import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import CONFIG, DATA_DIR
from app.models.schemas import (
    BusinessProfile,
    ChecklistItem,
    FourBuckets,
    RuleEvaluationItem,
    SessionStateEnum,
)


def _eval_predicate(pred: Dict[str, Any], profile: BusinessProfile) -> bool:
    """Safe, declarative predicate evaluator (no eval/exec) for swappable rule packs."""
    if pred.get("always"):
        return True
    if "any_of" in pred:
        return any(_eval_predicate(p, profile) for p in pred["any_of"])
    if "all_of" in pred:
        return all(_eval_predicate(p, profile) for p in pred["all_of"])

    field = pred.get("field", "")
    op = pred.get("op", "eq")
    expected = pred.get("value")
    actual = getattr(profile, field, None)

    if op == "is_true":
        return bool(actual) is True
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "in":
        return actual in (expected or [])
    if op == "not_in":
        return actual not in (expected or [])
    if op == "gt":
        return (actual or 0) > expected
    if op == "gte":
        return (actual or 0) >= expected
    if op == "lt":
        return (actual or 0) < expected
    if op == "lte":
        return (actual or 0) <= expected
    return False


class DeterministicRuleEngine:
    """Pure Python data-driven deterministic eligibility, 4-bucket classifier, and checklist engine.
    Strictly separated from LLM text generation. Swappable via JSON rule_pack + official_clauses.
    """

    def __init__(
        self,
        rule_pack_path: Optional[Path] = None,
        clauses_path: Optional[Path] = None,
    ) -> None:
        rp_path = rule_pack_path or (DATA_DIR / CONFIG.active_rule_pack)
        cl_path = clauses_path or (DATA_DIR / CONFIG.active_clauses_pack)
        with open(rp_path, "r", encoding="utf-8") as f:
            self.rule_pack: Dict[str, Any] = json.load(f)
        with open(cl_path, "r", encoding="utf-8") as f:
            self.clauses: Dict[str, dict] = json.load(f)["clauses"]

    def _make_item(
        self, rule_id: str, title: str, bucket: str, clause_id: str, reason: str
    ) -> RuleEvaluationItem:
        clause = self.clauses.get(
            clause_id,
            {"source": "Official Rule Pack Reference", "title": title, "summary": reason},
        )
        return RuleEvaluationItem(
            rule_id=rule_id,
            title=title,
            bucket=bucket,  # type: ignore[arg-type]
            clause_id=clause_id,
            clause_source=clause["source"],
            reason=reason,
        )

    def get_missing_facts(self, profile: BusinessProfile) -> List[str]:
        missing: List[str] = []
        for field in self.rule_pack.get("mandatory_facts", []):
            if getattr(profile, field, None) is None:
                missing.append(field)
        return missing

    def evaluate(
        self, profile: BusinessProfile
    ) -> Tuple[SessionStateEnum, Optional[str], List[str], FourBuckets, List[ChecklistItem]]:
        buckets = FourBuckets()
        checklist: List[ChecklistItem] = []

        # 1. Check Ineligibility Exclusions first
        for excl in self.rule_pack.get("eligibility_exclusions", []):
            if _eval_predicate(excl["when"], profile):
                buckets.applicable.append(
                    self._make_item(
                        excl["rule_id"],
                        excl["title"],
                        "Applicable",
                        excl["clause_id"],
                        excl["reason"],
                    )
                )
                return "INELIGIBLE", "Not Eligible — Prerequisite Unmet", [], buckets, checklist

        # 2. Check missing mandatory facts before locking pathway
        missing_facts = self.get_missing_facts(profile)
        if missing_facts:
            return "CLARIFYING_FACTS", None, missing_facts, buckets, checklist

        # 3. Determine Regulatory Pathway deterministically from ordered pack pathways
        turnover = profile.annual_turnover_inr or 0
        pathway: Optional[str] = None
        for p_rule in self.rule_pack.get("pathways", []):
            if _eval_predicate(p_rule["when"], profile):
                pathway = p_rule["name"]
                reason = p_rule.get("reason_template", "").format(turnover=turnover)
                buckets.applicable.append(
                    self._make_item(
                        p_rule["rule_id"],
                        p_rule["title"],
                        "Applicable",
                        p_rule["clause_id"],
                        reason,
                    )
                )
                for sib in p_rule.get("inapplicable_siblings", []):
                    buckets.inapplicable.append(
                        self._make_item(
                            sib["rule_id"],
                            sib["title"],
                            "Inapplicable",
                            sib["clause_id"],
                            sib["reason"],
                        )
                    )
                break

        # 4. Evaluate Ambiguous / Conflicting Rules -> Unresolved
        for u_rule in self.rule_pack.get("unresolved_rules", []):
            if _eval_predicate(u_rule["when"], profile):
                reason_field = u_rule.get("reason_field")
                dyn_reason = getattr(profile, reason_field, None) if reason_field else None
                buckets.unresolved.append(
                    self._make_item(
                        u_rule["rule_id"],
                        u_rule["title"],
                        "Unresolved",
                        u_rule["clause_id"],
                        dyn_reason or u_rule["reason"],
                    )
                )

        # 5. Evaluate Document Groups & Build Personalized Checklist
        available = set(profile.documents_available)
        labels = self.rule_pack.get("document_labels", {})

        def add_doc(
            doc_key: str, required: bool, clause_id: str, note: str, conditional: bool = False
        ) -> None:
            if not required:
                status = "Not Applicable"
            elif doc_key in available:
                status = "Available"
            elif conditional:
                status = "Conditional"
            else:
                status = "Missing"
            checklist.append(
                ChecklistItem(
                    doc_key=doc_key,
                    doc_name=labels.get(doc_key, doc_key),
                    status=status,  # type: ignore[arg-type]
                    clause_id=clause_id,
                    note=note,
                )
            )

        for grp in self.rule_pack.get("document_groups", []):
            matched = _eval_predicate(grp["when"], profile)
            if matched:
                if grp.get("emit_rule", True):
                    target_bucket = grp.get("bucket", "Applicable")
                    item = self._make_item(
                        grp["rule_id"],
                        grp["title"],
                        target_bucket,
                        grp["clause_id"],
                        grp["reason"],
                    )
                    getattr(buckets, target_bucket.lower()).append(item)
                for d in grp.get("docs", []):
                    add_doc(
                        d["doc_key"],
                        bool(d.get("required", True)),
                        grp["clause_id"],
                        d["note"],
                        bool(d.get("conditional", False)),
                    )
            else:
                if grp.get("else_bucket"):
                    eb = grp["else_bucket"]
                    item = self._make_item(
                        grp["rule_id"],
                        grp["title"],
                        eb,
                        grp["clause_id"],
                        grp.get("else_reason", ""),
                    )
                    getattr(buckets, eb.lower()).append(item)
                for d in grp.get("else_docs", []):
                    add_doc(
                        d["doc_key"],
                        bool(d.get("required", False)),
                        grp["clause_id"],
                        d["note"],
                        bool(d.get("conditional", False)),
                    )

        # 6. Determine Final Session State
        if buckets.unresolved:
            return "ESCALATION_REQUIRED", pathway, [], buckets, checklist

        missing_docs = [c for c in checklist if c.status in ("Missing", "Conditional")]
        if missing_docs:
            return "AWAITING_DOCS", pathway, [], buckets, checklist

        return "READY_FOR_MOCK_DRAFT", pathway, [], buckets, checklist
