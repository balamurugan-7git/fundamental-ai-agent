"""Hybrid policy retriever combining Chroma dense vector search and BM25 keyword search."""

from __future__ import annotations

import re
from rank_bm25 import BM25Okapi

from app.llm import embed_texts
from app.rag.ingest import get_policy_collection
from app.schemas import Citation

TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[a-z0-9]+)*")


def _tokenize(text: str) -> list[str]:
    """Lowercase tokenizer preserving dotted clause numbers like 4.1 or 5.2."""
    return TOKEN_RE.findall(text.lower())


def _extract_body_quote(clause_text: str) -> str:
    """Return the primary rule sentence(s) of a clause without repeating the heading."""
    lines = [line.strip() for line in clause_text.splitlines() if line.strip()]
    if len(lines) > 1:
        return " ".join(lines[1:])
    return lines[0] if lines else ""


def search(
    query: str,
    policy_id: str,
    k: int = 5,
    type_filter: str | None = None,
    collection=None,
) -> list[Citation]:
    """Run hybrid vector + BM25 search over a single policy and return Citation objects."""
    col = collection or get_policy_collection()

    where_filter: dict = {"policy_id": policy_id}
    if type_filter:
        where_filter = {"$and": [{"policy_id": policy_id}, {"clause_type": type_filter}]}

    stored = col.get(where=where_filter, include=["documents", "metadatas"])
    ids = stored.get("ids") or []
    docs = stored.get("documents") or []
    metas = stored.get("metadatas") or []

    if not ids:
        return []

    # 1. Dense vector ranking via Chroma + Gemini query embedding.
    query_embedding = embed_texts([query])[0]
    n_results = min(max(k * 2, 5), len(ids))
    vec_res = col.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        where=where_filter,
        include=["documents", "metadatas"],
    )
    vec_ids = (vec_res.get("ids") or [[]])[0]

    # 2. Keyword ranking via BM25 over the filtered policy clauses.
    tokenized_corpus = [_tokenize(doc) for doc in docs]
    bm25 = BM25Okapi(tokenized_corpus)
    bm25_scores = bm25.get_scores(_tokenize(query))
    bm25_ranked_indices = sorted(range(len(ids)), key=lambda idx: bm25_scores[idx], reverse=True)

    # 3. Reciprocal Rank Fusion (RRF) merges semantic similarity and exact keyword hits.
    rrf_scores: dict[str, float] = {}
    for rank, doc_id in enumerate(vec_ids, start=1):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (60 + rank)
    for rank, idx in enumerate(bm25_ranked_indices, start=1):
        if bm25_scores[idx] > 0:
            doc_id = ids[idx]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (60 + rank)

    id_to_data = {doc_id: (doc, meta) for doc_id, doc, meta in zip(ids, docs, metas)}
    ranked_ids = sorted(rrf_scores.keys(), key=lambda doc_id: rrf_scores[doc_id], reverse=True)[:k]

    citations: list[Citation] = []
    for doc_id in ranked_ids:
        doc_text, meta = id_to_data[doc_id]
        citations.append(
            Citation(
                clause_id=str(meta.get("clause_id", "")),
                section_title=str(meta.get("section_title", "")),
                page_number=int(meta.get("page_number", 1)),
                quote=_extract_body_quote(doc_text),
                full_text=doc_text,
            )
        )
    return citations
