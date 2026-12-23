"""Strict Pydantic schemas for claim extraction, deterministic rules, citations, and reviews."""

from datetime import date
from typing import Literal
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """Single itemized charge extracted from a hospital bill."""

    line_id: int
    description: str
    category: str | None = None
    service_date: date | None = None
    quantity: float | None = 1.0
    unit_price: float | None = None
    billed_amount: float | None = None


class ClaimData(BaseModel):
    """Merged claim details extracted from bill, discharge summary, and ID proof.

    Fields are nullable so missing documents or unreadable scans never crash
    extraction and instead flow cleanly into validation rules.
    """

    patient_name: str | None = None
    policy_number: str | None = None
    policy_start_date: date | None = None
    diagnosis: str | None = None
    procedure: str | None = None
    admission_date: date | None = None
    discharge_date: date | None = None
    claim_submitted_date: date | None = None
    hospital_name: str | None = None
    room_category: str | None = None
    room_rent_per_day: float | None = None
    days_admitted: int | None = None
    total_billed: float | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    documents_present: list[str] = Field(default_factory=list)
    field_sources: dict[str, str] = Field(default_factory=dict)
    conflicts: list[str] = Field(default_factory=list)
    slot_warnings: list[str] = Field(default_factory=list)
    extraction_confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class RuleResult(BaseModel):
    """Outcome of a single deterministic Python validation check."""

    name: str
    passed: bool
    hard_fail: bool = False
    deduction_amount: float = 0.0
    detail: str


class DeductionItem(BaseModel):
    """Explains one specific rupee/dollar deduction applied by Python payout logic."""

    line_id: int | None = None
    description: str
    reason: str
    deducted_amount: float
    rule_name: str


class PayoutSummary(BaseModel):
    """Exact financial breakdown computed purely in Python (never by the LLM)."""

    total_billed: float
    total_deducted: float
    copay_amount: float
    approved_payout: float
    deductions: list[DeductionItem] = Field(default_factory=list)


class Citation(BaseModel):
    """Policy clause retrieved from Chroma + BM25 with exact source location."""

    clause_id: str
    section_title: str
    page_number: int
    quote: str
    full_text: str


class CitedReason(BaseModel):
    """Single reasoning point backed by a policy clause and verbatim quote."""

    statement: str
    clause_id: str
    quote: str


class ClaimReview(BaseModel):
    """Final structured recommendation produced by the ClaimPilot agent."""

    decision: Literal["approve", "partial_approve", "reject", "needs_info"]
    reasons: list[CitedReason] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    payout: PayoutSummary | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    trace_steps: list[str] = Field(default_factory=list)
