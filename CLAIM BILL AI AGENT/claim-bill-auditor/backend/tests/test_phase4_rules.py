"""Phase 4 unit tests: >= 2 tests per rule (pass & fail) + exact payout math across all 10 dev labels."""

from datetime import date
import json
from pathlib import Path

from app.schemas import ClaimData, LineItem
from app.validation.normalizer import load_policy_config, normalize_claim
from app.validation.payout import calculate_payout
from app.validation.rules import (
    check_date_logic,
    check_identity_match,
    check_required_documents,
    check_waiting_period_and_exclusions,
    run_all_rules,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
EVAL_DIR = BACKEND_DIR / "data" / "raw" / "eval"


def _base_claim(**overrides) -> ClaimData:
    defaults = dict(
        patient_name="Arjun Mehta",
        policy_number="CS-991001",
        policy_start_date=date(2024, 1, 1),
        diagnosis="Acute Appendicitis",
        procedure="Appendectomy",
        admission_date=date(2026, 4, 2),
        discharge_date=date(2026, 4, 5),
        claim_submitted_date=date(2026, 4, 10),
        room_rent_per_day=4000.0,
        total_billed=20000.0,
        documents_present=["hospital_bill", "discharge_summary", "id_proof"],
        line_items=[
            LineItem(line_id=1, description="Standard Room", service_date=date(2026, 4, 2), quantity=3, unit_price=4000.0, billed_amount=12000.0),
            LineItem(line_id=2, description="Surgery Fee", service_date=date(2026, 4, 3), quantity=1, unit_price=8000.0, billed_amount=8000.0),
        ],
    )
    defaults.update(overrides)
    return ClaimData(**defaults)


def test_required_documents_pass_and_fail():
    assert check_required_documents(_base_claim()).passed is True
    missing = check_required_documents(_base_claim(documents_present=["hospital_bill", "id_proof"]))
    assert missing.passed is False
    assert missing.hard_fail is True

    swapped = check_required_documents(_base_claim(slot_warnings=["Hospital Bill and Discharge Summary appear to be swapped across upload slots."]))
    assert swapped.passed is False
    assert swapped.hard_fail is True
    assert "swapped" in swapped.detail


def test_date_logic_pass_and_fail():
    cfg = {"filing_window_days": 30}
    assert check_date_logic(_base_claim(), cfg).passed is True
    bad = check_date_logic(_base_claim(discharge_date=date(2026, 4, 1)), cfg)
    assert bad.passed is False and bad.hard_fail is True


def test_identity_match_pass_and_fail():
    assert check_identity_match(_base_claim()).passed is True
    bad = check_identity_match(_base_claim(conflicts=["Patient name mismatch"]))
    assert bad.passed is False and bad.hard_fail is True


def test_waiting_period_and_exclusions_pass_and_fail():
    cfg = {
        "initial_waiting_days": 30,
        "specific_waiting_days": 730,
        "specific_waiting_conditions": ["Cataract", "Hernia"],
        "excluded_keywords": ["Cosmetic", "Rhinoplasty"],
    }
    ok_norm = normalize_claim(_base_claim(), cfg, use_llm=False)
    assert check_waiting_period_and_exclusions(ok_norm, cfg).passed is True

    cataract_claim = _base_claim(policy_start_date=date(2025, 10, 1), diagnosis="Senile Cataract")
    cat_norm = normalize_claim(cataract_claim, cfg, use_llm=False)
    res = check_waiting_period_and_exclusions(cat_norm, cfg)
    assert res.passed is False and res.hard_fail is True

    cosmetic_claim = _base_claim(procedure="Cosmetic Rhinoplasty")
    cos_norm = normalize_claim(cosmetic_claim, cfg, use_llm=False)
    res2 = check_waiting_period_and_exclusions(cos_norm, cfg)
    assert res2.passed is False and res2.hard_fail is True


def test_arithmetic_duplicates_and_sublimits_pass_and_fail():
    cfg = {"room_rent_limit_per_day": 5000.0, "sum_insured": 500000.0, "copay_pct": 0.0, "non_payable_keywords": ["gloves"]}
    norm_ok = normalize_claim(_base_claim(), cfg, use_llm=False)
    rules_ok, deds_ok = run_all_rules(norm_ok, cfg)
    assert all(r.passed for r in rules_ok)
    assert calculate_payout(norm_ok.claim_data, rules_ok, deds_ok, cfg).approved_payout == 20000.0

    # Faulty: duplicate CBC (1200) + gloves (800) + room 10000/day (50% cut on room 10000 & service 4000)
    faulty = _base_claim(
        room_rent_per_day=10000.0,
        total_billed=17200.0,
        line_items=[
            LineItem(line_id=1, description="Deluxe Room", service_date=date(2026, 4, 2), quantity=1, unit_price=10000.0, billed_amount=10000.0),
            LineItem(line_id=2, description="CBC", service_date=date(2026, 4, 2), quantity=1, unit_price=1200.0, billed_amount=1200.0),
            LineItem(line_id=3, description="CBC", service_date=date(2026, 4, 2), quantity=1, unit_price=1200.0, billed_amount=1200.0),
            LineItem(line_id=4, description="Sterile Gloves", service_date=date(2026, 4, 2), quantity=1, unit_price=800.0, billed_amount=800.0),
            LineItem(line_id=5, description="Doctor Fee", service_date=date(2026, 4, 3), quantity=1, unit_price=4000.0, billed_amount=4000.0),
        ],
    )
    norm_bad = normalize_claim(faulty, cfg, use_llm=False)
    rules_bad, deds_bad = run_all_rules(norm_bad, cfg)
    payout = calculate_payout(faulty, rules_bad, deds_bad, cfg)
    # 1200 (dup CBC) + 800 (gloves) + 5000 (room 50%) + 600 (CBC#1 50%) + 2000 (doctor 50%) = 9600 deducted -> 7600 approved
    assert payout.total_deducted == 9600.0
    assert payout.approved_payout == 7600.0

    # Verify sum_insured cap and co-payment math.
    cap_cfg = {"room_rent_limit_per_day": 5000.0, "sum_insured": 15000.0, "copay_pct": 10.0, "non_payable_keywords": []}
    cap_claim = _base_claim(total_billed=20000.0)
    cap_norm = normalize_claim(cap_claim, cap_cfg, use_llm=False)
    cap_rules, cap_deds = run_all_rules(cap_norm, cap_cfg)
    cap_payout = calculate_payout(cap_claim, cap_rules, cap_deds, cap_cfg)
    assert cap_payout.total_deducted == 5000.0
    assert cap_payout.copay_amount == 1500.0
    assert cap_payout.approved_payout == 13500.0


def test_all_10_dev_scenarios_match_expected_payout_exactly():
    cfg = load_policy_config("POL-CARESHIELD-2026")
    for label_file in sorted(EVAL_DIR.glob("CLM-DEV-*.json")):
        s = json.loads(label_file.read_text(encoding="utf-8"))
        docs = ["hospital_bill", "id_proof"]
        if s["include_discharge_summary"]:
            docs.append("discharge_summary")
        conflicts = []
        if s["patient_name"] != s["id_patient_name"]:
            conflicts.append("Patient name mismatch")

        claim = ClaimData(
            patient_name=s["patient_name"],
            policy_number=s["policy_number"],
            policy_start_date=date.fromisoformat(s["policy_start_date"]),
            diagnosis=s["diagnosis"] if s["include_discharge_summary"] else None,
            procedure=s["procedure"] if s["include_discharge_summary"] else None,
            admission_date=date.fromisoformat(s["admission_date"]),
            discharge_date=date.fromisoformat(s["discharge_date"]),
            claim_submitted_date=date.fromisoformat(s["claim_submitted_date"]),
            hospital_name=s["hospital_name"],
            room_category=s["room_category"],
            room_rent_per_day=s["room_rent_per_day"],
            days_admitted=s["days_admitted"],
            total_billed=s["declared_total_billed"],
            documents_present=docs,
            conflicts=conflicts,
            line_items=[
                LineItem(
                    line_id=it["line_id"],
                    description=it["description"],
                    service_date=date.fromisoformat(it["service_date"]),
                    quantity=it["quantity"],
                    unit_price=it["unit_price"],
                    billed_amount=it["billed_amount"],
                )
                for it in s["line_items"]
            ],
        )
        norm = normalize_claim(claim, cfg, use_llm=False)
        rules, deds = run_all_rules(norm, cfg)
        payout = calculate_payout(claim, rules, deds, cfg)
        assert payout.approved_payout == s["expected_approved_payout"], f"Mismatch on {s['claim_code']}"
