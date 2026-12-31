"""轉換政策矩陣：13 × 13 每個組合的開放決定。

規則：
- 預設 DISABLED。
- 只有附上測試依據（evidence）的組合才可設為 ENABLED / ENABLED_WITH_WARNING；
  tests/unit/test_conversion_matrix.py 會檢查每個 evidence 都對應到實際存在的測試。
- PLANNED：在開發計畫內、尚未完成驗證的組合。
- REJECTED：經評估不提供的組合，附上使用者能理解的原因。
"""
from __future__ import annotations

from itertools import product

from universal_converter.models.capability import PolicyEntry
from universal_converter.models.enums import CapabilityStatus, DocFormat as F

D = CapabilityStatus.DISABLED

MSG_NOT_VERIFIED = "此轉換尚未完成實作與驗證，暫不開放。"
MSG_SAME_FORMAT = "來源與目標格式相同，不需要轉換。"
MSG_NOT_EVALUATED = "此轉換組合未經評估，基於安全考量預設不開放。"

IMAGES = (F.PNG, F.JPG, F.WEBP)
LEGACY = (F.DOC, F.PPT)

# ── 計畫實作的組合（完成實作與整合測試後，改為 ENABLED / ENABLED_WITH_WARNING 並填入 evidence）──
PLANNED: set[tuple[F, F]] = set()   # Phase 6 完成後已無計畫中的組合

# ── 經評估不提供的組合 ──
_OCR = "圖片中的文字需要文字辨識（OCR）才能擷取，本軟體不提供 OCR，因此不開放此轉換。"
_LEGACY_OUT = "舊版 Office 格式（DOC / PPT）僅支援作為來源；請改為輸出 DOCX 或 PPTX。"
_PDF_TABLE = "PDF 不保存表格結構，無法可靠還原為試算表資料，因此暫不開放此轉換。"
_PDF_SLIDES = "目前不支援可靠的投影片結構還原，因此暫不開放此轉換。"
_STRUCTURE = "來源與目標的文件結構差異過大，轉換結果無法保證正確，因此不開放此轉換。"
_TO_IMG = "多頁文件轉圖片會產生多個檔案，目前不直接支援；請先轉為 PDF，再由 PDF 轉為圖片。"

REJECTED: dict[tuple[F, F], str] = {}
for _img in IMAGES:
    for _t in (F.DOCX, F.XLSX, F.PPTX, F.TXT, F.MD, F.HTML, F.CSV):
        REJECTED[(_img, _t)] = _OCR
for _s in F:
    for _t in LEGACY:
        if _s != _t:
            REJECTED[(_s, _t)] = _LEGACY_OUT
for _t in (F.XLSX, F.CSV):
    REJECTED[(F.PDF, _t)] = _PDF_TABLE
REJECTED[(F.PDF, F.PPTX)] = _PDF_SLIDES
for _s, _t in [
    (F.DOCX, F.XLSX), (F.DOCX, F.CSV), (F.DOCX, F.PPTX),
    (F.DOC, F.XLSX), (F.DOC, F.CSV), (F.DOC, F.PPTX),
    (F.XLSX, F.DOCX), (F.XLSX, F.PPTX), (F.CSV, F.DOCX), (F.CSV, F.PPTX),
    (F.PPTX, F.DOCX), (F.PPTX, F.XLSX), (F.PPTX, F.CSV),
    (F.PPT, F.DOCX), (F.PPT, F.XLSX), (F.PPT, F.CSV),
    (F.MD, F.XLSX), (F.MD, F.CSV), (F.MD, F.PPTX),
    (F.TXT, F.XLSX), (F.TXT, F.CSV), (F.TXT, F.PPTX),
    (F.HTML, F.XLSX), (F.HTML, F.CSV), (F.HTML, F.PPTX),
]:
    REJECTED[(_s, _t)] = _STRUCTURE
