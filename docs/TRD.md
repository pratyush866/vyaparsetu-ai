# Technical Requirements Document (TRD)
## VyaparSetu AI — Voice-First MSME Government Interface Navigator
**Team:** Orbitals  
**Stack:** Python (FastAPI) · Deterministic Rule Engine · Grounded RAG · Sarvam AI / Whisper STT · Web UI  

---

## 1. System Architecture Overview

```
+-------------------------------------------------------------------+
|                     1. FRONTEND (Web App / Voice UI)              |
|  - Mic Recorder (Web Audio API) + Text Fallback + Doc Upload      |
|  - Live Hinglish Transcript + 4-Bucket Checklist + Audit Viewer   |
|  - Live Latency (ms) & Cost (INR) Telemetry Bar                   |
+---------------------------------+---------------------------------+
                                  | REST / JSON (FastAPI)
+---------------------------------v---------------------------------+
|                     2. ORCHESTRATION & SPEECH LAYER               |
|  - STT Adapter: Sarvam AI (Saarika) / OpenAI Whisper (code-mixed) |
|  - TTS Adapter: Sarvam Bulbul / Edge-TTS (Hinglish voice reply)   |
|  - Fact Extractor: Structured JSON extraction w/ confidence score |
+---------------------------------+---------------------------------+
                                  |
          +-----------------------+-----------------------+
          |                                               |
+---------v-----------------------+   +-------------------v---------+
| 3. DETERMINISTIC ENGINE (Python)|   | 4. OFFICIAL MATERIAL RAG    |
| - Workflow State Machine        |   | - Official Govt PDFs Only   |
| - Eligibility & Threshold Rules |   | - Clause-Level Chunks + IDs |
| - 4-Bucket Classifier           |   | - LLM Explainer (Hinglish)  |
| - Live Mid-Flow Re-evaluator    |   | - Strict Citation Enforcer  |
+---------+-----------------------+   +-------------------+---------+
          |                                               |
          +-----------------------+-----------------------+
                                  |
+---------------------------------v---------------------------------+
|                  5. OUTPUT PACK & AUDIT GENERATOR                 |
|  - Regulatory-Readiness Decision Pack (JSON / Printable HTML-PDF) |
|  - Mock Submission Draft (Watermarked, Gated by Completeness)     |
|  - Authority / Human Escalation Brief                             |
|  - Immutable Session Audit Log (facts, transitions, citations)    |
+-------------------------------------------------------------------+
```

---

## 2. Directory Structure (Planned Implementation)

```text
vyaparsetu-ai/
├── docs/
│   ├── PRD.md
│   ├── TRD.md
│   ├── RULE_ENGINE_SPEC.md
│   └── TEST_AND_EVAL_PLAN.md
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint & CORS
│   │   ├── config.py                # Env vars, model/STT config, cost rates
│   │   ├── models/
│   │   │   └── schemas.py           # Pydantic models (Profile, RuleResult, DecisionPack)
│   │   ├── engine/
│   │   │   ├── state_machine.py     # Session state & mid-flow re-evaluation
│   │   │   ├── rule_engine.py       # Deterministic 4-bucket evaluator
│   │   │   └── checklist.py         # Personalized document checklist builder
│   │   ├── rag/
│   │   │   ├── indexer.py           # Official govt material chunker + clause IDs
│   │   │   └── explainer.py         # Grounded Hinglish explanation generator
│   │   ├── speech/
│   │   │   ├── stt.py               # Sarvam AI / Whisper STT adapter
│   │   │   └── tts.py               # Edge-TTS / Sarvam TTS adapter
│   │   ├── outputs/
│   │   │   ├── decision_pack.py     # Decision Pack + Mock Draft + Escalation generator
│   │   │   └── telemetry.py         # Per-turn latency & token/INR cost tracker
│   │   └── data/
│   │       ├── rule_pack_fssai.json # Swappable deterministic rule pack
│   │       └── official_clauses.json# Indexed official govt clauses
│   └── tests/
│       └── test_stress_scenarios.py # Automated 5 mandatory stress tests
└── frontend/
    ├── index.html                   # Single-page Voice + Checklist + Audit UI
    ├── styles.css
    └── app.js                       # Mic capture, API calls, live telemetry
```

---

## 3. Core API Contracts (FastAPI)

### `POST /api/session/start`
Creates a new regulatory navigation session with an optional pre-loaded organizer business profile.
- **Response:** `{ session_id, state, missing_facts, current_pack }`

### `POST /api/session/{session_id}/turn`
Processes a user voice recording (`.wav`/`.webm`) or text message + optional uploaded document metadata.
- **Pipeline:**
  1. Start latency timer.
  2. If audio: transcribe via STT adapter (`transcript`, `stt_confidence`).
  3. Extract business fact deltas (`turnover`, `business_type`, `premises_type`, `documents_available`, `ambiguous_flags`).
  4. Merge deltas into `SessionState`; detect if any existing fact **changed** (triggers `fact_changed_re_evaluation` audit event).
  5. Run deterministic `RuleEngine.evaluate(profile)` → returns `pathway`, `4_buckets`, `missing_facts`, `missing_docs`, `escalation_required`.
  6. Generate grounded Hinglish response citing official `clause_id`s.
  7. Record `latency_ms` and `cost_inr` in `Telemetry`.
- **Response:**
  ```json
  {
    "transcript": "Mera cloud kitchen hai, turnover 18 lakh hai, rented shop hai",
    "reply_text": "...",
    "reply_audio_url": "/api/audio/...",
    "state": "AWAITING_DOCS | READY_FOR_MOCK_DRAFT | ESCALATION_REQUIRED | INELIGIBLE",
    "pathway": "FSSAI State License",
    "missing_facts": [],
    "buckets": {
      "applicable": [...],
      "conditional": [...],
      "inapplicable": [...],
      "unresolved": [...]
    },
    "checklist": [...],
    "telemetry": { "latency_ms": 1420, "tokens_used": 310, "estimated_cost_inr": 0.04 }
  }
  ```

### `GET /api/session/{session_id}/decision-pack`
Returns the complete auditable **Regulatory-Readiness Decision Pack** (including `mock_submission_draft` if `state == READY_FOR_MOCK_DRAFT`, or `escalation_brief` if `ESCALATION_REQUIRED`, plus full `audit_trail`).

### `POST /api/evaluate/stress-suite`
Runs all 5 mandatory stress scenarios against the deterministic engine and returns pass/fail + latency/cost summary for demo verification.

---

## 4. Security, Privacy & Guardrail Controls
1. **No Real Portal Calls:** Outbound HTTP requests are strictly limited to configured STT/LLM APIs; zero government portal URLs are ever called.
2. **Mock Watermarking:** Every generated draft includes `"is_mock": true`, `"disclaimer": "MOCK DRAFT ONLY — NOT A REAL GOVERNMENT SUBMISSION OR APPROVAL"`.
3. **Strict Rule/LLM Separation:** LLM prompts receive the deterministic `RuleEngine` output as immutable truth and are instructed never to override `pathway` or `bucket` classifications.
4. **Minimal Data Collection:** Only collects facts explicitly required by the active rule pack.
