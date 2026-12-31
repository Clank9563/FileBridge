"""Markdown 跳脫：讓原文字在 Markdown 中只呈現為文字，不會被解讀為格式、連結、表格或原始 HTML。"""
from __future__ import annotations

import re

# 行內一律跳脫的字元
_INLINE = str.maketrans({
    "\\": "\\\\", "`": "\\`", "*": "\\*", "_": "\\_", "[": "\\[", "]": "\\]",
    "<": "&lt;", "&": "&amp;", "|": "&#124;", "~": "&#126;",
})
_ORDERED = re.compile(r"(\d+)([.)])")


def escape_inline(text: str) -> str:
    return text.translate(_INLINE)


def escape_line_start(s: str) -> str:
    """處理只在行首才有意義的語法；s 必須已經過 escape_inline。"""
    m = _ORDERED.match(s)
    if m:  # 「1. 」會變成有序清單
        return f"{m.group(1)}\\{m.group(2)}{s[m.end():]}"
    if s[:1] in "#>+-":  # 標題、引言、清單、分隔線
        return "\\" + s
    if s[:1] == "=":  # Setext 標題底線
        return "&#61;" + s[1:]
    return s


def escape_line(line: str) -> str:
    return escape_line_start(escape_inline(line.strip()))
