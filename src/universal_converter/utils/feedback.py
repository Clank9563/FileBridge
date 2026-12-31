"""意見回饋：組出預先填好的 GitHub Issue 網址，由使用者在瀏覽器確認後自行送出。

程式不內嵌任何 GitHub token，也不在背景傳送資料。
隱私：只附上版本與環境資訊；不附檔名、路徑、文件內容或錯誤訊息
（錯誤訊息可能引用文件中的文字），需要時由使用者自行補充。
"""
from __future__ import annotations

import platform
from urllib.parse import quote, urlencode

from universal_converter.config.paths import APP_NAME, APP_VERSION
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat

ISSUES_URL = "https://github.com/Clank9563/FileBridge/issues/new"

PRIVACY_NOTE = "> 為保護隱私，這份回報沒有自動附上檔名、檔案路徑或文件內容。如需補充，請自行決定要提供哪些資訊。"


def environment_lines(engines: set[Engine]) -> list[str]:
    from universal_converter.engines.pdf_engine import library_version
    lo = "可用" if Engine.LIBREOFFICE in engines else "不可用"
    return [
        f"- {APP_NAME} 版本：{APP_VERSION}",
        f"- 作業系統：{platform.platform()}",
        f"- PDF 引擎：{library_version()}",
        f"- LibreOffice：{lo}",
    ]


def _url(title: str, body: str) -> str:
    return f"{ISSUES_URL}?{urlencode({'title': title, 'body': body}, quote_via=quote)}"


def feedback_url(engines: set[Engine]) -> str:
    body = "\n".join([
        "## 問題或建議", "（請描述遇到的問題，或想要的功能）", "",
        "## 重現步驟（如果是問題）", "1. ", "2. ", "",
        "## 環境", *environment_lines(engines), "", PRIVACY_NOTE,
    ])
    return _url(f"[意見回饋] {APP_NAME} {APP_VERSION}", body)


def failure_report_url(engines: set[Engine], source: DocFormat, target: DocFormat, task_id: str,
                       error_code: str, validation_status: str) -> str:
    conversion = f"{source.value.upper()} → {target.value.upper()}"
    body = "\n".join([
        "## 轉換失敗",
        f"- 轉換：{conversion}",
        f"- 錯誤代碼：{error_code}",
        f"- 輸出驗證：{validation_status}",
        f"- 任務識別碼：{task_id}", "",
        "## 補充說明", "（例如：文件大概的內容與版面、是否每次都失敗）", "",
        "## 環境", *environment_lines(engines), "", PRIVACY_NOTE,
    ])
    return _url(f"[轉換失敗] {conversion}：{error_code}", body)
