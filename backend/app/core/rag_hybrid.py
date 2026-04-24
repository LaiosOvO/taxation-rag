"""混合检索 RAG（参考 RAGFlow）：ES BM25 + pgvector → RRF fusion → top-k → LLM。"""
from __future__ import annotations

import logging
from typing import Iterable

from elasticsearch import Elasticsearch
from sqlalchemy.orm import Session

from app.core.llm import chat, embed
from app.core.rag_traditional import retrieve as vec_retrieve
from app.database import settings
from app.models import Chunk

logger = logging.getLogger(__name__)

ES_INDEX = "taxation-chunks"
TOP_ES = 30
TOP_VEC = 30
TOP_FINAL = 8
MAX_CONTEXT_CHARS = 8000

_es: Elasticsearch | None = None


def es() -> Elasticsearch:
    global _es
    if _es is None:
        _es = Elasticsearch(settings.es_url)
    return _es


def ensure_index() -> None:
    client = es()
    if client.indices.exists(index=ES_INDEX):
        return
    client.indices.create(
        index=ES_INDEX,
        body={
            "mappings": {
                "properties": {
                    "chunk_id": {"type": "keyword"},
                    "file_id": {"type": "keyword"},
                    "text": {"type": "text", "analyzer": "standard"},
                }
            }
        },
    )


def index_chunk(chunk_id: int, file_id: int, text: str) -> None:
    ensure_index()
    es().index(index=ES_INDEX, id=chunk_id, document={
        "chunk_id": str(chunk_id),
        "file_id": str(file_id),
        "text": text,
    })


def _es_search(question: str, accessible_file_ids: Iterable[int] | None) -> list[int]:
    body: dict = {
        "query": {"match": {"text": question}},
        "size": TOP_ES,
        "_source": ["chunk_id"],
    }
    if accessible_file_ids is not None:
        body["query"] = {
            "bool": {
                "must": [{"match": {"text": question}}],
                "filter": [{"terms": {"file_id": [str(i) for i in accessible_file_ids]}}],
            }
        }
    resp = es().search(index=ES_INDEX, body=body)
    return [int(h["_source"]["chunk_id"]) for h in resp["hits"]["hits"]]


def _rrf_fuse(ranked_lists: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal Rank Fusion。"""
    scores: dict[int, float] = {}
    for lst in ranked_lists:
        for rank, cid in enumerate(lst):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return [cid for cid, _ in sorted(scores.items(), key=lambda x: -x[1])]


def answer(db: Session, question: str, *, accessible_file_ids: Iterable[int] | None = None) -> dict:
    # 1. 两路召回
    try:
        es_ids = _es_search(question, accessible_file_ids)
    except Exception as exc:
        logger.warning("[hybrid] ES 失败，降级纯向量: %s", exc)
        es_ids = []

    vec_chunks = vec_retrieve(db, question, accessible_file_ids=accessible_file_ids)
    vec_ids = [c.id for c in vec_chunks]

    # 2. RRF 融合
    fused = _rrf_fuse([es_ids, vec_ids])[:TOP_FINAL]

    # 3. 拿 chunk 详情
    if not fused:
        return {"answer": "资料库中未找到相关内容。", "mode": "hybrid", "sources": []}
    chunks_by_id = {c.id: c for c in db.query(Chunk).filter(Chunk.id.in_(fused)).all()}
    ordered = [chunks_by_id[i] for i in fused if i in chunks_by_id]

    # 4. 拼 context
    parts: list[str] = []
    total = 0
    for c in ordered:
        t = (c.text or "").strip()
        if total + len(t) > MAX_CONTEXT_CHARS:
            break
        parts.append(t)
        total += len(t)
    context = "\n\n---\n\n".join(parts)

    prompt = (
        "你是税务领域的 AI 助手。请基于以下多路召回的资料回答问题。"
        "资料包含全文检索命中 + 向量相似命中，优先使用高相关段。\n\n"
        f"【资料】\n{context}\n\n【问题】{question}\n\n【回答】"
    )
    ans = chat(prompt)
    return {
        "answer": ans,
        "mode": "hybrid",
        "sources": [{"chunk_id": c.id, "file_id": c.file_id, "excerpt": (c.text or "")[:200]} for c in ordered],
    }
