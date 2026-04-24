"""多轮搜索 + 多轮网搜（agentic retrieval）。

流程：
  1. 初始 query 搜一遍（本地 RAG 或 web）
  2. LLM 阅读结果 → 判断"还缺什么信息"→ 产出 1-3 个 follow-up 子 query
  3. 对 follow-up 再搜（最多 MAX_ROUNDS 轮）
  4. 把所有轮次资料聚合 → map-reduce 产出最终答案

两个独立入口：
- `multi_round_local(db, question, ...)` — 本地 RAG（走 rag_traditional.retrieve）
- `multi_round_web(question, ...)` — DDG 搜 → webfetch 正文
- `multi_round_hybrid(db, question, ...)` — 本地 + 网搜并行
"""
from __future__ import annotations

import json
import logging
import re
from typing import Iterable
from sqlalchemy.orm import Session

from app.core.llm import chat
from app.core import webfetch, rag_traditional
from app.core.map_reduce import answer_map_reduce

logger = logging.getLogger(__name__)

MAX_ROUNDS = 3
FOLLOWUPS_PER_ROUND = 2
WEB_FETCH_PER_ROUND = 3


_FOLLOWUP_PROMPT = (
    "你是检索助手，正在迭代回答一个税务问题。\n"
    "【原始问题】{question}\n\n"
    "【已检索的资料摘要】\n{summary}\n\n"
    "如果资料已经足够回答原问题，输出 JSON：{{\"done\": true}}\n"
    "否则产出最多 {n} 个 follow-up 子查询（中文，具体，和原问题有关），严格用 JSON：\n"
    '{{"done": false, "queries": ["子查询1", "子查询2"]}}\n\n'
    "只输出 JSON，不要多余文字。"
)


def _parse_followups(llm_out: str) -> tuple[bool, list[str]]:
    try:
        m = re.search(r"\{.*\}", llm_out, re.DOTALL)
        if not m:
            return True, []
        data = json.loads(m.group(0))
        if data.get("done"):
            return True, []
        qs = [q.strip() for q in (data.get("queries") or []) if q and q.strip()]
        return False, qs[:FOLLOWUPS_PER_ROUND]
    except Exception as exc:
        logger.warning("[multi_round] follow-up 解析失败: %s", exc)
        return True, []


def _summarize(question: str, chunks: list[str], max_chars: int = 3000) -> str:
    """把已检索 chunks 摘到 max_chars 给 LLM 看，让它产 follow-up。"""
    joined = "\n\n".join(c.strip() for c in chunks if (c or "").strip())
    if len(joined) <= max_chars:
        return joined
    # 直接截断，不额外 LLM（减少往返）
    return joined[:max_chars] + "\n\n[已截断]"


def multi_round_local(
    db: Session,
    question: str,
    *,
    accessible_file_ids: Iterable[int] | None = None,
    max_rounds: int = MAX_ROUNDS,
) -> dict:
    """本地多轮检索：每轮 pgvector 召回 + LLM 产 follow-up 子查询。"""
    all_chunks: list = []
    all_queries = [question]
    seen_chunk_ids: set[int] = set()

    for round_idx in range(max_rounds):
        current_q = all_queries[-1]
        hits = rag_traditional.retrieve(db, current_q, accessible_file_ids=accessible_file_ids)
        new = [h for h in hits if h.id not in seen_chunk_ids]
        for h in new:
            seen_chunk_ids.add(h.id)
        all_chunks.extend(new)
        logger.info("[multi_round_local] round %d q=%r new_chunks=%d", round_idx + 1, current_q[:50], len(new))

        summary = _summarize(question, [h.text or "" for h in all_chunks])
        followup_prompt = _FOLLOWUP_PROMPT.format(
            question=question, summary=summary, n=FOLLOWUPS_PER_ROUND,
        )
        fu_out = chat(followup_prompt, max_tokens=300)
        done, followups = _parse_followups(fu_out)
        if done or not followups:
            break
        all_queries.extend(followups)

    # 最终 map-reduce 产答案
    texts = [h.text or "" for h in all_chunks]
    ans = answer_map_reduce(question, texts)
    return {
        "answer": ans,
        "mode": "multi_round_local",
        "rounds": len(all_queries),
        "queries": all_queries,
        "sources": [{"chunk_id": h.id, "file_id": h.file_id, "excerpt": (h.text or "")[:200]} for h in all_chunks],
    }