for _key, _msg in {
    (F.XLSX, F.TXT): "試算表轉為純文字會失去欄位結構；請改為輸出 CSV 或 HTML。",
    (F.XLSX, F.MD): "試算表轉為純文字會失去欄位結構；請改為輸出 CSV 或 HTML。",
    (F.CSV, F.TXT): "CSV 本身就是純文字檔，不需要轉換。",
    (F.PPTX, F.MD): "簡報版面無法以 Markdown 合理呈現；請改為輸出 PDF 或 TXT。",
    (F.PPTX, F.HTML): "簡報版面無法以網頁合理呈現；請改為輸出 PDF 或 TXT。",
    (F.DOC, F.MD): "請先將 DOC 轉為 DOCX，再轉為 Markdown。",
    (F.PPT, F.TXT): "請先將 PPT 轉為 PPTX，再轉為所需格式。",
    (F.PPT, F.MD): "請先將 PPT 轉為 PPTX，再轉為所需格式。",
    (F.PPT, F.HTML): "請先將 PPT 轉為 PPTX，再轉為所需格式。",
}.items():
    REJECTED[_key] = _msg
for _s in F:
    if _s not in IMAGES and _s != F.PDF:
        for _t in IMAGES:
            REJECTED[(_s, _t)] = _TO_IMG

# ── 已驗證開放的組合（每筆必須有 evidence：實際轉換並重新解析輸出的整合測試）──
E = CapabilityStatus.ENABLED
W = CapabilityStatus.ENABLED_WITH_WARNING
_PDF_T = "tests/integration/test_pdf_converters.py"
_IMG_T = "tests/integration/test_image_converters.py"

_W_PDF_IMAGE = (
    "每頁輸出一張圖片；多頁 PDF 會在以檔名命名的資料夾中產生多個檔案（檔名_p001、檔名_p002…）。",
    "輸出為 150 DPI 的點陣圖，圖片中的文字無法再編輯或搜尋。",
)
_W_PDF_TEXT = (
    "只擷取 PDF 的文字層；版面、字型、圖片與表格結構不會保留。",
    "掃描或純圖片的頁面沒有文字層，這些頁面不會有內容（整份都沒有文字的 PDF 會直接拒絕轉換）。",
    "部分 PDF 內部的字元對應不完整，emoji 或阿拉伯文等從右至左的文字可能擷取錯誤或順序不同。",
)
_W_TO_JPG = (
    "JPG 不支援透明度，透明區域會以白色填滿。",
    "JPG 為失真壓縮格式，畫質會有極輕微的損失。",
)


def _ev(file: str, *tests: str) -> tuple[str, ...]:
    return tuple(f"{file}::{t}" for t in tests)


def _pdf_to_image(t: F) -> PolicyEntry:
    lossy = {F.JPG: ("JPG 為失真壓縮格式。",), F.WEBP: ("WEBP 以失真壓縮（品質 90）輸出。",)}.get(t, ())
    tests = [f"TestPdfToImage::test_single_page_gives_single_file[{t.value}]",
             f"TestPdfToImage::test_multi_page_one_image_per_page_in_folder[{t.value}]"]
    if t == F.PNG:
        tests.append("TestPdfToImage::test_pages_render_matches_direct_render")
    return PolicyEntry(W, warnings=_W_PDF_IMAGE + lossy, evidence=_ev(_PDF_T, *tests))


def _pdf_to_text(t: F) -> PolicyEntry:
    extra = ("每個文字區塊成為一個段落，頁與頁之間插入分頁。",) if t == F.DOCX else ()
    return PolicyEntry(W, warnings=_W_PDF_TEXT + extra, evidence=_ev(
        _PDF_T,
        f"TestPdfToText::test_text_identical_in_reading_order[rich-{t.value}]",
        f"TestPdfToText::test_special_characters_preserved[{t.value}]",
        f"TestPdfToText::test_markup_in_pdf_stays_literal_text[{t.value}]",
        f"TestPdfToText::test_pdf_without_text_is_refused[image_only-{t.value}]",
    ))


def _image_to_image(s: F, t: F) -> PolicyEntry:
    tests = [f"TestImageToImage::test_simple_images[normal-{s.value}-{t.value}]"]
    if t == F.JPG:
        tests.append(f"TestImageToImage::test_to_jpg_flattens_transparency_on_white[{s.value}]")
    else:
        tests.append(f"TestImageToImage::test_lossless_targets_are_pixel_identical[{s.value}-{t.value}]")
    if s == F.JPG:
        tests.append(f"test_exif_orientation_applied_and_metadata_kept[{t.value}]")
    if s != F.WEBP:  # WEBP 只能保存 RGB / RGBA，沒有其他色彩模式
        tests.append("test_color_modes_convert_correctly")
    return PolicyEntry(W if t == F.JPG else E, warnings=_W_TO_JPG if t == F.JPG else (),
                       evidence=_ev(_IMG_T, *tests))


