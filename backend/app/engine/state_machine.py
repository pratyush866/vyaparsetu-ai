import re
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.config import CONFIG
from app.engine.doc_intake import parse_uploaded_document
from app.engine.rule_engine import DeterministicRuleEngine
from app.models.schemas import (
    AuditEvent,
    BusinessProfile,
    DecisionPack,
    DocumentIngestionResponse,
    ProfilePatchRequest,
    TurnResponse,
)
from app.outputs.decision_pack import build_decision_pack
from app.outputs.telemetry import build_telemetry
from app.rag.explainer import GroundedHinglishExplainer
from app.speech.stt import STTAdapter
from app.speech.tts import TTSAdapter

SPOKEN_NUMBER_WORDS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3,
    "chaar": 4, "four": 4, "paanch": 5, "five": 5, "chhah": 6, "che": 6, "six": 6,
    "saat": 7, "seven": 7, "aath": 8, "eight": 8, "nau": 9, "nine": 9,
    "das": 10, "ten": 10, "gyarah": 11, "baara": 12, "barah": 12, "twelve": 12,
    "pandrah": 15, "fifteen": 15, "solah": 16, "atharah": 18, "eighteen": 18,
    "bees": 20, "twenty": 20, "pachis": 25, "pachees": 25, "twenty five": 25,
    "tees": 30, "pachaas": 50, "sau": 100,
}

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _normalize_hinglish_text(text: str) -> str:
    norm = text.translate(DEVANAGARI_DIGITS).lower()
    replacements = {
        "लाख": " lakh ",
        "करोड़": " crore ",
        "करोड": " crore ",
        "किराये": " rented ",
        "किराए": " rented ",
        "खुद की": " owned ",
        "अपनी": " apni ",
        "घर": " ghar ",
        "दुकान": " shop ",
        "नहीं": " nahi ",
        "हाँ": " haan ",
        "दिल्ली": " delhi ",
        "महाराष्ट्र": " maharashtra ",
        "उत्तर प्रदेश": " uttar pradesh ",
        "कर्नाटक": " karnataka ",
        "गुजरात": " gujarat ",
        "तमिलनाडु": " tamil nadu ",
        "राजस्थान": " rajasthan ",
        "बिहार": " bihar ",
        "हरियाणा": " haryana ",
        "पंजाब": " punjab ",
    }
    for src, dst in replacements.items():
        norm = norm.replace(src, dst)
    return norm


