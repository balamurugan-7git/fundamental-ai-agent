"""Claim upload, LangGraph review execution, PDF streaming, and HITL decision endpoints."""

from __future__ import annotations

import io
import json
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Literal
import pymupdf
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agent.graph import claim_review_graph
from app.config import BACKEND_DIR, settings
from app.db import get_db
from app.guardrails import create_access_token, require_reviewer
from app.models import AuditLogRecord, ClaimRecord, PolicyRecord

router = APIRouter(tags=["claims"])
UPLOADS_DIR = BACKEND_DIR / "data" / "processed" / "uploads"
ALLOWED_DOCS = {"hospital_bill", "discharge_summary", "id_proof"}


class ReviewerLoginRequest(BaseModel):
    username: str = "reviewer_demo"


class DecisionRequest(BaseModel):
    action: Literal["approve", "override"]
    final_decision: Literal["approve", "partial_approve", "reject", "needs_info"] | None = None
    reason: str = ""


class DemoSampleRequest(BaseModel):
    sample_id: Literal["CLM-DEV-003", "CLM-DEV-004", "CLM-HELD-002"] = "CLM-DEV-003"


DEMO_SAMPLES = {
    "CLM-DEV-003": ("dev", "POL-CARESHIELD-2026"),
    "CLM-DEV-004": ("dev", "POL-CARESHIELD-2026"),
    "CLM-HELD-002": ("heldout", "POL-MEDIGUARD-2026"),
}


async def _save_pdf_upload(upload: UploadFile, target_path: Path) -> None:
    """Validate PDF filename/size and write uploaded bytes to disk."""
    if not upload.filename or not upload.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"Only PDF files are allowed (got {upload.filename}).")
    content = await upload.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File {upload.filename} exceeds {settings.max_upload_mb} MB limit.")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(content)


@router.post("/auth/reviewer-token")
def issue_reviewer_token(body: ReviewerLoginRequest) -> dict[str, str]:
    """Issue a signed JWT for the Reviewer Workbench UI."""
    username = body.username.strip() or "reviewer_demo"
    token = create_access_token(username=username, role="reviewer")
    return {"access_token": token, "token_type": "bearer", "role": "reviewer", "username": username}


@router.get("/claims")
def list_claims(db: Session = Depends(get_db)) -> list[dict]:
    """List all uploaded claims with status and latest decision."""
    records = db.query(ClaimRecord).order_by(ClaimRecord.created_at.desc()).all()
    items = []
    for r in records:
        review = json.loads(r.review_json) if r.review_json else None
        payout = review.get("payout") if review else None
        items.append(
            {
                "claim_code": r.claim_code,
                "policy_id": r.policy_id,
                "status": r.status,
                "decision": review.get("decision") if review else None,
                "approved_payout": payout.get("approved_payout") if payout else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return items


@router.post("/claims/upload")
async def upload_claim(
    policy_id: str = Form(...),
    hospital_bill: UploadFile = File(...),
    discharge_summary: UploadFile | None = File(None),
    id_proof: UploadFile | None = File(None),
    db: Session = Depends(get_db),
) -> dict:
    """Upload claim PDFs for a registered policy and create a pending claim record."""
    policy = db.query(PolicyRecord).filter(PolicyRecord.policy_id == policy_id).first()
    if policy is None:
        raise HTTPException(status_code=404, detail=f"Unknown policy_id '{policy_id}'. Ingest the policy first.")

    claim_code = f"CLM-{uuid.uuid4().hex[:8].upper()}"
    claim_dir = UPLOADS_DIR / claim_code
    saved_paths: dict[str, str] = {}

    for doc_type, upload in (
        ("hospital_bill", hospital_bill),
        ("discharge_summary", discharge_summary),
        ("id_proof", id_proof),
    ):
        if upload is not None:
            dest = claim_dir / f"{doc_type}.pdf"
            await _save_pdf_upload(upload, dest)
            saved_paths[doc_type] = str(dest)

    record = ClaimRecord(
        claim_code=claim_code,
        policy_id=policy_id,
        status="pending",
        file_paths_json=json.dumps(saved_paths),
    )
    db.add(record)
    db.commit()
    return {"claim_code": claim_code, "policy_id": policy_id, "status": "pending", "documents": list(saved_paths.keys())}


@router.get("/claims/demo-sample/{sample_id}/zip")
def download_demo_sample_zip(sample_id: Literal["CLM-DEV-003", "CLM-DEV-004", "CLM-HELD-002"]):
    """Optional download endpoint so visitors can grab a sample bundle as a ZIP to test manual upload."""
    split, _ = DEMO_SAMPLES[sample_id]
    src_dir = BACKEND_DIR / "data" / "raw" / "synthetic_claims" / split / sample_id
    if not src_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Sample bundle {sample_id} not found.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for doc_type in sorted(ALLOWED_DOCS):
            src_file = src_dir / f"{doc_type}.pdf"
            if src_file.is_file():
                zf.write(src_file, arcname=f"{sample_id}/{doc_type}.pdf")

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{sample_id}_sample_pdfs.zip"'},
    )


@router.post("/claims/demo-sample")
def load_demo_sample_claim(body: DemoSampleRequest, db: Session = Depends(get_db)) -> dict:
    """Create a pending claim directly from a built-in synthetic sample bundle for 1-click demos."""
    split, policy_id = DEMO_SAMPLES[body.sample_id]
    src_dir = BACKEND_DIR / "data" / "raw" / "synthetic_claims" / split / body.sample_id
    if not src_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Sample bundle {body.sample_id} not found.")

    claim_code = f"CLM-{uuid.uuid4().hex[:8].upper()}"
    claim_dir = UPLOADS_DIR / claim_code
    claim_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: dict[str, str] = {}

    for doc_type in ALLOWED_DOCS:
        src_file = src_dir / f"{doc_type}.pdf"
        if src_file.is_file():
            dest = claim_dir / f"{doc_type}.pdf"
            shutil.copy2(src_file, dest)
            saved_paths[doc_type] = str(dest)

    record = ClaimRecord(
        claim_code=claim_code,
        policy_id=policy_id,
        status="pending",
        file_paths_json=json.dumps(saved_paths),
    )
    db.add(record)
    db.commit()
    return {"claim_code": claim_code, "policy_id": policy_id, "status": "pending", "documents": list(saved_paths.keys())}


@router.get("/claims/demo-sample/{sample_id}/zip")
def download_demo_sample_zip(sample_id: Literal["CLM-DEV-003", "CLM-DEV-004", "CLM-HELD-002"]):
    """Optional download endpoint so visitors can grab a sample bundle as a ZIP to test manual upload."""
    split, _ = DEMO_SAMPLES[sample_id]
    src_dir = BACKEND_DIR / "data" / "raw" / "synthetic_claims" / split / sample_id
    if not src_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Sample bundle {sample_id} not found.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for doc_type in sorted(ALLOWED_DOCS):
            src_file = src_dir / f"{doc_type}.pdf"
            if src_file.is_file():
                zf.write(src_file, arcname=f"{sample_id}/{doc_type}.pdf")

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{sample_id}_sample_pdfs.zip"'},
    )


