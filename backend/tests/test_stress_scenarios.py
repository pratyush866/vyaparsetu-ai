import io
import json
import struct
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.engine.rule_engine import DeterministicRuleEngine
from app.main import app
from app.models.schemas import BusinessProfile

client = TestClient(app)


def _make_wav_bytes(amplitude: int = 8000, seconds: float = 0.5) -> bytes:
    buf = io.BytesIO()
    rate = 16000
    frames = int(rate * seconds)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        sample = struct.pack("<h", amplitude)
        wf.writeframes(sample * frames)
    return buf.getvalue()


def test_stress_suite_all_five() -> None:
    res = client.post("/api/evaluate/stress-suite")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 5
    assert data["all_passed"] is True, f"Stress suite failed: {data}"


def test_happy_path_mock_draft_unlocked_and_export() -> None:
    start = client.post("/api/session/start").json()
    sid = start["session_id"]

    # Turn 1: Incomplete facts -> must ask clarifying questions
    t1 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Mera cloud kitchen hai", "stt_confidence": 0.95},
    ).json()
    assert t1["state"] == "CLARIFYING_FACTS"
    assert "annual_turnover_inr" in t1["missing_facts"]

    # Turn 2: Provide remaining facts + all required docs for Basic Registration
    t2 = client.post(
        f"/api/session/{sid}/turn",
        json={
            "message": "Turnover 9 lakh hai, Delhi me owned shop hai, PAN, Aadhaar aur electricity bill hai",
            "stt_confidence": 0.95,
        },
    ).json()
    assert t2["state"] == "READY_FOR_MOCK_DRAFT"
    assert t2["pathway"] == "FSSAI Basic Registration (Form A)"
    assert len(t2["retrieved_clauses"]) >= 1

    pack = client.get(f"/api/session/{sid}/decision-pack").json()
    assert pack["mock_submission_draft"] is not None
    assert pack["mock_submission_draft"]["is_mock"] is True

    # Export JSON & HTML
    exp_json = client.get(f"/api/session/{sid}/decision-pack/export?format=json")
    assert exp_json.status_code == 200
    assert "attachment" in exp_json.headers.get("content-disposition", "")

    exp_html = client.get(f"/api/session/{sid}/decision-pack/export?format=html")
    assert exp_html.status_code == 200
    assert "MOCK DECISION PACK ONLY" in exp_html.text
    assert "Immutable Session Audit Trail" in exp_html.text


def test_low_stt_confidence_guardrail_and_confirmation() -> None:
    sid = client.post("/api/session/start").json()["session_id"]
    t1 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned hai", "stt_confidence": 0.42},
    ).json()
    assert t1["needs_confirmation"] is True
    assert "confirm" in t1["reply_text"].lower()
    assert t1["profile"]["annual_turnover_inr"] is None

    # Confirming with "haan" applies the pending utterance
    t2 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "haan", "stt_confidence": 0.95},
    ).json()
    assert t2["profile"]["annual_turnover_inr"] == 1_000_000
    assert t2["pathway"] == "FSSAI Basic Registration (Form A)"


def test_audio_turn_upload_and_silent_disclosure() -> None:
    sid = client.post("/api/session/start").json()["session_id"]

    # Loud WAV with hybrid hint transcript succeeds
    loud_wav = _make_wav_bytes(amplitude=6000)
    res_ok = client.post(
        f"/api/session/{sid}/audio-turn",
        files={"audio": ("voice.wav", loud_wav, "audio/wav")},
        data={"hint_transcript": "Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned premises hai"},
    )
    assert res_ok.status_code == 200
    d_ok = res_ok.json()
    assert d_ok["pathway"] == "FSSAI Basic Registration (Form A)"

    # Silent WAV forces low-confidence confirmation guardrail
    silent_wav = _make_wav_bytes(amplitude=0)
    res_low = client.post(
        f"/api/session/{sid}/audio-turn",
        files={"audio": ("silent.wav", silent_wav, "audio/wav")},
        data={"hint_transcript": "turnover 18 lakh"},
    )
    assert res_low.status_code == 200
    assert res_low.json()["needs_confirmation"] is True


