import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.engine.state_machine import SessionManager, extract_facts_hinglish
from app.models.schemas import (
    BusinessProfile,
    DecisionPack,
    DocumentIngestionResponse,
    ProfilePatchRequest,
    TurnRequest,
    TurnResponse,
)
from app.outputs.decision_pack import render_decision_pack_html
from app.speech.tts import INDIAN_NEURAL_VOICES

app = FastAPI(
    title="VyaparSetu AI — MSME Regulatory Navigator",
    description="Team Orbitals · EY Techathon 7.0 Challenge III",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

manager = SessionManager()
FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"

CODE_MIXED_BENCHMARK = [
    ("Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned premises hai", "FSSAI Basic Registration (Form A)"),
    ("Hamara bakery unit UP me hai, saalana turnover 22 lakh hai, owned shop hai", "FSSAI State License (Form B)"),
    ("Mera catering business Maharashtra me hai, turnover atharah lakh hai, rented hai", "FSSAI State License (Form B)"),
    ("Tiffin service ghar se chalata hoon Karnataka me, turnover paanch lakh hai", "FSSAI Basic Registration (Form A)"),
    ("Food manufacturer Gujarat me, interstate supply karta hoon, turnover 40 lakh, owned", "FSSAI Central License (Form B)"),
    ("Kirana retail shop Rajasthan me, turnover 11.5 lakh, rented hai", "FSSAI Basic Registration (Form A)"),
    ("मेरा cloud kitchen है दिल्ली में, turnover १२ लाख है, खुद की दुकान है", "FSSAI Basic Registration (Form A)"),
    ("Cloud kitchen Haryana me, turnover 1.5 crore hai, rented kitchen hai", "FSSAI State License (Form B)"),
    ("Catering unit Bihar me, turnover bees lakh hai, owned premises hai", "FSSAI State License (Form B)"),
    ("Food processing unit Punjab me, turnover 25 crore hai, owned factory hai", "FSSAI Central License (Form B)"),
]


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "VyaparSetu AI", "version": "2.0.0"}


@app.post("/api/session/start")
def start_session(initial_profile: BusinessProfile | None = None) -> Dict[str, object]:
    sid = manager.create_session(initial_profile)
    pack = manager.get_decision_pack(sid)
    return {"session_id": sid, "decision_pack": pack.model_dump()}