def _image_to_pdf(s: F) -> PolicyEntry:
    tests = [f"TestImageToPdf::test_page_matches_image[rich-{s.value}]"]
    if s == F.JPG:
        tests += ["TestImageToPdf::test_jpg_embedded_without_recompression", "test_exif_orientation_applied_to_pdf"]
    if s != F.WEBP:
        tests.append("test_color_modes_convert_correctly")
    return PolicyEntry(E, evidence=_ev(_IMG_T, *tests))


# ── Office（Phase 5） ──
_OFF_T = "tests/integration/test_office_converters.py"
_TXT_T = "tests/integration/test_docx_md_pptx_txt.py"
_W_RELAYOUT = "由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。"
_W_WORD_PDF = (_W_RELAYOUT, "若段落混用多種亞洲文字且文件未指定東亞字型，可能發生文字重疊；偵測到時會停止轉換並說明原因。")
_W_SLIDES_PDF = (_W_RELAYOUT, "每張投影片輸出為一頁；隱藏投影片不會輸出；動畫、轉場與影音不會保留。")
_W_WORD_HTML = ("網頁版面為簡化版本，頁首頁尾、分頁與部分排版不會保留；圖片會內嵌在 HTML 檔中。",)
_W_WORD_TXT = ("只保留文字；表格以 Tab 分隔欄位，圖片、文字方塊與格式不會保留。", "以 UTF-8（含 BOM）編碼輸出。")
# Phase 7 實測：文字方塊內容在 DOCX → TXT / MD 會遺失，由內容比對偵測（DOC 來源無法獨立擷取內容，不適用）
_W_LOSS_CHECK = "轉換後會比對來源與輸出內容；文字方塊等內容遺失較多時會停止轉換並說明原因，少量遺失會提出警告。"
_W_LEGACY = ("由 LibreOffice 轉換舊版格式，複雜排版或內嵌物件可能有差異；巨集不會保留。",)


def _office(warnings: tuple[str, ...], *tests: str, file: str = _OFF_T) -> PolicyEntry:
    return PolicyEntry(W, warnings=warnings, evidence=_ev(file, *tests))


