"""Shared LangGraph state definition for a single claim review run."""

from typing import TypedDict
from app.schemas import Citation, ClaimData, ClaimReview, DeductionItem, PayoutSummary, RuleResult


class ClaimState(TypedDict, total=False):
    """Typed state passed between nodes in the ClaimPilot LangGraph workflow."""

    claim_code: str
    policy_id: str
    file_paths: dict[str, str]
    claim_data: ClaimData | None
    rule_results: list[RuleResult]
    deductions: list[DeductionItem]
    payout_summary: PayoutSummary | None
    retrieval_queries: list[dict[str, str | None]]
    retrieved_clauses: list[Citation]
    draft_review: ClaimReview | None
    citation_errors: list[str]
    retry_count: int
    final_review: ClaimReview | None
    trace_steps: list[str]
