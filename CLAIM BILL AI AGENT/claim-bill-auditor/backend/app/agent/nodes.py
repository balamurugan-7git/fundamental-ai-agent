"""LangGraph node functions and strict citation-faithfulness + rule-consistency checks."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field

from app.agent.prompts import DECIDE_SYSTEM_PROMPT, PLAN_RETRIEVAL_SYSTEM_PROMPT
from app.agent.state import ClaimState
from app.extraction.extractor import extract_claim
from app.llm import call_llm
from app.rag.retriever import search
from app.schemas import Citation, CitedReason, ClaimReview
from app.validation.normalizer import load_policy_config, normalize_claim
from app.validation.payout import calculate_payout
from app.validation.rules import run_all_rules


class PlannedQuery(BaseModel):
    query: str
    type_filter: Literal["coverage", "exclusion", "waiting_period", "sub_limit", "definition"] | None = None


class RetrievalPlan(BaseModel):
    queries: list[PlannedQuery] = Field(default_factory=list)


class LLMDraftDecision(BaseModel):
    """LLM decision output without payout math (Python attaches exact PayoutSummary)."""

    decision: Literal["approve", "partial_approve", "reject", "needs_info"]
    reasons: list[CitedReason] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _append_step(state: ClaimState, step: str) -> list[str]:
    return [*state.get("trace_steps", []), step]


def extract_node(state: ClaimState) -> dict:
    """Node 1: Parse uploaded PDFs and extract merged nullable ClaimData."""
    doc_paths = {k: Path(v) for k, v in state.get("file_paths", {}).items()}
    claim_data = extract_claim(doc_paths)
    return {
        "claim_data": claim_data,
        "trace_steps": _append_step(
            state,
            f"extract: docs={claim_data.documents_present}, confidence={claim_data.extraction_confidence}",
        ),
    }


def validate_node(state: ClaimState) -> dict:
    """Node 2: Normalize medical terms and run deterministic Python rules + payout math."""
    claim_data = state["claim_data"]
    policy_cfg = load_policy_config(state["policy_id"])
    norm = normalize_claim(claim_data, policy_cfg, use_llm=True)
    rule_results, deductions = run_all_rules(norm, policy_cfg)
    payout_summary = calculate_payout(claim_data, rule_results, deductions, policy_cfg)

    failed = [r.name for r in rule_results if not r.passed]
    return {
        "rule_results": rule_results,
        "deductions": deductions,
        "payout_summary": payout_summary,
        "trace_steps": _append_step(
            state,
            f"validate: failed_rules={failed or 'none'}, approved_payout={payout_summary.approved_payout}",
        ),
    }


def route_after_validate(state: ClaimState) -> str:
    """Skip LLM reasoning immediately if mandatory documents are missing or unreadable."""
    for r in state.get("rule_results", []):
        if r.name == "required_documents" and not r.passed:
            return "hard_needs_info"
    return "plan_retrieval"


def hard_needs_info_node(state: ClaimState) -> dict:
    """Return an immediate needs_info review when required documents are missing."""
    rules = state.get("rule_results", [])
    issues = [r.detail for r in rules if not r.passed]
    clauses = search("complete claim documents required discharge summary", state["policy_id"], k=2)
    reasons = []
    if clauses:
        reasons.append(
            CitedReason(
                statement=issues[0] if issues else "Required claim documents are incomplete.",
                clause_id=clauses[0].clause_id,
                quote=clauses[0].quote,
            )
        )
    review = ClaimReview(
        decision="needs_info",
        reasons=reasons,
        issues=issues,
        payout=state.get("payout_summary"),
        confidence=0.95,
    )
    return {
        "retrieved_clauses": clauses,
        "final_review": review,
        "trace_steps": _append_step(state, "hard_needs_info: routed directly due to missing/unreadable docs"),
    }


def plan_retrieval_node(state: ClaimState) -> dict:
    """Node 3: Plan targeted Hybrid RAG queries based on claim diagnosis and failed rules."""
    claim = state["claim_data"]
    rules = state.get("rule_results", [])
    failed_summary = "\n".join(f"- {r.name}: {r.detail}" for r in rules if not r.passed) or "None"

    user_prompt = (
        f"Diagnosis: {claim.diagnosis}\n"
        f"Procedure: {claim.procedure}\n"
        f"Failed Rules:\n{failed_summary}"
    )
    plan = call_llm(
        PLAN_RETRIEVAL_SYSTEM_PROMPT,
        user_prompt,
        schema=RetrievalPlan,
        trace_name="plan_retrieval",
    )

    queries = [{"query": q.query, "type_filter": q.type_filter} for q in plan.queries[:4]]

    # Always include deterministic safety queries for any triggered failure mode, plus coverage.
    failed_names = {r.name for r in rules if not r.passed}
    if "waiting_period_and_exclusions" in failed_names:
        queries.append({"query": f"{claim.diagnosis or ''} {claim.procedure or ''} waiting period exclusion", "type_filter": None})
    if "sublimits_and_consumables" in failed_names:
        queries.append({"query": "room rent sub-limit non-payable consumables", "type_filter": None})
    if "date_logic" in failed_names or "identity_match" in failed_names:
        queries.append({"query": "eligible claim documents filing limit definitions", "type_filter": None})
    if not failed_names or not queries:
        queries.append({"query": f"{claim.diagnosis or 'inpatient'} hospitalization coverage", "type_filter": "coverage"})

    return {
        "retrieval_queries": queries,
        "trace_steps": _append_step(state, f"plan_retrieval: {len(queries)} queries planned"),
    }


def retrieve_node(state: ClaimState) -> dict:
    """Node 4: Execute Hybrid RAG (Chroma + BM25) searches and deduplicate clauses."""
    policy_id = state["policy_id"]
    seen: dict[str, Citation] = {}
    for q in state.get("retrieval_queries", []):
        hits = search(query=q["query"], policy_id=policy_id, k=3, type_filter=q.get("type_filter"))
        for c in hits:
            if c.clause_id not in seen:
                seen[c.clause_id] = c

    clauses = list(seen.values())
    return {
        "retrieved_clauses": clauses,
        "trace_steps": _append_step(state, f"retrieve: retrieved clauses {[c.clause_id for c in clauses]}"),
    }


def decide_node(state: ClaimState) -> dict:
    """Node 5: Synthesize rules, Python payout, and retrieved clauses into a cited ClaimReview."""
    claim = state["claim_data"]
    rules = state.get("rule_results", [])
    payout = state["payout_summary"]
    clauses = state.get("retrieved_clauses", [])
    errors = state.get("citation_errors", [])

    clauses_block = "\n\n".join(
        f'clause_id="{c.clause_id}" | section="{c.section_title}" | page={c.page_number}\n{c.full_text}'
        for c in clauses
    )
    rules_block = "\n".join(
        f"- {r.name}: passed={r.passed}, hard_fail={r.hard_fail}, deduction={r.deduction_amount}, detail={r.detail}"
        for r in rules
    )
    retry_note = ""
    if errors:
        retry_note = "\n\nPREVIOUS OUTPUT FAILED VERIFICATION. FIX THESE ERRORS:\n" + "\n".join(f"- {e}" for e in errors)

    user_prompt = (
        f"Claim Summary: patient={claim.patient_name}, diagnosis={claim.diagnosis}, procedure={claim.procedure}, "
        f"admission={claim.admission_date}, discharge={claim.discharge_date}\n\n"
        f"Deterministic Python Rules:\n{rules_block}\n\n"
        f"Python Payout Summary: total_billed={payout.total_billed}, total_deducted={payout.total_deducted}, "
        f"copay={payout.copay_amount}, approved_payout={payout.approved_payout}\n\n"
        f"Retrieved Policy Clauses:\n{clauses_block}"
        f"{retry_note}"
    )

    draft = call_llm(
        DECIDE_SYSTEM_PROMPT,
        user_prompt,
        schema=LLMDraftDecision,
        trace_name="decide_claim",
    )

    # Always attach Python's exact PayoutSummary so LLM cannot modify numbers.
    review = ClaimReview(
        decision=draft.decision,
        reasons=draft.reasons,
        issues=draft.issues,
        payout=payout,
        confidence=draft.confidence,
    )
    return {
        "draft_review": review,
        "trace_steps": _append_step(state, f"decide: draft decision={review.decision}"),
    }


def _quote_matches_clause(quote: str, full_text: str) -> bool:
    """Verify quote appears verbatim (ignoring extra whitespace) or with >= 0.85 fuzzy overlap."""
    q_norm = _norm_ws(quote)
    t_norm = _norm_ws(full_text)
    if not q_norm or len(q_norm) < 12:
        return False
    if q_norm in t_norm:
        return True
    matcher = difflib.SequenceMatcher(None, q_norm, t_norm)
    match = matcher.find_longest_match(0, len(q_norm), 0, len(t_norm))
    return (match.size / len(q_norm)) >= 0.85


def _normalize_clause_id(raw_id: str) -> str:
    """Extract canonical dotted clause ID like '5.1' from strings such as 'Clause 5.1 (Page 1)'."""
    match = re.search(r"\d+(?:\.\d+)+", raw_id or "")
    return match.group(0) if match else raw_id.strip()


def check_citations_node(state: ClaimState) -> dict:
    """Node 6: Verify citation existence, verbatim quote faithfulness, and rule consistency."""
    draft = state["draft_review"]
    clauses = {c.clause_id: c for c in state.get("retrieved_clauses", [])}
    rules = state.get("rule_results", [])
    payout = state.get("payout_summary")
    retries = state.get("retry_count", 0)
    errors: list[str] = []

    if not draft.reasons and draft.decision != "needs_info":
        errors.append("At least one cited reason is required for approve/partial_approve/reject.")

    normalized_reasons: list[CitedReason] = []
    for r in draft.reasons:
        cid = _normalize_clause_id(r.clause_id)
        normalized_reasons.append(CitedReason(statement=r.statement, clause_id=cid, quote=r.quote))
        if cid not in clauses:
            errors.append(f"Cited clause_id '{r.clause_id}' was not in retrieved clauses.")
        elif not _quote_matches_clause(r.quote, clauses[cid].full_text):
            errors.append(
                f"Quote for clause '{cid}' does not match retrieved text verbatim: '{r.quote}'"
            )
    draft = draft.model_copy(update={"reasons": normalized_reasons})

    has_hard_fail = any(r.hard_fail for r in rules)
    has_deduction = bool(payout and payout.total_deducted > 0)
    if has_hard_fail and draft.decision != "reject":
        errors.append(f"A hard_fail rule failed, so decision must be 'reject' (got '{draft.decision}').")
    elif not has_hard_fail and has_deduction and draft.decision == "approve":
        errors.append("Deductions > 0 were computed by Python rules, so decision cannot be 'approve' (use 'partial_approve').")

    if not errors:
        return {
            "citation_errors": [],
            "final_review": draft,
            "trace_steps": _append_step(state, "check_citations: verified cleanly"),
        }

    if retries < 2:
        return {
            "citation_errors": errors,
            "retry_count": retries + 1,
            "trace_steps": _append_step(state, f"check_citations: retrying ({retries + 1}/2) due to {errors}"),
        }

    # Circuit breaker: escalate cleanly to human reviewer if retries exhausted.
    escalated = ClaimReview(
        decision="needs_info",
        reasons=draft.reasons,
        issues=[*draft.issues, *errors],
        payout=payout,
        confidence=min(draft.confidence, 0.5),
    )
    return {
        "citation_errors": errors,
        "final_review": escalated,
        "trace_steps": _append_step(state, "check_citations: max retries reached -> escalated to needs_info"),
    }


def route_after_citation_check(state: ClaimState) -> str:
    """Loop back to decide_node on repairable citation errors, else finish."""
    if state.get("final_review") is not None:
        return "done"
    return "retry_decide"
