"""Clause-level policy PDF ingestion, Gemini embeddings, Chroma storage, and YAML config bootstrapping."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
import chromadb
import pymupdf
import yaml
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, settings
from app.llm import call_llm, embed_texts
from app.models import PolicyRecord

CLAUSE_LINE_RE = re.compile(r"^(?:Section\s+)?(\d+(?:\.\d+)+)\s+(.+)$", re.IGNORECASE)
POLICY_CONFIG_DIR = BACKEND_DIR / "app" / "validation" / "policy_config"


@dataclass
class PolicyChunk:
    """Single clause-level chunk ready for vector + keyword indexing."""

    policy_id: str
    clause_id: str
    section_title: str
    clause_type: str
    page_number: int
    text: str


class PolicyConfigSchema(BaseModel):
    """Structured numeric policy limits extracted once during policy ingestion."""

    sum_insured: float = 500000.0
    initial_waiting_days: int = 30
    specific_waiting_days: int = 730
    specific_waiting_conditions: list[str] = Field(default_factory=list)
    room_rent_limit_per_day: float = 5000.0
    copay_pct: float = 0.0
    filing_window_days: int = 30
    non_payable_keywords: list[str] = Field(default_factory=list)
    excluded_keywords: list[str] = Field(default_factory=list)


def get_policy_collection(chroma_dir: str | None = None):
    """Return (or create) the persistent Chroma collection for policy clauses."""
    target_dir = chroma_dir or settings.chroma_dir
    Path(target_dir).mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=target_dir)
    return client.get_or_create_collection(
        name="policy_clauses",
        metadata={"hnsw:space": "cosine"},
    )


def _normalize_pdf_text(text: str) -> str:
    """Normalize Unicode ligatures (e.g., fi/fl) so keyword and regex matching work reliably."""
    return unicodedata.normalize("NFKC", text)


def extract_policy_pages(pdf_path: Path) -> list[tuple[int, str]]:
    """Extract normalized text from a policy PDF along with 1-based page numbers."""
    pages: list[tuple[int, str]] = []
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            pages.append((idx, _normalize_pdf_text(page.get_text())))
    return pages


def tag_clause_type(title: str, body: str) -> str:
    """Assign a coarse category tag to support metadata filtering during retrieval."""
    combined = f"{title} {body}".lower()
    if "waiting period" in combined:
        return "waiting_period"
    if "exclusion" in combined or "excluded" in combined or "non-payable" in combined:
        return "exclusion"
    if "sub-limit" in combined or "room rent" in combined or "capped" in combined or "co-payment" in combined:
        return "sub_limit"
    if "definition" in combined:
        return "definition"
    return "coverage"


def split_by_clause(pages: list[tuple[int, str]], policy_id: str) -> list[PolicyChunk]:
    """Split policy text on numbered clause boundaries instead of arbitrary character counts."""
    chunks: list[PolicyChunk] = []
    current_id: str | None = None
    current_title = ""
    current_page = 1
    buffer: list[str] = []

    def _flush() -> None:
        if current_id and buffer:
            full_text = "\n".join(buffer).strip()
            chunks.append(
                PolicyChunk(
                    policy_id=policy_id,
                    clause_id=current_id,
                    section_title=current_title,
                    clause_type=tag_clause_type(current_title, full_text),
                    page_number=current_page,
                    text=full_text,
                )
            )

    for page_num, raw_text in pages:
        for raw_line in raw_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = CLAUSE_LINE_RE.match(line)
            if match:
                clause_id, remainder = match.group(1), match.group(2).strip()
                if clause_id != current_id:
                    _flush()
                    current_id = clause_id
                    # Short heading lines (<= 7 words) become the section title.
                    current_title = remainder if len(remainder.split()) <= 7 else f"Clause {clause_id}"
                    current_page = page_num
                    buffer = [line]
                else:
                    buffer.append(line)
            elif current_id is not None:
                buffer.append(line)

    _flush()
    return chunks


def bootstrap_policy_yaml(policy_id: str, chunks: list[PolicyChunk], output_dir: Path | None = None) -> Path:
    """Use Gemini once at ingestion time to draft structured numeric limits into YAML."""
    target_dir = output_dir or POLICY_CONFIG_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = target_dir / f"{policy_id}.yaml"

    joined_clauses = "\n\n".join(f"[{c.clause_id} - {c.section_title}]\n{c.text}" for c in chunks)
    system_prompt = (
        "Extract numeric health insurance policy parameters from the provided clauses. "
        "Return exact numbers and condition/exclusion keywords explicitly stated in the text."
    )
    user_prompt = f"Policy ID: {policy_id}\n\nClauses:\n{joined_clauses}"
    extracted = call_llm(system_prompt, user_prompt, schema=PolicyConfigSchema, trace_name="bootstrap_policy_yaml")

    payload = extracted.model_dump()
    payload["policy_id"] = policy_id
    payload["verified"] = False  # Flagged for one-time human confirmation in production.
    yaml_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return yaml_path


def ingest_policy(
    pdf_path: Path,
    policy_id: str,
    policy_name: str,
    db: Session | None = None,
    bootstrap_yaml: bool = True,
    chroma_dir: str | None = None,
    yaml_dir: Path | None = None,
) -> dict:
    """Parse a policy PDF by clause, embed into Chroma, save metadata, and draft YAML limits."""
    pages = extract_policy_pages(pdf_path)
    chunks = split_by_clause(pages, policy_id=policy_id)
    if not chunks:
        raise ValueError(f"No numbered policy clauses detected in {pdf_path.name}")

    embeddings = embed_texts([c.text for c in chunks])
    collection = get_policy_collection(chroma_dir)

    collection.upsert(
        ids=[f"{policy_id}::{c.clause_id}" for c in chunks],
        embeddings=embeddings,
        documents=[c.text for c in chunks],
        metadatas=[
            {
                "policy_id": c.policy_id,
                "clause_id": c.clause_id,
                "section_title": c.section_title,
                "clause_type": c.clause_type,
                "page_number": c.page_number,
            }
            for c in chunks
        ],
    )

    yaml_path_str = ""
    if bootstrap_yaml:
        yaml_path_str = str(bootstrap_policy_yaml(policy_id, chunks, output_dir=yaml_dir))

    if db is not None:
        existing = db.query(PolicyRecord).filter(PolicyRecord.policy_id == policy_id).first()
        if existing:
            existing.name = policy_name
            existing.source_filename = pdf_path.name
            existing.yaml_config_path = yaml_path_str
        else:
            db.add(
                PolicyRecord(
                    policy_id=policy_id,
                    name=policy_name,
                    source_filename=pdf_path.name,
                    yaml_config_path=yaml_path_str,
                )
            )
        db.commit()

    return {
        "policy_id": policy_id,
        "policy_name": policy_name,
        "chunks_indexed": len(chunks),
        "yaml_config_path": yaml_path_str,
    }
