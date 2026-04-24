"""Map-Reduce 问答：大 context 分片并行答题 → 聚合。

何时触发：
- 召回内容总长 > MAP_REDUCE_THRESHOLD 字符
- 或 mode=="map_reduce" 显式指定

Map 阶段：把 chunks 按 ~3500 字分组，每组并行让 LLM 给出"阶段答案"
Reduce 阶段：把所有阶段答案 + 原问题再喂一遍 LLM 生成最终答案

参考 RAGFlow 的 batching 思路。
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable

from app.core.llm import chat

logger = logging.getLogger(__name__)

MAP_REDUCE_THRESHOLD = 10000
MAP_CHUNK_CHARS = 3500
MAP_MAX_WORKERS = 4


def should_map_reduce(chunks: Iterable[str]) -> bool:
    total = sum(len(c or "") for c in chunks)
    return total > MAP_REDUCE_THRESHOLD


def _group(chunks: list[str], max_chars: int) -> list[str]:
    """把 chunks 拼成尽量接近 max_chars 的 group。"""
    groups: list[str] = []
    buf: list[str] = []
    total = 0
    for c in chunks:
        c = (c or "").strip()
        if not c:
            continue
        if total + len(c) > max_chars and buf:
            groups.append("\n\n---\n\n".join(buf))
            buf, total = [], 0
        buf.append(c)
        total += len(c)
    if buf:
        groups.append("\n\n---\n\n".join(buf))
    return groups


_MAP_PROMPT = (
    "你是税务助手。以下是相关资料的一部分（片段 {idx}/{total}）。"
    "仅根据这段资料，给出与用户问题有关的信息要点；资料无相关信息就直说没有。\n\n"
    "【资料片段】\n{context}\n\n"
    "【问题】{question}\n\n"
    "【要点】"
)

_REDUCE_PROMPT = (
    "你是税务助手。以下是多段资料的阶段性要点，请综合它们回答用户问题。"
    "要点间可能有重复或冲突，请自行裁决；资料都不相关就说明情况。\n\n"
    "【各段要点】\n{partials}\n\n"
    "【问题】{question}\n\n"
    "【最终回答】"
)


def answer_map_reduce(question: str, chunks: list[str]) -> str:
    groups = _group(chunks, MAP_CHUNK_CHARS)
    if not groups:
        return "资料为空，无法回答。"
    if len(groups) == 1:
        # 无需 map-reduce，直接一次 LLM
        return chat(
            f"基于下列资料回答问题：\n\n{groups[0]}\n\n问题：{question}\n\n回答："
        )

    logger.info("[map_reduce] question=%r groups=%d", question[:60], len(groups))

    # Map: 并发
    def _map_one(i: int, grp: str) -> tuple[int, str]:
        prompt = _MAP_PROMPT.format(idx=i + 1, total=len(groups), context=grp, question=question)
        try:
            return i, chat(prompt, max_tokens=1024)
        except Exception as exc:
            logger.warning("[map_reduce] map %d 失败: %s", i, exc)
            return i, ""

    partials: list[tuple[int, str]] = []
    with ThreadPoolExecutor(max_workers=MAP_MAX_WORKERS) as ex:
        futs = [ex.submit(_map_one, i, g) for i, g in enumerate(groups)]
        for fut in as_completed(futs):
            partials.append(fut.result())
    partials.sort(key=lambda x: x[0])
    joined = "\n\n".join(f"【片段 {i + 1}】\n{p}" for i, p in partials if p.strip())
    if not joined:
        return "各资料片段均未能产出有效要点。"

    # Reduce
    return chat(
        _REDUCE_PROMPT.format(partials=joined, question=question),
        max_tokens=2048,
    )