def multi_round_web(question: str, *, max_rounds: int = MAX_ROUNDS) -> dict:
    """纯联网多轮：每轮 DDG 搜 top-k → fetch 前 N 篇 → LLM 产 follow-up → 再搜。"""
    all_pages: list[dict] = []
    seen_urls: set[str] = set()
    all_queries = [question]

    for round_idx in range(max_rounds):
        current_q = all_queries[-1]
        hits = webfetch.search(current_q, top_k=WEB_FETCH_PER_ROUND + 2)
        new_pages = 0
        for h in hits[: WEB_FETCH_PER_ROUND + 2]:
            if h["url"] in seen_urls:
                continue
            p = webfetch.fetch(h["url"])
            if not p.get("markdown"):
                continue
            seen_urls.add(h["url"])
            all_pages.append({"url": p["url"], "title": p.get("title") or h.get("title"), "md": p["markdown"][:6000]})
            new_pages += 1
            if new_pages >= WEB_FETCH_PER_ROUND:
                break
        logger.info("[multi_round_web] round %d q=%r new=%d total=%d", round_idx + 1, current_q[:50], new_pages, len(all_pages))

        summary_text = "\n\n".join(f"- {p['title']}: {p['md'][:400]}" for p in all_pages)
        fu_out = chat(_FOLLOWUP_PROMPT.format(question=question, summary=summary_text, n=FOLLOWUPS_PER_ROUND), max_tokens=300)
        done, followups = _parse_followups(fu_out)
        if done or not followups:
            break
        all_queries.extend(followups)

    # map-reduce 最终答案
    texts = [f"【{p['title']}】({p['url']})\n{p['md']}" for p in all_pages]
    ans = answer_map_reduce(question, texts) if texts else "网络搜索未能获取到相关内容。"
    return {
        "answer": ans,
        "mode": "multi_round_web",
        "rounds": len(all_queries),
        "queries": all_queries,
        "sources": [{"url": p["url"], "title": p["title"]} for p in all_pages],
    }


def multi_round_hybrid(
    db: Session,
    question: str,
    *,
    accessible_file_ids: Iterable[int] | None = None,
    max_rounds: int = MAX_ROUNDS,
) -> dict:
    """本地 + 联网 多轮并行。两路各自多轮迭代，最后汇总答题。"""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_local = ex.submit(multi_round_local, db, question, accessible_file_ids=accessible_file_ids, max_rounds=max_rounds)
        f_web = ex.submit(multi_round_web, question, max_rounds=max_rounds)
        local_res = f_local.result()
        web_res = f_web.result()

    # 合并两路上下文做最终综合
    combined = (
        f"【本地资料综合回答】\n{local_res['answer']}\n\n"
        f"【联网搜索综合回答】\n{web_res['answer']}"
    )
    final = chat(
        f"你是税务助手。以下是对同一问题的两路独立回答（本地知识库 vs 最新网页）。\n"
        f"请综合两者，明确标注哪些结论来自本地库、哪些来自网页。冲突时以较新且权威的为准。\n\n"
        f"{combined}\n\n问题：{question}\n\n最终综合答案：",
        max_tokens=3000,
    )
    return {
        "answer": final,
        "mode": "multi_round_hybrid",
        "rounds": {"local": local_res["rounds"], "web": web_res["rounds"]},
        "queries": {"local": local_res["queries"], "web": web_res["queries"]},
        "sources": {
            "local": local_res["sources"],
            "web": web_res["sources"],
        },
    }
