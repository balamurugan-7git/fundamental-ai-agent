"""Phase 1 tests for nullable schemas, SQLAlchemy table creation, and synthetic PDFs."""

from pathlib import Path
import pymupdf
import pytest
from pydantic import ValidationError
from sqlalchemy import inspect

from app.db import engine, init_db
from app.schemas import ClaimData, ClaimReview

BACKEND_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BACKEND_DIR / "data" / "raw"


def test_claim_data_allows_missing_fields():
    empty_claim = ClaimData(documents_present=["hospital_bill"], extraction_confidence=0.35)
    assert empty_claim.patient_name is None
    assert empty_claim.admission_date is None
    assert empty_claim.discharge_date is None
    assert empty_claim.total_billed is None


def test_claim_review_supports_partial_approve_and_rejects_invalid():
    review = ClaimReview(decision="partial_approve", confidence=0.9)
    assert review.decision == "partial_approve"

    with pytest.raises(ValidationError):
        ClaimReview(decision="maybe_approve")


def test_init_db_creates_tables():
    init_db()
    table_names = set(inspect(engine).get_table_names())
    assert {"policies", "claims", "audit_logs"}.issubset(table_names)


def test_synthetic_data_and_scanned_pdf_exist():
    policies = list((RAW_DIR / "policies").glob("*.pdf"))
    dev_claims = list((RAW_DIR / "synthetic_claims" / "dev").iterdir())
    held_claims = list((RAW_DIR / "synthetic_claims" / "heldout").iterdir())
    eval_labels = list((RAW_DIR / "eval").glob("*.json"))

    assert len(policies) == 2
    assert len(dev_claims) == 10
    assert len(held_claims) == 6
    assert len(eval_labels) == 16

    # Confirm missing discharge summary scenario truly omits the file.
    assert not (RAW_DIR / "synthetic_claims" / "dev" / "CLM-DEV-006" / "discharge_summary.pdf").exists()

    # Confirm scanned heldout bill has zero selectable text (forces OCR fallback later).
    with pymupdf.open(RAW_DIR / "synthetic_claims" / "heldout" / "CLM-HELD-002" / "hospital_bill.pdf") as doc:
        selectable_text = "".join(page.get_text().strip() for page in doc)
        assert selectable_text == ""
