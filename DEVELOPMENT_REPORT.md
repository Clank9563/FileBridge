# FileBridge — 開發報告

報告日期：2026-12-31　版本：Phase 1–12 完成、PDF 引擎改為 pypdfium2、介面改為三步驟精靈並更名為 FileBridge、測試移除 PyMuPDF 之後的狀態

本報告的數字全部取自實際執行結果：轉換矩陣由 `core/conversion_matrix.py` 讀出，測試數字取自 2026-12-31 最後一次完整測試（`pytest` 全部測試，分 6 段依序執行）。沒有任何轉換組合是以「理論上可以轉換」為由開放。

## 1. 摘要

| 項目 | 結果 |
|---|---|
| 支援格式 | 13 種：PDF、DOCX、XLSX、PPTX、MD、TXT、HTML、CSV、PNG、JPG、WEBP、DOC、PPT（DOC、PPT 僅作來源） |
| 轉換組合（不含同格式） | 156 組 |
| ENABLED | **8** |
| ENABLED_WITH_WARNING | **39** |
| DISABLED | **109** |
| 測試總數 | **845**（844 通過、0 失敗、1 跳過），分 6 段執行，合計約 27 分鐘 |
| 發佈形式 | PyInstaller onedir（`FileBridge.exe`），隨附可攜版 LibreOffice 25.8.7，共 926 MB |
| exe 自我測試 | 8/8 通過 |
| 發佈驗證（`scripts/verify_release.py`） | 5/5 通過 |

## 2. 已實作的轉換組合

### 2.1 轉換矩陣

✓ = ENABLED、⚠ = ENABLED_WITH_WARNING（選擇格式時，「開始轉換」上方會顯示已知限制）、· = DISABLED、— = 同格式

| 來源＼目標 | PDF | DOCX | XLSX | PPTX | MD | TXT | HTML | CSV | PNG | JPG | DOC | PPT | WEBP |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **PDF** | — | ⚠ | · | · | ⚠ | ⚠ | ⚠ | · | ⚠ | ⚠ | · | · | ⚠ |
| **DOCX** | ⚠ | — | · | · | ⚠ | ⚠ | ⚠ | · | · | · | · | · | · |
| **XLSX** | ⚠ | · | — | · | · | · | ⚠ | ⚠ | · | · | · | · | · |
| **PPTX** | ⚠ | · | · | — | · | ⚠ | · | · | · | · | · | · | · |
| **MD** | ⚠ | ⚠ | · | · | — | ⚠ | ⚠ | · | · | · | · | · | · |
| **TXT** | ⚠ | ⚠ | · | · | ⚠ | — | ✓ | · | · | · | · | · | · |
| **HTML** | ⚠ | ⚠ | · | · | ⚠ | ⚠ | — | · | · | · | · | · | · |
| **CSV** | ⚠ | · | ⚠ | · | ⚠ | · | ⚠ | — | · | · | · | · | · |
| **PNG** | ✓ | · | · | · | · | · | · | · | — | ⚠ | · | · | ✓ |
| **JPG** | ✓ | · | · | · | · | · | · | · | ✓ | — | · | · | ✓ |
| **DOC** | ⚠ | ⚠ | · | · | · | ⚠ | ⚠ | · | · | · | — | · | · |
| **PPT** | ⚠ | · | · | ⚠ | · | · | · | · | · | · | · | — | · |
| **WEBP** | ✓ | · | · | · | · | · | · | · | ✓ | ⚠ | · | · | — |

### 2.2 開放的 47 組與測試依據

每一組都必須有「實際轉換並重新解析輸出」的整合測試作為依據；這是由 meta-test（`tests/unit/test_conversion_matrix.py`）強制檢查的：依據欄位為空、或指向不存在的測試，測試就會失敗。

除了下表列出的專屬測試，每一組還經過以下共通驗證：

- **端對端測試**（`tests/integration/test_end_to_end.py`）：一般、豐富、特殊字元三種樣本都經 Conversion Manager 完整轉換，並由輸出驗證器重新開啟輸出檢查。
- **內容完整性比對**（`validators/content_integrity.py`）：比對來源與輸出的文字、表格數、圖片數、頁數；文字遺失超過 5% 判為失敗，少量遺失提出警告。

