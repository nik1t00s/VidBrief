"""GUI приложения VidBrief на PySide6."""
from __future__ import annotations

import re
import shutil
import sys
from .desktop_theme import apply_theme
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from . import downloader, transcriber
from .llm_client import LMStudioClient
from .pipeline import summarize_text, translate_text

WHISPER_SIZES = ["tiny", "base", "small", "medium", "large-v3"]
# Модели-подсказки из шпаргалки пользователя (используются, если найдутся в LM Studio)
# Выжимка — нужна связная синтезированная проза по всему длинному тексту.
# gemma-4-12b-qat и Qwen3-30B-A3B-2507 показали себя на равных по качеству
# на открытых текстовых задачах (проза, понимание подтекста), но 30B работает
# в 2.2-2.3 раза быстрее — ставим её первой, гемма как более тщательный запасной вариант.
DEFAULT_SUMMARY_MODEL_HINTS = ["Qwen3-30B-A3B-Instruct-2507", "gemma-4-12b-qat", "Qwen3-VL-8B"]
# Перевод — не нужна глубина, нужна точность и скорость на много кусков подряд.
DEFAULT_TRANSLATE_MODEL_HINTS = ["Qwen3-4B-2507", "Qwen3-VL-8B", "T-lite-it-2.1"]

VIDEO_FILE_FILTER = (
    "Видео и аудио файлы (*.mp4 *.mkv *.mov *.avi *.webm *.mp3 *.wav *.m4a *.flac *.aac);;"
    "Все файлы (*.*)"
)

STATUS_ICON = {
    "В очереди": "⏳",
    "Обработка": "⚙",
    "Готово": "✅",
    "Ошибка": "❌",
}

SAVE_SUFFIX = {
    "transcript": "транскрипт",
    "summary": "выжимка",
    "translation": "перевод",
}

