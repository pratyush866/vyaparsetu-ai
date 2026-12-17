# VyaparSetu AI — Benchmark & Failure Disclosure Report
**Team:** Orbitals · **Track:** EY Techathon 7.0 — Challenge III

---

## 1. Automated Verification Summary
Verified via `pytest` (`7/7` tests passing) and `GET /api/evaluate/benchmark`:

| Suite | Result | Details | Observed Latency |
|---|---|---|---|
| **5 Mandatory Stress Scenarios** (`S1`–`S5`) | **5 / 5 Passed (100%)** | Mid-flow `10L -> 18L` re-eval, missing NOC gating, shared kitchen `Unresolved`, ineligible block, GST/Udyam escalation | ~12 ms/turn (local mode) |
| **10-Utterance Code-Mixed Hinglish + Devanagari Set** (`CM-01`–`CM-10`) | **10 / 10 Passed (100%)** | Covers numeric, spoken Hindi words (`atharah lakh`, `paanch lakh`, `bees lakh`), `crore`, and Devanagari (`१२ लाख`, `दिल्ली`, `खुद की दुकान`) | **4.87 ms** total (all 10 cases) |
| **Speech & Guardrail Tests** | **Passed** | Low STT confidence (`0.42 < 0.65`) holds profile, prompts confirmation, and commits on `"haan"`; silent WAV triggers guardrail | < 20 ms |
| **Document Upload & Conflict Detection** | **Passed** | Empty/corrupt scan safely flagged `unreadable`; valid Rent + NOC unlocks `READY_FOR_MOCK_DRAFT`; GST/Udyam conflict triggers `ESCALATION_REQUIRED` | < 20 ms |
| **Swappable Unseen Rule Pack Test** | **Passed** | Loaded an unseen Udyam JSON pack into `DeterministicRuleEngine` with zero Python edits | < 10 ms |

---

## 2. Architecture Comparison vs. Naive Baseline

| Dimension | Naive Single-Prompt LLM Baseline | VyaparSetu AI (Team Orbitals) |
|---|---|---|
| **Threshold & Pathway Math** | LLM infers `12L` / `20Cr` limits in prose; prone to threshold drift | **100% Deterministic** via data-driven JSON rule pack (`rule_pack_fssai.json`) |
| **Mid-Flow Fact Change (`S1`)** | Often retains stale pathway/checklist in chat history | Invalidates stale state, emits `FACT_CHANGE_RE_EVAL` audit event, recomputes 4 buckets & checklist |
| **Mock Draft Gating (`S2`, `S4`)** | May hallucinate readiness despite missing NOC or unmet prerequisites | Strictly blocked unless `state == READY_FOR_MOCK_DRAFT`; watermarked `MOCK DRAFT ONLY` |
| **Official Citations** | Unverified citations or generic advice | Clause-level `OfficialClauseIndexer` + citation-verified `GroundedHinglishExplainer` |
| **Rule Eval Token Cost** | ~600–900 LLM tokens per turn | **0 LLM tokens** (`₹0.00`) for rule/checklist evaluation |

---

## 3. Known Limitations & Safe Failure Disclosures
1. **Offline Audio Transcription:** When `SARVAM_API_KEY` or `OPENAI_API_KEY` is not configured and no browser Web Speech transcript is attached, `/api/session/{id}/audio-turn` inspects WAV signal energy and returns `stt_confidence = 0.0` (`local_stt_unconfigured`) rather than fabricating a transcript, prompting the user to confirm or type.
2. **Document Intake Without External OCR:** Text-based files (`.txt`, `.json`, `.csv`, uncompressed `.pdf`) are parsed directly; scanned/handwritten image files (`.png`, `.jpg`) without external OCR require selecting the document type in the UI or confirming verbally, otherwise they are safely marked `unreadable`.
3. **Strict Journey Scope:** Coverage is intentionally bounded to the active loaded JSON rule & clause pack (default: *FSSAI Food Business Registration & State/Central License*), never acting as a generic MSME chatbot or making real government portal submissions.
