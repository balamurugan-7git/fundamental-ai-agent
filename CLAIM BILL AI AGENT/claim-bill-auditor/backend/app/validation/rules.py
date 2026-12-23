"""Deterministic Python validation checks (zero LLM arithmetic)."""

from __future__ import annotations

import re
from app.schemas import ClaimData, DeductionItem, RuleResult
from app.validation.normalizer import NormalizedClaim

REQUIRED_DOCS = ("hospital_bill", "discharge_summary", "id_proof")
MONEY_TOLERANCE = 0.01


def check_required_documents(claim_data: ClaimData) -> RuleResult:
    """Verify all mandatory documents were present and readable."""
    present = set(claim_data.documents_present)
    missing = [doc for doc in REQUIRED_DOCS if doc not in present]
    if missing:
        return RuleResult(
            name="required_documents",
            passed=False,
            hard_fail=True,
            detail=f"Missing required document(s): {', '.join(missing)}.",
        )
    if claim_data.slot_warnings:
        return RuleResult(
            name="required_documents",
            passed=False,
            hard_fail=True,
            detail="; ".join(claim_data.slot_warnings),
        )
    if claim_data.extraction_confidence < 0.5:
        return RuleResult(
            name="required_documents",
            passed=False,
            hard_fail=True,
            detail=f"Extraction confidence too low ({claim_data.extraction_confidence}); manual verification required.",
        )
    return RuleResult(name="required_documents", passed=True, detail="All required documents present.")


def check_date_logic(claim_data: ClaimData, policy_cfg: dict) -> RuleResult:
    """Verify admission/discharge chronology and timely claim submission window."""
    adm = claim_data.admission_date
    dis = claim_data.discharge_date
    pol_start = claim_data.policy_start_date
    submitted = claim_data.claim_submitted_date

    if adm is None or dis is None:
        return RuleResult(
            name="date_logic",
            passed=False,
            hard_fail=True,
            detail="Missing admission_date or discharge_date.",
        )
    if dis < adm:
        return RuleResult(
            name="date_logic",
            passed=False,
            hard_fail=True,
            detail=f"Invalid dates: discharge_date ({dis}) is earlier than admission_date ({adm}).",
        )
    if pol_start and adm < pol_start:
        return RuleResult(
            name="date_logic",
            passed=False,
            hard_fail=True,
            detail=f"Admission ({adm}) occurred before policy start date ({pol_start}).",
        )

    filing_limit = int(policy_cfg.get("filing_window_days", 30))
    if submitted is not None and (submitted - dis).days > filing_limit:
        return RuleResult(
            name="date_logic",
            passed=False,
            hard_fail=True,
            detail=f"Claim submitted {(submitted - dis).days} days after discharge (limit: {filing_limit} days).",
        )
    return RuleResult(name="date_logic", passed=True, detail="Admission, discharge, and filing dates are valid.")


def check_identity_match(claim_data: ClaimData) -> RuleResult:
    """Verify patient name and policy number match across uploaded documents."""
    if claim_data.conflicts:
        return RuleResult(
            name="identity_match",
            passed=False,
            hard_fail=True,
            detail="; ".join(claim_data.conflicts),
        )
    if not claim_data.patient_name or not claim_data.policy_number:
        return RuleResult(
            name="identity_match",
            passed=False,
            hard_fail=True,
            detail="Missing patient_name or policy_number.",
        )
    return RuleResult(name="identity_match", passed=True, detail="Patient identity matches across documents.")


def check_waiting_period_and_exclusions(norm: NormalizedClaim, policy_cfg: dict) -> RuleResult:
    """Verify initial 30-day waiting period, 24-month specific illness waiting period, and exclusions."""
    if norm.matched_exclusions:
        return RuleResult(
            name="waiting_period_and_exclusions",
            passed=False,
            hard_fail=True,
            detail=f"Procedure/diagnosis matches permanent policy exclusion: {', '.join(norm.matched_exclusions)}.",
        )

    adm = norm.claim_data.admission_date
    pol_start = norm.claim_data.policy_start_date
    if adm and pol_start:
        days_since_start = (adm - pol_start).days
        initial_wait = int(policy_cfg.get("initial_waiting_days", 30))
        if days_since_start < initial_wait and not norm.is_accidental_injury:
            return RuleResult(
                name="waiting_period_and_exclusions",
                passed=False,
                hard_fail=True,
                detail=(
                    f"Admission is {days_since_start} days after policy start "
                    f"(below {initial_wait}-day initial waiting period)."
                ),
            )

        specific_wait = int(policy_cfg.get("specific_waiting_days", 730))
        if norm.matched_waiting_conditions and days_since_start < specific_wait:
            return RuleResult(
                name="waiting_period_and_exclusions",
                passed=False,
                hard_fail=True,
                detail=(
                    f"Condition(s) {norm.matched_waiting_conditions} fall within the "
                    f"{specific_wait}-day specific waiting period (policy age: {days_since_start} days)."
                ),
            )

    return RuleResult(
        name="waiting_period_and_exclusions",
        passed=True,
        detail="No waiting period violations or permanent exclusions detected.",
    )