def test_document_upload_intake_and_unreadable_and_conflict() -> None:
    sid = client.post("/api/session/start").json()["session_id"]
    client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Mera cloud kitchen hai Maharashtra me, turnover 8 lakh hai, rented shop hai, PAN aur Aadhaar hai"},
    )

    # Empty/corrupt file safely flagged unreadable
    bad = client.post(
        f"/api/session/{sid}/upload-doc",
        files={"file": ("blur.png", b"tiny", "image/png")},
    ).json()
    assert bad["doc_quality"] == "unreadable"
    assert bad["state"] == "AWAITING_DOCS"

    # Upload Rent Agreement + NOC text -> unlocks READY_FOR_MOCK_DRAFT
    client.post(
        f"/api/session/{sid}/upload-doc",
        files={"file": ("rent.txt", b"Registered Rent Agreement between Landlord and Tenant", "text/plain")},
    )
    noc = client.post(
        f"/api/session/{sid}/upload-doc",
        files={"file": ("noc.txt", b"Landlord No Objection Certificate for FSSAI food business", "text/plain")},
    ).json()
    assert noc["doc_quality"] == "verified"
    assert noc["state"] == "READY_FOR_MOCK_DRAFT"

    # Uploading a conflicting GST/Udyam doc triggers ESCALATION_REQUIRED
    conf = client.post(
        f"/api/session/{sid}/upload-doc",
        files={"file": ("gst_udyam.txt", b"GST shows trading but Udyam shows manufacturing mismatch", "text/plain")},
    ).json()
    assert conf["doc_quality"] == "conflict_detected"
    assert conf["state"] == "ESCALATION_REQUIRED"


def test_benchmark_10_codemixed_utterances() -> None:
    res = client.get("/api/evaluate/benchmark")
    assert res.status_code == 200
    data = res.json()
    assert data["stress_suite"]["all_passed"] is True
    assert data["code_mixed_suite"]["total"] == 10
    assert data["code_mixed_suite"]["passed"] == 10, f"Code-mixed failures: {data['code_mixed_suite']}"


def test_swappable_unseen_rule_pack(tmp_path: Path) -> None:
    """Proves Billion Voices Reality Test: zero Python changes needed to load a new journey JSON pack."""
    custom_pack = {
        "journey_id": "udyam_msme_demo",
        "journey_name": "Udyam MSME Registration (Swapped Pack Demo)",
        "mandatory_facts": ["business_type", "annual_turnover_inr", "state"],
        "document_labels": {"pan": "PAN Card", "aadhaar": "Aadhaar Card"},
        "eligibility_exclusions": [],
        "pathways": [
            {
                "id": "micro",
                "name": "Udyam Micro Enterprise",
                "rule_id": "U-MICRO",
                "title": "Micro Enterprise Tier",
                "clause_id": "UDYAM-01",
                "reason_template": "Turnover INR {turnover:,} <= 5 Crore",
                "when": {"field": "annual_turnover_inr", "op": "lte", "value": 50000000},
            }
        ],
        "unresolved_rules": [],
        "document_groups": [
            {
                "rule_id": "U-DOC",
                "title": "Udyam KYC",
                "bucket": "Applicable",
                "clause_id": "UDYAM-01",
                "reason": "PAN & Aadhaar required.",
                "when": {"always": True},
                "docs": [
                    {"doc_key": "pan", "required": True, "note": "PAN required."},
                    {"doc_key": "aadhaar", "required": True, "note": "Aadhaar required."},
                ],
            }
        ],
    }
    custom_clauses = {
        "journey_id": "udyam_msme_demo",
        "journey_name": "Udyam MSME Registration",
        "clauses": {
            "UDYAM-01": {
                "clause_id": "UDYAM-01",
                "title": "MSME Micro Definition",
                "source": "MSMED Notification S.O. 2119(E)",
                "summary": "Micro enterprises have turnover up to INR 5 Crore.",
            }
        },
    }
    rp = tmp_path / "pack.json"
    cp = tmp_path / "clauses.json"
    rp.write_text(json.dumps(custom_pack), encoding="utf-8")
    cp.write_text(json.dumps(custom_clauses), encoding="utf-8")

    engine = DeterministicRuleEngine(rule_pack_path=rp, clauses_path=cp)
    state, pathway, _, buckets, _ = engine.evaluate(
        BusinessProfile(
            business_type="retail_trader",
            annual_turnover_inr=2_500_000,
            state="Maharashtra",
            documents_available=["pan", "aadhaar"],
        )
    )
    assert state == "READY_FOR_MOCK_DRAFT"
    assert pathway == "Udyam Micro Enterprise"
    assert buckets.applicable[0].clause_id == "UDYAM-01"


