import html
import json
from typing import Any, Dict, List, Optional

from app.models.schemas import (
    AuditEvent,
    BusinessProfile,
    ChecklistItem,
    ClauseSnippet,
    DecisionPack,
    FourBuckets,
    SessionStateEnum,
)


def build_decision_pack(
    session_id: str,
    journey_name: str,
    state: SessionStateEnum,
    pathway: Optional[str],
    profile: BusinessProfile,
    buckets: FourBuckets,
    checklist: List[ChecklistItem],
    retrieved_clauses: List[ClauseSnippet],
    audit_trail: List[AuditEvent],
) -> DecisionPack:
    mock_draft: Optional[Dict[str, Any]] = None
    escalation_brief: Optional[Dict[str, Any]] = None

    if state == "READY_FOR_MOCK_DRAFT":
        mock_draft = {
            "is_mock": True,
            "watermark": "MOCK DRAFT ONLY — NOT A REAL GOVERNMENT SUBMISSION",
            "target_form": pathway,
            "applicant_business_name": profile.business_name or "MSME Applicant (Name Not Specified)",
            "applicant_business_type": profile.business_type,
            "annual_turnover_inr": profile.annual_turnover_inr,
            "premises_type": profile.premises_type,
            "interstate_supply": bool(profile.interstate_supply),
            "state": profile.state,
            "attached_documents": profile.documents_available,
        }
    elif state == "ESCALATION_REQUIRED":
        escalation_brief = {
            "escalation_to": "Designated FSSAI Officer / Human Compliance Reviewer",
            "pathway_under_review": pathway,
            "unresolved_items": [u.model_dump() for u in buckets.unresolved],
            "business_profile_snapshot": profile.model_dump(),
        }

    return DecisionPack(
        session_id=session_id,
        journey_name=journey_name,
        state=state,
        pathway=pathway,
        profile=profile,
        buckets=buckets,
        checklist=checklist,
        retrieved_clauses=retrieved_clauses,
        mock_submission_draft=mock_draft,
        escalation_brief=escalation_brief,
        audit_trail=audit_trail,
    )