def _norm_desc(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def evaluate_line_item_deductions(
    norm: NormalizedClaim,
    policy_cfg: dict,
) -> tuple[list[RuleResult], list[DeductionItem]]:
    """Run arithmetic, duplicate, non-payable consumable, and room-rent cap checks."""
    claim = norm.claim_data
    results: list[RuleResult] = []
    deductions: list[DeductionItem] = []
    deducted_line_ids: set[int] = set()

    # 1. Arithmetic integrity check (qty * unit_price == billed_amount and sum == total_billed).
    line_sum = 0.0
    math_notes: list[str] = []
    for item in claim.line_items:
        amt = float(item.billed_amount or 0.0)
        line_sum += amt
        if item.quantity is not None and item.unit_price is not None and item.billed_amount is not None:
            expected = round(item.quantity * item.unit_price, 2)
            if abs(expected - amt) > MONEY_TOLERANCE:
                math_notes.append(f"Line #{item.line_id} ({item.description}) expected {expected:.2f}, billed {amt:.2f}")

    line_sum = round(line_sum, 2)
    math_deduction = 0.0
    if claim.total_billed is not None and abs(line_sum - claim.total_billed) > MONEY_TOLERANCE:
        diff = round(claim.total_billed - line_sum, 2)
        if diff > MONEY_TOLERANCE:
            math_deduction = diff
            deductions.append(
                DeductionItem(
                    line_id=None,
                    description="Bill Total Mismatch",
                    reason=f"Declared total ({claim.total_billed:.2f}) exceeds line-item sum ({line_sum:.2f}).",
                    deducted_amount=diff,
                    rule_name="arithmetic_and_duplicates",
                )
            )
        math_notes.append(f"Declared total {claim.total_billed:.2f} != line-item sum {line_sum:.2f}")

    # 2. Duplicate line-item detection (same normalized description + service_date + billed_amount).
    seen_keys: set[tuple[str, str, float]] = set()
    dup_deduction = 0.0
    for item in claim.line_items:
        amt = round(float(item.billed_amount or 0.0), 2)
        key = (_norm_desc(item.description), str(item.service_date or ""), amt)
        if amt > 0 and key in seen_keys:
            dup_deduction = round(dup_deduction + amt, 2)
            deducted_line_ids.add(item.line_id)
            deductions.append(
                DeductionItem(
                    line_id=item.line_id,
                    description=item.description,
                    reason=f"Duplicate charge for '{item.description}' on {item.service_date}.",
                    deducted_amount=amt,
                    rule_name="arithmetic_and_duplicates",
                )
            )
        else:
            seen_keys.add(key)

    total_arith_dup = round(math_deduction + dup_deduction, 2)
    if math_notes or dup_deduction > 0:
        results.append(
            RuleResult(
                name="arithmetic_and_duplicates",
                passed=False,
                hard_fail=False,
                deduction_amount=total_arith_dup,
                detail="; ".join(math_notes + ([f"Duplicate charges deducted: {dup_deduction:.2f}"] if dup_deduction else [])),
            )
        )
    else:
        results.append(RuleResult(name="arithmetic_and_duplicates", passed=True, detail="Line-item math and duplicates clean."))

    # 3. Non-payable consumables + proportional room-rent sub-limit.
    consumable_deduction = 0.0
    for item in claim.line_items:
        if item.line_id in deducted_line_ids:
            continue
        if norm.line_item_categories.get(item.line_id) == "non_payable_consumable":
            amt = round(float(item.billed_amount or 0.0), 2)
            if amt > 0:
                consumable_deduction = round(consumable_deduction + amt, 2)
                deducted_line_ids.add(item.line_id)
                deductions.append(
                    DeductionItem(
                        line_id=item.line_id,
                        description=item.description,
                        reason="Non-payable medical consumable/administrative charge.",
                        deducted_amount=amt,
                        rule_name="sublimits_and_consumables",
                    )
                )

    room_deduction = 0.0
    room_limit = float(policy_cfg.get("room_rent_limit_per_day", 0.0))
    billed_room = float(claim.room_rent_per_day or 0.0)
    if room_limit > 0 and billed_room > room_limit:
        allowed_ratio = room_limit / billed_room
        for item in claim.line_items:
            if item.line_id in deducted_line_ids:
                continue
            cat = norm.line_item_categories.get(item.line_id, "medical_service")
            # Proportional deduction applies to room rent and room-linked medical services (not pharmacy).
            if cat in ("room_rent", "medical_service"):
                amt = round(float(item.billed_amount or 0.0), 2)
                cut = round(amt * (1.0 - allowed_ratio), 2)
                if cut > 0:
                    room_deduction = round(room_deduction + cut, 2)
                    deductions.append(
                        DeductionItem(
                            line_id=item.line_id,
                            description=item.description,
                            reason=(
                                f"Room rent {billed_room:.0f}/day exceeds limit {room_limit:.0f}/day "
                                f"(proportional {allowed_ratio * 100:.1f}% allowed)."
                            ),
                            deducted_amount=cut,
                            rule_name="sublimits_and_consumables",
                        )
                    )

    total_sub_cons = round(consumable_deduction + room_deduction, 2)
    if total_sub_cons > 0:
        parts = []
        if consumable_deduction > 0:
            parts.append(f"Non-payable consumables deducted: {consumable_deduction:.2f}")
        if room_deduction > 0:
            parts.append(f"Room-rent proportional deduction: {room_deduction:.2f}")
        results.append(
            RuleResult(
                name="sublimits_and_consumables",
                passed=False,
                hard_fail=False,
                deduction_amount=total_sub_cons,
                detail="; ".join(parts),
            )
        )
    else:
        results.append(
            RuleResult(name="sublimits_and_consumables", passed=True, detail="Within room-rent limits with no non-payable items.")
        )

    return results, deductions


def run_all_rules(norm: NormalizedClaim, policy_cfg: dict) -> tuple[list[RuleResult], list[DeductionItem]]:
    """Run all 6 deterministic checks in fixed order."""
    claim = norm.claim_data
    results = [
        check_required_documents(claim),
        check_date_logic(claim, policy_cfg),
        check_identity_match(claim),
        check_waiting_period_and_exclusions(norm, policy_cfg),
    ]
    item_results, deductions = evaluate_line_item_deductions(norm, policy_cfg)
    results.extend(item_results)
    return results, deductions
