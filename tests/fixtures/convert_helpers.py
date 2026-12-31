"""整合測試共用：以完整流程（validate_input → convert → validate_output）執行轉換，並重新解析輸出。"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

import docx
import markdown
from bs4 import BeautifulSoup
from PIL import Image, ImageChops, ImageStat

from pdf_tools import page_texts
from universal_converter.converters import all_converters
from universal_converter.models.enums import DocFormat as F

MD_EXTENSIONS = ["tables", "fenced_code"]


def converter_for(source: F, target: F):
    return next(c for c in all_converters() if c.can_convert(source, target))


def run(src: Path, out_dir: Path, source: F, target: F, stem: str | None = None,
        integrity_warnings: list[str] | None = None) -> list[Path]:
    """與 ConversionManager 相同的流程，包含來源與輸出的內容比對。

    測試樣本的內容都應完整轉出，因此預設要求內容比對沒有任何警告；
    預期會有警告的測試傳入 integrity_warnings（list）接收警告。
    """
    conv = converter_for(source, target)
    conv.validate_input(src, source)
    out = out_dir / f"{stem or src.stem}.{target.value}"
    outputs = conv.convert(src, out, source, target)
    conv.validate_output(outputs, target)
    found = conv.check_integrity(src, source, outputs, target)
    if integrity_warnings is None:
        assert not found, f"內容比對有警告：{found}"
    else:
        integrity_warnings.extend(found)
    return outputs


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def pdf_text(path: Path) -> str:
    return "".join(page_texts(path))


def output_text(path: Path, target: F) -> str:
    """以目標格式的解析器讀回使用者會看到的文字。"""
    if target == F.DOCX:
        return "\n".join(p.text for p in docx.Document(str(path)).paragraphs)
    raw = path.read_text(encoding="utf-8")
    if target == F.TXT:
        return raw
    html = markdown.markdown(raw, extensions=MD_EXTENSIONS) if target == F.MD else raw
    soup = BeautifulSoup(html, "html.parser")
    if target == F.HTML:
        soup = soup.body
    return soup.get_text()


def same_chars(a: str, b: str) -> bool:
    """不計順序與空白的字元多重集合比對（用於多欄或從右至左文字等閱讀順序可能不同的情況）。

    先做 NFKC 正規化：阿拉伯文的「呈現形式」字元（例如 ﻣ）與基本字母（م）是同一個字，
    不同 PDF 引擎擷取時可能回傳其中任一種。"""
    return Counter(squash(unicodedata.normalize("NFKC", a))) == Counter(squash(unicodedata.normalize("NFKC", b)))


def mean_diff(a: Image.Image, b: Image.Image) -> float:
    """兩張圖每個色版的平均絕對差（0–255）。"""
    assert a.size == b.size, (a.size, b.size)
    diff = ImageChops.difference(a, b)
    return sum(ImageStat.Stat(diff).mean) / len(diff.getbands())


def is_uniform(img: Image.Image) -> bool:
    return all(lo == hi for lo, hi in img.convert("RGB").getextrema())
