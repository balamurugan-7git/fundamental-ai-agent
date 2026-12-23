"""Phase 5 tests for LangGraph citation faithfulness, routing, and HITL decision endpoints."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.agent.nodes import check_citations_node, route_after_validate
from app.main import app
from app.schemas import Citation, CitedReason, ClaimReview, PayoutSummary, RuleResult

BACKEND_DIR = Path(__file__).resolve().parent.parent
SAMPLE_BILL = BACKEND_DIR / "data" / "raw" / "synthetic_claims" / "dev" / "CLM-DEV-001" / "hospital_bill.pdf"


def test_check_citations_rejects_bad_quote_and_rule_contradiction():
    clause = Citation(
        clause_id="5.1",
        section_title="Non-Payable Consumables",
        page_number=1,
        quote="admission kit and sterile gloves are non-payable",
        full_text="5.1 Non-Payable Consumables\n5.1 Non-medical items including admission kit and sterile gloves are non-payable.",
    )
    bad_quote_review = ClaimReview(
        decision="approve",
        reasons=[CitedReason(statement="Approved", clause_id="5.1", quote="all items are 100% covered forever")],
        confidence=0.9,
    )
    res = check_citations_node(
        {
            "draft_review": bad_quote_review,
            "retrieved_clauses": [clause],
            "rule_results": [RuleResult(name="sublimits_and_consumables", passed=False, deduction_amount=1800.0, detail="gloves")],
            "payout_summary": PayoutSummary(total_billed=10000, total_deducted=1800, copay_amount=0, approved_payout=8200),
            "retry_count": 0,
            "trace_steps": [],
        }
    )
    assert res["retry_count"] == 1
    assert any("does not match retrieved text" in e for e in res["citation_errors"])
    assert any("cannot be 'approve'" in e for e in res["citation_errors"])


def test_check_citations_escalates_to_needs_info_after_max_retries():
    review = ClaimReview(
        decision="reject",
        reasons=[CitedReason(statement="Bad", clause_id="9.9", quote="fake quote text here")],
        confidence=0.8,
    )
    res = check_citations_node(
        {
            "draft_review": review,
            "retrieved_clauses": [],
            "rule_results": [],
            "payout_summary": PayoutSummary(total_billed=5000, total_deducted=5000, copay_amount=0, approved_payout=0),
            "retry_count": 2,
            "trace_steps": [],
        }
    )
    assert res["final_review"].decision == "needs_info"


def test_route_after_validate_skips_llm_when_docs_missing():
    route = route_after_validate(
        {"rule_results": [RuleResult(name="required_documents", passed=False, hard_fail=True, detail="Missing summary")]}
    )
    assert route == "hard_needs_info"


def test_claims_upload_review_and_hitl_decision_flow(monkeypatch):
    client = TestClient(app)

    fake_review = ClaimReview(
        decision="partial_approve",
        reasons=[CitedReason(statement="Gloves deducted", clause_id="5.1", quote="sterile gloves are non-payable")],
        issues=["non_payable_consumable"],
        payout=PayoutSummary(total_billed=25500, total_deducted=3000, copay_amount=0, approved_payout=22500),
        confidence=0.92,
    )
    monkeypatch.setattr(
        "app.routes.claims.claim_review_graph.invoke",
        lambda _: {
            "claim_data": None,
            "rule_results": [RuleResult(name="sublimits_and_consumables", passed=False, deduction_amount=1800, detail="gloves")],
            "retrieved_clauses": [],
            "final_review": fake_review,
            "trace_steps": ["extract", "validate", "decide", "check_citations"],
        },
    )

    with SAMPLE_BILL.open("rb") as f:
        up = client.post(
            "/claims/upload",
            data={"policy_id": "POL-CARESHIELD-2026"},
            files={"hospital_bill": ("hospital_bill.pdf", f, "application/pdf")},
        )
    assert up.status_code == 200
    claim_code = up.json()["claim_code"]

    rev = client.post(f"/claims/{claim_code}/review")
    assert rev.status_code == 200
    assert rev.json()["review"]["decision"] == "partial_approve"

    # Unauthenticated decision must fail with 401.
    unauth = client.post(f"/claims/{claim_code}/decision", json={"action": "approve"})
    assert unauth.status_code == 401

    tok = client.post("/auth/reviewer-token", json={"username": "balamurugan"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Override without reason must fail with 422.
    bad_ovr = client.post(
        f"/claims/{claim_code}/decision",
        headers=headers,
        json={"action": "override", "final_decision": "approve", "reason": ""},
    )
    assert bad_ovr.status_code == 422

    # Valid override succeeds and logs audit trail.
    ok_ovr = client.post(
        f"/claims/{claim_code}/decision",
        headers=headers,
        json={"action": "override", "final_decision": "approve", "reason": "Confirmed emergency exception"},
    )
    assert ok_ovr.status_code == 200
    assert ok_ovr.json()["status"] == "overridden"

    detail = client.get(f"/claims/{claim_code}")
    assert detail.status_code == 200
    assert len(detail.json()["audit_logs"]) == 2

    # Verify PDF serves inline (no forced download) and PNG page preview works cleanly.
    pdf_inline = client.get(f"/claims/{claim_code}/files/hospital_bill")
    assert pdf_inline.status_code == 200
    assert "inline" in pdf_inline.headers.get("content-disposition", "")

    pages_info = client.get(f"/claims/{claim_code}/files/hospital_bill/pages")
    assert pages_info.status_code == 200
    assert pages_info.json()["page_count"] >= 1

    page_img = client.get(f"/claims/{claim_code}/files/hospital_bill/page/1")
    assert page_img.status_code == 200
    assert page_img.headers["content-type"] == "image/png"

    demo_zip = client.get("/claims/demo-sample/CLM-DEV-003/zip")
    assert demo_zip.status_code == 200
    assert demo_zip.headers["content-type"] == "application/zip"
