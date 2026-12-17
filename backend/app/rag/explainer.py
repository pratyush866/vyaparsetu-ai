import re
from typing import Dict, List, Optional, Tuple

import httpx

from app.config import CONFIG
from app.models.schemas import (
    ChecklistItem,
    ClauseSnippet,
    FourBuckets,
    SessionStateEnum,
)
from app.rag.indexer import OfficialClauseIndexer

FACT_PROMPTS = {
    "business_type": "Aapka business kis type ka hai? (jaise cloud kitchen, food manufacturer, catering, ya retail trader)",
    "annual_turnover_inr": "Aapka estimated annual turnover (saalana bikri) kitna hai? (jaise 10 lakh ya 18 lakh)",
    "premises_type": "Aapki dukaan/kitchen apni (owned) hai, rented hai, ya home-based/shared kitchen hai?",
    "state": "Aapka business kis state me operate karta hai? (jaise Maharashtra, Delhi, UP)",
}


def _strip_markdown_for_tts(text: str) -> str:
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    # Remove bracketed clause IDs in spoken TTS so Indian neural voice flows naturally
    cleaned = re.sub(r"\((?:FSSAI|UDYAM)-[A-Z0-9.\-,\s]+\)", "", cleaned)
    cleaned = cleaned.replace("INR 12,00,000", "12 lakh rupaye")
    cleaned = cleaned.replace("INR 20,00,00,000", "20 crore rupaye")
    cleaned = cleaned.replace("₹", "rupaye ")
    cleaned = re.sub(r"\bFSSAI\b", "F S S A I", cleaned)
    cleaned = re.sub(r"\bFSMS\b", "F S M S", cleaned)
    cleaned = re.sub(r"\bNABL\b", "N A B L", cleaned)
    cleaned = re.sub(r"\bNOC\b", "N O C", cleaned)
    cleaned = re.sub(r"\bGST\b", "G S T", cleaned)
    cleaned = cleaned.replace("\n- ", ". ").replace("\n", ". ")
    return re.sub(r"\s+", " ", cleaned).strip()


