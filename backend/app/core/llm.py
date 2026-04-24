"""GLM Coding Plan LLM 客户端（OpenAI 兼容）。"""
from __future__ import annotations

from typing import Iterator
import openai
from app.database import settings

_client: openai.OpenAI | None = None


def client() -> openai.OpenAI:
    global _client
    if _client is None:
        _client = openai.OpenAI(
            base_url=settings.glm_base_url,
            api_key=settings.glm_api_key,
            timeout=120,
        )
    return _client


def chat(prompt: str, *, model: str | None = None, max_tokens: int = 4096) -> str:
    """同步 chat 完成。"""
    resp = client().chat.completions.create(
        model=model or settings.chat_model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
    )
    return resp.choices[0].message.content or ""


def chat_stream(
    prompt: str, *, model: str | None = None, max_tokens: int = 4096
) -> Iterator[str]:
    """流式 chat：按 token chunk 逐步 yield delta 文本。

    GLM 在 stream 模式偶尔会发 reasoning_content/tool_calls/空 content，这里兜底都读。
    若一条 delta 都没吐（API 抽风），最后同步调用一次兜底。
    """
    import logging as _log
    _logger = _log.getLogger(__name__)
    mdl = model or settings.chat_model
    _logger.info(
        "[llm.stream] start model=%s prompt_chars=%d max_tokens=%d",
        mdl, len(prompt), max_tokens,
    )
    yielded_any = False
    chunk_count = 0
    total_chars = 0
    try:
        stream = client().chat.completions.create(
            model=mdl,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
            stream=True,
        )
    except Exception as exc:
        _logger.warning("[llm.stream] create stream 失败，fallback 同步: %s", exc)
        fallback = chat(prompt, model=model, max_tokens=max_tokens)
        _logger.info("[llm.stream] fallback 同步返回 %d 字", len(fallback))
        yield fallback
        return

    try:
        for chunk in stream:
            chunk_count += 1
            try:
                choice = chunk.choices[0]
            except (IndexError, AttributeError):
                if chunk_count <= 3:
                    _logger.info("[llm.stream] chunk#%d 无 choices: %r", chunk_count, chunk)
                continue
            # 前 3 个 chunk 打详细结构方便排查
            if chunk_count <= 3:
                _logger.info(
                    "[llm.stream] chunk#%d finish_reason=%s delta=%r message=%r",
                    chunk_count,
                    getattr(choice, "finish_reason", None),
                    getattr(choice, "delta", None),
                    getattr(choice, "message", None),
                )
            delta = getattr(choice, "delta", None)
            if delta is None:
                msg = getattr(choice, "message", None)
                text = getattr(msg, "content", None) if msg else None
                if text:
                    yielded_any = True
                    total_chars += len(text)
                    yield text
                continue
            text = getattr(delta, "content", None)
            if not text:
                text = getattr(delta, "reasoning_content", None)
            if text:
                yielded_any = True
                total_chars += len(text)
                yield text
    except Exception as exc:
        _logger.warning("[llm.stream] 流迭代异常 chunk#%d: %s", chunk_count, exc)

    _logger.info(
        "[llm.stream] done chunks=%d yielded_chars=%d yielded_any=%s",
        chunk_count, total_chars, yielded_any,
    )
    if not yielded_any:
        _logger.warning("[llm.stream] stream 返回空，改用同步 chat 兜底（chunks=%d）", chunk_count)
        fallback = chat(prompt, model=model, max_tokens=max_tokens)
        _logger.info("[llm.stream] 同步兜底返回 %d 字", len(fallback))
        if fallback:
            yield fallback


def embed(texts: list[str]) -> list[list[float]]:
    """批量 embedding。"""
    resp = client().embeddings.create(
        model=settings.embedding_model,
        input=texts,
    )
    return [d.embedding for d in resp.data]
