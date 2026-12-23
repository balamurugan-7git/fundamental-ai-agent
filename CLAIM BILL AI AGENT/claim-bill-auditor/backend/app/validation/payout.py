"""Exact financial payout computation in Python (never delegated to an LLM)."""

from __future__ import annotations

from app.schemas import ClaimData, DeductionItem, PayoutSummary, RuleResult


def calculate_payout(
    claim_data: ClaimData,
    rule_results: list[RuleResult],
    deductions: list[DeductionItem],
    policy_cfg: dict,
) -> PayoutSummary:
    """Compute final approved payout from total_billed, deterministic deductions, and co-pay."""
    total_billed = round(float(claim_data.total_billed or 0.0), 2)

    if any(r.hard_fail for r in rule_results):
        return PayoutSummary(
            total_billed=total_billed,
            total_deducted=total_billed,
            copay_amount=0.0,
            approved_payout=0.0,
            deductions=deductions,
        )

    total_deducted = round(sum(d.deducted_amount for d in deductions), 2)
    eligible = max(0.0, round(total_billed - total_deducted, 2))

    sum_insured = float(policy_cfg.get("sum_insured", eligible))
    capped_eligible = min(eligible, sum_insured)
    if eligible > sum_insured:
        excess = round(eligible - sum_insured, 2)
        total_deducted = round(total_deducted + excess, 2)
        deductions = [
            *deductions,
            DeductionItem(
                line_id=None,
                description="Sum Insured Cap",
                reason=f"Eligible amount ({eligible:.2f}) exceeds Sum Insured ({sum_insured:.2f}).",
                deducted_amount=excess,
                rule_name="sum_insured_cap",
            ),
        ]

    copay_pct = float(policy_cfg.get("copay_pct", 0.0))
    copay_amount = round(capped_eligible * (copay_pct / 100.0), 2)
    approved_payout = max(0.0, round(capped_eligible - copay_amount, 2))

    return PayoutSummary(
        total_billed=total_billed,
        total_deducted=total_deducted,
        copay_amount=copay_amount,
        approved_payout=approved_payout,
        deductions=deductions,
    )