def extract_facts_hinglish(text: str, current: BusinessProfile) -> Tuple[BusinessProfile, List[str]]:
    """Deterministic Hinglish/Hindi/English business fact extractor.
    Returns updated profile copy and list of changed field names.
    """
    low = _normalize_hinglish_text(text)
    updated = current.model_copy(deep=True)
    changed: List[str] = []

    def set_field(name: str, value: object) -> None:
        if getattr(updated, name) != value:
            setattr(updated, name, value)
            changed.append(name)

    # 0. Optional Business Name extraction
    name_match = re.search(
        r"(?:business\s+(?:ka\s+)?na+m|shop\s+(?:ka\s+)?na+m|company\s+name)\s*(?:is|hai|:)?\s*([a-z0-9 &'\-]{2,40}?)(?:\s+(?:hai|h|me|mein|,)|$)",
        low,
    )
    if name_match:
        set_field("business_name", name_match.group(1).strip().title())

    # 1. Business type
    if any(k in low for k in ["start nahi", "not started", "abhi shuru nahi", "no business"]):
        set_field("business_type", "not_started")
    elif any(k in low for k in ["cloud kitchen", "tiffin", "delivery kitchen", "kitchen", "restaurant", "cafe", "dhaba", "hotel", "eatery"]):
        set_field("business_type", "cloud_kitchen")
    elif any(k in low for k in ["manufactur", "factory", "processing", "bakery", "mithai", "sweet shop"]):
        set_field("business_type", "food_manufacturer")
    elif any(k in low for k in ["catering", "caterer"]):
        set_field("business_type", "catering")
    elif any(k in low for k in ["retail", "kirana", "shop", "trader", "store", "grocery"]):
        set_field("business_type", "retail_trader")

    # 2. Turnover extraction (supports "10 lakh", "18L", "1.5Cr", "₹18,00,000", spoken words)
    compact_low = low.replace(",", "")
    lakh_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l\b)", compact_low)
    crore_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:crore|crores|cr\b)", compact_low)
    raw_num_match = re.search(r"(?:turnover\s*(?:is|hai|:)?|rs\.?|inr|₹)\s*(\d{5,9})\b", compact_low)
    if lakh_match:
        set_field("annual_turnover_inr", int(float(lakh_match.group(1)) * 100_000))
    elif crore_match:
        set_field("annual_turnover_inr", int(float(crore_match.group(1)) * 10_000_000))
    elif raw_num_match:
        set_field("annual_turnover_inr", int(raw_num_match.group(1)))
    else:
        for word, num in SPOKEN_NUMBER_WORDS.items():
            if re.search(rf"\b{re.escape(word)}\s+(?:lakh|lakhs|lac|lacs)\b", compact_low):
                set_field("annual_turnover_inr", num * 100_000)
                break
            if re.search(rf"\b{re.escape(word)}\s+(?:crore|crores)\b", compact_low):
                set_field("annual_turnover_inr", num * 10_000_000)
                break

    # 3. Premises type
    if any(k in low for k in ["shared", "coworking", "dono se", "hybrid"]):
        set_field("premises_type", "shared_kitchen")
    elif any(k in low for k in ["no premises", "koi premises nahi", "jagah nahi"]):
        set_field("premises_type", "none")
    elif any(k in low for k in ["rent", "rented", "kiraye", "lease"]):
        set_field("premises_type", "rented")
    elif any(k in low for k in ["home", "ghar"]):
        set_field("premises_type", "home_based")
    elif any(k in low for k in ["owned", "apni", "khud ki"]):
        set_field("premises_type", "owned")

    # 4. State & major Indian city -> state detection
    state_aliases = {
        "maharashtra": "Maharashtra", "mumbai": "Maharashtra", "pune": "Maharashtra", "nagpur": "Maharashtra", "thane": "Maharashtra",
        "delhi": "Delhi", "new delhi": "Delhi",
        "uttar pradesh": "Uttar Pradesh", "up": "Uttar Pradesh", "noida": "Uttar Pradesh", "lucknow": "Uttar Pradesh", "kanpur": "Uttar Pradesh", "agra": "Uttar Pradesh", "varanasi": "Uttar Pradesh",
        "karnataka": "Karnataka", "bengaluru": "Karnataka", "bangalore": "Karnataka", "mysuru": "Karnataka",
        "gujarat": "Gujarat", "ahmedabad": "Gujarat", "surat": "Gujarat", "vadodara": "Gujarat",
        "tamil nadu": "Tamil Nadu", "chennai": "Tamil Nadu", "coimbatore": "Tamil Nadu",
        "rajasthan": "Rajasthan", "jaipur": "Rajasthan", "udaipur": "Rajasthan",
        "bihar": "Bihar", "patna": "Bihar",
        "west bengal": "West Bengal", "kolkata": "West Bengal",
        "haryana": "Haryana", "gurugram": "Haryana", "gurgaon": "Haryana", "faridabad": "Haryana",
        "madhya pradesh": "Madhya Pradesh", "mp": "Madhya Pradesh", "bhopal": "Madhya Pradesh", "indore": "Madhya Pradesh",
        "punjab": "Punjab", "chandigarh": "Punjab", "ludhiana": "Punjab", "amritsar": "Punjab",
        "telangana": "Telangana", "hyderabad": "Telangana",
        "kerala": "Kerala", "kochi": "Kerala",
    }
    for alias, norm in state_aliases.items():
        if re.search(rf"\b{re.escape(alias)}\b", low):
            set_field("state", norm)
            break

    # 5. Interstate supply (supports flipping back to local/False)
    if any(k in low for k in ["interstate nahi", "inter-state nahi", "sirf ek state", "only local", "within state"]):
        set_field("interstate_supply", False)
    elif any(k in low for k in ["interstate", "inter-state", "doosre state", "all india", "multiple states"]):
        set_field("interstate_supply", True)

    # 6. Conflicting statutory info detection (supports resolution)
    if any(k in low for k in ["mismatch nahi", "conflict nahi", "koi conflict nahi", "resolve ho gaya", "resolved"]):
        set_field("has_conflicting_info", False)
        set_field("conflict_details", None)
    elif any(k in low for k in ["alag-alag", "different", "mismatch", "conflict", "gst aur udyam"]):
        set_field("has_conflicting_info", True)
        set_field(
            "conflict_details",
            "User reported mismatch across GST and Udyam business categories requiring authority clarification.",
        )

    # 7. Documents available / missing extraction (clause-aware multi-doc negation)
    doc_keywords = {
        "pan": ["pan card", "pan"],
        "aadhaar": ["aadhaar", "aadhar", "id proof"],
        "rent_agreement": ["rent agreement", "lease agreement"],
        "noc_owner": ["owner noc", "landlord noc", "noc"],
        "electricity_bill": ["electricity bill", "bijli bill", "sale deed"],
        "fsms_plan": ["fsms", "safety plan"],
        "layout_plan": ["layout", "blueprint"],
        "water_test_report": ["water report", "water test", "nabl"],
    }
    docs = list(updated.documents_available)
    sub_clauses = re.split(r"[,;.]|\b(?:lekin|par|magar|but|however)\b", low)
    for clause in sub_clauses:
        clause = clause.strip()
        if not clause:
            continue
        clause_negated = bool(re.search(r"\b(?:nahi|missing|without|no)\b", clause))
        for doc_key, kws in doc_keywords.items():
            for kw in kws:
                if re.search(rf"\b{re.escape(kw)}\b", clause):
                    if clause_negated:
                        if doc_key in docs:
                            docs.remove(doc_key)
                    elif doc_key not in docs:
                        docs.append(doc_key)
                    break
    if docs != updated.documents_available:
        updated.documents_available = docs
        changed.append("documents_available")

    return updated, changed