STYLE_SHEET = """
QMainWindow, QWidget {
    background-color: #14151a;
    color: #e8e9ee;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QWidget#centralWidget {
    background-color: #14151a;
}
QLabel {
    color: #b6b8c4;
}
QLabel#sectionTitle {
    color: #8b8fa3;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
    padding-top: 4px;
}
QLineEdit, QComboBox, QPlainTextEdit, QListWidget {
    background-color: #1d1f27;
    border: 1px solid #2c2f3a;
    border-radius: 7px;
    padding: 6px 8px;
    color: #e8e9ee;
    selection-background-color: #6c5ce7;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #6c5ce7;
}
QPlainTextEdit {
    padding: 10px;
    font-family: "Cascadia Code", Consolas, monospace;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #1d1f27;
    border: 1px solid #2c2f3a;
    selection-background-color: #6c5ce7;
    outline: none;
}
QPushButton {
    background-color: #232631;
    border: 1px solid #2c2f3a;
    border-radius: 7px;
    padding: 7px 14px;
    color: #e8e9ee;
}
QPushButton:hover {
    background-color: #2b2f3d;
    border-color: #3a3f52;
}
QPushButton:pressed {
    background-color: #1d1f27;
}
QPushButton:disabled {
    color: #55586a;
    background-color: #1a1c23;
}
QPushButton#primaryButton {
    background-color: #6c5ce7;
    border: 1px solid #6c5ce7;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#primaryButton:hover {
    background-color: #7d6ef2;
}
QPushButton#primaryButton:disabled {
    background-color: #3a3560;
    border-color: #3a3560;
    color: #8a86a8;
}
QCheckBox {
    spacing: 6px;
    color: #e8e9ee;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #3a3f52;
    background-color: #1d1f27;
}
QCheckBox::indicator:checked {
    background-color: #6c5ce7;
    border-color: #6c5ce7;
}
QListWidget {
    padding: 4px;
}
QListWidget::item {
    padding: 8px;
    border-radius: 6px;
    margin: 2px 0;
}
QListWidget::item:selected {
    background-color: #2a2740;
    color: #ffffff;
}
QListWidget::item:hover:!selected {
    background-color: #1f212b;
}
QTabWidget::pane {
    border: 1px solid #2c2f3a;
    border-radius: 8px;
    top: -1px;
    background-color: #1d1f27;
}
QTabBar::tab {
    background-color: transparent;
    color: #8b8fa3;
    padding: 8px 16px;
    margin-right: 2px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}
QTabBar::tab:selected {
    background-color: #1d1f27;
    color: #e8e9ee;
    font-weight: 600;
}
QTabBar::tab:hover:!selected {
    color: #c8cad6;
}
QSplitter::handle {
    background-color: #14151a;
    width: 6px;
}
QScrollBar:vertical {
    background: #14151a;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #2c2f3a;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #3a3f52;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip().strip(".")
    return name or "video"


@dataclass
class QueueItem:
    source: str
    is_local: bool
    title: str = ""
    status: str = "В очереди"
    transcript: str = ""
    summary: str = ""
    translation: str = ""
    error: str = ""

    def display_title(self) -> str:
        return self.title or (Path(self.source).name if self.is_local else self.source)


class QueueWorker(QThread):
    log = Signal(str)
    item_status_changed = Signal(int, str)
    item_title_resolved = Signal(int, str)
    item_result = Signal(int, str, str)
    item_error = Signal(int, str)
    finished_all = Signal()

    def __init__(self, pending: List[Tuple[int, str, bool]], settings: dict):
        super().__init__()
        self.pending = pending
        self.s = settings

    def run(self):
        for idx, source, is_local in self.pending:
            self.item_status_changed.emit(idx, "Обработка")
            try:
                self._process_item(idx, source, is_local)
                self.item_status_changed.emit(idx, "Готово")
            except Exception as e:
                self.log.emit(f"[{idx + 1}] Ошибка: {e}")
                self.item_error.emit(idx, f"{e}\n\n{traceback.format_exc()}")
                self.item_status_changed.emit(idx, "Ошибка")
        self.finished_all.emit()

    def _process_item(self, idx: int, source: str, is_local: bool):
        tag = f"[{idx + 1}]"

        def log_cb(msg: str):
            self.log.emit(f"{tag} {msg}")

        if is_local:
            log_cb(f"Локальный файл: {source}")
            info = downloader.load_local(Path(source))
        else:
            log_cb(f"Скачиваю: {source}")
            info = downloader.download_audio(source, progress_cb=log_cb)

        self.item_title_resolved.emit(idx, info.title)
        log_cb(f"Видео: {info.title} ({info.duration_sec:.0f} сек)")

        try:
            transcript = transcriber.transcribe(
                info.audio_path,
                model_size=self.s["whisper_size"],
                device=self.s["whisper_device"],
                progress_cb=log_cb,
            )
        finally:
            if info.is_temp:
                self._cleanup(info.audio_path, log_cb)

        text = transcript.as_timestamped_text()
        self.item_result.emit(idx, "transcript", text)

        client = LMStudioClient(base_url=self.s["lmstudio_url"])

        if self.s["do_summary"]:
            summary = summarize_text(
                client, self.s["summary_model"], transcript.text,
                chunk_chars=self.s["chunk_chars"], progress_cb=log_cb,
            )
            self.item_result.emit(idx, "summary", summary)

        if self.s["do_translate"]:
            translation = translate_text(
                client, self.s["translate_model"], transcript.text,
                target_lang=self.s["target_lang"], chunk_chars=self.s["chunk_chars"],
                progress_cb=log_cb,
            )
            self.item_result.emit(idx, "translation", translation)

        log_cb("Готово.")

    @staticmethod
    def _cleanup(audio_path: Path, log_cb):
        try:
            shutil.rmtree(audio_path.parent, ignore_errors=True)
            log_cb("Временный аудиофайл удалён.")
        except Exception as e:
            log_cb(f"Не удалось удалить временные файлы: {e}")


class ModelsWorker(QThread):
    loaded = Signal(list, str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        try:
            self.loaded.emit(LMStudioClient(base_url=self.url).list_models(), "")
        except Exception as error:
            self.loaded.emit([], str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VidBrief — перевод и выжимка видео")
        self.resize(1380, 860)
        self.worker: Optional[QueueWorker] = None
        self.queue: List[QueueItem] = []
        self.selected_index: Optional[int] = None

        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        root.addLayout(self._build_add_row())
        root.addLayout(self._build_options_rows())

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_queue_panel())
        splitter.addWidget(self._build_results_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 880])
        root.addWidget(splitter, stretch=1)

        self.refresh_models()

    # ---------- построение UI ----------

    def _build_add_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Ссылка на видео (YouTube и т.п.)...")
        self.url_edit.returnPressed.connect(self.add_url_to_queue)
        row.addWidget(self.url_edit, stretch=1)

        add_url_btn = QPushButton("Добавить ссылку")
        add_url_btn.clicked.connect(self.add_url_to_queue)
        row.addWidget(add_url_btn)

        add_file_btn = QPushButton("Добавить файл...")
        add_file_btn.clicked.connect(self.add_files_to_queue)
        row.addWidget(add_file_btn)

        self.start_btn = QPushButton("Начать обработку")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.clicked.connect(self.start_queue)
        row.addWidget(self.start_btn)
        return row

    def _build_options_rows(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Whisper модель:"))
        self.whisper_combo = QComboBox()
        self.whisper_combo.addItems(WHISPER_SIZES)
        self.whisper_combo.setCurrentText("medium")
        row1.addWidget(self.whisper_combo)

        row1.addWidget(QLabel("Устройство:"))
        self.device_combo = QComboBox()
        self.device_combo.addItems(["cpu", "cuda"])
        row1.addWidget(self.device_combo)

        row1.addWidget(QLabel("Размер куска (симв.):"))
        self.chunk_edit = QLineEdit("6000")
        self.chunk_edit.setFixedWidth(70)
        row1.addWidget(self.chunk_edit)

        row1.addWidget(QLabel("LM Studio URL:"))
        self.lmstudio_url_edit = QLineEdit("http://localhost:1234/v1")
        row1.addWidget(self.lmstudio_url_edit)
        self.refresh_btn = QPushButton("Обновить модели")
        self.refresh_btn.clicked.connect(self.refresh_models)
        row1.addWidget(self.refresh_btn)
        row1.addStretch()
        col.addLayout(row1)

        row2 = QHBoxLayout()
        self.summary_check = QCheckBox("Делать выжимку")
        self.summary_check.setChecked(True)
        row2.addWidget(self.summary_check)
        row2.addWidget(QLabel("модель:"))
        self.summary_model_combo = QComboBox()
        self.summary_model_combo.setEditable(True)
        row2.addWidget(self.summary_model_combo)

        self.translate_check = QCheckBox("Делать перевод на:")
        row2.addWidget(self.translate_check)
        self.target_lang_edit = QLineEdit("русский")
        self.target_lang_edit.setFixedWidth(100)
        row2.addWidget(self.target_lang_edit)
        row2.addWidget(QLabel("модель:"))
        self.translate_model_combo = QComboBox()
        self.translate_model_combo.setEditable(True)
        row2.addWidget(self.translate_model_combo)
        row2.addStretch()
        col.addLayout(row2)

        return col

    def _build_queue_panel(self) -> QWidget:
        panel = QWidget()
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        title = QLabel("ОЧЕРЕДЬ")
        title.setObjectName("sectionTitle")
        v.addWidget(title)

        self.queue_list = QListWidget()
        self.queue_list.currentRowChanged.connect(self.on_queue_selection_changed)
        v.addWidget(self.queue_list, stretch=1)

        btn_row = QHBoxLayout()
        remove_btn = QPushButton("Убрать")
        remove_btn.clicked.connect(self.remove_selected)
        btn_row.addWidget(remove_btn)
        clear_btn = QPushButton("Очистить готовые")
        clear_btn.clicked.connect(self.clear_finished)
        btn_row.addWidget(clear_btn)
        v.addLayout(btn_row)
        return panel

    def _build_results_panel(self) -> QWidget:
        self.tabs = QTabWidget()
        self.transcript_edit = QPlainTextEdit()
        self.transcript_edit.setReadOnly(True)
        self.transcript_edit.setPlaceholderText("Добавьте видео в очередь — здесь появится расшифровка с таймкодами.")
        self.summary_edit = QPlainTextEdit()
        self.summary_edit.setReadOnly(True)
        self.translation_edit = QPlainTextEdit()
        self.translation_edit.setReadOnly(True)
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)

        self.tabs.addTab(self._with_save_button(self.transcript_edit, "transcript"), "Транскрипт")
        self.tabs.addTab(self._with_save_button(self.summary_edit, "summary"), "Выжимка")
        self.tabs.addTab(self._with_save_button(self.translation_edit, "translation"), "Перевод")
        self.tabs.addTab(self.log_edit, "Лог")
        return self.tabs

    def _with_save_button(self, text_edit: QPlainTextEdit, kind: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(text_edit)
        btn = QPushButton("Сохранить в файл...")
        btn.clicked.connect(lambda: self.save_text(text_edit, kind))
        v.addWidget(btn)
        return w

    # ---------- очередь ----------

    def add_url_to_queue(self):
        url = self.url_edit.text().strip()
        if not url:
            return
        self.queue.append(QueueItem(source=url, is_local=False))
        self._refresh_queue_list(select_last=True)
        self.url_edit.clear()

    def add_files_to_queue(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Выбрать видео/аудио файлы", "", VIDEO_FILE_FILTER)
        for p in paths:
            self.queue.append(QueueItem(source=p, is_local=True, title=Path(p).stem))
        if paths:
            self._refresh_queue_list(select_last=True)

    def remove_selected(self):
        if self.worker and self.worker.isRunning():
            return
        row = self.queue_list.currentRow()
        if row < 0:
            return
        if self.queue[row].status == "Обработка":
            QMessageBox.warning(self, "VidBrief", "Нельзя убрать элемент, который сейчас обрабатывается.")
            return
        del self.queue[row]
        self._refresh_queue_list()

    def clear_finished(self):
        if self.worker and self.worker.isRunning():
            return
        self.queue = [item for item in self.queue if item.status not in ("Готово", "Ошибка")]
        self._refresh_queue_list()

    def _refresh_queue_list(self, select_last: bool = False):
        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for item in self.queue:
            icon = STATUS_ICON.get(item.status, "")
            list_item = QListWidgetItem(f"{icon}  {item.display_title()}")
            list_item.setToolTip(item.error or item.source)
            self.queue_list.addItem(list_item)
        self.queue_list.blockSignals(False)
        if select_last and self.queue:
            self.queue_list.setCurrentRow(len(self.queue) - 1)
        elif self.selected_index is not None and self.selected_index < len(self.queue):
            self.queue_list.setCurrentRow(self.selected_index)

    def on_queue_selection_changed(self, row: int):
        self.selected_index = row if row >= 0 else None
        if row < 0 or row >= len(self.queue):
            self.transcript_edit.setPlainText("")
            self.summary_edit.setPlainText("")
            self.translation_edit.setPlainText("")
            return
        item = self.queue[row]
        self.transcript_edit.setPlainText(item.transcript)
        self.summary_edit.setPlainText(item.summary)
        self.translation_edit.setPlainText(item.translation)

    # ---------- обработка ----------

    def refresh_models(self):
        existing = getattr(self, "models_worker", None)
        if existing is not None and existing.isRunning():
            return
        self.refresh_btn.setEnabled(False)
        self.models_worker = ModelsWorker(self.lmstudio_url_edit.text().strip())
        self.models_worker.loaded.connect(self._apply_models)
        self.models_worker.finished.connect(lambda: self.refresh_btn.setEnabled(True))
        self.models_worker.start()

    def _apply_models(self, models, error):
        if error:
            self.log_edit.appendPlainText(f"Не удалось получить модели LM Studio: {error}")
            return
        previous_summary_model_combo = self.summary_model_combo.currentText()
        previous_translate_model_combo = self.translate_model_combo.currentText()
        self.summary_model_combo.clear()
        self.translate_model_combo.clear()
        if models:
            self.summary_model_combo.addItems(models)
            self.translate_model_combo.addItems(models)
            self._select_hint(self.summary_model_combo, models, DEFAULT_SUMMARY_MODEL_HINTS)
            self._select_hint(self.translate_model_combo, models, DEFAULT_TRANSLATE_MODEL_HINTS)

        if previous_summary_model_combo:
            self.summary_model_combo.setCurrentText(previous_summary_model_combo)
        if previous_translate_model_combo:
            self.translate_model_combo.setCurrentText(previous_translate_model_combo)

    @staticmethod
    def _select_hint(combo: QComboBox, models: list, hints: list):
        for hint in hints:
            for i, m in enumerate(models):
                if hint.lower() in m.lower():
                    combo.setCurrentIndex(i)
                    return

    def start_queue(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "VidBrief", "Обработка уже идёт.")
            return

        pending = [(i, item.source, item.is_local) for i, item in enumerate(self.queue)
                   if item.status == "В очереди"]
        if not pending:
            QMessageBox.information(self, "VidBrief", "Очередь пуста — добавь ссылку или файл.")
            return

        try:
            chunk_chars = int(self.chunk_edit.text().strip())
        except ValueError:
            chunk_chars = 6000

        if chunk_chars <= 400:
            QMessageBox.warning(self, "VidBrief", "Размер куска должен быть больше 400 символов.")
            return
        if ((self.summary_check.isChecked() and not self.summary_model_combo.currentText().strip())
                or (self.translate_check.isChecked() and not self.translate_model_combo.currentText().strip())):
            QMessageBox.warning(self, "VidBrief", "Выберите модель LM Studio для включённых операций.")
            return

        settings = dict(
            whisper_size=self.whisper_combo.currentText(),
            whisper_device=self.device_combo.currentText(),
            lmstudio_url=self.lmstudio_url_edit.text().strip(),
            summary_model=self.summary_model_combo.currentText(),
            translate_model=self.translate_model_combo.currentText(),
            chunk_chars=chunk_chars,
            do_summary=self.summary_check.isChecked(),
            do_translate=self.translate_check.isChecked(),
            target_lang=self.target_lang_edit.text().strip() or "русский",
        )

        self.start_btn.setEnabled(False)
        self.worker = QueueWorker(pending, settings)
        self.worker.log.connect(self.log_edit.appendPlainText)
        self.worker.item_status_changed.connect(self.on_item_status_changed)
        self.worker.item_title_resolved.connect(self.on_item_title_resolved)
        self.worker.item_result.connect(self.on_item_result)
        self.worker.item_error.connect(self.on_item_error)
        self.worker.finished_all.connect(self.on_queue_finished)
        self.worker.start()

    def on_item_status_changed(self, idx: int, status: str):
        if idx < len(self.queue):
            self.queue[idx].status = status
            self._refresh_queue_list()

    def on_item_title_resolved(self, idx: int, title: str):
        if idx < len(self.queue):
            self.queue[idx].title = title
            self._refresh_queue_list()

    def on_item_result(self, idx: int, kind: str, text: str):
        if idx >= len(self.queue):
            return
        setattr(self.queue[idx], kind, text)
        if idx == self.selected_index:
            {"transcript": self.transcript_edit, "summary": self.summary_edit,
             "translation": self.translation_edit}[kind].setPlainText(text)

    def on_item_error(self, idx: int, message: str):
        if idx < len(self.queue):
            self.queue[idx].error = message
        self.log_edit.appendPlainText(f"[{idx + 1}] {message}")

    def on_queue_finished(self):
        self.start_btn.setEnabled(True)
        self.log_edit.appendPlainText("Очередь обработана.")

    # ---------- сохранение ----------

    def save_text(self, text_edit: QPlainTextEdit, kind: str):
        default_name = ""
        if self.selected_index is not None and self.selected_index < len(self.queue):
            item = self.queue[self.selected_index]
            title = sanitize_filename(item.display_title())
            default_name = f"{title} - {SAVE_SUFFIX[kind]}.txt"

        path, _ = QFileDialog.getSaveFileName(self, "Сохранить", default_name, "Текстовые файлы (*.txt)")
        if path:
            Path(path).write_text(text_edit.toPlainText(), encoding="utf-8")

    def closeEvent(self, event):
        workers = [self.worker, getattr(self, "models_worker", None)]
        if any(worker is not None and worker.isRunning() for worker in workers):
            QMessageBox.information(self, "Операция выполняется", "Дождитесь завершения обработки перед закрытием окна.")
            event.ignore()
            return
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE_SHEET)
    window = MainWindow()
    apply_theme(window, 'VidBrief', 'От длинного видео — к ясным мыслям. Расшифровка, выжимка и перевод.', ('start_btn',))
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
