"""轉換器註冊入口：所有轉換器在此集中註冊，註冊順序即優先順序。"""
from __future__ import annotations

from universal_converter.core.base_converter import BaseConverter
from universal_converter.core.conversion_registry import ConversionRegistry, engines_from_environment
from universal_converter.utils.environment import EnvironmentReport


def all_converters() -> list[BaseConverter]:
    # 延後匯入：缺少某個套件時不影響其他轉換器與白名單建立
    from universal_converter.converters.image_converter import ImageConverter, ImageToPdfConverter
    from universal_converter.converters.office_converter import (
        DocxToMarkdownConverter, LibreOfficeConverter, PptxToTextConverter, XlsxToCsvConverter,
    )
    from universal_converter.converters.pdf_converter import (
        PdfTextConverter, PdfToDocxConverter, PdfToImageConverter,
    )
    from universal_converter.converters.text_converter import (
        CsvToPdfConverter, CsvToXlsxConverter, MarkupViaLibreOfficeConverter, TextMarkupConverter,
    )
    return [
        PdfToImageConverter(), PdfTextConverter(), PdfToDocxConverter(),
        ImageConverter(), ImageToPdfConverter(),
        LibreOfficeConverter(), XlsxToCsvConverter(), DocxToMarkdownConverter(), PptxToTextConverter(),
        TextMarkupConverter(), MarkupViaLibreOfficeConverter(), CsvToXlsxConverter(), CsvToPdfConverter(),
    ]


def build_registry(report: EnvironmentReport) -> ConversionRegistry:
    return ConversionRegistry(engines_from_environment(report), all_converters())
