# Product Requirements Document (PRD)
## VyaparSetu AI — Voice-First MSME Government Interface Navigator
**Team:** Orbitals  
**Track:** EY Techathon 7.0 — Challenge III: AI for every business  
**Version:** 1.0  

---

## 1. Executive Summary
**VyaparSetu AI** is a voice-first Government Interface Navigator designed to guide an Indian MSME through **one prescribed regulatory, registration, approval, or compliance journey** at a time. It accepts Indian-language / code-mixed speech (e.g., Hinglish) and supporting documents, clarifies missing business facts before making any determination, evaluates eligibility using **deterministic rules grounded in official government material**, and outputs an auditable **Regulatory-Readiness Decision Pack** alongside a **Draft Mock Submission** or **Authority Escalation**.

---

## 2. Problem Statement & Pain Points
Indian MSMEs face four primary barriers during government compliance journeys:
1. **Language & Jargon Barrier:** Official rules and portal forms use dense legal English, whereas MSME owners communicate naturally in Indian languages and code-mixed speech (Hinglish).
2. **Pathway Confusion:** Owners struggle to identify which registration tier, exemption, or approval applies to their exact turnover, business activity, and premises type.
3. **Document & Prerequisite Blind Spots:** Applicants often miss conditional documents (e.g., rented premises NOC, local body clearance) or cannot distinguish mandatory vs conditional vs inapplicable rules.
4. **Dynamic Rule Shifts & Unchecked Errors:** Mid-process changes in business facts (e.g., revised turnover or activity scope) alter the entire regulatory pathway, leading to rejected filings or unflagged conflicts.

---

## 3. Strict Product Scope & Authority Guardrails
### In Scope (Narrow & Deep)
- **Single Prescribed Journey:** Focuses on completing **one** organizer-selected MSME registration, approval, or compliance journey end-to-end (configurable via a swappable official rule & document pack; default practice pack: *FSSAI Food Business Registration / State License*).
- **Voice-First + Document Intake:** Hinglish / Indian-language speech input and structured extraction from uploaded business profile / supporting documents.
- **4-Bucket Requirement Classification:** Every requirement is classified as `Applicable`, `Conditional`, `Inapplicable`, or `Unresolved`.
- **Personalized Document Checklist & Missing-Item Tracking.**
- **Regulatory-Readiness Decision Pack + Draft Mock Submission / Escalation.**

### Out of Scope (Disqualifying / Prohibited Behaviors)
- **NO** generic MSME chatbot, sales bot, or multi-process search wrapper.
- **NO** real government portal submissions or live API filings.
- **NO** unsupported compliance conclusions or claims that regulatory approval has been granted.
- **NO** guessing when rules are ambiguous or facts conflict (must mark `Unresolved` and escalate).

---

## 4. Target Persona
- **Primary User:** Indian MSME Owner / Operator (e.g., cloud kitchen, small manufacturer, retail trader) comfortable with Hindi/Hinglish voice interaction rather than English web forms.
- **Secondary User (Reviewer):** Compliance / Regulatory Reviewer or Hackathon Judge inspecting the generated Decision Pack, official clause citations, and audit trail.

---

## 5. Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| **FR-01** | **Code-Mixed Voice & Text Intake:** Accept Hinglish / Indian-language audio and text, transcribe accurately, and extract structured business facts (`business_type`, `annual_turnover_inr`, `premises_type`, `state`, `documents_available`). | P0 |
| **FR-02** | **Pre-Determination Clarification Loop:** Detect missing mandatory business facts and ask targeted follow-up questions *before* locking the regulatory pathway. | P0 |
| **FR-03** | **Deterministic Pathway & Eligibility Engine:** Evaluate eligibility and compliance rules deterministically in Python—strictly separated from LLM-generated explanations. | P0 |
| **FR-04** | **Dynamic Mid-Flow Re-Evaluation:** When any business fact changes mid-conversation, invalidate stale conclusions, recompute the pathway, and update the checklist live. | P0 |
| **FR-05** | **Official Material Grounding:** Retrieve and display exact official government source clauses for every applicable/conditional/unresolved requirement. | P0 |
| **FR-06** | **4-Bucket Classification & Checklist:** Group requirements into `Applicable`, `Conditional`, `Inapplicable`, and `Unresolved`, and generate a personalized document checklist showing Available vs Missing items. | P0 |
| **FR-07** | **Mock Submission Drafting:** Generate a pre-filled Draft Mock Submission strictly from verified facts, clearly watermarked `MOCK DRAFT — NOT A REAL GOVERNMENT SUBMISSION`. Block drafting if mandatory facts/docs are missing or MSME is ineligible. | P0 |
| **FR-08** | **Authority / Human Escalation:** Automatically generate a structured Escalation Brief when eligibility is unclear, facts conflict, or official department clarification is required. | P0 |
| **FR-09** | **Auditable Decision Pack Export:** Export a complete Regulatory-Readiness Decision Pack (JSON + printable PDF/HTML) containing pathway, checklist, citations, state history, and escalation status. | P1 |
| **FR-10** | **Live Latency & Cost Telemetry:** Display per-turn response latency (`ms`), token usage, and estimated operating cost (`₹` / `$`) in the UI. | P1 |

---

## 6. Non-Functional Requirements
- **Latency:** End-to-end voice/text turn latency target `< 2.5s` (excluding external audio upload time).
- **Reliability & Safe Failure:** Zero silent failures; explicit uncertainty disclosure when STT confidence is low or rules are ambiguous.
- **Auditability:** 100% of material requirements traced to an official source ID and user-confirmed fact timestamp.
- **Cost Efficiency:** Deterministic rule evaluation runs locally in Python (`0` LLM tokens for threshold/eligibility math).

---

## 7. Success Metrics (Aligned with EY Techathon 7.0 Rubric)
- **Outcome Quality (25%):** Accurate pathway determination and complete, decision-ready output pack.
- **Indian Speech Performance (20%):** Reliable handling of Hinglish code-mixing, accents, and background noise.
- **Reliability & Safe Failure (15%):** Correct detection of missing docs, source citations, confirmations, and escalations.
- **Technical Execution (15%):** Clean separation of deterministic rules, state machine, and grounded RAG.
- **Evidence & Evaluation (10%):** Automated 5-scenario stress test harness + baseline comparison.
- **Latency & Cost (10%):** Transparent per-session latency and unit-economics reporting.
- **Billion Voices Reality Test (5%):** Generalization to unseen organizer-provided profiles/rules.