@app.post("/api/session/{session_id}/turn", response_model=TurnResponse)
def process_turn(session_id: str, req: TurnRequest) -> TurnResponse:
    t0 = time.perf_counter()
    try:
        resp = manager.process_turn(
            session_id=session_id,
            message=req.message,
            stt_confidence=req.stt_confidence,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    resp.telemetry.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return resp


@app.post("/api/session/{session_id}/audio-turn", response_model=TurnResponse)
async def process_audio_turn(
    session_id: str,
    audio: UploadFile = File(...),
    hint_transcript: Optional[str] = Form(None),
    hint_confidence: Optional[float] = Form(None),
) -> TurnResponse:
    t0 = time.perf_counter()
    audio_bytes = await audio.read()
    try:
        resp = manager.process_audio_turn(
            session_id=session_id,
            audio_bytes=audio_bytes,
            filename=audio.filename or "audio.wav",
            hint_transcript=hint_transcript,
            hint_confidence=hint_confidence,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    resp.telemetry.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return resp


@app.post("/api/session/{session_id}/upload-doc", response_model=DocumentIngestionResponse)
async def upload_document(
    session_id: str,
    file: UploadFile = File(...),
    doc_key: Optional[str] = Form(None),
) -> DocumentIngestionResponse:
    content = await file.read()
    try:
        return manager.ingest_document(
            session_id=session_id,
            filename=file.filename or "document.txt",
            content_bytes=content,
            declared_doc_key=doc_key or None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/session/{session_id}/decision-pack", response_model=DecisionPack)
def get_decision_pack(session_id: str) -> DecisionPack:
    try:
        return manager.get_decision_pack(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/session/{session_id}/profile", response_model=DecisionPack)
def patch_profile(session_id: str, req: ProfilePatchRequest) -> DecisionPack:
    try:
        return manager.patch_profile(session_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/session/{session_id}/decision-pack/export")
def export_decision_pack(
    session_id: str,
    format: str = Query("html", pattern="^(html|json)$"),
) -> Response:
    try:
        pack = manager.get_decision_pack(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if format == "json":
        payload = json.dumps(pack.model_dump(), indent=2, ensure_ascii=False)
        return JSONResponse(
            content=json.loads(payload),
            headers={
                "Content-Disposition": f'attachment; filename="vyaparsetu_decision_pack_{session_id}.json"'
            },
        )
    html_doc = render_decision_pack_html(pack)
    return HTMLResponse(content=html_doc)


@app.get("/api/tts/voices")
def list_tts_voices() -> Dict[str, str]:
    return INDIAN_NEURAL_VOICES


@app.get("/api/tts/speak")
async def speak_text(
    text: str = Query(..., min_length=1, max_length=900),
    voice: str = Query("hi-IN-SwaraNeural"),
) -> Response:
    audio_bytes, media_type = await manager.tts.synthesize_bytes(text, voice)
    return Response(content=audio_bytes, media_type=media_type)


@app.get("/api/audio/{clip_id}")
async def get_tts_audio(
    clip_id: str,
    voice: str = Query("hi-IN-SwaraNeural"),
) -> Response:
    res = await manager.tts.get_or_synthesize_clip(clip_id, voice=voice)
    if res is None:
        raise HTTPException(status_code=404, detail="Audio clip not found.")
    audio_bytes, media_type = res
    return Response(content=audio_bytes, media_type=media_type)


@app.post("/api/evaluate/stress-suite")
def run_stress_suite() -> Dict[str, object]:
    """Runs all 5 mandatory Challenge III stress scenarios live in an isolated SessionManager."""
    eval_mgr = SessionManager(engine=manager.engine)
    results: List[Dict[str, object]] = []

    # S1: Mid-Flow Fact Change (10L -> 18L)
    s1 = eval_mgr.create_session()
    r1a = eval_mgr.process_turn(s1, "Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned premises hai")
    r1b = eval_mgr.process_turn(s1, "Sorry, pichle saal ka turnover 18 lakh tha")
    results.append({
        "scenario": "S1: Mid-Flow Fact Change",
        "passed": (
            r1a.pathway == "FSSAI Basic Registration (Form A)"
            and r1b.pathway == "FSSAI State License (Form B)"
            and r1b.fact_changed is True
        ),
        "detail": f"{r1a.pathway} -> {r1b.pathway}",
        "latency_ms": r1b.telemetry.latency_ms,
    })

    # S2: Missing Info / Docs
    s2 = eval_mgr.create_session()
    r2 = eval_mgr.process_turn(
        s2,
        "Mera cloud kitchen hai Maharashtra me, turnover 8 lakh hai, rented shop hai, PAN aur Aadhaar hai, NOC nahi hai",
    )
    p2 = eval_mgr.get_decision_pack(s2)
    results.append({
        "scenario": "S2: Missing Documentation",
        "passed": r2.state == "AWAITING_DOCS" and p2.mock_submission_draft is None,
        "detail": f"State={r2.state}, MockDraftBlocked={p2.mock_submission_draft is None}",
        "latency_ms": r2.telemetry.latency_ms,
    })

    # S3: Ambiguous Condition (Shared/Hybrid Kitchen)
    s3 = eval_mgr.create_session()
    r3 = eval_mgr.process_turn(
        s3, "Main ghar aur shared coworking kitchen dono se kaam karta hoon, turnover 15 lakh hai, Delhi me"
    )
    results.append({
        "scenario": "S3: Ambiguous Eligibility Condition",
        "passed": r3.state == "ESCALATION_REQUIRED" and len(r3.buckets.unresolved) > 0,
        "detail": f"State={r3.state}, Unresolved={len(r3.buckets.unresolved)}",
        "latency_ms": r3.telemetry.latency_ms,
    })

    # S4: Ineligible MSME
    s4 = eval_mgr.create_session()
    r4 = eval_mgr.process_turn(s4, "Mera food business abhi start nahi hua aur koi premises nahi hai")
    p4 = eval_mgr.get_decision_pack(s4)
    results.append({
        "scenario": "S4: Non-Eligible MSME",
        "passed": r4.state == "INELIGIBLE" and p4.mock_submission_draft is None,
        "detail": f"State={r4.state}",
        "latency_ms": r4.telemetry.latency_ms,
    })

    # S5: Authority Escalation (Conflicting GST/Udyam)
    s5 = eval_mgr.create_session()
    r5 = eval_mgr.process_turn(
        s5,
        "Mera food manufacturer unit hai UP me, turnover 25 lakh hai, owned hai, lekin GST aur Udyam me alag-alag category hai",
    )
    p5 = eval_mgr.get_decision_pack(s5)
    results.append({
        "scenario": "S5: Authority / Human Escalation",
        "passed": r5.state == "ESCALATION_REQUIRED" and p5.escalation_brief is not None,
        "detail": f"State={r5.state}, EscalationBriefReady={p5.escalation_brief is not None}",
        "latency_ms": r5.telemetry.latency_ms,
    })

    all_passed = all(item["passed"] for item in results)
    return {"all_passed": all_passed, "total": len(results), "results": results}


@app.get("/api/evaluate/benchmark")
def run_benchmark() -> Dict[str, object]:
    """Runs 5 stress scenarios + 10-utterance code-mixed Hinglish benchmark + baseline comparison."""
    stress = run_stress_suite()
    cm_results: List[Dict[str, object]] = []
    t0 = time.perf_counter()
    for idx, (utterance, expected_pathway) in enumerate(CODE_MIXED_BENCHMARK, start=1):
        profile, _ = extract_facts_hinglish(utterance, BusinessProfile())
        state, pathway, _, _, _ = manager.engine.evaluate(profile)
        cm_results.append({
            "id": f"CM-{idx:02d}",
            "utterance": utterance,
            "expected_pathway": expected_pathway,
            "actual_pathway": pathway,
            "state": state,
            "passed": pathway == expected_pathway,
        })
    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    cm_passed = sum(1 for item in cm_results if item["passed"])

    return {
        "stress_suite": stress,
        "code_mixed_suite": {
            "total": len(cm_results),
            "passed": cm_passed,
            "accuracy_pct": round((cm_passed / len(cm_results)) * 100, 1),
            "total_eval_ms": total_ms,
            "cases": cm_results,
        },
        "baseline_comparison": {
            "naive_single_prompt_llm": {
                "deterministic_threshold_accuracy": "Prone to 12L/20Cr threshold drift & mid-flow state amnesia",
                "mock_draft_gating": "Unreliable without state machine",
                "rule_eval_tokens": "~600-900 tokens/turn",
            },
            "vyaparsetu_ai": {
                "deterministic_threshold_accuracy": "100% deterministic via JSON rule pack",
                "mock_draft_gating": "Strictly gated by RuleEngine state",
                "rule_eval_tokens": "0 tokens for eligibility math",
            },
        },
        "known_limitations": [
            "Audio STT requires SARVAM_API_KEY or OPENAI_API_KEY for raw file transcription without browser mic transcript; otherwise safely discloses low confidence.",
            "Document intake verifies txt/pdf-text/filenames locally; scanned handwritten images without OCR require manual document-type selection.",
            "Scope is intentionally constrained to the loaded regulatory rule pack (default: FSSAI Registration & State/Central License).",
        ],
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))