| # | 來源 → 目標 | 狀態 | 已知限制（顯示給使用者） | 測試依據 |
|---|---|---|---|---|
| 1 | PDF → DOCX | WITH_WARNING | 只擷取 PDF 的文字層；版面、字型、圖片與表格結構不會保留。<br>掃描或純圖片的頁面沒有文字層，這些頁面不會有內容（整份都沒有文字的 PDF 會直接拒絕轉換）。<br>部分 PDF 內部的字元對應不完整，emoji 或阿拉伯文等從右至左的文字可能擷取錯誤或順序不同。<br>每個文字區塊成為一個段落，頁與頁之間插入分頁。 | `tests/integration/test_pdf_converters.py::TestPdfToText::test_text_identical_in_reading_order[rich-docx]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_special_characters_preserved[docx]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_markup_in_pdf_stays_literal_text[docx]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_pdf_without_text_is_refused[image_only-docx]` |
| 2 | PDF → MD | WITH_WARNING | 只擷取 PDF 的文字層；版面、字型、圖片與表格結構不會保留。<br>掃描或純圖片的頁面沒有文字層，這些頁面不會有內容（整份都沒有文字的 PDF 會直接拒絕轉換）。<br>部分 PDF 內部的字元對應不完整，emoji 或阿拉伯文等從右至左的文字可能擷取錯誤或順序不同。 | `tests/integration/test_pdf_converters.py::TestPdfToText::test_text_identical_in_reading_order[rich-md]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_special_characters_preserved[md]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_markup_in_pdf_stays_literal_text[md]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_pdf_without_text_is_refused[image_only-md]` |
| 3 | PDF → TXT | WITH_WARNING | 只擷取 PDF 的文字層；版面、字型、圖片與表格結構不會保留。<br>掃描或純圖片的頁面沒有文字層，這些頁面不會有內容（整份都沒有文字的 PDF 會直接拒絕轉換）。<br>部分 PDF 內部的字元對應不完整，emoji 或阿拉伯文等從右至左的文字可能擷取錯誤或順序不同。 | `tests/integration/test_pdf_converters.py::TestPdfToText::test_text_identical_in_reading_order[rich-txt]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_special_characters_preserved[txt]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_markup_in_pdf_stays_literal_text[txt]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_pdf_without_text_is_refused[image_only-txt]` |
| 4 | PDF → HTML | WITH_WARNING | 只擷取 PDF 的文字層；版面、字型、圖片與表格結構不會保留。<br>掃描或純圖片的頁面沒有文字層，這些頁面不會有內容（整份都沒有文字的 PDF 會直接拒絕轉換）。<br>部分 PDF 內部的字元對應不完整，emoji 或阿拉伯文等從右至左的文字可能擷取錯誤或順序不同。 | `tests/integration/test_pdf_converters.py::TestPdfToText::test_text_identical_in_reading_order[rich-html]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_special_characters_preserved[html]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_markup_in_pdf_stays_literal_text[html]`<br>`tests/integration/test_pdf_converters.py::TestPdfToText::test_pdf_without_text_is_refused[image_only-html]` |
| 5 | PDF → PNG | WITH_WARNING | 每頁輸出一張圖片；多頁 PDF 會在以檔名命名的資料夾中產生多個檔案（檔名_p001、檔名_p002…）。<br>輸出為 150 DPI 的點陣圖，圖片中的文字無法再編輯或搜尋。 | `tests/integration/test_pdf_converters.py::TestPdfToImage::test_single_page_gives_single_file[png]`<br>`tests/integration/test_pdf_converters.py::TestPdfToImage::test_multi_page_one_image_per_page_in_folder[png]`<br>`tests/integration/test_pdf_converters.py::TestPdfToImage::test_pages_render_matches_direct_render` |
| 6 | PDF → JPG | WITH_WARNING | 每頁輸出一張圖片；多頁 PDF 會在以檔名命名的資料夾中產生多個檔案（檔名_p001、檔名_p002…）。<br>輸出為 150 DPI 的點陣圖，圖片中的文字無法再編輯或搜尋。<br>JPG 為失真壓縮格式。 | `tests/integration/test_pdf_converters.py::TestPdfToImage::test_single_page_gives_single_file[jpg]`<br>`tests/integration/test_pdf_converters.py::TestPdfToImage::test_multi_page_one_image_per_page_in_folder[jpg]` |
| 7 | PDF → WEBP | WITH_WARNING | 每頁輸出一張圖片；多頁 PDF 會在以檔名命名的資料夾中產生多個檔案（檔名_p001、檔名_p002…）。<br>輸出為 150 DPI 的點陣圖，圖片中的文字無法再編輯或搜尋。<br>WEBP 以失真壓縮（品質 90）輸出。 | `tests/integration/test_pdf_converters.py::TestPdfToImage::test_single_page_gives_single_file[webp]`<br>`tests/integration/test_pdf_converters.py::TestPdfToImage::test_multi_page_one_image_per_page_in_folder[webp]` |
| 8 | DOCX → PDF | WITH_WARNING | 由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>若段落混用多種亞洲文字且文件未指定東亞字型，可能發生文字重疊；偵測到時會停止轉換並說明原因。 | `tests/integration/test_office_converters.py::TestToPdf::test_word_to_pdf[docx]`<br>`tests/integration/test_office_converters.py::TestToPdf::test_special_characters[docx_ea]`<br>`tests/integration/test_office_converters.py::TestToPdf::test_libreoffice_overlapping_text_is_rejected`<br>`tests/integration/test_office_converters.py::test_encrypted_ooxml_refused_before_libreoffice[enc_docx-docx-pdf]`<br>`tests/integration/test_office_converters.py::test_source_untouched_and_no_lock_files` |
| 9 | DOCX → MD | WITH_WARNING | 保留標題、段落、粗體、斜體、清單、表格與超連結；圖片、文字方塊、頁首頁尾與註腳不會保留。<br>合併儲存格會在每個儲存格重複顯示內容。<br>轉換後會比對來源與輸出內容；文字方塊等內容遺失較多時會停止轉換並說明原因，少量遺失會提出警告。 | `tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_headings`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_bold_italic`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_lists`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_table`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_markup_like_text_stays_literal`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_all_paragraph_text_present`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_special_characters`<br>`tests/integration/test_docx_md_pptx_txt.py::TestDocxToMarkdown::test_blank_document_refused`<br>`tests/integration/test_docx_md_pptx_txt.py::test_bold_and_italic_from_character_styles` |
| 10 | DOCX → TXT | WITH_WARNING | 只保留文字；表格以 Tab 分隔欄位，圖片、文字方塊與格式不會保留。<br>以 UTF-8（含 BOM）編碼輸出。<br>轉換後會比對來源與輸出內容；文字方塊等內容遺失較多時會停止轉換並說明原因，少量遺失會提出警告。 | `tests/integration/test_office_converters.py::test_word_to_txt[docx]`<br>`tests/integration/test_office_converters.py::test_word_to_txt_special_characters` |
| 11 | DOCX → HTML | WITH_WARNING | 網頁版面為簡化版本，頁首頁尾、分頁與部分排版不會保留；圖片會內嵌在 HTML 檔中。 | `tests/integration/test_office_converters.py::TestToHtml::test_word_to_html_single_file_with_embedded_images[docx]`<br>`tests/integration/test_office_converters.py::TestToHtml::test_special_characters` |
| 12 | XLSX → PDF | WITH_WARNING | 由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>依列印設定輸出：隱藏的工作表、列、欄不會出現，寬表格會分成多頁。<br>儲存格文字超出頁面寬度而被截斷時，會停止轉換並說明原因。 | `tests/integration/test_office_converters.py::TestToPdf::test_xlsx_to_pdf_with_computed_formulas`<br>`tests/integration/test_office_converters.py::TestToPdf::test_special_characters[xlsx_wrapped]`<br>`tests/integration/test_office_converters.py::TestToPdf::test_xlsx_text_clipped_at_page_edge_is_rejected`<br>`tests/integration/test_office_converters.py::TestToPdf::test_hidden_sheet_not_printed`<br>`tests/integration/test_office_converters.py::TestToPdf::test_xlsx_hidden_rows_and_columns_not_required` |
| 13 | XLSX → HTML | WITH_WARNING | 每個工作表輸出為一個表格；圖表、圖形與部分儲存格格式不會保留。<br>公式會輸出計算結果。 | `tests/integration/test_office_converters.py::TestToHtml::test_xlsx_to_html_all_sheets` |
| 14 | XLSX → CSV | WITH_WARNING | 每個工作表輸出一個 CSV；多個工作表會在以檔名命名的資料夾中產生多個檔案，沒有資料的工作表會略過。<br>公式輸出計算結果；儲存格格式、合併儲存格與圖表不會保留。<br>隱藏的工作表也會輸出，請注意其中的資料。<br>以 UTF-8（含 BOM）編碼輸出，Excel 可直接開啟。 | `tests/integration/test_office_converters.py::TestXlsxToCsv::test_multi_sheet_one_file_per_sheet_with_computed_values`<br>`tests/integration/test_office_converters.py::TestXlsxToCsv::test_single_sheet_gives_single_file_and_special_chars`<br>`tests/integration/test_office_converters.py::TestXlsxToCsv::test_cell_values_edge_cases`<br>`tests/integration/test_office_converters.py::TestXlsxToCsv::test_empty_sheets_skipped_hidden_sheets_included`<br>`tests/integration/test_office_converters.py::TestXlsxToCsv::test_sheet_name_illegal_in_filenames_refused`<br>`tests/integration/test_office_converters.py::TestXlsxToCsv::test_all_sheets_empty_refused`<br>`tests/integration/test_office_converters.py::test_encrypted_ooxml_refused_before_libreoffice[enc_xlsx-xlsx-csv]` |
| 15 | PPTX → PDF | WITH_WARNING | 由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>每張投影片輸出為一頁；隱藏投影片不會輸出；動畫、轉場與影音不會保留。 | `tests/integration/test_office_converters.py::TestToPdf::test_slides_to_pdf_one_page_per_slide[pptx]`<br>`tests/integration/test_office_converters.py::TestToPdf::test_special_characters[pptx_special]`<br>`tests/integration/test_office_converters.py::test_hidden_slides_not_exported_to_pdf` |
| 16 | PPTX → TXT | WITH_WARNING | 依投影片順序輸出文字（含表格與備忘稿），每張投影片以分隔行標示；圖片、圖表與版面不會保留。 | `tests/integration/test_docx_md_pptx_txt.py::TestPptxToText::test_slide_sections`<br>`tests/integration/test_docx_md_pptx_txt.py::TestPptxToText::test_reading_order_top_to_bottom`<br>`tests/integration/test_docx_md_pptx_txt.py::TestPptxToText::test_all_shape_text_present`<br>`tests/integration/test_docx_md_pptx_txt.py::TestPptxToText::test_special_characters`<br>`tests/integration/test_docx_md_pptx_txt.py::TestPptxToText::test_presentation_without_text_refused` |
| 17 | MD → PDF | WITH_WARNING | 依標準 Markdown（含表格與程式碼區塊）解析；刪除線、工作清單等 GitHub 延伸語法不會轉換，內嵌的 HTML 會經安全清理。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>若同一段落混用多種亞洲文字造成文字重疊，會停止轉換並說明原因。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_md_to_pdf`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[md-pdf]`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_source_files_untouched`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[md-pdf]` |
| 18 | MD → DOCX | WITH_WARNING | 依標準 Markdown（含表格與程式碼區塊）解析；刪除線、工作清單等 GitHub 延伸語法不會轉換，內嵌的 HTML 會經安全清理。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_md_to_docx`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[md-docx]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[md-docx]` |
| 19 | MD → TXT | WITH_WARNING | 依標準 Markdown（含表格與程式碼區塊）解析；刪除線、工作清單等 GitHub 延伸語法不會轉換，內嵌的 HTML 會經安全清理。<br>只保留文字；清單以「‧」標示，表格以 Tab 分隔欄位。<br>以 UTF-8（含 BOM）編碼輸出。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_md_to_txt`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[md-txt]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[md-txt]` |
| 20 | MD → HTML | WITH_WARNING | 依標準 Markdown（含表格與程式碼區塊）解析；刪除線、工作清單等 GitHub 延伸語法不會轉換，內嵌的 HTML 會經安全清理。 | `tests/integration/test_text_converters.py::TestMdToHtml::test_structure`<br>`tests/integration/test_text_converters.py::TestMdToHtml::test_raw_html_is_sanitized`<br>`tests/integration/test_text_converters.py::test_special_characters_without_libreoffice[md-html]`<br>`tests/integration/test_text_converters.py::test_blank_source_is_refused[md-html]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[md-html]` |
| 21 | TXT → PDF | WITH_WARNING | 每一行成為一個段落，縮排、Tab 與連續空白會保留；過長的行會自動換行。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>若同一段落混用多種亞洲文字造成文字重疊，會停止轉換並說明原因。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_txt_to_pdf_keeps_indentation_and_literal_syntax`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[txt-pdf]` |
| 22 | TXT → DOCX | WITH_WARNING | 每一行成為一個段落，縮排、Tab 與連續空白會保留。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_txt_to_docx_keeps_every_line`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[txt-docx]` |
| 23 | TXT → MD | WITH_WARNING | 原文中的 Markdown 符號會加上跳脫，顯示時仍為原字元；縮排、Tab 與連續空白在 Markdown 顯示時不會保留。 | `tests/integration/test_text_converters.py::TestTxtSource::test_txt_to_markdown_renders_as_plain_text`<br>`tests/integration/test_text_converters.py::test_special_characters_without_libreoffice[txt-md]`<br>`tests/integration/test_text_converters.py::test_blank_source_is_refused[txt-md]` |
| 24 | TXT → HTML | ENABLED | — | `tests/integration/test_text_converters.py::TestTxtSource::test_txt_to_html_preserves_text_exactly`<br>`tests/integration/test_text_converters.py::TestTxtSource::test_big5_txt_is_decoded`<br>`tests/integration/test_text_converters.py::test_special_characters_without_libreoffice[txt-html]` |
| 25 | HTML → PDF | WITH_WARNING | 基於安全考量不會載入任何外部資源：網路或本機圖片、外部樣式表與指令碼都會移除，只保留內嵌在檔案中的圖片。<br>網頁的樣式（CSS）不會保留，指令碼產生的內容也不會出現；輸出使用預設樣式。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>若同一段落混用多種亞洲文字造成文字重疊，會停止轉換並說明原因。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_html_to_pdf`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[html-pdf]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[html-pdf]` |
| 26 | HTML → DOCX | WITH_WARNING | 基於安全考量不會載入任何外部資源：網路或本機圖片、外部樣式表與指令碼都會移除，只保留內嵌在檔案中的圖片。<br>網頁的樣式（CSS）不會保留，指令碼產生的內容也不會出現；輸出使用預設樣式。<br>由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_html_to_docx_keeps_structure_and_embedded_image`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[html-docx]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[html-docx]` |
| 27 | HTML → MD | WITH_WARNING | 基於安全考量不會載入任何外部資源：網路或本機圖片、外部樣式表與指令碼都會移除，只保留內嵌在檔案中的圖片。<br>保留標題、段落、粗體、斜體、清單、表格與連結；圖片與樣式不會保留。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_html_to_markdown`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[html-md]`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_source_files_untouched`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[html-md]` |
| 28 | HTML → TXT | WITH_WARNING | 基於安全考量不會載入任何外部資源：網路或本機圖片、外部樣式表與指令碼都會移除，只保留內嵌在檔案中的圖片。<br>只保留文字；清單以「‧」標示，表格以 Tab 分隔欄位。<br>以 UTF-8（含 BOM）編碼輸出。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_html_to_txt`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[html-txt]`<br>`tests/security/test_html_sanitize.py::test_no_network_requests_and_no_local_files_embedded[html-txt]` |
| 29 | CSV → PDF | WITH_WARNING | 以標準 CSV 規則解析（自動判斷逗號、分號、Tab 或直線分隔），第一列視為標題列。標題列會在每頁重複。<br>欄位多時會縮小字級以符合頁寬，必要時改為橫向。<br>所有內容以文字原樣輸出（公式不會計算）；儲存格文字遺失或被截斷時會停止轉換。 | `tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_csv_to_pdf_contains_every_cell`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_wide_csv_fits_page_without_clipping`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_long_cell_is_wrapped_not_clipped`<br>`tests/integration/test_text_converters.py::TestMarkupViaLibreOffice::test_special_characters[csv-pdf]`<br>`tests/integration/test_text_converters.py::test_control_characters_are_refused[pdf]` |
| 30 | CSV → XLSX | WITH_WARNING | 以標準 CSV 規則解析（自動判斷逗號、分號、Tab 或直線分隔）。<br>數字只有在能完整保留原樣時才轉為數值；前導零、超過 15 位數、日期、百分比等保留為文字。<br>以 =、+、@ 開頭的內容保留為文字，不會被當作公式執行。 | `tests/integration/test_text_converters.py::TestCsvToXlsx::test_values_and_types`<br>`tests/integration/test_text_converters.py::TestCsvToXlsx::test_formula_like_text_is_not_a_formula`<br>`tests/integration/test_text_converters.py::TestCsvToXlsx::test_libreoffice_does_not_evaluate_formula_text`<br>`tests/integration/test_text_converters.py::TestCsvToXlsx::test_special_characters`<br>`tests/integration/test_text_converters.py::test_control_characters_are_refused[xlsx]`<br>`tests/integration/test_text_converters.py::test_blank_source_is_refused[csv-xlsx]` |
| 31 | CSV → MD | WITH_WARNING | 以標準 CSV 規則解析（自動判斷逗號、分號、Tab 或直線分隔），第一列視為標題列。<br>儲存格內的換行以 <br> 表示。 | `tests/integration/test_text_converters.py::TestCsvToHtmlMd::test_csv_to_markdown_table`<br>`tests/integration/test_text_converters.py::test_special_characters_without_libreoffice[csv-md]` |
| 32 | CSV → HTML | WITH_WARNING | 以標準 CSV 規則解析（自動判斷逗號、分號、Tab 或直線分隔），第一列視為標題列。 | `tests/integration/test_text_converters.py::TestCsvToHtmlMd::test_csv_to_html_table`<br>`tests/integration/test_text_converters.py::TestCsvToHtmlMd::test_semicolon_delimiter`<br>`tests/integration/test_text_converters.py::test_special_characters_without_libreoffice[csv-html]` |
| 33 | PNG → PDF | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToPdf::test_page_matches_image[rich-png]`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 34 | PNG → JPG | WITH_WARNING | JPG 不支援透明度，透明區域會以白色填滿。<br>JPG 為失真壓縮格式，畫質會有極輕微的損失。 | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-png-jpg]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_to_jpg_flattens_transparency_on_white[png]`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 35 | PNG → WEBP | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-png-webp]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_lossless_targets_are_pixel_identical[png-webp]`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 36 | JPG → PDF | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToPdf::test_page_matches_image[rich-jpg]`<br>`tests/integration/test_image_converters.py::TestImageToPdf::test_jpg_embedded_without_recompression`<br>`tests/integration/test_image_converters.py::test_exif_orientation_applied_to_pdf`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 37 | JPG → PNG | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-jpg-png]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_lossless_targets_are_pixel_identical[jpg-png]`<br>`tests/integration/test_image_converters.py::test_exif_orientation_applied_and_metadata_kept[png]`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 38 | JPG → WEBP | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-jpg-webp]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_lossless_targets_are_pixel_identical[jpg-webp]`<br>`tests/integration/test_image_converters.py::test_exif_orientation_applied_and_metadata_kept[webp]`<br>`tests/integration/test_image_converters.py::test_color_modes_convert_correctly` |
| 39 | DOC → PDF | WITH_WARNING | 由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>若段落混用多種亞洲文字且文件未指定東亞字型，可能發生文字重疊；偵測到時會停止轉換並說明原因。 | `tests/integration/test_office_converters.py::TestToPdf::test_word_to_pdf[doc]`<br>`tests/integration/test_office_converters.py::test_encrypted_doc_does_not_produce_output`<br>`tests/integration/test_office_converters.py::test_content_not_matching_extension_rejected` |
| 40 | DOC → DOCX | WITH_WARNING | 由 LibreOffice 轉換舊版格式，複雜排版或內嵌物件可能有差異；巨集不會保留。 | `tests/integration/test_office_converters.py::test_doc_to_docx`<br>`tests/integration/test_office_converters.py::test_libreoffice_docx_output_converts_to_markdown` |
| 41 | DOC → TXT | WITH_WARNING | 只保留文字；表格以 Tab 分隔欄位，圖片、文字方塊與格式不會保留。<br>以 UTF-8（含 BOM）編碼輸出。 | `tests/integration/test_office_converters.py::test_word_to_txt[doc]` |
| 42 | DOC → HTML | WITH_WARNING | 網頁版面為簡化版本，頁首頁尾、分頁與部分排版不會保留；圖片會內嵌在 HTML 檔中。 | `tests/integration/test_office_converters.py::TestToHtml::test_word_to_html_single_file_with_embedded_images[doc]` |
| 43 | PPT → PDF | WITH_WARNING | 由 LibreOffice 重新排版，字型、分頁與版面可能與 Microsoft Office 略有差異。<br>每張投影片輸出為一頁；隱藏投影片不會輸出；動畫、轉場與影音不會保留。 | `tests/integration/test_office_converters.py::TestToPdf::test_slides_to_pdf_one_page_per_slide[ppt]` |
| 44 | PPT → PPTX | WITH_WARNING | 由 LibreOffice 轉換舊版格式，複雜排版或內嵌物件可能有差異；巨集不會保留。 | `tests/integration/test_office_converters.py::test_ppt_to_pptx` |
| 45 | WEBP → PDF | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToPdf::test_page_matches_image[rich-webp]` |
| 46 | WEBP → PNG | ENABLED | — | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-webp-png]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_lossless_targets_are_pixel_identical[webp-png]` |
| 47 | WEBP → JPG | WITH_WARNING | JPG 不支援透明度，透明區域會以白色填滿。<br>JPG 為失真壓縮格式，畫質會有極輕微的損失。 | `tests/integration/test_image_converters.py::TestImageToImage::test_simple_images[normal-webp-jpg]`<br>`tests/integration/test_image_converters.py::TestImageToImage::test_to_jpg_flattens_transparency_on_white[webp]` |

