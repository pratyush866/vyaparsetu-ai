# VyaparSetu AI — Voice-First MSME Government Interface Navigator

**Team Orbitals · EY Techathon 7.0 — Challenge III (AI for Every Business)**

VyaparSetu AI guides Indian MSMEs through a **single prescribed regulatory journey** end-to-end (default pack: *FSSAI Food Business Registration & State/Central License*), combining code-mixed Hindi/Hinglish/English voice intake with a **pure Python deterministic rule engine** strictly separated from grounded LLM explanations.

---

## Key Capabilities
- **Indian Neural Voice + Hinglish Intake:** Supports `hi-IN-SwaraNeural`, `hi-IN-MadhurNeural`, `en-IN-NeerjaNeural`, and `en-IN-PrabhatNeural` via `edge-tts` (plus optional `SARVAM_API_KEY` / `OPENAI_API_KEY` STT & TTS), browser Web Speech mic + MediaRecorder fallback, and low-confidence confirmation guardrails (`< 0.65`).
- **Deterministic 4-Bucket Rule Engine:** Evaluates `Applicable`, `Conditional`, `Inapplicable`, and `Unresolved` requirements from swappable JSON packs (`backend/app/data/rule_pack_fssai.json`) with **0 LLM tokens** used for threshold or eligibility math.
- **Dynamic Mid-Flow Re-Evaluation:** Detects mid-conversation fact updates (e.g., `10L → 18L` turnover), logs `FACT_CHANGE_RE_EVAL` audit events, and recomputes pathway & checklist live.
- **Grounded Official Material RAG:** Retrieves exact official clauses (`backend/app/data/official_clauses.json`) with citation-verified explanations.
- **Document Intake & Watermarked Decision Pack Export:** Supports file verification, unreadable/conflict detection, downloadable JSON, printable HTML/PDF report (`MOCK DRAFT ONLY — NOT A REAL GOVERNMENT SUBMISSION`), and Authority Escalation Briefs.

---

## Quick Start (Local)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/` in your browser.

## Run Automated Tests & Benchmarks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

All 10 test suites pass (`5/5` Challenge III stress scenarios, `10/10` code-mixed Hinglish & Devanagari utterances, speech guardrails, document intake, neural TTS synthesis, and swappable rule pack verification).
