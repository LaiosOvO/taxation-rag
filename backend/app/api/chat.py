"""问答 API — 支持 3 种 RAG 模式切换 + 联网搜索。"""
from __future__ import annotations

import json
import logging
import re
from typing import Iterator
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ChatMessage, File
from app.core import rag_traditional, rag_hybrid, webfetch, multi_round, llm as llm_core
from app.core.map_reduce import answer_map_reduce
from app.api.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    """按 SSE 协议输出一条事件。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


_AGENT_SYSTEM_PROMPT = (
    "你是税务解答智能体。你可以调用工具搜索/抓取网页，也可以在资料足够后直接回答。\n"
    "【绝对规则】你的回复必须以 { 开头，以 } 结尾，**只有 JSON，一个字多余的文字都不行**，"
    "不要写任何 Markdown/编号/前言/分析步骤/代码块包裹。违反就是失败。\n\n"
    "JSON 模式：\n"
    '{"thought": "中文 1-2 句推理", "action": "search|fetch|answer", "args": {...}}\n'
    "各 action 的 args：\n"
    '- search：{"query": "要搜索的关键词"}\n'
    '- fetch：{"url": "https://..."}（只对可靠网页抓取）\n'
    '- answer：{"text": "最终给用户的完整中文答案，包含来源 URL"}\n'
    "只有在资料已充分时才 answer，否则继续 search / fetch。最多 8 步。"
)


_AGENT_MAX_STEPS = 8


def _agent_scratchpad_char_budget() -> int:
    """根据聊天模型的 context 窗口，动态给 scratchpad 留字符预算。

    GLM 系列中文 ≈ 1.5 chars/token。扣掉系统提示、用户问题、期望的输出余量后，
    把剩余全部给 scratchpad。
    """
    from app.database import settings as _settings
    tokens = getattr(_settings, "chat_context_tokens", 128_000) or 128_000
    # 每 token 近似 1.5 个中文字符；保留 4k token 给系统提示 + 问题 + 输出
    reserved = 4_000
    effective = max(tokens - reserved, 1_000)
    return int(effective * 1.5)


def _find_all_json_blocks(text: str) -> list[str]:
    """在 text 中扫出所有顶层平衡的 {...} 子串。"""
    blocks: list[str] = []
    if not text:
        return blocks
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "{":
            i += 1
            continue
        start = i
        depth = 0
        in_str = False
        esc = False
        j = i
        while j < n:
            ch = text[j]
            if esc:
                esc = False
                j += 1
                continue
            if ch == "\\":
                esc = True
                j += 1
                continue
            if ch == '"':
                in_str = not in_str
                j += 1
                continue
            if in_str:
                j += 1
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(text[start : j + 1])
                    i = j + 1
                    break
            j += 1
        else:
            # 未闭合
            break
        if not blocks or blocks[-1] != text[start : j + 1]:
            i = j + 1
    return blocks


def _parse_agent_step(llm_out: str) -> dict | None:
    """从 LLM 输出中解析 JSON：先剥 ```json``` 代码块；否则找所有平衡 {...} 块，
    取 **最后一个** 能 json.loads 且同时含 action 字段的对象（忽略前面 LLM 复述模板的例子）。"""
    if not llm_out:
        return None
    text = llm_out.strip()
    # 1) ```json``` 代码块优先
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidates: list[str] = []
    if fence:
        candidates.append(fence.group(1))
    # 2) 全部平衡 {...} 块
    candidates.extend(_find_all_json_blocks(text))

    parsed_candidates: list[dict] = []
    for block in candidates:
        try:
            data = json.loads(block)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        parsed_candidates.append(data)

    # 先找明确含 action 字段的；多个时取最后一个（LLM 的真实指令）
    with_action = [d for d in parsed_candidates if isinstance(d.get("action"), str)]
    if with_action:
        return with_action[-1]
    # 兜底：返回最后一个解析成功的 dict
    return parsed_candidates[-1] if parsed_candidates else None


def _truncate_scratchpad(pad: str, limit: int | None = None) -> str:
    budget = limit if limit is not None else _agent_scratchpad_char_budget()
    if len(pad) <= budget:
        return pad
    # 保留最新的部分
    return "...[前文已截断]...\n" + pad[-budget:]


class AskRequest(BaseModel):
    question: str
    # traditional / hybrid / web / multi_round_local / multi_round_web / multi_round_hybrid
    mode: str = "traditional"
    session_id: str | None = None
    with_web_search: bool = False
    search_urls: list[str] | None = None
    max_rounds: int = 3  # 多轮搜索时的最大轮数


class AskResponse(BaseModel):
    answer: str
    sources: list[dict]
    mode: str
    session_id: str | None = None


def _accessible_ids(db: Session, user) -> list[int]:
    q = db.query(File.id)
    if not user.is_superuser:
        q = q.filter((File.owner_id == user.id) | (File.is_public == True))  # noqa: E712
    return [r[0] for r in q.all()]


@router.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not req.question.strip():
        raise HTTPException(400, "question 不能为空")

    aids = _accessible_ids(db, user)

    if req.mode == "traditional":
        result = rag_traditional.answer(db, req.question, accessible_file_ids=aids)
    elif req.mode == "hybrid":
        result = rag_hybrid.answer(db, req.question, accessible_file_ids=aids)
    elif req.mode == "multi_round_local":
        result = multi_round.multi_round_local(db, req.question, accessible_file_ids=aids, max_rounds=req.max_rounds)
    elif req.mode == "multi_round_web":
        result = multi_round.multi_round_web(req.question, max_rounds=req.max_rounds)
    elif req.mode == "multi_round_hybrid":
        result = multi_round.multi_round_hybrid(db, req.question, accessible_file_ids=aids, max_rounds=req.max_rounds)
    elif req.mode == "web":
        # 纯联网：用 DDG 搜前 k + fetch 前 3 篇 → LLM
        hits = webfetch.search(req.question, top_k=5)
        pages = []
        for h in hits[:3]:
            p = webfetch.fetch(h["url"])
            if p.get("markdown"):
                pages.append({"url": p["url"], "title": p.get("title"), "md": p["markdown"][:4000]})
        ctx = "\n\n---\n\n".join(f"# {p['title']}\n{p['md']}" for p in pages)
        ans = llm_core.chat(
            f"基于以下网页内容回答税务问题。引用时标明来源 URL。\n\n{ctx}\n\n问题：{req.question}"
        )
        result = {"answer": ans, "mode": "web", "sources": [{"url": p["url"], "title": p["title"]} for p in pages]}
    else:
        raise HTTPException(400, f"不支持的 mode: {req.mode}")

    # 如果还勾了 with_web_search，追加网搜结果到 context（在任何模式下）
    if req.with_web_search and req.mode != "web":
        hits = webfetch.search(req.question, top_k=3)
        extra_sources = []
        if hits:
            extra_ctx: list[str] = []
            for h in hits[:2]:
                p = webfetch.fetch(h["url"])
                if p.get("markdown"):
                    extra_ctx.append(f"# 网页：{p.get('title')}\n{p['markdown'][:3000]}")
                    extra_sources.append({"url": p["url"], "title": p.get("title")})
            if extra_ctx:
                merged = "\n\n---\n\n".join(extra_ctx)
                followup = llm_core.chat(
                    f"已有答案：\n{result['answer']}\n\n"
                    f"补充网页资料：\n{merged}\n\n"
                    f"请结合网页资料补充或修正你的答案。原问题：{req.question}"
                )
                result["answer"] = followup
                result["sources"] = list(result["sources"]) + extra_sources

    # 持久化
    db.add(ChatMessage(
        user_id=user.id,
        session_id=req.session_id,
        rag_mode=result["mode"],
        question=req.question,
        answer=result["answer"],
        sources=json.dumps(result["sources"], ensure_ascii=False),
    ))
    db.commit()

    return AskResponse(
        answer=result["answer"],
        sources=result["sources"],
        mode=result["mode"],
        session_id=req.session_id,
    )


# 前端用的 SSE 接口：字段名略有不同（file_ids / web_search）
class StreamAskRequest(BaseModel):
    question: str
    mode: str = "traditional"
    session_id: str | None = None
    parent_id: int | None = None
    file_ids: list[int] | None = None
    web_search: bool = False
    max_rounds: int = 3


_HISTORY_MAX_TURNS = 6  # 最多回溯 6 轮 Q/A
_HISTORY_CHAR_BUDGET = 4000  # 旧对话在 prompt 里占用的上限（约 2.7k token）


def _load_recent_history(db: Session, user_id: int, session_id: str | None) -> list[dict]:
    """读取同 session 下最近 N 轮对话（按时间正序返回，最后一条是最新）。"""
    if not session_id:
        return []
    rows = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.user_id == user_id,
            ChatMessage.session_id == session_id,
        )
        .order_by(ChatMessage.created_at.desc())
        .limit(_HISTORY_MAX_TURNS)
        .all()
    )
    rows = list(reversed(rows))  # 时间正序
    out: list[dict] = []
    for m in rows:
        q = (m.question or "").strip()
        a = (m.answer or "").strip()
        if q:
            out.append({"role": "user", "content": q})
        if a:
            out.append({"role": "assistant", "content": a})
    return out


def _format_history_block(history: list[dict]) -> str:
    """把历史对话格式化为 prompt 中的一段，超预算则只保留最新的。"""
    if not history:
        return ""
    lines: list[str] = []
    total = 0
    # 从最新向前累加，超预算就停
    for turn in reversed(history):
        role = "用户" if turn["role"] == "user" else "助手"
        piece = f"【{role}】{turn['content']}"
        if total + len(piece) > _HISTORY_CHAR_BUDGET:
            break
        lines.append(piece)
        total += len(piece)
    lines.reverse()
    return "\n\n".join(lines)


@router.post("/ask/stream")
def ask_stream(
    req: StreamAskRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    if not req.question.strip():
        raise HTTPException(400, "question 不能为空")

    aids = _accessible_ids(db, user)
    # 若前端指定了 file_ids，则仅在其中检索（交集可访问范围）
    if req.file_ids:
        aids = [fid for fid in aids if fid in set(req.file_ids)]

    question = req.question
    mode = req.mode
    with_web = bool(req.web_search)
    max_rounds = req.max_rounds or 3

    # 多轮对话：加载同 session 的历史
    history = _load_recent_history(db, user.id, req.session_id)
    history_block = _format_history_block(history)
    logger.info(
        "[agent] session=%s history_turns=%d history_chars=%d",
        req.session_id, len(history), len(history_block),
    )

    # 没有可检索的本地文件 → 自动切换到多轮联网搜索（思考链 + 搜索日志可视化）
    auto_switch_to_web = not aids and mode in ("traditional", "hybrid", "multi_round_local")

    def event_stream() -> Iterator[str]:
        try:
            effective_mode = "multi_round_web" if auto_switch_to_web else mode
            if auto_switch_to_web:
                yield _sse("progress", {
                    "step": "auto_switch",
                    "message": "资料库无可检索文件，自动切换到多轮联网搜索",
                })
            yield _sse("progress", {"step": "start", "message": f"模式：{effective_mode}"})

            if effective_mode == "multi_round_web":
                # Agent loop (ReAct 风格)：LLM 每一步自己决定 search / fetch / answer
                scratchpad_lines: list[str] = []
                visited_urls: set[str] = set()
                fetched_pages: list[dict] = []  # 做最终 sources 用
                final_answer = ""

                for step in range(_AGENT_MAX_STEPS):
                    scratchpad = _truncate_scratchpad("\n".join(scratchpad_lines))
                    history_part = (
                        f"【历史对话（最近几轮，仅供参考）】\n{history_block}\n\n"
                        if history_block
                        else ""
                    )
                    prompt = (
                        f"{_AGENT_SYSTEM_PROMPT}\n\n"
                        f"{history_part}"
                        f"【用户本次问题】{question}\n\n"
                        f"【本次已有的推理与观察】\n{scratchpad or '（空）'}\n\n"
                        f"请输出第 {step + 1} 步的 JSON（思考+动作）。"
                    )
                    logger.info(
                        "[agent] step=%d scratchpad_chars=%d prompt_chars=%d",
                        step + 1, len(scratchpad), len(prompt),
                    )
                    yield _sse("progress", {
                        "step": "thinking",
                        "message": f"第 {step + 1} 步：LLM 规划中…",
                    })
                    # 流式 LLM：把 token 逐步作为"thought_stream"事件送给前端
                    raw_parts: list[str] = []
                    try:
                        for delta in llm_core.chat_stream(prompt, max_tokens=800):
                            raw_parts.append(delta)
                            yield _sse("progress", {
                                "step": "thought_stream",
                                "message": delta,
                            })
                    except Exception as exc:
                        logger.warning("[agent] stream 失败，改用同步调用: %s", exc)
                        raw_parts = [llm_core.chat(prompt, max_tokens=800)]
                    raw = "".join(raw_parts).strip()
                    logger.info("[agent] step=%d raw_output=%s", step + 1, raw[:500])
                    yield _sse("progress", {
                        "step": "llm_raw",
                        "message": f"LLM 返回（{len(raw)} 字）",
                    })
                    parsed = _parse_agent_step(raw)
                    if not parsed:
                        logger.warning("[agent] 解析 JSON 失败，原始输出: %s", raw[:1000])
                        yield _sse("progress", {
                            "step": "llm_parse_fail",
                            "message": "LLM 未返回有效 JSON，继续下一步",
                        })
                        scratchpad_lines.append(
                            f"Step {step + 1}: LLM 输出无效 JSON，被忽略。"
                        )
                        # 不把 raw 当作 final_answer；留给后续步骤或综合阶段处理
                        continue

                    thought = str(parsed.get("thought") or "").strip()
                    action = str(parsed.get("action") or "").strip().lower()
                    args = parsed.get("args") or {}
                    logger.info(
                        "[agent] step=%d thought=%r action=%s args_keys=%s",
                        step + 1, thought[:120], action, list(args.keys()) if isinstance(args, dict) else args,
                    )

                    if thought:
                        yield _sse("progress", {
                            "step": "thought",
                            "message": f"💭 {thought}",
                        })

                    if action == "answer":
                        final_answer = str(args.get("text") or "").strip()
                        yield _sse("progress", {
                            "step": "action_answer",
                            "message": "LLM 判断资料已足够，开始生成最终答案",
                        })
                        break
                    elif action == "search":
                        q = str(args.get("query") or "").strip()
                        if not q:
                            scratchpad_lines.append("Action: search 但缺少 query，跳过。")
                            continue
                        logger.info("[agent] step=%d search query=%r", step + 1, q)
                        yield _sse("progress", {
                            "step": "action_search",
                            "message": f"🔍 搜索：{q}",
                        })
                        hits = webfetch.search(q, top_k=6)
                        logger.info("[agent] step=%d search got %d hits", step + 1, len(hits))
                        # 把每条命中链接单独推一条 SSE，让前端可以展示 URL 和摘要
                        for h in hits[:6]:
                            yield _sse("progress", {
                                "step": "search_hit",
                                "message": f"🔗 {h.get('title') or h.get('url')}",
                                "file_name": h.get("url"),
                            })
                        yield _sse("progress", {
                            "step": "action_search_result",
                            "message": f"得到 {len(hits)} 条候选",
                        })
                        brief = "\n".join(
                            f"  - {h.get('title') or ''} | {h.get('url') or ''}\n    {(h.get('snippet') or '')[:200]}"
                            for h in hits[:6]
                        ) or "（无结果）"
                        scratchpad_lines.append(f"Step {step + 1}:")
                        scratchpad_lines.append(f"Thought: {thought}")
                        scratchpad_lines.append(f"Action: search(query={q!r})")
                        scratchpad_lines.append(f"Observation:\n{brief}")
                    elif action == "fetch":
                        url = str(args.get("url") or "").strip()
                        if not url:
                            scratchpad_lines.append("Action: fetch 但缺少 url，跳过。")
                            continue
                        if url in visited_urls:
                            yield _sse("progress", {
                                "step": "action_fetch_skip",
                                "message": f"已抓过：{url[:80]}",
                            })
                            scratchpad_lines.append(f"Step {step + 1}: fetch {url} → 已抓过")
                            continue
                        logger.info("[agent] step=%d fetch url=%s", step + 1, url)
                        yield _sse("progress", {
                            "step": "action_fetch",
                            "message": f"📄 抓取：{url}",
                            "file_name": url,
                        })
                        p = webfetch.fetch(url)
                        logger.info(
                            "[agent] step=%d fetch done url=%s md_chars=%d title=%s",
                            step + 1, url, len(p.get("markdown") or ""), (p.get("title") or "")[:60],
                        )
                        visited_urls.add(url)
                        md = (p.get("markdown") or "").strip()
                        if not md:
                            yield _sse("progress", {
                                "step": "action_fetch_empty",
                                "message": "抓取为空或失败",
                            })
                            scratchpad_lines.append(
                                f"Step {step + 1}: fetch {url} → 空"
                            )
                            continue
                        fetched_pages.append({
                            "url": p.get("url") or url,
                            "title": p.get("title") or url,
                        })
                        yield _sse("progress", {
                            "step": "action_fetch_ok",
                            "message": f"✅ 已抓取 {len(md)} 字：{p.get('title') or url}",
                            "file_name": url,
                        })
                        # 把抓取到的正文前若干字也 SSE 推给前端展示
                        yield _sse("progress", {
                            "step": "fetch_preview",
                            "message": md[:1500],
                            "file_name": url,
                        })
                        scratchpad_lines.append(f"Step {step + 1}:")
                        scratchpad_lines.append(f"Thought: {thought}")
                        scratchpad_lines.append(f"Action: fetch(url={url!r})")
                        scratchpad_lines.append(
                            f"Observation:\n# {p.get('title') or ''}\n{md[:2500]}"
                        )
                    else:
                        scratchpad_lines.append(
                            f"Step {step + 1}: 未知动作 {action!r}，视为结束。"
                        )
                        break
                else:
                    yield _sse("progress", {
                        "step": "max_steps",
                        "message": f"达到最大步数 {_AGENT_MAX_STEPS}，强制生成答案",
                    })

                if not final_answer:
                    # 达到上限或解析失败 → 用已有 scratchpad 生成答案（流式）
                    scratchpad = _truncate_scratchpad("\n".join(scratchpad_lines))
                    synth_prompt = (
                        "根据以下检索与观察资料，用中文综合回答用户问题。"
                        "请列出参考过的来源 URL。\n\n"
                        + (f"【历史对话】\n{history_block}\n\n" if history_block else "")
                        + f"【用户问题】{question}\n\n【资料】\n{scratchpad}\n\n【答案】"
                    )
                    yield _sse("progress", {
                        "step": "synthesize",
                        "message": "基于已有观察生成最终答案…",
                    })
                    # 先把 sources 发了
                    if fetched_pages:
                        yield _sse("sources", {
                            "documents": [
                                {
                                    "file_id": None,
                                    "file_name": p.get("title") or p.get("url"),
                                    "type": "web",
                                    "content": p.get("url") or "",
                                    "relevance": None,
                                }
                                for p in fetched_pages
                            ],
                        })
                    parts: list[str] = []
                    try:
                        for delta in llm_core.chat_stream(synth_prompt, max_tokens=3000):
                            parts.append(delta)
                            yield _sse("content", {"text": delta})
                    except Exception as exc:
                        logger.warning("[agent] 综合 stream 失败，改同步: %s", exc)
                        fallback = llm_core.chat(synth_prompt, max_tokens=3000)
                        parts.append(fallback)
                        yield _sse("content", {"text": fallback})
                    final_answer = "".join(parts)
                else:
                    # LLM 直接给了 final_answer → 作为一段流式输出推给前端
                    yield _sse("progress", {
                        "step": "synthesize",
                        "message": "开始输出最终答案…",
                    })
                    if fetched_pages:
                        yield _sse("sources", {
                            "documents": [
                                {
                                    "file_id": None,
                                    "file_name": p.get("title") or p.get("url"),
                                    "type": "web",
                                    "content": p.get("url") or "",
                                    "relevance": None,
                                }
                                for p in fetched_pages
                            ],
                        })
                    # 按较小粒度切片推 content 事件，让前端看到"打字"效果
                    step_chars = 40
                    for i in range(0, len(final_answer), step_chars):
                        yield _sse("content", {"text": final_answer[i : i + step_chars]})

                result = {
                    "answer": final_answer,
                    "mode": "multi_round_web",
                    "sources": fetched_pages,
                }
                # 已经通过 content/sources 推了内容，下方的归一化逻辑对这些来源再做兜底会重复推送；
                # 这里把 sources 清空避免重复 SSE
                result["_already_streamed"] = True
            elif effective_mode == "traditional":
                result = rag_traditional.answer(db, question, accessible_file_ids=aids)
            elif effective_mode == "hybrid":
                result = rag_hybrid.answer(db, question, accessible_file_ids=aids)
            elif effective_mode == "multi_round_local":
                result = multi_round.multi_round_local(
                    db, question, accessible_file_ids=aids, max_rounds=max_rounds
                )
            elif effective_mode == "multi_round_hybrid":
                result = multi_round.multi_round_hybrid(
                    db, question, accessible_file_ids=aids, max_rounds=max_rounds
                )
            elif effective_mode == "web":
                yield _sse("progress", {"step": "web_search", "message": "联网检索中…"})
                hits = webfetch.search(question, top_k=5)
                pages = []
                for h in hits[:3]:
                    p = webfetch.fetch(h["url"])
                    if p.get("markdown"):
                        pages.append({
                            "url": p["url"],
                            "title": p.get("title"),
                            "md": p["markdown"][:4000],
                        })
                ctx = "\n\n---\n\n".join(f"# {p['title']}\n{p['md']}" for p in pages)
                ans = llm_core.chat(
                    f"基于以下网页内容回答税务问题。引用时标明来源 URL。\n\n{ctx}\n\n问题：{question}"
                )
                result = {
                    "answer": ans,
                    "mode": "web",
                    "sources": [
                        {"url": p["url"], "title": p["title"]} for p in pages
                    ],
                }
            else:
                yield _sse("error", {"message": f"不支持的 mode: {mode}"})
                return

            # 额外联网补充
            if with_web and mode != "web":
                yield _sse("progress", {"step": "web_search", "message": "联网补充中…"})
                hits = webfetch.search(question, top_k=3)
                extra_sources: list[dict] = []
                extra_ctx: list[str] = []
                for h in (hits or [])[:2]:
                    p = webfetch.fetch(h["url"])
                    if p.get("markdown"):
                        extra_ctx.append(f"# 网页：{p.get('title')}\n{p['markdown'][:3000]}")
                        extra_sources.append({"url": p["url"], "title": p.get("title")})
                if extra_ctx:
                    merged = "\n\n---\n\n".join(extra_ctx)
                    followup = llm_core.chat(
                        f"已有答案：\n{result['answer']}\n\n"
                        f"补充网页资料：\n{merged}\n\n"
                        f"请结合网页资料补充或修正你的答案。原问题：{question}"
                    )
                    result["answer"] = followup
                    result["sources"] = list(result.get("sources", [])) + extra_sources
                    yield _sse("web_results", {"results": extra_sources})

            already_streamed = bool(result.pop("_already_streamed", False))

            # 归一化 sources 为前端 ChatSource 形状
            raw_sources = result.get("sources") or []
            chat_sources: list[dict] = []
            for s in raw_sources:
                if "file_id" in s or "file_name" in s:
                    chat_sources.append({
                        "file_id": s.get("file_id"),
                        "file_name": s.get("file_name") or s.get("title") or "",
                        "type": s.get("type") or "local",
                        "content": s.get("content") or s.get("excerpt") or "",
                        "relevance": s.get("relevance"),
                    })
                else:
                    chat_sources.append({
                        "file_id": None,
                        "file_name": s.get("title") or s.get("url") or "网页",
                        "type": "web",
                        "content": s.get("url") or "",
                        "relevance": None,
                    })
            if chat_sources and not already_streamed:
                yield _sse("sources", {"documents": chat_sources})

            # 按段发送 content（让前端逐步渲染）—— agent 分支已经流式推过，跳过
            answer_text = result.get("answer") or ""
            if not already_streamed:
                chunk_size = 80
                for i in range(0, len(answer_text), chunk_size):
                    yield _sse("content", {"text": answer_text[i : i + chunk_size]})

            # 持久化
            msg = ChatMessage(
                user_id=user.id,
                session_id=req.session_id,
                rag_mode=result.get("mode") or mode,
                question=question,
                answer=answer_text,
                sources=json.dumps(result.get("sources") or [], ensure_ascii=False),
            )
            db.add(msg)
            db.commit()
            db.refresh(msg)

            yield _sse("done", {
                "method": result.get("mode") or mode,
                "session_id": req.session_id,
                "message_id": msg.id,
            })
        except Exception as exc:  # 兜底保护 stream 不崩
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(event_stream(), media_type="text/event-stream")