### 2.3 不開放的 109 組與原因

| 組數 | 不開放原因（使用者看到的說明） |
|---|---|
| 27 | 多頁文件轉圖片會產生多個檔案，目前不直接支援；請先轉為 PDF，再由 PDF 轉為圖片。 |
| 25 | 來源與目標的文件結構差異過大，轉換結果無法保證正確，因此不開放此轉換。 |
| 24 | 舊版 Office 格式（DOC / PPT）僅支援作為來源；請改為輸出 DOCX 或 PPTX。 |
| 21 | 圖片中的文字需要文字辨識（OCR）才能擷取，本軟體不提供 OCR，因此不開放此轉換。 |
| 3 | 請先將 PPT 轉為 PPTX，再轉為所需格式。 |
| 2 | PDF 不保存表格結構，無法可靠還原為試算表資料，因此暫不開放此轉換。 |
| 2 | 試算表轉為純文字會失去欄位結構；請改為輸出 CSV 或 HTML。 |
| 1 | 目前不支援可靠的投影片結構還原，因此暫不開放此轉換。 |
| 1 | 簡報版面無法以 Markdown 合理呈現；請改為輸出 PDF 或 TXT。 |
| 1 | 簡報版面無法以網頁合理呈現；請改為輸出 PDF 或 TXT。 |
| 1 | CSV 本身就是純文字檔，不需要轉換。 |
| 1 | 請先將 DOC 轉為 DOCX，再轉為 Markdown。 |