@router.post("/claims/{claim_code}/review")
def run_claim_review(claim_code: str, db: Session = Depends(get_db)) -> dict:
    """Run the LangGraph ClaimPilot review workflow and save results to DB."""
    record = db.query(ClaimRecord).filter(ClaimRecord.claim_code == claim_code).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_code}' not found.")

    file_paths = json.loads(record.file_paths_json or "{}")
    final_state = claim_review_graph.invoke(
        {
            "claim_code": claim_code,
            "policy_id": record.policy_id,
            "file_paths": file_paths,
            "retry_count": 0,
            "trace_steps": [],
        }
    )

    claim_data = final_state.get("claim_data")
    rule_results = final_state.get("rule_results", [])
    trace_steps = final_state.get("trace_steps", [])
    final_review = final_state["final_review"].model_copy(update={"trace_steps": trace_steps})
    retrieved_clauses = final_state.get("retrieved_clauses", [])

    record.claim_data_json = claim_data.model_dump_json() if claim_data else None
    record.rule_results_json = json.dumps([r.model_dump() for r in rule_results])
    record.review_json = final_review.model_dump_json()
    record.status = "reviewed"

    db.add(
        AuditLogRecord(
            claim_id=record.id,
            actor_role="claimpilot_agent",
            action="ai_recommendation",
            previous_decision=None,
            final_decision=final_review.decision,
            reason=f"Confidence={final_review.confidence}",
        )
    )
    db.commit()

    return {
        "claim_code": claim_code,
        "policy_id": record.policy_id,
        "status": record.status,
        "claim_data": claim_data.model_dump() if claim_data else None,
        "rule_results": [r.model_dump() for r in rule_results],
        "retrieved_clauses": [c.model_dump() for c in retrieved_clauses],
        "review": final_review.model_dump(),
        "trace_steps": final_state.get("trace_steps", []),
    }


