from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


SessionStateEnum = Literal[
    "CLARIFYING_FACTS",
    "AWAITING_DOCS",
    "READY_FOR_MOCK_DRAFT",
    "ESCALATION_REQUIRED",
    "INELIGIBLE",
]


class BusinessProfile(BaseModel):
    business_name: Optional[str] = None
    business_type: Optional[
        Literal["cloud_kitchen", "food_manufacturer", "retail_trader", "catering", "not_started"]
    ] = None
    annual_turnover_inr: Optional[int] = None
    premises_type: Optional[
        Literal["owned", "rented", "home_based", "shared_kitchen", "none"]
    ] = None
    interstate_supply: Optional[bool] = False
    state: Optional[str] = None
    documents_available: List[str] = Field(default_factory=list)
    has_conflicting_info: bool = False
    conflict_details: Optional[str] = None


class ProfilePatchRequest(BaseModel):
    business_name: Optional[str] = None
    business_type: Optional[
        Literal["cloud_kitchen", "food_manufacturer", "retail_trader", "catering", "not_started"]
    ] = None
    annual_turnover_inr: Optional[int] = None
    premises_type: Optional[
        Literal["owned", "rented", "home_based", "shared_kitchen", "none"]
    ] = None
    interstate_supply: Optional[bool] = None
    state: Optional[str] = None
    toggle_doc_key: Optional[str] = None
    has_conflicting_info: Optional[bool] = None
    conflict_details: Optional[str] = None


class RuleEvaluationItem(BaseModel):
    rule_id: str
    title: str
    bucket: Literal["Applicable", "Conditional", "Inapplicable", "Unresolved"]
    clause_id: str
    clause_source: str
    reason: str


class FourBuckets(BaseModel):
    applicable: List[RuleEvaluationItem] = Field(default_factory=list)
    conditional: List[RuleEvaluationItem] = Field(default_factory=list)
    inapplicable: List[RuleEvaluationItem] = Field(default_factory=list)
    unresolved: List[RuleEvaluationItem] = Field(default_factory=list)


class ChecklistItem(BaseModel):
    doc_key: str
    doc_name: str
    status: Literal["Available", "Missing", "Conditional", "Not Applicable"]
    clause_id: str
    note: str


class ClauseSnippet(BaseModel):
    clause_id: str
    title: str
    source: str
    summary: str
    score: float = 1.0


class AuditEvent(BaseModel):
    timestamp: str
    event_type: str
    detail: str


class TelemetryData(BaseModel):
    latency_ms: float
    stt_confidence: float = 1.0
    tokens_used: int = 0
    estimated_cost_inr: float = 0.0
    stt_provider: str = "text"
    rag_mode: str = "grounded_local"


class TurnRequest(BaseModel):
    message: str
    stt_confidence: float = 1.0


class TurnResponse(BaseModel):
    session_id: str
    transcript: str
    reply_text: str
    tts_text: str = ""
    reply_audio_url: Optional[str] = None
    state: SessionStateEnum
    pathway: Optional[str] = None
    missing_facts: List[str] = Field(default_factory=list)
    buckets: FourBuckets
    checklist: List[ChecklistItem] = Field(default_factory=list)
    retrieved_clauses: List[ClauseSnippet] = Field(default_factory=list)
    profile: BusinessProfile
    telemetry: TelemetryData
    fact_changed: bool = False
    needs_confirmation: bool = False


class DocumentIngestionResponse(BaseModel):
    session_id: str
    filename: str
    detected_docs: List[str] = Field(default_factory=list)
    doc_quality: Literal["verified", "unreadable", "conflict_detected"]
    note: str
    state: SessionStateEnum
    pathway: Optional[str] = None
    buckets: FourBuckets
    checklist: List[ChecklistItem] = Field(default_factory=list)
    retrieved_clauses: List[ClauseSnippet] = Field(default_factory=list)
    profile: BusinessProfile


class DecisionPack(BaseModel):
    session_id: str
    journey_name: str
    state: SessionStateEnum
    pathway: Optional[str]
    profile: BusinessProfile
    buckets: FourBuckets
    checklist: List[ChecklistItem]
    retrieved_clauses: List[ClauseSnippet] = Field(default_factory=list)
    mock_submission_draft: Optional[Dict[str, Any]] = None
    escalation_brief: Optional[Dict[str, Any]] = None
    audit_trail: List[AuditEvent] = Field(default_factory=list)
    disclaimer: str = (
        "MOCK DECISION PACK ONLY — NOT A REAL GOVERNMENT SUBMISSION OR REGULATORY APPROVAL."
    )