OFFICE_VERIFIED: dict[tuple[F, F], PolicyEntry] = {
    (F.DOCX, F.PDF): _office(_W_WORD_PDF, "TestToPdf::test_word_to_pdf[docx]", "TestToPdf::test_special_characters[docx_ea]",
                             "TestToPdf::test_libreoffice_overlapping_text_is_rejected",
                             "test_encrypted_ooxml_refused_before_libreoffice[enc_docx-docx-pdf]",
                             "test_source_untouched_and_no_lock_files"),
    (F.DOC, F.PDF): _office(_W_WORD_PDF, "TestToPdf::test_word_to_pdf[doc]", "test_encrypted_doc_does_not_produce_output",
                            "test_content_not_matching_extension_rejected"),
    (F.XLSX, F.PDF): _office(
        (_W_RELAYOUT, "依列印設定輸出：隱藏的工作表、列、欄不會出現，寬表格會分成多頁。",
         "儲存格文字超出頁面寬度而被截斷時，會停止轉換並說明原因。"),
        "TestToPdf::test_xlsx_to_pdf_with_computed_formulas", "TestToPdf::test_special_characters[xlsx_wrapped]",
        "TestToPdf::test_xlsx_text_clipped_at_page_edge_is_rejected", "TestToPdf::test_hidden_sheet_not_printed",
        "TestToPdf::test_xlsx_hidden_rows_and_columns_not_required"),
    (F.PPTX, F.PDF): _office(_W_SLIDES_PDF, "TestToPdf::test_slides_to_pdf_one_page_per_slide[pptx]",
                             "TestToPdf::test_special_characters[pptx_special]", "test_hidden_slides_not_exported_to_pdf"),
    (F.PPT, F.PDF): _office(_W_SLIDES_PDF, "TestToPdf::test_slides_to_pdf_one_page_per_slide[ppt]"),
    (F.DOC, F.DOCX): _office(_W_LEGACY, "test_doc_to_docx", "test_libreoffice_docx_output_converts_to_markdown"),
    (F.PPT, F.PPTX): _office(_W_LEGACY, "test_ppt_to_pptx"),
    (F.DOCX, F.HTML): _office(_W_WORD_HTML, "TestToHtml::test_word_to_html_single_file_with_embedded_images[docx]",
                              "TestToHtml::test_special_characters"),
    (F.DOC, F.HTML): _office(_W_WORD_HTML, "TestToHtml::test_word_to_html_single_file_with_embedded_images[doc]"),
    (F.XLSX, F.HTML): _office(("每個工作表輸出為一個表格；圖表、圖形與部分儲存格格式不會保留。",
                               "公式會輸出計算結果。"), "TestToHtml::test_xlsx_to_html_all_sheets"),
    (F.DOCX, F.TXT): _office((*_W_WORD_TXT, _W_LOSS_CHECK), "test_word_to_txt[docx]", "test_word_to_txt_special_characters"),
    (F.DOC, F.TXT): _office(_W_WORD_TXT, "test_word_to_txt[doc]"),
    (F.XLSX, F.CSV): _office(
        ("每個工作表輸出一個 CSV；多個工作表會在以檔名命名的資料夾中產生多個檔案，沒有資料的工作表會略過。",
         "公式輸出計算結果；儲存格格式、合併儲存格與圖表不會保留。",
         "隱藏的工作表也會輸出，請注意其中的資料。",
         "以 UTF-8（含 BOM）編碼輸出，Excel 可直接開啟。"),
        "TestXlsxToCsv::test_multi_sheet_one_file_per_sheet_with_computed_values",
        "TestXlsxToCsv::test_single_sheet_gives_single_file_and_special_chars",
        "TestXlsxToCsv::test_cell_values_edge_cases", "TestXlsxToCsv::test_empty_sheets_skipped_hidden_sheets_included",
        "TestXlsxToCsv::test_sheet_name_illegal_in_filenames_refused", "TestXlsxToCsv::test_all_sheets_empty_refused",
        "test_encrypted_ooxml_refused_before_libreoffice[enc_xlsx-xlsx-csv]"),
    (F.DOCX, F.MD): _office(
        ("保留標題、段落、粗體、斜體、清單、表格與超連結；圖片、文字方塊、頁首頁尾與註腳不會保留。",
         "合併儲存格會在每個儲存格重複顯示內容。", _W_LOSS_CHECK),
        "TestDocxToMarkdown::test_headings", "TestDocxToMarkdown::test_bold_italic", "TestDocxToMarkdown::test_lists",
        "TestDocxToMarkdown::test_table", "TestDocxToMarkdown::test_markup_like_text_stays_literal",
        "TestDocxToMarkdown::test_all_paragraph_text_present", "TestDocxToMarkdown::test_special_characters",
        "TestDocxToMarkdown::test_blank_document_refused", "test_bold_and_italic_from_character_styles",
        file=_TXT_T),
    (F.PPTX, F.TXT): _office(
        ("依投影片順序輸出文字（含表格與備忘稿），每張投影片以分隔行標示；圖片、圖表與版面不會保留。",),
        "TestPptxToText::test_slide_sections", "TestPptxToText::test_reading_order_top_to_bottom",
        "TestPptxToText::test_all_shape_text_present", "TestPptxToText::test_special_characters",
        "TestPptxToText::test_presentation_without_text_refused", file=_TXT_T),
}