@router.get("/claims/{claim_code}")
def get_claim_detail(claim_code: str, db: Session = Depends(get_db)) -> dict:
    """Return full extracted fields, rule results, AI review, and audit history."""
    record = db.query(ClaimRecord).filter(ClaimRecord.claim_code == claim_code).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_code}' not found.")

    file_paths = json.loads(record.file_paths_json or "{}")
    logs = (
        db.query(AuditLogRecord)
        .filter(AuditLogRecord.claim_id == record.id)
        .order_by(AuditLogRecord.created_at.asc())
        .all()
    )
    review = json.loads(record.review_json) if record.review_json else None
    retrieved_clauses: list[dict] = []
    if review and review.get("reasons"):
        try:
            from app.rag.ingest import get_policy_collection

            col = get_policy_collection()
            clause_ids = [f"{record.policy_id}::{r['clause_id']}" for r in review["reasons"] if r.get("clause_id")]
            if clause_ids:
                res = col.get(ids=list(dict.fromkeys(clause_ids)), include=["documents", "metadatas"])
                for doc_text, meta in zip(res.get("documents") or [], res.get("metadatas") or []):
                    retrieved_clauses.append(
                        {
                            "clause_id": meta.get("clause_id", ""),
                            "section_title": meta.get("section_title", ""),
                            "page_number": meta.get("page_number", 1),
                            "full_text": doc_text,
                        }
                    )
        except Exception:
            pass

    return {
        "claim_code": record.claim_code,
        "policy_id": record.policy_id,
        "status": record.status,
        "documents": list(file_paths.keys()),
        "claim_data": json.loads(record.claim_data_json) if record.claim_data_json else None,
        "rule_results": json.loads(record.rule_results_json) if record.rule_results_json else [],
        "retrieved_clauses": retrieved_clauses,
        "review": review,
        "audit_logs": [
            {
                "actor_role": log.actor_role,
                "action": log.action,
                "previous_decision": log.previous_decision,
                "final_decision": log.final_decision,
                "reason": log.reason,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
    }


def _resolve_claim_pdf(claim_code: str, doc_type: str, db: Session) -> Path:
    """Validate doc_type and return the stored PDF path for a claim."""
    if doc_type not in ALLOWED_DOCS:
        raise HTTPException(status_code=400, detail=f"doc_type must be one of {sorted(ALLOWED_DOCS)}.")
    record = db.query(ClaimRecord).filter(ClaimRecord.claim_code == claim_code).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_code}' not found.")

    file_paths = json.loads(record.file_paths_json or "{}")
    pdf_path = Path(file_paths.get(doc_type, ""))
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail=f"Document '{doc_type}' not present for this claim.")
    return pdf_path


@router.get("/claims/{claim_code}/files/{doc_type}")
def stream_claim_pdf(
    claim_code: str,
    doc_type: str,
    download: bool = Query(False),
    db: Session = Depends(get_db),
):
    """Serve an uploaded claim PDF inline by default (never forcing download unless requested)."""
    pdf_path = _resolve_claim_pdf(claim_code, doc_type, db)
    if download:
        return FileResponse(path=pdf_path, media_type="application/pdf", filename=f"{claim_code}_{doc_type}.pdf")
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{claim_code}_{doc_type}.pdf"'},
    )


@router.get("/claims/{claim_code}/files/{doc_type}/pages")
def get_claim_pdf_page_count(claim_code: str, doc_type: str, db: Session = Depends(get_db)) -> dict:
    """Return page count for rendering claim PDFs as inline PNG images in the UI."""
    pdf_path = _resolve_claim_pdf(claim_code, doc_type, db)
    with pymupdf.open(pdf_path) as doc:
        return {"claim_code": claim_code, "doc_type": doc_type, "page_count": len(doc)}


@router.get("/claims/{claim_code}/files/{doc_type}/page/{page_number}")
def render_claim_pdf_page_image(
    claim_code: str,
    doc_type: str,
    page_number: int,
    db: Session = Depends(get_db),
):
    """Render a 1-based PDF page as a crisp PNG image so browsers never force-download or show blank frames."""
    pdf_path = _resolve_claim_pdf(claim_code, doc_type, db)
    with pymupdf.open(pdf_path) as doc:
        if page_number < 1 or page_number > len(doc):
            raise HTTPException(status_code=404, detail=f"Page {page_number} out of range (1..{len(doc)}).")
        pix = doc[page_number - 1].get_pixmap(dpi=150)
        return Response(
            content=pix.tobytes("png"),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )


@router.post("/claims/{claim_code}/decision")
def submit_reviewer_decision(
    claim_code: str,
    body: DecisionRequest,
    reviewer: dict = Depends(require_reviewer),
    db: Session = Depends(get_db),
) -> dict:
    """Human-in-the-Loop endpoint allowing an authenticated reviewer to approve or override."""
    record = db.query(ClaimRecord).filter(ClaimRecord.claim_code == claim_code).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_code}' not found.")
    if not record.review_json:
        raise HTTPException(status_code=400, detail="Run AI review before recording a reviewer decision.")

    review_data = json.loads(record.review_json)
    ai_decision = review_data.get("decision")

    if body.action == "override":
        if not body.final_decision:
            raise HTTPException(status_code=422, detail="final_decision is required when overriding.")
        if not body.reason.strip():
            raise HTTPException(status_code=422, detail="A written reason is required when overriding.")
        final_decision = body.final_decision
        record.status = "overridden"
    else:
        final_decision = ai_decision
        record.status = "approved"

    db.add(
        AuditLogRecord(
            claim_id=record.id,
            actor_role=str(reviewer.get("sub", "reviewer")),
            action=body.action,
            previous_decision=ai_decision,
            final_decision=final_decision,
            reason=body.reason.strip() or "Approved AI recommendation.",
        )
    )
    db.commit()

    return {
        "claim_code": claim_code,
        "status": record.status,
        "action": body.action,
        "previous_decision": ai_decision,
        "final_decision": final_decision,
    }