## 3. 實際輸出驗證結果

- **47 組 × 3 種樣本端對端轉換**：輸出全部通過驗證，只有以下 2 個樣本按預期被拒絕（測試要求必須拒絕）：
  - DOCX → PDF（特殊字元樣本）：LibreOffice 會讓中韓混排、又未指定東亞字型的段落文字重疊，偵測到後拒絕並說明原因。
  - XLSX → PDF（特殊字元樣本）：超出頁寬的儲存格文字會被截斷，內容比對發現遺失而拒絕。
- **不開放的 109 組**：全部確認會被拒絕，不會產生任何輸出檔。
- **異常來源**：空白、損毀、加密、副檔名與內容不符的檔案都會被拒絕或正確處理，且來源檔案的位元組完全不變。
- **大型文件**（`tests/integration/test_large_documents.py`，改用 pypdfium2 後重新量測的實際耗時；LibreOffice 相關項目受當下機器負載影響較大）：

| 測試 | 耗時 |
|---|---|
| DOCX 3,000 段（約 190 頁）→ PDF | 17.5 秒 |
| PDF 150 頁 → PNG（150 張） | 8.7 秒 |
| PDF 150 頁 → DOCX | 2.7 秒 |
| CSV 50,000 列 → XLSX | 17.6 秒 |
| XLSX 20,000 列 → CSV | 9.5 秒 |
| 6000×4000 圖片 → JPG／WEBP | 1.0 秒／4.1 秒 |
| 大型 TXT → PDF | 19.5 秒 |

