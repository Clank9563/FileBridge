"""主視窗：三個步驟（新增文件 → 選擇格式 → 轉換與結果）切換的精靈式介面。

GUI 只透過 ConversionManager 執行驗證與轉換，且一律在背景執行緒進行。
狀態（文件清單、目標格式、轉換工作）集中在這裡；各頁面只負責顯示。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout,
)

from universal_converter.config.paths import APP_NAME, resource_dir
from universal_converter.core.conversion_manager import (
    ConversionManager, ConversionTask, TaskResult, new_task_id,
)
from universal_converter.core.conversion_registry import MSG_NO_FILES
from universal_converter.gui.pages.add_page import AddPage
from universal_converter.gui.pages.format_page import TILE_COLUMNS, FormatPage
from universal_converter.gui.pages.result_page import ResultPage
from universal_converter.gui.theme import STYLE, Backdrop
from universal_converter.gui.widgets.common import discard, label
from universal_converter.gui.widgets.file_row import FileRow
from universal_converter.gui.widgets.format_tile import FormatTile
from universal_converter.gui.widgets.result_card import ResultCard
from universal_converter.gui.widgets.step_bar import StepBar
from universal_converter.gui.workers.jobs import ConversionWorker, ValidationJob
from universal_converter.models.enums import CapabilityStatus, DocFormat, ErrorCode, TaskStatus, ValidationStatus
from universal_converter.models.errors import ConverterError
from universal_converter.models.formats import FORMATS, format_from_extension
from universal_converter.models.validation import InputValidationResult
from universal_converter.utils.feedback import failure_report_url, feedback_url

STEP_ADD, STEP_FORMAT, STEP_RESULT = 0, 1, 2

# 狀態一律「文字 + 顏色」，不只用顏色表示；tone 對應 theme.TONES
VALIDATION_LABELS = {
    None: ("檢查中…", "mut"),
    ValidationStatus.VALID: ("檢查通過", "ok"),
    ValidationStatus.VALID_WITH_WARNING: ("有警告", "warn"),
    ValidationStatus.INVALID: ("文件無效", "err"),
}
TASK_LABELS = {
    "pending": ("等待中", "mut"),
    "running": ("轉換中…", "mut"),
    TaskStatus.COMPLETED: ("成功", "ok"),
    TaskStatus.COMPLETED_WITH_WARNING: ("成功", "ok"),   # 注意事項列在卡片內
    TaskStatus.FAILED: ("失敗", "err"),
    TaskStatus.CANCELLED: ("已取消", "mut"),
}
OUTPUT_VALIDATION_LABELS = {
    ValidationStatus.VALID: "驗證通過",
    ValidationStatus.VALID_WITH_WARNING: "驗證通過",
    ValidationStatus.INVALID: "驗證未通過",
    ValidationStatus.INCOMPLETE: "輸出不完整",
    ValidationStatus.NOT_CHECKED: "未產生輸出",
}
HINT_SELECT = "請選擇要轉換成的格式。滑鼠移到格式上，可以查看說明。"
MSG_INVALID_IN_LIST = "清單中有無效或不支援的文件（紅色標示），請先移除。"


@dataclass
class FileEntry:
    key: int
    path: Path
    size: int
    validation: InputValidationResult | None = None

    @property
    def usable(self) -> bool:
        return self.validation is not None and self.validation.is_usable


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:,.1f} GB"


class MainWindow(QMainWindow):
    def __init__(self, manager: ConversionManager):
        super().__init__()
        self.manager = manager
        self.registry = manager.registry
        self.entries: dict[int, FileEntry] = {}
        self._next_key = 0
        self._jobs: dict[int, ValidationJob] = {}
        self._auto_advance = False   # 只加入一個文件時，檢查通過後直接進到第 2 步
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.worker: ConversionWorker | None = None
        self.tasks: list[ConversionTask] = []
        self.results: dict[int, TaskResult] = {}
        self.target: DocFormat | None = None
        self.file_rows: dict[int, FileRow] = {}
        self.format_tiles: dict[DocFormat, FormatTile] = {}
        self.result_cards: list[ResultCard] = []

        self.setWindowTitle(f"{APP_NAME} 文件轉換工具")
        self.setStyleSheet(STYLE)
        self.resize(1280, 860)
        self.setMinimumSize(1100, 760)
        self._build_ui()
        self.refresh()

    # ══ 介面建立 ══
    def _build_ui(self) -> None:
        root = Backdrop()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(32, 14, 32, 8)
        outer.setSpacing(16)

        head = QHBoxLayout()
        brand = QHBoxLayout()
        brand.setSpacing(12)
        logo = label()
        logo.setPixmap(QIcon(str(resource_dir() / "app.ico")).pixmap(38, 38))
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_NAME, "brandName"))
        names.addWidget(label("文件轉換工具・只開放經實際驗證的轉換", "brandSub"))
        brand.addLayout(names)
        brand.addStretch(1)
        head.addLayout(brand, 1)
        self.step_bar = StepBar()
        head.addWidget(self.step_bar)
        safe = label("🔒 原始檔案一律保留", "safe")
        safe.setToolTip("本程式不會修改、覆蓋或刪除原始文件；輸出檔名重複時會自動改名。")
        right = QHBoxLayout()
        right.setSpacing(8)
        right.addStretch(1)
        right.addWidget(safe)
        self.feedback_btn = QPushButton("💬 意見回饋")
        self.feedback_btn.setObjectName("pill")
        for w in (safe, self.feedback_btn):   # 右上角兩個膠囊同高
            w.setFixedHeight(32)
        self.feedback_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.feedback_btn.setToolTip("在瀏覽器開啟 GitHub 回報頁面；內容會先填好，確認後再自行送出。")
        self.feedback_btn.clicked.connect(
            lambda: self.open_url(feedback_url(self.registry.available_engines)))
        right.addWidget(self.feedback_btn)
        head.addLayout(right, 1)
        outer.addLayout(head)

        self.add_page, self.format_page, self.result_page = AddPage(), FormatPage(), ResultPage()
        self.stack = QStackedWidget()
        for page in (self.add_page, self.format_page, self.result_page):
            self.stack.addWidget(page)
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        # 第 1 步
        a = self.add_page
        self.drop_zone, self.clear_btn, self.next_btn = a.drop_zone, a.clear_btn, a.next_btn
        self.drop_zone.files_dropped.connect(self.add_files)
        self.clear_btn.clicked.connect(self.clear_files)
        self.next_btn.clicked.connect(lambda: self.go_to(STEP_FORMAT))
        # 第 2 步
        f = self.format_page
        self.batch_message, self.format_detail, self.start_hint = f.batch_message, f.format_detail, f.start_hint
        self.same_dir_radio, self.custom_dir_radio = f.same_dir_radio, f.custom_dir_radio
        self.out_dir_edit, self.browse_btn = f.out_dir_edit, f.browse_btn
        self.naming_combo, self.open_after_check, self.start_btn = f.naming_combo, f.open_after_check, f.start_btn
        f.back_btn.clicked.connect(lambda: self.go_to(STEP_ADD))
        f.edit_files_btn.clicked.connect(lambda: self.go_to(STEP_ADD))
        self.browse_btn.clicked.connect(self._browse_output_dir)
        self.same_dir_radio.toggled.connect(self.refresh_controls)
        self.out_dir_edit.textChanged.connect(self.refresh_controls)
        self.start_btn.clicked.connect(self.start_conversion)
        # 第 3 步
        r = self.result_page
        self.progress, self.summary_label, self.cancel_btn = r.progress, r.summary_label, r.cancel_btn
        r.again_btn.clicked.connect(lambda: self.go_to(STEP_FORMAT))
        r.new_batch_btn.clicked.connect(self.new_batch)
        self.cancel_btn.clicked.connect(self.cancel_conversion)

    # ══ 步驟切換 ══
    @property
    def current_step(self) -> int:
        return self.stack.currentIndex()

    def go_to(self, step: int) -> None:
        if self.is_running:
            return
        if step == STEP_FORMAT and self.add_block_reason():
            return
        self.stack.setCurrentIndex(step)
        self.step_bar.set_current(step)
        self.refresh()

    def new_batch(self) -> None:
        """轉換新的一批文件：清空清單，回到第 1 步。"""
        if self.is_running:
            return
        self.entries.clear()
        self.target = None
        self.go_to(STEP_ADD)

    # ══ 文件新增 / 移除 ══
    def add_files(self, paths: list[Path]) -> None:
        if self.is_running:
            return
        was_empty = not self.entries
        known = {e.path for e in self.entries.values()}
        skipped_dirs = skipped_dup = added = 0
        for raw in paths:
            path = Path(raw).resolve()
            if path.is_dir():
                skipped_dirs += 1
                continue
            if path in known:
                skipped_dup += 1
                continue
            known.add(path)
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            key = self._next_key
            self._next_key += 1
            self.entries[key] = FileEntry(key, path, size)
            self._submit_validation(key, path)
            added += 1
        self._auto_advance = was_empty and added == 1 and self.current_step == STEP_ADD
        notes = []
        if skipped_dup:
            notes.append(f"{skipped_dup} 個文件已在清單中，未重複加入")
        if skipped_dirs:
            notes.append(f"{skipped_dirs} 個資料夾未加入（請選擇文件）")
        if notes:
            self.statusBar().showMessage("；".join(notes), 8000)
        self.refresh()

    def _submit_validation(self, key: int, path: Path) -> None:
        job = ValidationJob(self.manager, key, path)
        job.setAutoDelete(False)   # 保留參考，直到結果送回 GUI 執行緒
        job.signals.done.connect(self._on_validated)
        self._jobs[key] = job
        self.pool.start(job)

    def _on_validated(self, key: int, result: InputValidationResult) -> None:
        self._jobs.pop(key, None)
        entry = self.entries.get(key)
        if entry is None or entry.path != result.path:   # 已被移除
            return
        entry.validation = result
        if self._auto_advance and not self._jobs:
            self._auto_advance = False
            if not self.add_block_reason():
                self.go_to(STEP_FORMAT)
                return
        self.refresh()

    def remove_file(self, key: int) -> None:
        if not self.is_running:
            self.entries.pop(key, None)
            self.refresh()

    def clear_files(self) -> None:
        if not self.is_running:
            self.entries.clear()
            self.refresh()

    # ══ 狀態計算 ══
    @property
    def is_running(self) -> bool:
        return self.worker is not None

    def usable_formats(self) -> list[DocFormat]:
        return list(dict.fromkeys(e.validation.detected_format for e in self.entries.values() if e.usable))

    def output_dir_for(self, entry: FileEntry) -> Path:
        return entry.path.parent if self.same_dir_radio.isChecked() else Path(self.out_dir_edit.text().strip())

    def add_block_reason(self) -> str:
        """第 1 步不能進到下一步的原因；空字串表示可以。"""
        if not self.entries:
            return MSG_NO_FILES
        if any(e.validation is None for e in self.entries.values()):
            return "文件檢查中，請稍候。"
        if any(not e.usable for e in self.entries.values()):
            return MSG_INVALID_IN_LIST
        options = self.registry.batch_options(self.usable_formats())
        if not options.selectable_targets:
            return options.message
        return ""

    def start_block_reason(self) -> str:
        """開始轉換按鈕被禁用的原因；空字串表示可以開始。"""
        if self.is_running:
            return "轉換進行中，請等待完成或取消任務。"
        reason = self.add_block_reason()
        if reason:
            return reason
        if self.target is None:
            return "請選擇要轉換成的格式。"
        if self.custom_dir_radio.isChecked():
            text = self.out_dir_edit.text().strip()
            if not text:
                return "請選擇輸出資料夾。"
            if not Path(text).is_dir():
                return "輸出資料夾不存在，請重新選擇。"
        return ""

    # ══ 畫面更新 ══
    def refresh(self) -> None:
        self._refresh_files()
        self._refresh_formats()
        self.refresh_controls()

    def _refresh_files(self) -> None:
        lst = self.add_page.file_list
        lst.clear()
        self.file_rows = {}
        for entry in self.entries.values():
            fmt = entry.validation.detected_format if entry.usable else \
                (format_from_extension(entry.path.suffix) if entry.path.suffix else None)
            row = FileRow(fmt, self._format_text(entry), entry.path.name, str(entry.path))
            v = entry.validation
            status, tone = VALIDATION_LABELS[v.status if v else None]
            if v is not None and v.status == ValidationStatus.INVALID and v.error_code == ErrorCode.UNSUPPORTED_FORMAT:
                status = "不支援"
            tip = "" if v is None else "\n".join([v.message, *v.warnings])
            row.set_state(status, tone, f"{human_size(entry.size)}・{self._convertible_text(entry)}", tip)
            row.remove_btn.setEnabled(not self.is_running)
            row.remove_clicked.connect(lambda k=entry.key: self.remove_file(k))
            lst.add(row)
            self.file_rows[entry.key] = row
        total = sum(e.size for e in self.entries.values())
        self.add_page.count_label.setText(f"{len(self.entries)} 個・{human_size(total)}" if self.entries else "")
        bad = sum(1 for e in self.entries.values() if e.validation is not None and not e.usable)
        pending = sum(1 for e in self.entries.values() if e.validation is None)
        reason = self.add_block_reason()
        info = self.add_page.info_label
        if not self.entries:
            info.setText("加入文件後，這裡會列出它們共同可以轉換的格式。")
        elif reason:
            info.setText(reason)
        else:
            names = "、".join(t.value.upper() for t in self.registry.batch_options(self.usable_formats()).selectable_targets)
            info.setText(f"這 {len(self.entries)} 個文件共同可以轉換的格式：{names}")
        parts = [f"{len(self.entries)} 個文件"] if self.entries else []
        if pending:
            parts.append(f"{pending} 個檢查中")
        if bad:
            parts.append(f"{bad} 個需要處理")
        self.add_page.foot_label.setText("・".join(parts))
        # 第 2 步頂部的文件標籤
        chips = self.format_page.chips
        while chips.count():
            w = chips.takeAt(0).widget()
            if w is not None and w is not self.format_page.edit_files_btn:
                discard(w)
        for entry in self.entries.values():
            chip = label(entry.path.name, "chip")
            chip.setToolTip(str(entry.path))
            chips.addWidget(chip)
        chips.addWidget(self.format_page.edit_files_btn)
        chips.addStretch(1)

    @staticmethod
    def _format_text(entry: FileEntry) -> str:
        if entry.usable:
            return entry.validation.detected_format.value.upper()
        guess = format_from_extension(entry.path.suffix) if entry.path.suffix else None
        return guess.value.upper() if guess else (entry.path.suffix.lstrip(".").upper() or "?")

    def _convertible_text(self, entry: FileEntry) -> str:
        v = entry.validation
        if v is None:
            return "等待檢查"
        if not v.is_usable:
            return f"無法轉換：{v.message}"
        warn = f"（文件注意事項：{'；'.join(v.warnings)}）" if v.warnings else ""
        targets = [c.target for c in self.registry.targets_for(v.detected_format) if c.selectable]
        if not targets:
            return "此格式目前沒有可用的輸出格式"
        return f"可轉為 {'、'.join(t.value.upper() for t in targets)}{warn}"

    def _refresh_formats(self) -> None:
        formats = self.usable_formats()
        options = self.registry.batch_options(formats)
        visible = self._visible_options(formats, options)
        if visible != [t.option for t in self.format_tiles.values()]:   # 格式選項有變才重建卡片，避免介面停頓
            grid = self.format_page.tile_grid
            while grid.count():
                w = grid.takeAt(0).widget()
                if w is not None:
                    discard(w)
            self.format_tiles = {}
            for i, opt in enumerate(visible):
                tile = FormatTile(opt, self._option_detail(opt))
                tile.clicked.connect(self._on_tile_clicked)
                tile.hovered.connect(self._on_tile_hovered)
                grid.addWidget(tile, i // TILE_COLUMNS, i % TILE_COLUMNS)
                self.format_tiles[opt.target] = tile
        if self.target not in self.format_tiles or not self.format_tiles[self.target].selectable:
            self.target = None
        for fmt, tile in self.format_tiles.items():
            tile.set_selected(fmt == self.target)
        if not formats:
            self.batch_message.setText(MSG_NO_FILES if not self.entries else "")
        else:
            self.batch_message.setText(options.message)
        self.batch_message.setVisible(bool(self.batch_message.text()))
        n = len(self.entries)
        self.format_page.lead.setText(f"只列出這 {n} 個文件都能可靠轉換的格式；灰色的格式會寫出無法轉換的原因。")
        self._show_selected_detail()

    def _visible_options(self, formats: list[DocFormat], options) -> list:
        """要顯示的格式卡片：可選的排在前面；不顯示任何來源都轉不出的格式（如 DOC、PPT 只能作為來源），
        也不顯示與全部來源相同的格式。"""
        if not formats:
            return []
        shown = [o for o in options.options
                 if any(self.registry.get_capability(s, o.target).selectable for s in DocFormat)
                 and set(formats) != {o.target}]
        return sorted(shown, key=lambda o: not o.selectable)

    def _show_selected_detail(self) -> None:
        tile = self.format_tiles.get(self.target) if self.target else None
        if tile is not None:
            self.show_format_detail(self.target)
        else:
            self.format_page.detail_title.setText("格式說明")
            self.format_detail.setText(HINT_SELECT)

    def show_format_detail(self, fmt: DocFormat) -> None:
        opt = self.format_tiles[fmt].option
        name = f"{fmt.value.upper()}（{FORMATS[fmt].display_name}）"
        if opt.status == CapabilityStatus.ENABLED_WITH_WARNING:
            title = f"轉換成 {name} 前請留意"
        elif opt.status == CapabilityStatus.DISABLED:
            title = f"無法轉換成 {name}"
        else:
            title = f"轉換成 {name}"
        self.format_page.detail_title.setText(title)
        self.format_detail.setText(self._option_detail(opt))

    @staticmethod
    def _option_detail(opt) -> str:
        if opt.status == CapabilityStatus.DISABLED:
            return "\n".join(f"• {r}" for r in opt.reasons)
        if opt.status == CapabilityStatus.ENABLED_WITH_WARNING:
            return "\n".join(f"• {w}" for w in opt.warnings) + "\n\n按下「開始轉換」即表示已了解以上限制。"
        return "已通過實際文件測試，可以完整轉換。"

    def _on_tile_clicked(self, opt) -> None:
        if self.is_running or not opt.selectable:
            return
        self.target = opt.target
        for fmt, tile in self.format_tiles.items():
            tile.set_selected(fmt == self.target)
        self._show_selected_detail()
        self.refresh_controls()

    def _on_tile_hovered(self, opt) -> None:
        self.show_format_detail(opt.target)

    def select_target(self, fmt: DocFormat) -> None:
        self.format_tiles[fmt].click()

    def refresh_controls(self) -> None:
        running = self.is_running
        add_reason = self.add_block_reason()
        self.next_btn.setEnabled(not add_reason and not running)
        self.clear_btn.setEnabled(not running and bool(self.entries))
        self.drop_zone.setEnabled(not running)
        reason = self.start_block_reason()
        self.start_btn.setEnabled(not reason)
        self.start_hint.setText(reason)
        self.start_hint.setVisible(bool(reason) and self.target is not None)
        custom = self.custom_dir_radio.isChecked()
        self.format_page.dir_row.setVisible(custom)
        if self.target is not None:
            self.format_page.summary.setText(f"{len(self.entries)} 個文件 → {self.target.value.upper()}")
        else:
            self.format_page.summary.setText("")
        r = self.result_page
        self.cancel_btn.setVisible(running)
        self.cancel_btn.setEnabled(running and not self.worker.cancel_requested)
        r.again_btn.setVisible(not running)
        r.new_batch_btn.setVisible(not running)
        if running and self.worker.cancel_requested:
            r.lead.setText("正在取消：目前的文件會立即停止且不保存輸出，其餘文件不會轉換。")

    # ══ 輸出資料夾 ══
    def _browse_output_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾", self.out_dir_edit.text())
        if d:
            self.out_dir_edit.setText(str(Path(d)))
            self.custom_dir_radio.setChecked(True)

    def open_path(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def notify(self, title: str, text: str, warning: bool = False) -> None:
        (QMessageBox.warning if warning else QMessageBox.information)(self, title, text)

    # ══ 轉換 ══
    def start_conversion(self) -> None:
        """有轉換限制的格式不另外跳出確認視窗：限制說明顯示在「開始轉換」上方，按下即視為已了解（使用者決定）。"""
        if self.start_block_reason():
            return
        # 轉換前防呆：文件在加入後被修改，必須重新驗證
        changed = [e for e in self.entries.values() if e.validation.has_changed()]
        if changed:
            for e in changed:
                e.validation = None
                self._submit_validation(e.key, e.path)
            self.refresh()
            self.notify("文件已變更", f"有 {len(changed)} 個文件在加入後被修改或移除，已重新檢查。\n"
                                  "請確認檢查結果後，再按一次「開始轉換」。", warning=True)
            return
        if self.custom_dir_radio.isChecked():
            try:
                ConversionManager._check_output_dir(Path(self.out_dir_edit.text().strip()))
            except ConverterError as exc:
                self.notify("無法使用輸出資料夾", f"{exc.user_message}\n請改選其他資料夾。", warning=True)
                return

        naming = self.naming_combo.currentData()
        self.tasks = [ConversionTask(new_task_id(), e.validation, self.target, self.output_dir_for(e), naming)
                      for e in self.entries.values()]
        self.results = {}
        self._init_results()
        self.worker = ConversionWorker(self.manager, self.tasks, self)
        self.worker.task_started.connect(self._on_task_started)
        self.worker.task_finished.connect(self._on_task_finished)
        self.worker.finished.connect(self._on_batch_finished)
        self.stack.setCurrentIndex(STEP_RESULT)
        self.step_bar.set_current(STEP_RESULT)
        self._update_summary()
        self.refresh()
        self.worker.start()

    def cancel_conversion(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.refresh_controls()

    def _init_results(self) -> None:
        r = self.result_page
        r.result_list.clear()
        self.result_cards = []
        for task in self.tasks:
            c = ResultCard(task.source_path.name, str(task.source_path))
            r.result_list.add(c)
            self.result_cards.append(c)
        r.title.setText("轉換中…")
        where = "來源文件所在的資料夾" if self.same_dir_radio.isChecked() else self.out_dir_edit.text().strip()
        r.lead.setText(f"{len(self.tasks)} 個文件 → {self.target.value.upper()}・輸出到{where}")
        self.progress.setRange(0, len(self.tasks))
        self.progress.setValue(0)

    def _on_task_started(self, index: int) -> None:
        text, tone = TASK_LABELS["running"]
        self.result_cards[index].set_state(text, tone, "")

    def _on_task_finished(self, index: int, r: TaskResult) -> None:
        self.results[index] = r
        c = self.result_cards[index]
        if r.output_path is not None and r.succeeded:
            c.title_label.setText(f"{r.source_path.name}  →  {r.output_path.name}")
        text, tone = TASK_LABELS[r.status]
        meta = [text, OUTPUT_VALIDATION_LABELS[r.validation_status], f"{r.elapsed:.1f} 秒"]
        if not r.succeeded and r.status != TaskStatus.CANCELLED:
            meta.append("沒有產生任何輸出檔")
        c.set_state(text, tone, "・".join(meta))
        c.set_detail(self.result_detail(r))
        if r.succeeded:
            c.add_button("開啟文件" if r.output_path.is_file() else "開啟輸出", True,
                         lambda _=False, p=r.output_path: self.open_path(p))
            c.add_button("開啟資料夾", False, lambda _=False, p=r.output_path.parent: self.open_path(p))
        elif r.status != TaskStatus.CANCELLED:
            if self.manager.log_file is not None:
                c.add_button("查看詳細紀錄", False, lambda _=False, p=self.manager.log_file: self.open_path(p))
            url = failure_report_url(self.registry.available_engines, self.tasks[index].validation.detected_format,
                                     r.target, r.task_id, r.error_code.value if r.error_code else "未知",
                                     OUTPUT_VALIDATION_LABELS[r.validation_status])
            c.add_button("回報問題", False, lambda _=False, u=url: self.open_url(u))
        self.progress.setValue(len(self.results))
        self._update_summary()

    def result_detail(self, r: TaskResult) -> str:
        if r.succeeded:
            lines = [r.message]
            if r.outputs and len(r.outputs) > 1:
                lines.append(f"輸出資料夾：{r.output_path}")
            lines += [f"• {w}" for w in r.warnings]
            return "\n".join(lines)
        lines = [f"原因：{r.message}", f"建議：{r.suggestion}", f"任務識別碼：{r.task_id}"]
        if self.manager.log_file is not None and r.status != TaskStatus.CANCELLED:
            lines.append(f"詳細紀錄：{self.manager.log_file}")
        if r.diagnostic_path is not None:
            lines.append(f"診斷檔案（未通過驗證的輸出）：{r.diagnostic_path}")
        return "\n".join(lines)

    def counts(self) -> dict[TaskStatus, int]:
        c = {s: 0 for s in TaskStatus}
        for r in self.results.values():
            c[r.status] += 1
        return c

    def _update_summary(self) -> None:
        c = self.counts()
        warn = c[TaskStatus.COMPLETED_WITH_WARNING]
        ok = c[TaskStatus.COMPLETED] + warn
        self.summary_label.setText(
            f"總任務數 {len(self.tasks)}｜已處理 {len(self.results)}｜成功 {ok}"
            f"（其中有注意事項 {warn}）｜失敗 {c[TaskStatus.FAILED]}"
            + (f"｜已取消 {c[TaskStatus.CANCELLED]}" if c[TaskStatus.CANCELLED] else ""))
        s = self.result_page.stats
        s["total"].setText(str(len(self.tasks)))
        s["ok"].setText(str(ok))
        s["failed"].setText(str(c[TaskStatus.FAILED]))
        s["elapsed"].setText(f"{sum(r.elapsed for r in self.results.values()):.1f} 秒")
        self.result_page.progress_text.setText(f"{len(self.results)} / {len(self.tasks)}")

    def _on_batch_finished(self) -> None:
        self.worker.deleteLater()
        self.worker = None
        c = self.counts()
        ok = c[TaskStatus.COMPLETED] + c[TaskStatus.COMPLETED_WITH_WARNING]
        failed, cancelled = c[TaskStatus.FAILED], c[TaskStatus.CANCELLED]
        self.result_page.title.setText("已取消" if cancelled else "轉換完成")
        where = "來源文件所在的資料夾" if self.same_dir_radio.isChecked() else self.out_dir_edit.text().strip()
        self.result_page.lead.setText(f"{len(self.tasks)} 個文件 → {self.target.value.upper()}・輸出到{where}")
        self.refresh()
        if failed or cancelled:
            parts = [f"成功 {ok} 個"]
            if failed:
                parts.append(f"失敗 {failed} 個")
            if cancelled:
                parts.append(f"取消 {cancelled} 個")
            self.notify("轉換結束", "，".join(parts) + "。\n失敗原因與建議請見「轉換結果」。", warning=bool(failed))
        else:
            self.statusBar().showMessage(f"轉換完成：{ok} 個文件全部成功。", 10000)
        if ok and self.open_after_check.isChecked():
            dirs = dict.fromkeys(r.output_path.parent for r in self.results.values() if r.succeeded)
            for d in list(dirs)[:3]:   # 避免一次開啟過多視窗
                self.open_path(d)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.worker is not None:
            answer = QMessageBox.question(self, "轉換進行中", "轉換尚未完成，確定要結束嗎？\n"
                                          "目前這個文件完成後才會結束，未完成的文件不會產生輸出。")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.worker.cancel()
            self.worker.wait()
        self.pool.clear()
        self.pool.waitForDone()
        event.accept()