class SessionManager:
    """In-memory session store managing workflow state, RAG, speech adapters, audit trails, and decision packs."""

    def __init__(self, engine: Optional[DeterministicRuleEngine] = None) -> None:
        self.engine = engine or DeterministicRuleEngine()
        self.explainer = GroundedHinglishExplainer()
        self.stt = STTAdapter()
        self.tts = TTSAdapter()
        self.sessions: Dict[str, dict] = {}

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_session(self, initial_profile: BusinessProfile | None = None) -> str:
        sid = str(uuid.uuid4())[:8]
        profile = initial_profile or BusinessProfile()
        self.sessions[sid] = {
            "profile": profile,
            "pending_confirmation": None,
            "audit_trail": [
                AuditEvent(
                    timestamp=self._now(),
                    event_type="SESSION_STARTED",
                    detail=f"Initialized single-journey navigator ({self.engine.rule_pack['journey_name']}).",
                )
            ],
        }
        return sid

    def process_turn(
        self,
        session_id: str,
        message: str,
        stt_confidence: float = 1.0,
        latency_ms: float = 12.0,
        stt_provider: str = "text",
        audio_seconds: float = 0.0,
    ) -> TurnResponse:
        if session_id not in self.sessions:
            raise KeyError(f"Session '{session_id}' not found.")

        sess = self.sessions[session_id]
        old_profile: BusinessProfile = sess["profile"]
        audit: List[AuditEvent] = sess["audit_trail"]

        # Handle confirmation of a previously held low-confidence utterance
        effective_message = message.strip()
        if sess.get("pending_confirmation") and effective_message.lower() in (
            "haan", "haan ji", "yes", "confirm", "sahi hai", "ok", "theek hai"
        ):
            effective_message = sess["pending_confirmation"]
            sess["pending_confirmation"] = None
            audit.append(
                AuditEvent(
                    timestamp=self._now(),
                    event_type="STT_CONFIRMED",
                    detail=f"User confirmed previously unclear utterance: \"{effective_message}\"",
                )
            )
        elif stt_confidence < CONFIG.stt_confidence_threshold:
            if effective_message:
                sess["pending_confirmation"] = effective_message
            audit.append(
                AuditEvent(
                    timestamp=self._now(),
                    event_type="LOW_STT_CONFIDENCE",
                    detail=(
                        f"Audio confidence {stt_confidence:.2f} below {CONFIG.stt_confidence_threshold:.2f} "
                        f"threshold ({stt_provider}); requested confirmation."
                    ),
                )
            )
            state, pathway, missing_facts, buckets, checklist = self.engine.evaluate(old_profile)
            clauses = self.explainer.collect_relevant_clauses(state, buckets, effective_message)
            if not effective_message:
                reply = (
                    "Aawaz clear nahi aayi ya STT service configured nahi hai. "
                    "Kripya apna business type, turnover aur premises dubara bolein ya type karein."
                )
            else:
                reply = (
                    "Aawaz thodi unclear thi (background noise). Kripya confirm karein ('haan' bolein) "
                    f"ya dubara bolein: \"{effective_message}\""
                )
            audio_url = self.tts.register_clip(reply)
            return TurnResponse(
                session_id=session_id,
                transcript=effective_message,
                reply_text=reply,
                tts_text=reply,
                reply_audio_url=audio_url,
                state=state,
                pathway=pathway,
                missing_facts=missing_facts,
                buckets=buckets,
                checklist=checklist,
                retrieved_clauses=clauses,
                profile=old_profile,
                telemetry=build_telemetry(
                    latency_ms=latency_ms,
                    stt_confidence=stt_confidence,
                    audio_seconds=audio_seconds,
                    stt_provider=stt_provider,
                    rag_mode="guardrail_confirmation",
                ),
                needs_confirmation=True,
            )

        sess["pending_confirmation"] = None
        new_profile, changed_fields = extract_facts_hinglish(effective_message, old_profile)
        fact_changed = any(
            getattr(old_profile, f) is not None and f != "documents_available" for f in changed_fields
        )
        sess["profile"] = new_profile

        if changed_fields:
            audit.append(
                AuditEvent(
                    timestamp=self._now(),
                    event_type="FACT_CHANGE_RE_EVAL" if fact_changed else "FACTS_UPDATED",
                    detail=f"Updated fields: {', '.join(changed_fields)}",
                )
            )

        state, pathway, missing_facts, buckets, checklist = self.engine.evaluate(new_profile)
        audit.append(
            AuditEvent(
                timestamp=self._now(),
                event_type="RULE_EVALUATION",
                detail=f"State={state}, Pathway={pathway}",
            )
        )

        rag_out = self.explainer.explain(
            user_query=effective_message,
            state=state,
            pathway=pathway,
            missing_facts=missing_facts,
            buckets=buckets,
            checklist=checklist,
            fact_changed=fact_changed,
        )
        reply_text = str(rag_out["reply_text"])
        tts_text = str(rag_out["tts_text"])
        audio_url = self.tts.register_clip(tts_text)

        return TurnResponse(
            session_id=session_id,
            transcript=effective_message,
            reply_text=reply_text,
            tts_text=tts_text,
            reply_audio_url=audio_url,
            state=state,
            pathway=pathway,
            missing_facts=missing_facts,
            buckets=buckets,
            checklist=checklist,
            retrieved_clauses=rag_out["clauses"],  # type: ignore[arg-type]
            profile=new_profile,
            telemetry=build_telemetry(
                latency_ms=latency_ms,
                stt_confidence=stt_confidence,
                tokens_used=int(rag_out["tokens_used"]),  # type: ignore[arg-type]
                audio_seconds=audio_seconds,
                tts_chars=len(tts_text) if audio_url else 0,
                stt_provider=stt_provider,
                rag_mode=str(rag_out["rag_mode"]),
            ),
            fact_changed=fact_changed,
        )

    def process_audio_turn(
        self,
        session_id: str,
        audio_bytes: bytes,
        filename: str = "audio.wav",
        hint_transcript: Optional[str] = None,
        hint_confidence: Optional[float] = None,
    ) -> TurnResponse:
        if session_id not in self.sessions:
            raise KeyError(f"Session '{session_id}' not found.")
        stt_res = self.stt.transcribe(
            audio_bytes=audio_bytes,
            filename=filename,
            hint_transcript=hint_transcript,
            hint_confidence=hint_confidence,
        )
        return self.process_turn(
            session_id=session_id,
            message=stt_res.transcript,
            stt_confidence=stt_res.confidence,
            stt_provider=stt_res.provider,
            audio_seconds=stt_res.audio_seconds,
        )

    def ingest_document(
        self,
        session_id: str,
        filename: str,
        content_bytes: bytes,
        declared_doc_key: Optional[str] = None,
    ) -> DocumentIngestionResponse:
        if session_id not in self.sessions:
            raise KeyError(f"Session '{session_id}' not found.")

        sess = self.sessions[session_id]
        profile: BusinessProfile = sess["profile"].model_copy(deep=True)
        audit: List[AuditEvent] = sess["audit_trail"]

        res = parse_uploaded_document(filename, content_bytes, declared_doc_key)
        if res.doc_quality == "conflict_detected":
            profile.has_conflicting_info = True
            profile.conflict_details = res.conflict_detail
        elif res.doc_quality == "verified":
            docs = list(profile.documents_available)
            for dk in res.detected_docs:
                if dk not in docs:
                    docs.append(dk)
            profile.documents_available = docs

        sess["profile"] = profile
        audit.append(
            AuditEvent(
                timestamp=self._now(),
                event_type="DOC_INGESTED",
                detail=f"{res.doc_quality.upper()}: {res.note}",
            )
        )
        state, pathway, _, buckets, checklist = self.engine.evaluate(profile)
        clauses = self.explainer.collect_relevant_clauses(state, buckets)
        return DocumentIngestionResponse(
            session_id=session_id,
            filename=filename,
            detected_docs=res.detected_docs,
            doc_quality=res.doc_quality,  # type: ignore[arg-type]
            note=res.note,
            state=state,
            pathway=pathway,
            buckets=buckets,
            checklist=checklist,
            retrieved_clauses=clauses,
            profile=profile,
        )

    def patch_profile(self, session_id: str, patch: ProfilePatchRequest) -> DecisionPack:
        if session_id not in self.sessions:
            raise KeyError(f"Session '{session_id}' not found.")

        sess = self.sessions[session_id]
        profile: BusinessProfile = sess["profile"].model_copy(deep=True)
        audit: List[AuditEvent] = sess["audit_trail"]
        changed_fields: List[str] = []

        for field in (
            "business_name",
            "business_type",
            "annual_turnover_inr",
            "premises_type",
            "interstate_supply",
            "state",
            "has_conflicting_info",
            "conflict_details",
        ):
            val = getattr(patch, field)
            if val is not None and getattr(profile, field) != val:
                setattr(profile, field, val)
                changed_fields.append(field)

        if patch.toggle_doc_key:
            docs = list(profile.documents_available)
            if patch.toggle_doc_key in docs:
                docs.remove(patch.toggle_doc_key)
                action = "removed"
            else:
                docs.append(patch.toggle_doc_key)
                action = "verified"
            profile.documents_available = docs
            audit.append(
                AuditEvent(
                    timestamp=self._now(),
                    event_type="DOC_TOGGLED_MANUAL",
                    detail=f"Document '{patch.toggle_doc_key}' manually {action} by user.",
                )
            )

        if changed_fields:
            audit.append(
                AuditEvent(
                    timestamp=self._now(),
                    event_type="FACT_CHANGE_RE_EVAL",
                    detail=f"Profile fields updated via UI editor: {', '.join(changed_fields)}",
                )
            )

        sess["profile"] = profile
        return self.get_decision_pack(session_id)

    def get_decision_pack(self, session_id: str) -> DecisionPack:
        if session_id not in self.sessions:
            raise KeyError(f"Session '{session_id}' not found.")
        sess = self.sessions[session_id]
        profile: BusinessProfile = sess["profile"]
        state, pathway, _, buckets, checklist = self.engine.evaluate(profile)
        clauses = self.explainer.collect_relevant_clauses(state, buckets)
        return build_decision_pack(
            session_id=session_id,
            journey_name=self.engine.rule_pack["journey_name"],
            state=state,
            pathway=pathway,
            profile=profile,
            buckets=buckets,
            checklist=checklist,
            retrieved_clauses=clauses,
            audit_trail=sess["audit_trail"],
        )