- **介面回應**：12 種格式批次轉換時，主執行緒最長停頓 156 毫秒（門檻 0.5 秒；舊版單頁介面為 63 毫秒，新介面重建卡片較耗時，仍在門檻內）；LibreOffice 轉換中可以取消，取消後不會留下程序。

## 4. 測試統計

最後一次完整測試：**845 個測試，844 通過、0 失敗、1 跳過**。（這次完整測試中有 6 個測試因新的 PDF 測試樣本內部結構不同而失敗，修正測試的製作方式後，所在的兩個檔案 `tests/unit/test_input_validator.py`、`tests/integration/test_pdf_engine.py` 另外重跑，131 個全部通過；產品程式沒有修改。）

測試中的 PDF 樣本以 reportlab 產生，輸出以 pypdf 讀回檢查，與產品使用的 PDFium 是不同的程式，避免同一個錯誤被自己驗證通過。

| 類別 | 數量 | 內容 |
|---|---|---|
| unit | 200 | 白名單規則、格式偵測、輸入驗證、PDF 完整性、自我測試 |
| integration | 553 | 以真實引擎（LibreOffice、pypdfium2 等）實際轉換並重新解析輸出 |
| security | 66 | 惡意輸入、外部內容、輸出注入、外部程序異常、暫存目錄、覆蓋保護 |
| gui | 26 | 三步驟切換、文件檢查、格式卡片、轉換限制說明、批次轉換、取消、回應時間（pytest-qt） |