def test_city_cafe_compact_lakh_and_profile_patch() -> None:
    sid = client.post("/api/session/start").json()["session_id"]

    # Compact "18L" + city "Mumbai" + "cafe"
    t1 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Mera cafe hai Mumbai me, turnover 18L, rented shop hai"},
    ).json()
    assert t1["profile"]["business_type"] == "cloud_kitchen"
    assert t1["profile"]["annual_turnover_inr"] == 1_800_000
    assert t1["profile"]["state"] == "Maharashtra"
    assert t1["pathway"] == "FSSAI State License (Form B)"

    # Patch profile via UI editor endpoint (change turnover down to 9L + toggle docs)
    patched = client.patch(
        f"/api/session/{sid}/profile",
        json={"annual_turnover_inr": 900_000, "premises_type": "owned"},
    ).json()
    assert patched["pathway"] == "FSSAI Basic Registration (Form A)"
    assert any(ev["event_type"] == "FACT_CHANGE_RE_EVAL" for ev in patched["audit_trail"])

    for dk in ("pan", "aadhaar", "electricity_bill"):
        patched = client.patch(
            f"/api/session/{sid}/profile",
            json={"toggle_doc_key": dk},
        ).json()
    assert patched["state"] == "READY_FOR_MOCK_DRAFT"
    assert patched["mock_submission_draft"]["is_mock"] is True


def test_indian_neural_tts_voices_and_clip() -> None:
    voices = client.get("/api/tts/voices")
    assert voices.status_code == 200
    assert "hi-IN-SwaraNeural" in voices.json()

    sid = client.post("/api/session/start").json()["session_id"]
    turn = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned premises hai"},
    ).json()
    assert turn["reply_audio_url"] and turn["reply_audio_url"].startswith("/api/audio/")

    audio_res = client.get(f"{turn['reply_audio_url']}?voice=hi-IN-SwaraNeural")
    assert audio_res.status_code == 200
    assert audio_res.headers["content-type"].startswith("audio/")
    assert len(audio_res.content) > 1000


def test_multidoc_negation_business_name_and_conflict_resolution() -> None:
    sid = client.post("/api/session/start").json()["session_id"]

    t1 = client.post(
        f"/api/session/{sid}/turn",
        json={
            "message": (
                "Mera business ka naam Sharma Tiffin hai, cloud kitchen hai Delhi me, "
                "turnover 10 lakh hai, rented shop hai, PAN aur Aadhaar hai, lekin rent agreement aur NOC nahi hai"
            )
        },
    ).json()
    assert t1["profile"]["business_name"] == "Sharma Tiffin"
    assert set(t1["profile"]["documents_available"]) == {"pan", "aadhaar"}
    assert "rent_agreement" not in t1["profile"]["documents_available"]
    assert "noc_owner" not in t1["profile"]["documents_available"]
    assert t1["state"] == "AWAITING_DOCS"

    # Trigger conflict & interstate, then resolve both
    t2 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Interstate supply karta hoon aur GST aur Udyam me mismatch hai"},
    ).json()
    assert t2["state"] == "ESCALATION_REQUIRED"
    assert t2["profile"]["interstate_supply"] is True

    t3 = client.post(
        f"/api/session/{sid}/turn",
        json={"message": "Interstate nahi karta sirf local hai, aur conflict resolve ho gaya, rent agreement aur NOC bhi mil gaya"},
    ).json()
    assert t3["profile"]["interstate_supply"] is False
    assert t3["profile"]["has_conflicting_info"] is False
    assert t3["pathway"] == "FSSAI Basic Registration (Form A)"
    assert t3["state"] == "READY_FOR_MOCK_DRAFT"