class GroundedHinglishExplainer:
    """Generates Hinglish explanations strictly constrained by deterministic rule outputs
    and retrieved official government clauses. Never overrides pathway or bucket status.
    """

    def __init__(self, indexer: Optional[OfficialClauseIndexer] = None) -> None:
        self.indexer = indexer or OfficialClauseIndexer()

    def collect_relevant_clauses(
        self,
        state: SessionStateEnum,
        buckets: FourBuckets,
        user_query: str = "",
    ) -> List[ClauseSnippet]:
        clause_ids: List[str] = []
        for item in buckets.unresolved + buckets.applicable + buckets.conditional:
            clause_ids.append(item.clause_id)
        if user_query.strip():
            for hit in self.indexer.search(user_query, top_k=2):
                if hit.clause_id not in clause_ids:
                    clause_ids.append(hit.clause_id)
        if state == "CLARIFYING_FACTS" and not clause_ids:
            return self.indexer.search(user_query or "FSSAI registration turnover premises", top_k=2)
        return self.indexer.get_by_ids(clause_ids)

    def _build_local_reply(
        self,
        state: SessionStateEnum,
        pathway: Optional[str],
        missing_facts: List[str],
        buckets: FourBuckets,
        checklist: List[ChecklistItem],
        clauses: List[ClauseSnippet],
        fact_changed: bool,
    ) -> str:
        clause_refs = ", ".join(c.clause_id for c in clauses[:3])
        if state == "INELIGIBLE":
            summary = clauses[0].summary if clauses else "Operational business aur valid premises zaroori hai."
            return (
                f"Aapka business abhi eligibility prerequisite poora nahi karta ({clause_refs or 'FSSAI-ELIG-01'}). "
                f"Official rule: {summary} Isliye abhi mock submission draft nahi ban sakta."
            )
        if state == "CLARIFYING_FACTS":
            questions = [FACT_PROMPTS[f] for f in missing_facts if f in FACT_PROMPTS]
            return "Sahi regulatory pathway nikalne ke liye mujhe kuch aur jaankari chahiye:\n- " + "\n- ".join(questions)
        if state == "ESCALATION_REQUIRED":
            reasons = "; ".join(u.reason for u in buckets.unresolved)
            return (
                f"Pathway estimate: {pathway}. Lekin unresolved/conflicting case mila hai ({clause_refs or 'FSSAI-ESC-01'}): "
                f"{reasons}. Main khud approval claim nahi kar sakta — maine Authority Escalation Brief taiyar kar diya hai."
            )
        if state == "AWAITING_DOCS":
            missing_names = [c.doc_name for c in checklist if c.status in ("Missing", "Conditional")]
            prefix = "Turnover/facts update ho gaye hain! " if fact_changed else ""
            primary_summary = clauses[0].summary if clauses else ""
            cite_note = f" ({clause_refs})" if clause_refs else ""
            return (
                f"{prefix}Aapke liye applicable pathway hai: **{pathway}**{cite_note}.\n"
                f"Abhi ye {len(missing_names)} document(s) missing hain: {', '.join(missing_names)}. "
                f"{primary_summary} Jab aap ye documents confirm/upload karenge, tab Mock Submission Draft taiyar hoga."
            )
        return (
            f"Badhai ho! **{pathway}** ke liye saari mandatory jaankari aur documents verified hain ({clause_refs}). "
            "Maine aapka **Regulatory-Readiness Decision Pack** aur **Draft Mock Submission** taiyar kar diya hai "
            "(Note: Ye sirf mock draft hai, real government submission nahi)."
        )

    def _call_llm_grounded(
        self,
        user_query: str,
        state: SessionStateEnum,
        pathway: Optional[str],
        missing_facts: List[str],
        buckets: FourBuckets,
        checklist: List[ChecklistItem],
        clauses: List[ClauseSnippet],
        fact_changed: bool,
    ) -> Optional[Tuple[str, int, str]]:
        """Optional live LLM Hinglish explainer via OpenAI/Gemini HTTP API.
        Returns (reply_text, tokens_used, mode) or None on fallback.
        """
        missing_docs = [c.doc_name for c in checklist if c.status in ("Missing", "Conditional")]
        clause_block = "\n".join(
            f"- [{c.clause_id}] {c.title} ({c.source}): {c.summary}" for c in clauses
        )
        system_prompt = (
            "You are VyaparSetu AI, a strict voice-first Hinglish MSME compliance guide. "
            "CRITICAL RULES: "
            "1) NEVER change or contradict the deterministic State, Pathway, or Missing Docs provided below. "
            "2) Cite at least one exact [clause_id] from the Official Clauses list. "
            "3) Never claim real government submission or regulatory approval. "
            "4) Respond in warm, simple Hinglish (Roman Hindi + English terms) in <= 4 sentences."
        )
        user_prompt = (
            f"User utterance: {user_query}\n"
            f"Deterministic State: {state}\n"
            f"Deterministic Pathway: {pathway}\n"
            f"Fact Changed Mid-Flow: {fact_changed}\n"
            f"Missing Facts: {missing_facts}\n"
            f"Missing Docs: {missing_docs}\n"
            f"Unresolved Reasons: {[u.reason for u in buckets.unresolved]}\n"
            f"Official Clauses:\n{clause_block}\n"
        )

        try:
            if CONFIG.openai_api_key:
                resp = httpx.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {CONFIG.openai_api_key}"},
                    json={
                        "model": CONFIG.openai_model,
                        "temperature": 0.2,
                        "max_tokens": 220,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                    timeout=8.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["choices"][0]["message"]["content"].strip()
                    tokens = int(data.get("usage", {}).get("total_tokens", 280))
                    # Strict guardrail: verify at least one valid clause_id is cited when clauses exist
                    if not clauses or any(c.clause_id in text for c in clauses):
                        return text, tokens, f"openai:{CONFIG.openai_model}"

            if CONFIG.gemini_api_key:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{CONFIG.gemini_model}:generateContent?key={CONFIG.gemini_api_key}"
                )
                resp = httpx.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 220},
                    },
                    timeout=8.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    usage = data.get("usageMetadata", {})
                    tokens = int(usage.get("totalTokenCount", 280))
                    if not clauses or any(c.clause_id in text for c in clauses):
                        return text, tokens, f"gemini:{CONFIG.gemini_model}"
        except Exception:
            return None
        return None

    def explain(
        self,
        user_query: str,
        state: SessionStateEnum,
        pathway: Optional[str],
        missing_facts: List[str],
        buckets: FourBuckets,
        checklist: List[ChecklistItem],
        fact_changed: bool = False,
    ) -> Dict[str, object]:
        clauses = self.collect_relevant_clauses(state, buckets, user_query)
        llm_res = self._call_llm_grounded(
            user_query, state, pathway, missing_facts, buckets, checklist, clauses, fact_changed
        )
        if llm_res is not None:
            reply_text, tokens_used, mode = llm_res
        else:
            reply_text = self._build_local_reply(
                state, pathway, missing_facts, buckets, checklist, clauses, fact_changed
            )
            tokens_used = 0
            mode = "grounded_local"

        return {
            "reply_text": reply_text,
            "tts_text": _strip_markdown_for_tts(reply_text),
            "clauses": clauses,
            "tokens_used": tokens_used,
            "rag_mode": mode,
        }