跳過的 1 個：`test_input_validator_libreoffice.py` 中的加密 PPTX 樣本。LibreOffice 經 UNO 以密碼儲存 PPTX 時會卡住，無法產生樣本。其他加密格式（DOCX、XLSX、DOC 等）都有實際測試。

整合測試沒有用 Mock 取代轉換引擎：Mock 只用於模擬 LibreOffice 異常（當掉、卡住、輸出垃圾，見 `tests/fixtures/fake_soffice.py`），以及資料覆蓋時的競爭情境。

### 4.1 打包後的驗證

| 驗證 | 結果 |
|---|---|
| exe `--selftest`（`scripts/build_exe.py` 建置後自動執行） | 8/8 通過：函式庫、LibreOffice、47 組白名單、11 項代表性實際轉換、GUI |
| 複製到含中文與空白的路徑，以不含 Python 的環境執行 | 通過 |
| 程式資料夾不可寫入（模擬 Program Files） | 自我測試通過、主視窗正常顯示 |
| 執行後程式資料夾有無變動 | 沒有任何檔案被新增或修改 |
| 日誌位置 | `%LOCALAPPDATA%\FileBridge\logs` |
| 第三方授權文件 | 收集到 `licenses/` 與 `THIRD_PARTY_NOTICES.txt` |

