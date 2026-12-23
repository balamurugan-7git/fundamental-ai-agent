"""Policy upload, ingestion, listing, and hybrid search endpoints."""

from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, settings
from app.db import get_db
from app.models import PolicyRecord
from app.rag.ingest import ingest_policy
from app.rag.retriever import search
from app.schemas import Citation

router = APIRouter(prefix="/policies", tags=["policies"])
UPLOAD_POLICY_DIR = BACKEND_DIR / "data" / "raw" / "policies"


@router.get("")
def list_policies(db: Session = Depends(get_db)) -> list[dict]:
    """List all ingested insurance policies."""
    records = db.query(PolicyRecord).order_by(PolicyRecord.created_at.desc()).all()
    return [
        {
            "policy_id": r.policy_id,
            "name": r.name,
            "source_filename": r.source_filename,
            "yaml_config_path": r.yaml_config_path,
        }
        for r in records
    ]


@router.post("/ingest")
async def upload_and_ingest_policy(
    policy_id: str = Form(...),
    name: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    """Upload a policy PDF, index its clauses into Chroma, and draft YAML limits."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit.")

    UPLOAD_POLICY_DIR.mkdir(parents=True, exist_ok=True)
    saved_path = UPLOAD_POLICY_DIR / Path(file.filename).name
    saved_path.write_bytes(content)

    try:
        return ingest_policy(saved_path, policy_id=policy_id, policy_name=name, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{policy_id}/search", response_model=list[Citation])
def search_policy_clauses(
    policy_id: str,
    q: str = Query(..., min_length=2),
    k: int = Query(5, ge=1, le=20),
    type_filter: str | None = Query(None),
) -> list[Citation]:
    """Search a policy's clauses using hybrid vector + BM25 retrieval."""
    return search(query=q, policy_id=policy_id, k=k, type_filter=type_filter)
