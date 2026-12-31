"""PDF 輸出與來源的完整性檢查。

結構損壞（自動修復後遺失頁面內容）的檢查見 engines/pdf_engine.structure_check。
"""
from __future__ import annotations

from universal_converter.engines.pdf_engine import page_glyphs

MSG_DAMAGED = "PDF 結構損壞，部分頁面內容已遺失，轉換結果會不完整，因此不執行轉換。"


MSG_OVERLAP = ("轉換結果的 PDF 有文字互相重疊，無法正確閱讀，因此不輸出。"
               "這通常發生在同一段落混用多種亞洲文字（例如中文與韓文）但文件未指定東亞字型時；"
               "可在 Word 中為該段落設定東亞字型後再轉換。")


def overlapping_text(page, limit: int = 1) -> list[tuple[str, str]]:
    """找出同一行中互相重疊的字（文字被畫在其他文字上方）。

    只有同時符合以下條件才算重疊，以避免誤判浮水印、陰影或加粗的重複繪製、行距很緊的多行文字：
    兩個不同的非空白字、字級相近（比例 ≤ 1.3）、基線相近（差距 ≤ 字級 30%）、水平重疊超過較窄字寬的一半。

    水平範圍以字的起點（origin）為準，寬度最多一個字級：已實測斜體（含合成斜體）的字框會因傾斜
    向左右放大到約兩倍字寬，直接用字框會把正常排列的斜體字誤判為重疊。
    """
    glyphs = []
    for g in page_glyphs(page):
        if g.width < 0.5 or g.size <= 0:
            continue
        glyphs.append((g.origin_x, g.origin_x + min(g.width, g.size), g.origin_y, g.size, g.char))
    glyphs.sort()
    found: list[tuple[str, str]] = []
    active: list[tuple] = []
    for g in glyphs:  # 依 x0 掃描，只比較水平範圍可能重疊的字
        x0, x1, base, size, c = g
        active = [a for a in active if a[1] > x0]
        for a in active:
            overlap = min(a[1], x1) - x0
            if (a[4] != c and max(a[3], size) / min(a[3], size) <= 1.3
                    and abs(a[2] - base) <= 0.3 * min(a[3], size)
                    and overlap > 0.5 * min(a[1] - a[0], x1 - x0)):
                found.append((a[4], c))
                if len(found) >= limit:
                    return found
        active.append(g)
    return found