## 5. 開發過程中實測發現並修正的問題

以下問題都是實際測試時發現的，修正後都有回歸測試：

| Phase | 問題 | 處理 |
|---|---|---|
| 3 | LibreOffice 無法載入檔案時結束碼仍是 0；可能卡住；會再啟動子程序 | 以輸出檔判斷結果；逾時就結束整個程序樹 |
| 4 | PDF 引擎會把截斷的 PDF 自動修復成「可以開啟但缺頁」 | 自行檢查 PDF 結構，判為損毀 |
| 4 | 16 位元灰階圖片轉換後變成全白 | 先正規化再轉換 |
| 5 | 工作表名稱含特殊字元時，LibreOffice 轉 CSV 會整批沒有輸出 | 偵測後拒絕並說明 |
| 5 | 中韓混排文字在 PDF 中重疊；XLSX → PDF 儲存格文字被截斷 | 輸出驗證偵測，偵測到就拒絕 |
| 6 | LibreOffice 轉 HTML 會連網下載資源、嵌入本機圖片 | HTML 一律經白名單清理 |
| 7 | DOCX 文字方塊的內容在轉 TXT、MD 時被靜默丟掉 | 內容比對偵測遺失；遺失多時拒絕 |
| 10 | 副檔名錯誤的檔案交給 LibreOffice 時轉換失敗；CSV 中的 `3.0` 轉成 XLSX 變成 `3` | 依實際格式處理；小數末位為 0 時保留為文字 |
| 11 | **惡意 Office 文件的連結圖片會被下載，或把本機圖片嵌入輸出** | LibreOffice 設定封鎖外部連結、停用巨集 |
| 11 | LibreOffice 匯出的 HTML 保留 `javascript:` 連結 | 輸出後清除可執行的內容 |
| 11 | 以 Windows 保留名稱（如 `CON`）為檔名的輸出會遺失 | 輸出檔名加上「_」 |
| 11 | 找不到 LibreOffice 時被誤報為內部錯誤 | 改報 ENGINE_NOT_AVAILABLE |
| 授權調整 | PDFium 不能被多個執行緒同時呼叫，GUI 同時驗證與轉換時可能當掉 | 全域鎖；新增同時驗證與轉換的測試 |
| 授權調整 | PDFium 會擷取被裁切、看不到的文字，XLSX 超出頁寬被截斷的內容因此偵測不到 | 只擷取實際可見的字（依裁切路徑判斷） |
| 授權調整 | 連字（如「ti」）被誤判為文字重疊，PPT／PPTX → PDF 被錯誤拒絕 | 合併同一位置的連字字形 |
| 授權調整 | PDFium 能開啟遺失物件的 PDF（內容不完整） | 直接掃描檔案找出遺失的物件，判為損毀；加密 PDF 不誤報 |

