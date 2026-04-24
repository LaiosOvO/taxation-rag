"""传统 RAG：pgvector 单路召回。"""
from __future__ import annotations

import logging
from typing import Iterable
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.llm import chat, embed
from app.models import Chunk, File

logger = logging.getLogger(__name__)

CHUNK_CHARS = 2000
CHUNK_OVERLAP = 200
TOP_K = 8
MAX_CONTEXT_CHARS = 8000


def split_chunks(text: str) -> list[str]:
    """按字符滑窗切。简单且足够稳。"""
    if not text:
        return []
    out: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + CHUNK_CHARS, n)
        out.append(text[start:end])
        if end == n:
            break
        start = end - CHUNK_OVERLAP
    return out


def index_file(db: Session, file: File, content: str) -> int:
    """切块 + embedding + 入库。返回 chunk 数量。"""
    chunks = split_chunks(content)
    if not chunks:
        return 0
    vecs = embed(chunks)
    for i, (text, v) in enumerate(zip(chunks, vecs)):
        db.add(Chunk(file_id=file.id, chunk_index=i, text=text, embedding=v))
    db.commit()
    logger.info("[RAG] indexed file %s: %d chunks", file.file_name, len(chunks))
    return len(chunks)


def retrieve(db: Session, question: str, *, accessible_file_ids: Iterable[int] | None = None) -> list[Chunk]:
    q_vec = embed([question])[0]
    stmt = select(Chunk).order_by(Chunk.embedding.cosine_distance(q_vec)).limit(TOP_K)
    if accessible_file_ids is not None:
        stmt = stmt.where(Chunk.file_id.in_(list(accessible_file_ids)))
    return list(db.execute(stmt).scalars())


def answer(db: Session, question: str, *, accessible_file_ids: Iterable[int] | None = None) -> dict:
    hits = retrieve(db, question, accessible_file_ids=accessible_file_ids)
    context_parts: list[str] = []
    total = 0
    for h in hits:
        t = (h.text or "").strip()
        if total + len(t) > MAX_CONTEXT_CHARS:
            break
        context_parts.append(t)
        total += len(t)
    context = "\n\n---\n\n".join(context_parts)
    prompt = (
        "你是税务领域的 AI 助手。请基于以下资料回答用户问题。"
        "如资料不足，说明不足之处，不要编造。\n\n"
        f"【资料】\n{context}\n\n"
        f"【问题】{question}\n\n"
        "【回答】"
    )
    ans = chat(prompt)
    return {
        "answer": ans,
        "mode": "traditional",
        "sources": [{"chunk_id": h.id, "file_id": h.file_id, "excerpt": (h.text or "")[:200]} for h in hits],
    }
