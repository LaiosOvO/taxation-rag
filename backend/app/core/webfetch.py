"""Web Fetch — 参考 opencode/packages/opencode/src/tool/webfetch.ts 的实现思路。

URL → HTML → 正文 markdown。可选配合 LLM 做 prompt-based 问答。
15 min 内存缓存。默认 1MB 内容上限。
"""
from __future__ import annotations

import logging
import time
from typing import Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify

from app.database import settings

logger = logging.getLogger(__name__)

_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_TTL = 15 * 60  # 15 min
_MAX_BYTES = 1 * 1024 * 1024  # 1MB
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _needs_proxy(url: str) -> bool:
    """国外 URL 走代理，国内不走。简化判断。"""
    host = (urlparse(url).netloc or "").lower()
    if not host:
        return False
    cn_suffixes = [".cn", ".org.cn", "baidu.com", "qq.com", "aliyun.com"]
    return not any(host.endswith(s) for s in cn_suffixes)


def _proxy_for(url: str) -> Optional[str]:
    if _needs_proxy(url) and settings.http_proxy:
        return settings.http_proxy
    return None


def fetch(url: str, *, prompt: str | None = None, use_cache: bool = True) -> dict:
    """抓 URL 返回 {url, title, markdown[, answer]}。"""
    if not url or not url.startswith(("http://", "https://")):
        return {"error": "invalid url"}

    cache_key = f"{url}|{prompt or ''}"
    if use_cache:
        hit = _CACHE.get(cache_key)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            return hit[1]

    proxy = _proxy_for(url)
    try:
        resp = httpx.get(
            url,
            headers=_HEADERS,
            follow_redirects=True,
            timeout=30,
            proxies=proxy,
        )
    except Exception as exc:
        logger.warning("[webfetch] request failed %s: %s", url[:80], exc)
        return {"url": url, "error": str(exc)}

    content = resp.content[:_MAX_BYTES]
    html = content.decode(resp.encoding or "utf-8", errors="ignore")

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()

    title = (soup.title.string if soup.title else "").strip()
    body = soup.body or soup
    md = markdownify(str(body), strip=["img"]).strip()
    # 压缩多空行
    md = "\n".join(line for line in md.split("\n") if line.strip() or md)
    # 限长
    if len(md) > 50000:
        md = md[:50000] + "\n\n[截断]"

    result = {
        "url": str(resp.url),
        "status": resp.status_code,
        "title": title[:200],
        "markdown": md,
    }

    # 如果给了 prompt，就 LLM 过一遍做 fit 摘要
    if prompt and md:
        try:
            from app.core.llm import chat
            q = f"基于以下网页内容回答问题：{prompt}\n\n网页内容：\n{md[:20000]}"
            result["answer"] = chat(q, max_tokens=1024)
        except Exception as exc:
            logger.warning("[webfetch] LLM 摘要失败 %s", exc)

    _CACHE[cache_key] = (time.time(), result)
    return result


_EXA_MCP_BASE = "https://mcp.exa.ai/mcp"


def _exa_url() -> str:
    """若配置了 EXA_API_KEY 则带 key，否则走免费公开入口。对齐 opencode/mcp-exa.ts。"""
    import os as _os
    from urllib.parse import quote as _quote
    key = _os.environ.get("EXA_API_KEY")
    if key:
        return f"{_EXA_MCP_BASE}?exaApiKey={_quote(key)}"
    return _EXA_MCP_BASE


def _search_exa(query: str, top_k: int, *, search_type: str = "auto") -> list[dict]:
    """直接对接 opencode 使用的 Exa MCP 搜索（JSON-RPC over SSE，无需 API Key）。

    参考：opencode/packages/opencode/src/tool/{websearch.ts,mcp-exa.ts}。
    """
    import json as _json
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "web_search_exa",
            "arguments": {
                "query": query,
                "type": search_type,
                "numResults": max(1, min(top_k, 10)),
                "livecrawl": "fallback",
                "contextMaxCharacters": 8000,
            },
        },
    }
    headers = {
        "accept": "application/json, text/event-stream",
        "content-type": "application/json",
    }
    try:
        resp = httpx.post(
            _exa_url(),
            json=payload,
            headers=headers,
            timeout=30,
        )
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("[webfetch] Exa MCP 请求失败: %s", exc)
        return []

    # Exa 回 SSE 风格：逐行找 `data: {...}`，拿首个 `result.content[0].text`
    raw_text = ""
    for line in resp.text.split("\n"):
        if line.startswith("data: "):
            try:
                chunk = _json.loads(line[6:])
            except Exception:
                continue
            content_list = (chunk.get("result") or {}).get("content") or []
            if content_list and isinstance(content_list, list):
                raw_text = content_list[0].get("text") or ""
                if raw_text:
                    break

    if not raw_text:
        logger.warning("[webfetch] Exa MCP 返回空结果")
        return []

    # Exa MCP 返回的是以 `---` 分隔的多段，每段含 Title/URL/Published/Author/Highlights
    parsed: list[dict] = []
    sections = [s.strip() for s in raw_text.split("\n---\n") if s.strip()]
    for sec in sections[:top_k]:
        title = ""
        url = ""
        highlights_lines: list[str] = []
        in_highlights = False
        for line in sec.split("\n"):
            if line.startswith("Title:"):
                title = line[len("Title:"):].strip()
                in_highlights = False
            elif line.startswith("URL:"):
                url = line[len("URL:"):].strip()
                in_highlights = False
            elif line.startswith("Published:") or line.startswith("Author:"):
                in_highlights = False
            elif line.startswith("Highlights:"):
                in_highlights = True
            elif in_highlights:
                highlights_lines.append(line)
        if not url:
            continue
        snippet = "\n".join(highlights_lines).strip()[:1000]
        parsed.append({
            "title": (title or url)[:200],
            "url": url,
            "snippet": snippet,
        })
    # 若按 `---` 拆不出来，兜底按正则找 URL
    if not parsed:
        import re as _re
        for m in _re.finditer(r"Title:\s*(.+?)\nURL:\s*(\S+)", raw_text):
            parsed.append({
                "title": m.group(1).strip()[:200],
                "url": m.group(2).strip(),
                "snippet": "",
            })
            if len(parsed) >= top_k:
                break
    return parsed


def search(query: str, *, top_k: int = 5) -> list[dict]:
    """Web Search — 优先 Exa MCP（opencode 同源），返回 [{title, url, snippet}]。"""
    logger.info("[webfetch] search q=%r top_k=%d", query, top_k)
    hits = _search_exa(query, top_k)
    logger.info("[webfetch] search q=%r → %d hits (exa)", query, len(hits))
    return hits