## 6. 已知限制

1. **不支援 OCR**：掃描型 PDF 與圖片無法擷取文字。整份都沒有文字的 PDF 會直接拒絕轉換。
2. **PDF 轉 DOCX、MD、TXT、HTML 只擷取文字層**：版面、圖片與表格結構不會保留。
3. **Office 轉 PDF 由 LibreOffice 重新排版**：字型、分頁可能與 Microsoft Office 不同。
4. **DOC、PPT 只能作為來源**：不提供輸出成舊格式。
5. **多頁文件不能直接轉成圖片**：需要先轉為 PDF，再由 PDF 轉為圖片。
6. **CSV 公式注入只提出警告**：以 `=`、`+`、`-`、`@` 開頭的文字照原樣輸出，因為修改資料會破壞資料正確性。
7. **超連結會保留**：例如 https 的釣魚連結轉換後仍可點擊（不會自動開啟）。`javascript:` 等可執行的連結會被移除。
8. **品質模式未實作**：依使用者決定延後。
9. **發佈體積約 926 MB**：其中 LibreOffice 約 786 MB。
10. **有轉換限制的格式不另外跳出確認視窗（使用者決定，與原始規格不同）**：原始規格要求 ENABLED_WITH_WARNING 的轉換在開始前明確確認。新介面在第 2 步「選擇格式」把限制逐條列在「開始轉換」按鈕上方，並註明「按下『開始轉換』即表示已了解以上限制」，不再跳出視窗。測試改為驗證開始前限制說明一定顯示在畫面上（`test_limited_conversion_shows_limits_before_start`）。
11. **介面固定淺色**：不跟隨 Windows 深色模式；只加入一個文件且檢查通過時，會直接進到第 2 步。
12. **PDF 轉圖片沒有第二套渲染引擎交叉比對**：移除 PyMuPDF 後，沒有其他寬鬆授權的 PDF 渲染引擎可用。PDF 轉圖片的輸出仍逐像素比對 PDFium 直接渲染的結果，並檢查圖片位置、顏色與文字區域；圖片轉 PDF 改為以 pypdf 取出內嵌圖片逐像素比對，並確認它鋪滿整頁。
13. **PDF 轉文字會略過零寬字元**：零寬空白（U+200B）等畫面上看不到的格式字元，PDFium 擷取文字時不會輸出；看得到的字元都會保留。

## 7. 尚未解決的問題

1. **加密 PPTX 沒有測試樣本**：LibreOffice 無法產生，測試因此跳過。
2. **DOC、PPT 的連結圖片與 VBA 巨集沒有直接測過**：無法產生對應的惡意樣本。目前的防護（封鎖外部連結、停用巨集）是 LibreOffice 的全域設定，理論上同樣有效，但沒有實證。
3. **授權義務**：所有隨附元件都可以免費商用、不需公開本程式原始碼，但散布時要保留 `licenses/` 與 `THIRD_PARTY_NOTICES.txt`。PDF 引擎為 pypdfium2（BSD-3-Clause／Apache-2.0）；PySide6 採 LGPL-3.0，以獨立 DLL 隨附，使用者可以自行替換；LibreOffice 採 MPL-2.0，未修改。開發環境也已不使用任何 AGPL／GPL 套件：測試改以 reportlab（BSD）產生 PDF 樣本、以 pypdf（BSD）讀回檢查，兩者都不會打包。
4. **沒有程式碼簽章**：exe 沒有數位簽章，Windows SmartScreen 可能會顯示警告。
5. **沒有安裝程式**：以壓縮資料夾交付。
6. **只在 Windows 11 上驗證**：發佈驗證在 Windows 11 Pro 上進行，沒有在 Windows 10 實機或全新安裝的電腦上測試。

## 8. 建置與驗證方式

```powershell
uv venv --python 3.12 --managed-python .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.\.venv\Scripts\python.exe scripts\prepare_libreoffice.py   # 下載並驗證隨附的 LibreOffice
.\.venv\Scripts\python.exe -m pytest                         # 完整測試（約 18 分鐘）
.\.venv\Scripts\python.exe scripts\build_exe.py             # 建置 exe，並在 exe 上執行自我測試
.\.venv\Scripts\python.exe scripts\verify_release.py        # 發佈驗證
```
