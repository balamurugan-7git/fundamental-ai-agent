"""Phase 2 tests for clause-boundary splitting, hybrid RAG retrieval, and policy search API."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.rag import ingest, retriever

BACKEND_DIR = Path(__file__).resolve().parent.parent
CARESHIELD_PDF = BACKEND_DIR / "data" / "raw" / "policies" / "CareShield_Silver_Policy.pdf"


def _fake_embed(texts: list[str]) -> list[list[float]]:
    """Deterministic lightweight vector helper for offline unit tests."""
    vectors = []
    vocab = ["waiting", "room", "rent", "gloves", "consumables", "cosmetic", "surgery", "documents"]
    for text in texts:
        lower = text.lower()
        vectors.append([float(lower.count(word)) + 0.01 for word in vocab])
    return vectors


def test_split_by_clause_extracts_all_numbered_clauses():
    pages = ingest.extract_policy_pages(CARESHIELD_PDF)
    chunks = ingest.split_by_clause(pages, policy_id="POL-CARESHIELD-2026")
    clause_ids = [c.clause_id for c in chunks]
    assert clause_ids == ["1.1", "2.1", "3.1", "3.2", "4.1", "4.2", "5.1", "5.2"]
    # Confirm ligatures were normalized cleanly.
    assert "Definitions" in chunks[0].section_title
    assert "final itemized bill" in next(c.text for c in chunks if c.clause_id == "4.2")


def test_hybrid_search_returns_expected_clause(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "embed_texts", _fake_embed)
    monkeypatch.setattr(retriever, "embed_texts", _fake_embed)

    chroma_dir = str(tmp_path / "chroma")
    result = ingest.ingest_policy(
        CARESHIELD_PDF,
        policy_id="POL-CARESHIELD-2026",
        policy_name="CareShield Silver",
        db=None,
        bootstrap_yaml=False,
        chroma_dir=chroma_dir,
    )
    assert result["chunks_indexed"] == 8

    col = ingest.get_policy_collection(chroma_dir)
    hits = retriever.search("sterile gloves admission kit non-payable", "POL-CARESHIELD-2026", k=3, collection=col)
    assert len(hits) >= 1
    assert hits[0].clause_id == "5.1"
    assert hits[0].page_number == 1

    filtered = retriever.search("cataract hernia", "POL-CARESHIELD-2026", k=3, type_filter="waiting_period", collection=col)
    assert any(c.clause_id == "3.2" for c in filtered)


def test_policy_search_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.routes.policies.search",
        lambda query, policy_id, k, type_filter: [
            {
                "clause_id": "4.1",
                "section_title": "Room Rent Sub-Limit",
                "page_number": 1,
                "quote": "Standard Room Rent is capped at 1% of Sum Insured per day.",
                "full_text": "4.1 Room Rent Sub-Limit\n4.1 Standard Room Rent is capped at 1% of Sum Insured per day.",
            }
        ],
    )
    client = TestClient(app)
    resp = client.get("/policies/POL-CARESHIELD-2026/search?q=room+rent&k=3")
    assert resp.status_code == 200
    assert resp.json()[0]["clause_id"] == "4.1"