# ── MD / TXT / HTML / CSV（Phase 6） ──
_TC_T = "tests/integration/test_text_converters.py"
_SEC_T = "tests/security/test_html_sanitize.py"
_W_SAFE = "基於安全考量不會載入任何外部資源：網路或本機圖片、外部樣式表與指令碼都會移除，只保留內嵌在檔案中的圖片。"
_W_NO_CSS = "網頁的樣式（CSS）不會保留，指令碼產生的內容也不會出現；輸出使用預設樣式。"
_W_MD = "依標準 Markdown（含表格與程式碼區塊）解析；刪除線、工作清單等 GitHub 延伸語法不會轉換，內嵌的 HTML 會經安全清理。"
_W_TO_TXT = ("只保留文字；清單以「‧」標示，表格以 Tab 分隔欄位。", "以 UTF-8（含 BOM）編碼輸出。")
_W_CSV = "以標準 CSV 規則解析（自動判斷逗號、分號、Tab 或直線分隔），第一列視為標題列。"


def _text(status, warnings: tuple[str, ...], *tests: str, sec: tuple[str, ...] = ()) -> PolicyEntry:
    return PolicyEntry(status, warnings=warnings, evidence=_ev(_TC_T, *tests) + _ev(_SEC_T, *sec))


def _sec(s: F, t: F) -> tuple[str, ...]:
    return (f"test_no_network_requests_and_no_local_files_embedded[{s.value}-{t.value}]",)


def _special(s: F, t: F, lo: bool = True) -> str:
    return (f"TestMarkupViaLibreOffice::test_special_characters[{s.value}-{t.value}]" if lo
            else f"test_special_characters_without_libreoffice[{s.value}-{t.value}]")


_PDF_NOTE = "若同一段落混用多種亞洲文字造成文字重疊，會停止轉換並說明原因。"