def render_decision_pack_html(pack: DecisionPack) -> str:
    """Render a self-contained, print-to-PDF Regulatory-Readiness Decision Pack HTML document."""
    esc = html.escape
    all_rules = (
        pack.buckets.applicable
        + pack.buckets.conditional
        + pack.buckets.inapplicable
        + pack.buckets.unresolved
    )
    rule_rows = "".join(
        f"<tr><td><strong>{esc(r.bucket)}</strong></td><td>{esc(r.title)}</td>"
        f"<td><code>{esc(r.clause_id)}</code></td><td>{esc(r.reason)}</td></tr>"
        for r in all_rules
    ) or "<tr><td colspan='4'>No rules evaluated yet.</td></tr>"

    doc_rows = "".join(
        f"<tr><td><strong>{esc(c.status)}</strong></td><td>{esc(c.doc_name)}</td>"
        f"<td><code>{esc(c.clause_id)}</code></td><td>{esc(c.note)}</td></tr>"
        for c in pack.checklist
    ) or "<tr><td colspan='4'>No checklist generated yet.</td></tr>"

    clause_rows = "".join(
        f"<li><strong>[{esc(cl.clause_id)}] {esc(cl.title)}</strong> — <em>{esc(cl.source)}</em><br/>{esc(cl.summary)}</li>"
        for cl in pack.retrieved_clauses
    ) or "<li>None retrieved yet.</li>"

    audit_rows = "".join(
        f"<tr><td>{esc(a.timestamp)}</td><td><code>{esc(a.event_type)}</code></td><td>{esc(a.detail)}</td></tr>"
        for a in pack.audit_trail
    )

    draft_section = ""
    if pack.mock_submission_draft:
        draft_json = json.dumps(pack.mock_submission_draft, indent=2, ensure_ascii=False)
        draft_section = (
            "<div class='box warn'><h2>MOCK SUBMISSION DRAFT (WATERMARKED)</h2>"
            "<p><strong>MOCK DRAFT ONLY — NOT A REAL GOVERNMENT SUBMISSION OR REGULATORY APPROVAL</strong></p>"
            f"<pre>{esc(draft_json)}</pre></div>"
        )
    elif pack.escalation_brief:
        esc_json = json.dumps(pack.escalation_brief, indent=2, ensure_ascii=False)
        draft_section = (
            "<div class='box alert'><h2>AUTHORITY ESCALATION BRIEF</h2>"
            f"<p><strong>Escalation Target:</strong> {esc(str(pack.escalation_brief.get('escalation_to')))}</p>"
            f"<pre>{esc(esc_json)}</pre></div>"
        )

    turnover_disp = (
        f"₹{pack.profile.annual_turnover_inr:,}" if pack.profile.annual_turnover_inr is not None else "Not Provided"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>VyaparSetu AI — Regulatory-Readiness Decision Pack ({esc(pack.session_id)})</title>
  <style>
    body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1A2433; margin: 0; padding: 0; line-height: 1.5; background: #FFFFFF; }}
    .tricolor {{ display: grid; grid-template-columns: 1fr 1fr 1fr; height: 5px; }}
    .s {{ background: #FF9933; }} .w {{ background: #FFFFFF; }} .g {{ background: #138808; }}
    .header {{ background: #0B2545; color: #FFFFFF; padding: 18px 28px; border-bottom: 3px solid #D99B26; }}
    .header h1 {{ margin: 0; font-size: 20px; }}
    .kicker {{ font-size: 11px; color: #E2B14C; font-weight: 700; letter-spacing: 0.8px; }}
    .content {{ padding: 22px 28px; }}
    .watermark {{ background: #FFFBEB; border: 2px dashed #D97706; color: #92400E; padding: 10px 14px; font-weight: 700; margin-bottom: 16px; border-radius: 4px; }}
    h2 {{ margin-top: 22px; border-bottom: 2px solid #0B2545; padding-bottom: 4px; font-size: 15.5px; color: #0B2545; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }}
    th, td {{ border: 1px solid #CBD5E1; padding: 7px 9px; text-align: left; vertical-align: top; }}
    th {{ background: #0B2545; color: #FFFFFF; }}
    .box {{ padding: 12px 14px; border-radius: 6px; margin-top: 16px; }}
    .warn {{ background: #ECFDF5; border: 1px solid #059669; }}
    .alert {{ background: #FEF2F2; border: 1px solid #DC2626; }}
    pre {{ white-space: pre-wrap; font-size: 12px; background: #F8FAFC; padding: 10px; border: 1px solid #CBD5E1; border-radius: 4px; }}
    .print-btn {{ background: #0B2545; color: #FFFFFF; border: none; padding: 8px 14px; border-radius: 5px; font-weight: 700; cursor: pointer; }}
    @media print {{ .no-print {{ display: none; }} }}
  </style>
</head>
<body>
  <div class="tricolor"><span class="s"></span><span class="w"></span><span class="g"></span></div>
  <div class="header">
    <div class="kicker">MSME REGULATORY READINESS &amp; ADVISORY DESK · TEAM ORBITALS</div>
    <h1>VyaparSetu AI — Regulatory-Readiness Decision Pack</h1>
  </div>
  <div class="content">
    <div class="no-print" style="margin-bottom:14px;">
      <button class="print-btn" onclick="window.print()">🖨 Print / Save as Official PDF</button>
    </div>
    <div class="watermark">{esc(pack.disclaimer)}</div>
    <p><strong>Session ID:</strong> <code>{esc(pack.session_id)}</code> &nbsp;|&nbsp; <strong>Journey:</strong> {esc(pack.journey_name)} &nbsp;|&nbsp; <strong>State:</strong> {esc(pack.state)} &nbsp;|&nbsp; <strong>Pathway:</strong> {esc(pack.pathway or 'Pending')}</p>

    <h2>1. Verified MSME Business Profile</h2>
    <table>
      <tr><th>Business Name</th><td>{esc(str(pack.profile.business_name or 'Not Specified'))}</td><th>Business Category</th><td>{esc(str(pack.profile.business_type))}</td></tr>
      <tr><th>Annual Turnover</th><td>{esc(turnover_disp)}</td><th>Premises Type</th><td>{esc(str(pack.profile.premises_type))}</td></tr>
      <tr><th>Operating State</th><td>{esc(str(pack.profile.state))}</td><th>Inter-state Supply</th><td>{esc('Yes' if pack.profile.interstate_supply else 'No')}</td></tr>
      <tr><th>Documents Verified</th><td colspan="3">{esc(', '.join(pack.profile.documents_available) or 'None')}</td></tr>
    </table>

    {draft_section}

    <h2>2. 4-Bucket Deterministic Rule Classification</h2>
    <table>
      <thead><tr><th>Bucket</th><th>Rule</th><th>Clause ID</th><th>Reason</th></tr></thead>
      <tbody>{rule_rows}</tbody>
    </table>

    <h2>3. Personalized Supporting Document Checklist</h2>
    <table>
      <thead><tr><th>Status</th><th>Document</th><th>Clause ID</th><th>Note</th></tr></thead>
      <tbody>{doc_rows}</tbody>
    </table>

    <h2>4. Official Government Material Citations</h2>
    <ul>{clause_rows}</ul>

    <h2>5. Immutable Session Audit Trail</h2>
    <table>
      <thead><tr><th>Timestamp (UTC)</th><th>Event</th><th>Detail</th></tr></thead>
      <tbody>{audit_rows}</tbody>
    </table>
  </div>
</body>
</html>"""
