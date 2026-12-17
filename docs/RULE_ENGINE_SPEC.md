# Deterministic Rule Engine & State Machine Specification
## VyaparSetu AI — Team Orbitals

---

## 1. Design Principle
Per EY Techathon 7.0 Challenge III requirements:
> *"Keep deterministic eligibility and compliance rules separate from model-generated explanations."*

The LLM **never decides** eligibility, thresholds, or document requirements. All decisions are computed by a pure Python rule engine operating on a swappable JSON **Rule Pack**.

---

## 2. Business Profile Schema (`BusinessProfile`)
```json
{
  "business_name": "string | null",
  "business_type": "food_manufacturer | cloud_kitchen | retail_trader | catering | null",
  "annual_turnover_inr": "number | null",
  "premises_type": "owned | rented | home_based | shared_kitchen | null",
  "interstate_supply": "boolean | null",
  "state": "string | null",
  "documents_available": ["pan", "aadhaar", "rent_agreement", "noc_owner", "water_test_report"],
  "has_conflicting_info": "boolean",
  "conflict_details": "string | null"
}
```

---

## 3. Workflow State Machine

```
[INIT]
  │
  ▼ (Extract initial facts)
[CLARIFYING_FACTS] ◄─────────────────────────────┐
  │ (All mandatory facts collected)              │ (Mid-flow fact changed)
  ▼                                              │
[EVALUATING_PATHWAY] ────────────────────────────┘
  │
  ├──► If non_eligible == true ──────────────► [INELIGIBLE] (Block mock draft)
  │
  ├──► If unresolved_rules > 0 or conflict ──► [ESCALATION_REQUIRED] (Generate Escalation Brief)
  │
  ├──► If missing_mandatory_docs > 0 ────────► [AWAITING_DOCS] (Checklist w/ red flags)
  │
  └──► Else (All facts & docs verified) ─────► [READY_FOR_MOCK_DRAFT] (Generate Mock Submission)
```

---

## 4. 4-Bucket Requirement Classification Logic

Every rule in `rule_pack_*.json` evaluates to one of 4 buckets:

1. **`Applicable`**
   - Condition evaluates deterministically to `True` with confirmed facts.
   - Example: `annual_turnover_inr > 1200000` → *FSSAI State License Mandatory (Clause FSSAI-3.1.2)*.
2. **`Conditional`**
   - Depends on a condition that is either conditionally triggered or requires situational verification.
   - Example: `premises_type == "rented"` → *Owner NOC + Registered Rent Agreement Required (Clause FSSAI-DOC-04)*.
3. **`Inapplicable`**
   - Condition evaluates deterministically to `False` based on verified facts.
   - Example: `business_type == "retail_trader"` → *Manufacturing Water Test Report Not Applicable*.
4. **`Unresolved`**
   - Required fact is ambiguous (`premises_type == "shared_kitchen"` or `has_conflicting_info == true`), or official rule requires authority clarification.
   - Automatically sets `escalation_required = true`.

---

## 5. Swappable Rule Pack Structure
Organizers may provide a different MSME journey during evaluation. Swapping journeys requires **zero code changes**—only loading a new `rule_pack.json` and `official_clauses.json` defining:
- `journey_id`, `journey_name`
- `mandatory_facts` (fields needed before pathway lock)
- `eligibility_thresholds` (ineligibility conditions)
- `pathways` (ordered rules determining tier/registration type)
- `document_rules` (mapped to `Applicable` / `Conditional` / `Inapplicable` / `Unresolved` + `clause_id`)
