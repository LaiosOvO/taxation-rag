"""文档 → Markdown（基于 microsoft/markitdown）。"""
from __future__ import annotations

import logging
from io import BytesIO
from typing import Optional

from markitdown import MarkItDown

logger = logging.getLogger(__name__)

_converter: MarkItDown | None = None


def converter() -> MarkItDown:
    global _converter
    if _converter is None:
        _converter = MarkItDown(enable_plugins=False)
    return _converter


def parse_bytes(data: bytes, filename: str) -> Optional[str]:
    """输入 bytes + 原始文件名 → markdown 正文；失败返回 None。"""
    try:
        bio = BytesIO(data)
        res = converter().convert_stream(bio, file_extension=filename.rsplit(".", 1)[-1].lower())
        md = res.text_content or ""
        logger.info("[Markitdown] parse %s → %d chars", filename[:60], len(md))
        return md.strip() or None
    except Exception as exc:
        logger.warning("[Markitdown] parse 失败 %s: %s", filename[:60], exc)
        return None


def parse_path(path: str) -> Optional[str]:
    """输入本地文件路径 → markdown。"""
    try:
        res = converter().convert(path)
        return (res.text_content or "").strip() or None
    except Exception as exc:
        logger.warning("[Markitdown] parse_path 失败 %s: %s", path, exc)
        return None
