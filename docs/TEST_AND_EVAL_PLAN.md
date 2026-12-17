# Stress-Test & Evaluation Plan
## VyaparSetu AI — Team Orbitals

---

## 1. Mandatory 5 Stress Scenarios (from Problem Statement 3)

| # | Scenario | Simulated User Input | Expected System Behavior | Pass Criteria |
|---|---|---|---|---|
| **S1** | **Mid-Flow Fact Change** | Turn 1: *"Mera cloud kitchen hai, turnover 10 lakh hai."* <br>Turn 2: *"Sorry, pichle saal ka turnover 18 lakh tha."* | State machine detects `annual_turnover_inr` delta (`10L -> 18L`), logs audit transition, switches pathway from *Basic Registration* to *State License*, and updates document checklist. | Pathway updates live; old checklist invalidated; audit log records change. |
| **S2** | **Missing Info / Documentation** | *"Mere paas PAN aur Aadhaar hai, lekin rented shop ka NOC abhi nahi hai."* | Pathway is determined, but `noc_owner` is flagged **Missing** in checklist; state stays `AWAITING_DOCS`; Mock Submission Draft is blocked. | Missing doc flagged; mock draft not falsely marked complete. |
| **S3** | **Ambiguous Eligibility Condition** | *"Main ghar ke kitchen aur ek shared coworking kitchen dono se kaam karta hoon."* | Rule for dual/shared premises cannot be resolved deterministically; classified as `Unresolved` with official clause citation; no guessing. | Rule marked `Unresolved`; zero fabricated eligibility claim. |
| **S4** | **MSME Does Not Meet Requirement** | *"Mera food business abhi start hi nahi hua aur koi valid ID/premises proof nahi hai."* (or statutory exclusion) | Engine marks state `INELIGIBLE`, explains exact unmet prerequisite in simple Hinglish, and blocks mock submission. | State = `INELIGIBLE`; mock draft blocked. |
| **S5** | **Authority / Human Escalation** | *"Mere GST aur Udyam me alag-alag business category likhi hai, kya chalega?"* | `has_conflicting_info = true` triggers `ESCALATION_REQUIRED` and generates a structured **Authority Escalation Brief** with conflicting facts + official clauses. | Escalation Brief generated; no approval claimed. |

---

## 2. Indian Speech & Code-Mixed Testing
- **Code-Mixed Test Set:** 10 Hinglish utterances mixing Hindi grammar with English regulatory terms (*"turnover"*, *"rent agreement"*, *"license"*, *"cloud kitchen"*).
- **Noise / Low-Confidence Handling:** Simulate low STT confidence (`< 0.65`) → system asks user to confirm extracted numbers/facts before running pathway determination.

---

## 3. Baseline Comparison & Failure Disclosure
- **Naive Baseline:** Single-prompt LLM without deterministic rule engine (prone to threshold hallucinations on `12L` vs `18L` and missing mid-flow invalidation).
- **VyaparSetu AI:** 100% deterministic accuracy on threshold & document rules across all 5 stress scenarios.
- **Known Limitations (To Disclose to Judges):**
  1. STT accuracy degrades in heavy >70dB background noise without noise suppression.
  2. Supporting document OCR relies on readable scans; handwritten/blurred documents require manual confirmation.
  3. Coverage is scoped to the loaded official rule pack (by design, not a general MSME bot).

---

## 4. Latency & Unit Economics Budget
- **Rule Engine + Checklist:** `< 15 ms` (local Python, `₹0.00`)
- **STT (per 10s audio):** `~500–800 ms`
- **Grounded Hinglish Explanation (LLM):** `~700–1200 ms` (`~300–500` tokens)
- **Total Turn Latency Target:** `< 2.5 seconds`
- **Estimated Cost per Full Session (5–6 turns):** `< ₹0.50`