TEXT_VERIFIED: dict[tuple[F, F], PolicyEntry] = {
    (F.MD, F.HTML): _text(W, (_W_MD,), "TestMdToHtml::test_structure", "TestMdToHtml::test_raw_html_is_sanitized",
                          _special(F.MD, F.HTML, lo=False), "test_blank_source_is_refused[md-html]",
                          sec=_sec(F.MD, F.HTML)),
    (F.MD, F.PDF): _text(W, (_W_MD, _W_RELAYOUT, _PDF_NOTE), "TestMarkupViaLibreOffice::test_md_to_pdf",
                         _special(F.MD, F.PDF), "TestMarkupViaLibreOffice::test_source_files_untouched",
                         sec=_sec(F.MD, F.PDF)),
    (F.MD, F.DOCX): _text(W, (_W_MD, _W_RELAYOUT), "TestMarkupViaLibreOffice::test_md_to_docx",
                          _special(F.MD, F.DOCX), sec=_sec(F.MD, F.DOCX)),
    (F.MD, F.TXT): _text(W, (_W_MD, *_W_TO_TXT), "TestMarkupViaLibreOffice::test_md_to_txt",
                         _special(F.MD, F.TXT), sec=_sec(F.MD, F.TXT)),
    (F.TXT, F.HTML): _text(E, (), "TestTxtSource::test_txt_to_html_preserves_text_exactly",
                           "TestTxtSource::test_big5_txt_is_decoded", _special(F.TXT, F.HTML, lo=False)),
    (F.TXT, F.MD): _text(W, ("原文中的 Markdown 符號會加上跳脫，顯示時仍為原字元；縮排、Tab 與連續空白在 Markdown 顯示時不會保留。",),
                         "TestTxtSource::test_txt_to_markdown_renders_as_plain_text", _special(F.TXT, F.MD, lo=False),
                         "test_blank_source_is_refused[txt-md]"),
    (F.TXT, F.PDF): _text(W, ("每一行成為一個段落，縮排、Tab 與連續空白會保留；過長的行會自動換行。", _W_RELAYOUT, _PDF_NOTE),
                          "TestMarkupViaLibreOffice::test_txt_to_pdf_keeps_indentation_and_literal_syntax",
                          _special(F.TXT, F.PDF)),
    (F.TXT, F.DOCX): _text(W, ("每一行成為一個段落，縮排、Tab 與連續空白會保留。", _W_RELAYOUT),
                           "TestMarkupViaLibreOffice::test_txt_to_docx_keeps_every_line", _special(F.TXT, F.DOCX)),
    (F.HTML, F.PDF): _text(W, (_W_SAFE, _W_NO_CSS, _W_RELAYOUT, _PDF_NOTE), "TestMarkupViaLibreOffice::test_html_to_pdf",
                           _special(F.HTML, F.PDF), sec=_sec(F.HTML, F.PDF)),
    (F.HTML, F.DOCX): _text(W, (_W_SAFE, _W_NO_CSS, _W_RELAYOUT),
                            "TestMarkupViaLibreOffice::test_html_to_docx_keeps_structure_and_embedded_image",
                            _special(F.HTML, F.DOCX), sec=_sec(F.HTML, F.DOCX)),
    (F.HTML, F.TXT): _text(W, (_W_SAFE, *_W_TO_TXT), "TestMarkupViaLibreOffice::test_html_to_txt",
                           _special(F.HTML, F.TXT), sec=_sec(F.HTML, F.TXT)),
    (F.HTML, F.MD): _text(W, (_W_SAFE, "保留標題、段落、粗體、斜體、清單、表格與連結；圖片與樣式不會保留。"),
                          "TestMarkupViaLibreOffice::test_html_to_markdown", _special(F.HTML, F.MD),
                          "TestMarkupViaLibreOffice::test_source_files_untouched", sec=_sec(F.HTML, F.MD)),
    (F.CSV, F.XLSX): _text(W, (_W_CSV.replace("，第一列視為標題列", ""),
                               "數字只有在能完整保留原樣時才轉為數值；前導零、超過 15 位數、日期、百分比等保留為文字。",
                               "以 =、+、@ 開頭的內容保留為文字，不會被當作公式執行。"),
                           "TestCsvToXlsx::test_values_and_types", "TestCsvToXlsx::test_formula_like_text_is_not_a_formula",
                           "TestCsvToXlsx::test_libreoffice_does_not_evaluate_formula_text",
                           "TestCsvToXlsx::test_special_characters", "test_control_characters_are_refused[xlsx]",
                           "test_blank_source_is_refused[csv-xlsx]"),
    (F.CSV, F.HTML): _text(W, (_W_CSV,), "TestCsvToHtmlMd::test_csv_to_html_table", "TestCsvToHtmlMd::test_semicolon_delimiter",
                           _special(F.CSV, F.HTML, lo=False)),
    (F.CSV, F.MD): _text(W, (_W_CSV, "儲存格內的換行以 <br> 表示。"), "TestCsvToHtmlMd::test_csv_to_markdown_table",
                         _special(F.CSV, F.MD, lo=False)),
    (F.CSV, F.PDF): _text(W, (_W_CSV + "標題列會在每頁重複。",
                              "欄位多時會縮小字級以符合頁寬，必要時改為橫向。",
                              "所有內容以文字原樣輸出（公式不會計算）；儲存格文字遺失或被截斷時會停止轉換。"),
                          "TestMarkupViaLibreOffice::test_csv_to_pdf_contains_every_cell",
                          "TestMarkupViaLibreOffice::test_wide_csv_fits_page_without_clipping",
                          "TestMarkupViaLibreOffice::test_long_cell_is_wrapped_not_clipped",
                          _special(F.CSV, F.PDF), "test_control_characters_are_refused[pdf]"),
}

VERIFIED: dict[tuple[F, F], PolicyEntry] = {
    **OFFICE_VERIFIED,
    **TEXT_VERIFIED,
    **{(F.PDF, t): _pdf_to_image(t) for t in IMAGES},
    **{(F.PDF, t): _pdf_to_text(t) for t in (F.TXT, F.MD, F.HTML, F.DOCX)},
    **{(s, t): _image_to_image(s, t) for s, t in product(IMAGES, IMAGES) if s != t},
    **{(s, F.PDF): _image_to_pdf(s) for s in IMAGES},
}


def get_policy(source: F, target: F) -> PolicyEntry:
    key = (source, target)
    if source == target:
        return PolicyEntry(D, MSG_SAME_FORMAT)
    if key in VERIFIED:
        return VERIFIED[key]
    if key in REJECTED:
        return PolicyEntry(D, REJECTED[key])
    if key in PLANNED:
        return PolicyEntry(D, MSG_NOT_VERIFIED, planned=True)
    return PolicyEntry(D, MSG_NOT_EVALUATED)


def all_policies() -> dict[tuple[F, F], PolicyEntry]:
    return {(s, t): get_policy(s, t) for s, t in product(F, F)}
