"""轉換器統一介面。

每個轉換器宣告自己實作的轉換組合與所需引擎；是否開放給使用者由 ConversionRegistry 決定，
轉換器本身不能決定開放狀態。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat, ErrorCode
from universal_converter.models.errors import ConverterError
from universal_converter.validators.content_integrity import check_integrity
from universal_converter.validators.output_validator import check_output


class BaseConverter(ABC):
    #: 轉換器識別名稱
    name: str = ""
    #: 所需引擎；任一不可用時，此轉換器的所有組合皆為 DISABLED
    engines: tuple[Engine, ...] = ()

    @abstractmethod
    def get_capabilities(self) -> set[tuple[DocFormat, DocFormat]]:
        """回傳已實作的 (來源, 目標) 組合。"""

    def can_convert(self, source: DocFormat, target: DocFormat) -> bool:
        return (source, target) in self.get_capabilities()

    def get_warnings(self, source: DocFormat, target: DocFormat) -> list[str]:
        """轉換器層級的動態警告（例如依文件內容而定），預設無。"""
        return []

    @abstractmethod
    def validate_input(self, source_path: Path, source: DocFormat) -> None:
        """轉換前針對此轉換器的輸入檢查；不通過時拋出 ConverterError。"""

    @abstractmethod
    def convert(self, source_path: Path, output_path: Path,
                source: DocFormat, target: DocFormat) -> list[Path]:
        """執行轉換並回傳實際產生的檔案。

        output_path 為任務暫存目錄中的預定輸出檔；會產生多個檔案的轉換（例如多頁 PDF 轉圖片）
        改寫入以 output_path 主檔名命名的子資料夾。失敗時拋出 ConverterError。
        """

    def validate_output(self, outputs: list[Path], target: DocFormat) -> None:
        """重新以目標格式解析器開啟每個輸出檔；不通過時拋出 ConverterError。"""
        if not outputs:
            raise ConverterError(ErrorCode.VALIDATION_FAILED, "轉換沒有產生任何輸出檔案。")
        for path in outputs:
            check_output(path, target)

    def check_integrity(self, source_path: Path, source: DocFormat, outputs: list[Path],
                        target: DocFormat) -> list[str]:
        """比對來源與輸出內容，回傳品質警告；內容大量遺失或不完整時拋出 ConverterError。"""
        return check_integrity(source_path, source, outputs, target)
