"""Media Studio — port các tiện ích media từ AImesiaStudio sang PySide6."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog,
    QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from ..services import ams
from ..pages.media import MediaPage
from .audioeditor import AudioEditor
from .imageeditor import ImageEditor, PhotoVideoEditor
from .media_job import MediaJob
from .studio_tools import show_toast
from .studiotools import StudioToolsPage
from .subtitle_editor import SubtitleEditor
from .videoeditor import EditorTab


def field(key, label, default="", kind="text"):
    return {"key": key, "label": label, "default": default, "kind": kind}


LANG_LABELS = {
    "vi": "Tiếng Việt", "en": "English", "ja": "日本語 (Japanese)",
    "zh-CN": "中文 (Chinese)", "zh-TW": "中文 繁體", "ko": "한국어 (Korean)",
    "fr": "Français", "de": "Deutsch", "es": "Español", "pt": "Português",
    "ru": "Русский", "ar": "العربية", "hi": "हिन्दी (Hindi)", "id": "Bahasa Indonesia",
    "th": "ไทย (Thai)", "tr": "Türkçe", "it": "Italiano", "nl": "Nederlands",
    "pl": "Polski", "sv": "Svenska", "da": "Dansk", "fi": "Suomi",
    "nb": "Norsk", "cs": "Čeština", "el": "Ελληνικά", "he": "עברית",
    "ms": "Bahasa Melayu", "uk": "Українська", "ro": "Română", "hu": "Magyar",
}


def _lang_label(locale: str) -> str:
    base = locale.split("-")[0]
    name = LANG_LABELS.get(base) or LANG_LABELS.get(locale) or locale
    return f"{name} ({locale})"


class TtsCard(QFrame):
    """Card Text-to-Voice: văn bản → giọng nói (tốc độ/cường độ/âm lượng/ngôn ngữ/giọng)."""

    ACCENT = "#A78BFA"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("mediaCard")
        self.worker = None
        self._voices = []
        accent = self.ACCENT
        self.setStyleSheet(f"""
            QFrame#mediaCard {{
                background: #111827; border: 1px solid #24304A;
                border-radius: 14px;
            }}
            QFrame#mediaCard:hover {{ border-color: {accent}88; }}
            QLabel#cardTitle {{ color: #E9ECF5; font-size: 13px; font-weight: 700; }}
            QLabel#cardIcon {{
                background: {accent}22; color: {accent}; border-radius: 8px;
                font-size: 15px; font-weight: bold; min-width: 28px;
            }}
            QTextEdit, QLineEdit, QComboBox {{
                background: #0D1424; border: 1px solid #26304A; border-radius: 8px;
                padding: 6px 9px; color: #E9ECF5; font-size: 12px;
            }}
            QComboBox::drop-down {{ border: none; }}
            QComboBox QAbstractItemView {{
                background: #0D1424; color: #E9ECF5; border: 1px solid #26304A;
                selection-background-color: {accent}44;
            }}
            QSlider::groove:horizontal {{
                height: 5px; background: #1B2436; border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
            QSlider::handle:horizontal {{
                background: {accent}; width: 13px; height: 13px;
                margin: -5px 0; border-radius: 7px;
            }}
            QPushButton#primary {{
                background: {accent}; color: #07160A; border: none;
                border-radius: 8px; padding: 6px 12px; font-weight: 700;
            }}
            QPushButton#ghost {{
                background: #172033; border: 1px solid #2E3A55; border-radius: 8px;
                color: #B9C4DA; padding: 5px 9px;
            }}
            QProgressBar {{ background: #1B2436; border: none; height: 5px; border-radius: 3px; }}
            QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        head = QHBoxLayout()
        icon = QLabel("◆")
        icon.setObjectName("cardIcon")
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(28, 28)
        icon.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        head.addWidget(icon)
        title = QLabel("🔊  TEXT TO VOICE")
        title.setObjectName("cardTitle")
        head.addWidget(title, 1)
        self.status = QLabel("Sẵn sàng")
        self.status.setFixedHeight(22)
        self.status.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.status.setStyleSheet(
            f"color:#8E9AB5; background:{accent}18; border-radius:8px; "
            "padding:3px 8px; font-size:10px;"
        )
        head.addWidget(self.status)
        layout.addLayout(head)

        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText("Nhập văn bản cần đọc...")
        self.text_edit.setFixedHeight(74)
        layout.addWidget(self.text_edit)

        # Ngôn ngữ + giọng đọc
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Ngôn ngữ"))
        self.lang_combo = QComboBox()
        self.lang_combo.setMinimumWidth(150)
        row1.addWidget(self.lang_combo, 1)
        row1.addWidget(QLabel("Giọng"))
        self.voice_combo = QComboBox()
        self.voice_combo.setMinimumWidth(180)
        row1.addWidget(self.voice_combo, 1)
        refresh = QPushButton("⟳")
        refresh.setObjectName("ghost")
        refresh.setMaximumWidth(34)
        refresh.setToolTip("Tải lại danh sách giọng (cần mạng)")
        refresh.clicked.connect(lambda: self._load_voices(force=True))
        row1.addWidget(refresh)
        layout.addLayout(row1)

        # Sliders
        self.rate_slider = self._make_slider(layout, "Tốc độ", -50, 100, 0, "%")
        self.pitch_slider = self._make_slider(layout, "Cường độ", -50, 50, 0, "Hz")
        self.volume_slider = self._make_slider(layout, "Âm lượng", -50, 100, 0, "%")

        # Output
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("File"))
        self.out_edit = QLineEdit()
        row2.addWidget(self.out_edit, 1)
        save = QPushButton("💾")
        save.setObjectName("ghost")
        save.setMaximumWidth(34)
        save.clicked.connect(self._browse_out)
        row2.addWidget(save)
        layout.addLayout(row2)

        controls = QHBoxLayout()
        self.run_btn = QPushButton("▶ Tạo giọng nói")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        controls.addWidget(self.run_btn)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.setObjectName("ghost")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        controls.addWidget(self.cancel_btn)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFormat("")
        layout.addWidget(self.progress)

        self.lang_combo.currentIndexChanged.connect(self._fill_voices)
        self._load_voices()

    # ---------------- helpers ----------------
    def _make_slider(self, layout, label, lo, hi, default, unit):
        row = QHBoxLayout()
        cap = QLabel(label)
        cap.setStyleSheet("color:#8E9AB5; font-size:11px;")
        cap.setMinimumWidth(88)
        row.addWidget(cap)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(default)
        row.addWidget(slider, 1)
        value = QLabel(f"{default:+d}{unit}")
        value.setFixedWidth(58)
        value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        value.setStyleSheet("color:#E9ECF5; font-size:11px;")
        slider.valueChanged.connect(
            lambda v, lbl=value, u=unit: lbl.setText(f"{v:+d}{u}")
        )
        row.addWidget(value)
        layout.addLayout(row)
        return slider

    def set_default_out(self, path):
        if not self.out_edit.text().strip():
            self.out_edit.setText(str(path))

    def _browse_out(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu file giọng nói", self.out_edit.text(),
            "Audio (*.wav *.mp3 *.m4a);;Tất cả (*.*)",
        )
        if path:
            self.out_edit.setText(path)

    # ---------------- voices ----------------
    def _load_voices(self, force=False):
        # Đọc cache trước (offline, không chặn UI).
        import json as _json
        from ..services.system import CONFIG_DIR as _CFG
        cache = _CFG / "edge_voices.json"
        if not force and cache.exists():
            try:
                data = _json.loads(cache.read_text(encoding="utf-8"))
                if data:
                    self._apply_voices(data)
                    return
            except Exception:
                pass
        # Đừng đè QThread đang chạy (PySide6 sẽ crash khi destroy).
        old = getattr(self, "_voice_job", None)
        if old is not None and old.isRunning():
            if not force:
                return
            old.wait(3000)
        self.status.setText("Đang tải giọng...")
        self._voice_job = MediaJob(ams.tts_voices, force)
        self._voice_job.done.connect(self._apply_voices)
        self._voice_job.error.connect(
            lambda msg: self.status.setText("Lỗi tải giọng: " + msg[:50])
        )
        self._voice_job.finished.connect(self._clear_voice_job)
        self._voice_job.start()

    def _clear_voice_job(self):
        job = getattr(self, "_voice_job", None)
        if job is not None and not job.isRunning():
            self._voice_job = None

    def _apply_voices(self, voices):
        if not isinstance(voices, list) or not voices:
            self.status.setText("Không có danh sách giọng")
            return
        self._voices = voices
        locales = sorted({v.get("locale", "") for v in voices if v.get("locale")})
        current_lang = self.lang_combo.currentData()
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        for loc in locales:
            self.lang_combo.addItem(_lang_label(loc), loc)
        if current_lang in locales:
            self.lang_combo.setCurrentIndex(locales.index(current_lang))
        elif "vi" in locales:
            self.lang_combo.setCurrentIndex(locales.index("vi"))
        self.lang_combo.blockSignals(False)
        self._fill_voices()
        self.status.setText(f"{len(voices)} giọng")

    def _fill_voices(self, *_):
        locale = self.lang_combo.currentData()
        self.voice_combo.clear()
        if not locale:
            return
        matches = [v for v in self._voices if v.get("locale") == locale]
        for v in matches:
            short = v.get("short", "").split("-")[-1]
            gender = "Nữ" if v.get("gender") == "Female" else "Nam"
            self.voice_combo.addItem(f"{short} ({gender})", v.get("short"))
        if self.voice_combo.count() == 0:
            self.voice_combo.addItem(locale, locale)

    # ---------------- run ----------------
    def run(self):
        if self.worker and self.worker.isRunning():
            return
        text = self.text_edit.toPlainText().strip()
        if not text:
            self.status.setText("Nhập văn bản trước")
            return
        out = self.out_edit.text().strip()
        if not out:
            self.status.setText("Chọn file xuất")
            return
        voice = self.voice_combo.currentData() or "vi-VN-HoaiMyNeural"
        rate = f"{self.rate_slider.value():+d}%"
        volume = f"{self.volume_slider.value():+d}%"
        pitch = f"{self.pitch_slider.value():+d}Hz"

        self.status.setText("Đang tạo giọng nói...")
        self._style_status(self.ACCENT, f"{self.ACCENT}22")
        self.progress.setRange(0, 0)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.worker = MediaJob(
            ams.tts_speech, text, out,
            voice=voice, rate=rate, volume=volume, pitch=pitch,
        )

        def on_progress(value):
            try:
                self.progress.setRange(0, 1000)
                self.progress.setValue(int(max(0.0, min(1.0, float(value))) * 1000))
            except (TypeError, ValueError):
                pass

        def on_done(result):
            self.status.setText("✔ " + Path(str(result)).name[-40:])
            self._style_status(self.ACCENT, f"{self.ACCENT}22")
            self.progress.setRange(0, 1000)
            self.progress.setValue(1000)
            self._finish()
            show_toast("Đã tạo giọng nói: " + str(result))

        def on_error(msg):
            self.status.setText("Lỗi: " + str(msg)[:70])
            self._style_status("#FF6B7A", "#3A1F2A")
            self.progress.setRange(0, 1000)
            self.progress.setValue(0)
            self._finish()

        self.worker.progress.connect(on_progress)
        self.worker.done.connect(on_done)
        self.worker.error.connect(on_error)
        self.worker.finished.connect(
            lambda job=self.worker: (self.worker is job)
            and setattr(self, "worker", None)
        )
        self.worker.start()

    def _style_status(self, color, background):
        self.status.setStyleSheet(
            f"color:{color}; background:{background}; border-radius:8px; "
            "padding:3px 8px; font-size:10px;"
        )

    def _finish(self):
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def _cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("Đang hủy...")


class ToolCard(QFrame):
    ACCENTS = ["#22D3EE", "#34D399", "#A78BFA", "#F472B6", "#FBBF24", "#60A5FA"]

    def __init__(self, title, fields, job, accent=None, parent=None):
        super().__init__(parent)
        accent = accent or self.ACCENTS[0]
        self.setObjectName("mediaCard")
        self.job_fn = job
        self.edits = {}
        self.setStyleSheet(f"""
            QFrame#mediaCard {{
                background: #111827; border: 1px solid #24304A;
                border-radius: 14px;
            }}
            QFrame#mediaCard:hover {{ border-color: {accent}88; }}
            QLabel#cardTitle {{
                color: #E9ECF5; font-size: 13px; font-weight: 700;
            }}
            QLabel#cardIcon {{
                background: {accent}22; color: {accent}; border-radius: 8px;
                font-size: 15px; font-weight: bold; min-width: 28px;
            }}
            QLineEdit {{
                background: #0D1424; border: 1px solid #26304A; border-radius: 8px;
                padding: 6px 9px; color: #E9ECF5; font-size: 12px;
            }}
            QPushButton#primary {{
                background: {accent}; color: #07160A; border: none;
                border-radius: 8px; padding: 6px 12px; font-weight: 700;
            }}
            QPushButton#ghost {{
                background: #172033; border: 1px solid #2E3A55; border-radius: 8px;
                color: #B9C4DA; padding: 5px 9px;
            }}
            QProgressBar {{
                background: #1B2436; border: none; height: 5px;
                border-radius: 3px;
            }}
            QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        head = QHBoxLayout()
        icon = QLabel("◆")
        icon.setObjectName("cardIcon")
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(28, 28)
        icon.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        head.addWidget(icon)
        label = QLabel(title)
        label.setObjectName("cardTitle")
        head.addWidget(label, 1)
        self.status = QLabel("Sẵn sàng")
        self.status.setFixedHeight(22)
        self.status.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.status.setStyleSheet(
            f"color:#8E9AB5; background:{accent}18; border-radius:8px; "
            "padding:3px 8px; font-size:10px;"
        )
        head.addWidget(self.status)
        layout.addLayout(head)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(5)
        for row, spec in enumerate(fields):
            caption = QLabel(spec["label"])
            caption.setStyleSheet("color:#8E9AB5; font-size:11px;")
            caption.setMinimumWidth(88)
            form.addWidget(caption, row, 0)
            edit = QLineEdit(str(spec["default"]))
            self.edits[spec["key"]] = edit
            form.addWidget(edit, row, 1)
            kind = spec["kind"]
            if kind in ("file", "save", "folder", "files"):
                button = QPushButton("📁" if kind != "save" else "💾")
                button.setObjectName("ghost")
                button.setMaximumWidth(34)
                button.clicked.connect(
                    lambda _checked=False, k=spec["key"], t=kind: self._browse(k, t)
                )
                form.addWidget(button, row, 2)
        layout.addLayout(form)

        controls = QHBoxLayout()
        self.run_btn = QPushButton("▶ Chạy")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        controls.addWidget(self.run_btn)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.setObjectName("ghost")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        controls.addWidget(self.cancel_btn)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFormat("")
        layout.addWidget(self.progress)
        self.worker = None
        self.accent = accent

    def _browse(self, key, kind):
        edit = self.edits[key]
        if kind == "folder":
            path = QFileDialog.getExistingDirectory(self, "Chọn thư mục", edit.text())
        elif kind == "files":
            paths, _ = QFileDialog.getOpenFileNames(self, "Chọn file")
            path = ";".join(paths)
        elif kind == "save":
            path, _ = QFileDialog.getSaveFileName(self, "Lưu file", edit.text())
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Chọn file", edit.text())
        if path:
            edit.setText(path)

    def values(self):
        return {key: edit.text().strip() for key, edit in self.edits.items()}

    def run(self):
        if self.worker and self.worker.isRunning():
            return
        self.status.setText("Đang chạy")
        self.status.setStyleSheet(
            f"color:{self.accent}; background:{self.accent}22; "
            "border-radius:8px; padding:3px 8px; font-size:10px;"
        )
        self.progress.setRange(0, 0)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.worker = MediaJob(self.job_fn, self.values())

        def on_progress(value):
            try:
                percent = max(0, min(1, float(value)))
                self.progress.setRange(0, 1000)
                self.progress.setValue(int(percent * 1000))
            except (TypeError, ValueError):
                pass

        def on_done(result):
            self.status.setText(str(result)[:90])
            self.status.setStyleSheet(
                "color:#8E9AB5; background:#1B2436; border-radius:8px; "
                "padding:3px 8px; font-size:10px;"
            )
            self.progress.setRange(0, 1000)
            self.progress.setValue(1000)
            self.run_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)

        self.worker.progress.connect(on_progress)
        self.worker.done.connect(on_done)
        self.worker.error.connect(
            lambda message: (
                self.status.setText("Lỗi: " + message[:60]),
                self.status.setStyleSheet(
                    "color:#FF6B7A; background:#3A1F2A; border-radius:8px; "
                    "padding:3px 8px; font-size:10px;"
                ),
                self.run_btn.setEnabled(True),
                self.cancel_btn.setEnabled(False),
                self.progress.setRange(0, 1000),
            )
        )
        self.worker.finished.connect(
            lambda w=self.worker: setattr(self, "worker", None)
        )
        self.worker.start()

    def _cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("Đang hủy...")


class MediaStudioPage(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = ams.load_settings()
        self.output = self.settings.get("output", str(Path.home() / "Videos" / "MediaStudio"))
        Path(self.output).mkdir(parents=True, exist_ok=True)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        title = QLabel("Media Studio")
        title.setObjectName("title")
        root.addWidget(title)
        sub = QLabel(
            "Một nguồn video · tool overlay · preview rộng · xuất video đồng bộ vị trí."
        )
        sub.setObjectName("subtitle")
        root.addWidget(sub)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Thư mục output:"))
        self.output_edit = QLineEdit(self.output)
        out_row.addWidget(self.output_edit, 1)
        browse = QPushButton("📁")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse_output)
        out_row.addWidget(browse)
        root.addLayout(out_row)

        self.tabs = QTabWidget()
        self.editor = EditorTab(self)
        self.tabs.addTab(self.editor, "Dựng video")
        self.tabs.addTab(self._scroll(self._video_tab()), "Tiện ích")
        self.audio_editor = AudioEditor(self)
        self.tabs.addTab(self.audio_editor, "Audio")
        self.image_editor = ImageEditor(self)
        self.tabs.addTab(self.image_editor, "Ảnh")
        self.slides_editor = PhotoVideoEditor(self)
        self.tabs.addTab(self.slides_editor, "Photo → Video")
        self.tabs.addTab(SubtitleEditor(self), "Phụ đề")
        self.tabs.addTab(MediaPage(), "Media Download")
        self.tabs.addTab(self._scroll(self._ai_tab()), "AI")
        self.tabs.addTab(StudioToolsPage(self), "Dự án+")
        root.addWidget(self.tabs, 1)

    # ---------------- helpers ----------------
    def _scroll(self, widget):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setWidget(widget)
        return area

    def _browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "Thư mục output", self.output_edit.text())
        if path:
            self.output_edit.setText(path)
            self.output = path
            self.settings["output"] = path
            ams.save_settings(self.settings)

    def _out(self, name):
        return str(Path(self.output_edit.text().strip() or self.output) / name)

    def _next_pos(self, layout):
        index = sum(
            1 for i in range(layout.count())
            if isinstance(layout.itemAt(i).widget(), (ToolCard, TtsCard))
        )
        return index // 2 + 1, index % 2

    def _add(self, layout, title, fields, job):
        colors = ToolCard.ACCENTS
        index = sum(
            1 for i in range(layout.count())
            if isinstance(layout.itemAt(i).widget(), (ToolCard, TtsCard))
        )
        accent = colors[index % len(colors)]
        row, col = self._next_pos(layout)
        layout.addWidget(ToolCard(title, fields, job, accent=accent), row, col)

    def _v(self, values, key, default=""):
        return values.get(key) or default

    # ---------------- tabs ----------------
    def _video_tab(self):
        widget = QWidget()
        layout = QGridLayout(widget)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(10)
        banner = QLabel("🧩  TIỆN ÍCH VIDEO — gộp, GIF, thumbnail, phân tích cảnh")
        banner.setObjectName("section")
        banner.setStyleSheet("color:#94A3B8; font-size:11px; padding:2px 0 6px;")
        layout.addWidget(banner, 0, 0, 1, 2)
        src = field("src", "Video đầu vào", kind="file")
        out = field("out", "File output", kind="save")

        self._add(layout, "Gộp video", [
            field("files", "Các video (;` phân cách)", kind="files"), out,
        ], lambda v, progress_cb=None, cancel_cb=None: ams.video_merge(
            [x for x in self._v(v, "files").split(";") if x],
            self._v(v, "out", self._out("merged.mp4")), progress_cb, cancel_cb))

        self._add(layout, "Video → GIF", [
            src, field("start", "Bắt đầu", "0"),
            field("length", "Thời lượng", "3"),
            field("fps", "FPS", "12"),
            field("out", "File GIF", self._out("clip.gif"), "save"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.video_gif(
            self._v(v, "src"), self._v(v, "out", self._out("clip.gif")),
            self._v(v, "start", "0"), self._v(v, "length", "3"),
            self._v(v, "fps", "12"), progress_cb, cancel_cb))

        self._add(layout, "Ảnh thumbnail tại thời điểm", [
            src, field("at", "Giây", "1"),
            field("out", "File ảnh", self._out("thumb.jpg"), "save"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.video_thumbnail(
            self._v(v, "src"), self._v(v, "out", self._out("thumb.jpg")),
            self._v(v, "at", "1"), progress_cb, cancel_cb))

        self._add(layout, "Phát hiện đoạn im lặng", [
            src, field("noise", "Ngưỡng dB", "-35dB"),
            field("minimum", "Tối thiểu (s)", "0.4"),
        ], lambda v, progress_cb=None, cancel_cb=None: str(ams.detect_silence(
            self._v(v, "src"), self._v(v, "noise", "-35dB"),
            self._v(v, "minimum", "0.4"))))

        self._add(layout, "Phát hiện cảnh (scene cut)", [
            src, field("threshold", "Ngưỡng", "0.3"),
        ], lambda v, progress_cb=None, cancel_cb=None: str(ams.detect_scenes(
            self._v(v, "src"), self._v(v, "threshold", "0.3"))))

        self._add(layout, "Collage", [
            field("files", "Các ảnh (;` phân cách)", kind="files"),
            field("cols", "Số cột", "3"), field("cell", "Kích thước ô", "320"), out,
        ], lambda v, progress_cb=None, cancel_cb=None: ams.image_collage(
            [x for x in self._v(v, "files").split(";") if x],
            self._v(v, "out", self._out("collage.png")),
            self._v(v, "cols", "3"), self._v(v, "cell", "320")))

        self._add(layout, "Batch thư mục", [
            field("folder", "Thư mục ảnh", kind="folder"),
            field("outfolder", "Thư mục output", kind="folder"),
            field("op", "resize/grayscale/auto/convert", "resize"),
            field("value", "Giá trị", "800"), field("fmt", "Định dạng", "JPG"),
        ], lambda v, progress_cb=None, cancel_cb=None: f"Đã xử lý {ams.image_batch(
            self._v(v, "folder"), self._v(v, "outfolder"),
            self._v(v, "op", "resize"), self._v(v, "value", "800"),
            self._v(v, "fmt", "JPG"))} file")

        self._add(layout, "OCR ảnh (cần Tesseract)", [
            src, field("lang", "Ngôn ngữ", "vie"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.image_ocr(self._v(v, "src"), self._v(v, "lang", "vie")))

        return widget

    def _ai_tab(self):
        widget = QWidget()
        layout = QGridLayout(widget)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(10)
        banner = QLabel("🤖  AI TOOLS — tạo ảnh/chat, dịch phụ đề, TTS")
        banner.setObjectName("section")
        banner.setStyleSheet("color:#94A3B8; font-size:11px; padding:2px 0 6px;")
        layout.addWidget(banner, 0, 0, 1, 2)
        self._add(layout, "Tạo ảnh AI (Pollinations)", [
            field("prompt", "Prompt", "a cinematic cyberpunk city"),
            field("w", "Rộng", "768"), field("h", "Cao", "768"),
            field("out", "File ảnh", self._out("ai_image.png"), "save"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.pollinations_image(
            self._v(v, "prompt"), self._v(v, "out", self._out("ai_image.png")),
            self._v(v, "w", "768"), self._v(v, "h", "768")))
        self._add(layout, "Chat AI", [
            field("prompt", "Câu hỏi", "Viết giới thiệu ngắn về PC NetShare"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.pollinations_chat(self._v(v, "prompt")))
        self._add(layout, "Dịch phụ đề SRT", [
            field("src", "File SRT", kind="file"),
            field("target", "Ngôn ngữ đích", "vi"),
            field("out", "File SRT mới", self._out("translated.srt"), "save"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.translate_srt(
            self._v(v, "src"), self._v(v, "out", self._out("translated.srt")),
            self._v(v, "target", "vi")))
        # Text to Voice — kiểm soát tốc độ / cường độ / âm lượng / ngôn ngữ / giọng.
        tts = TtsCard()
        tts.set_default_out(self._out("speech.wav"))
        row, col = self._next_pos(layout)
        layout.addWidget(tts, row, col)
        self._add(layout, "Tăng chất lượng prompt", [
            field("prompt", "Prompt gốc", "a girl in the rain"),
            field("style", "cinematic/anime/product/nature", "cinematic"),
        ], lambda v, progress_cb=None, cancel_cb=None: ams.prompt_enhance(
            self._v(v, "prompt"), self._v(v, "style", "cinematic")))
        return widget

    def _project_tab(self):
        widget = QWidget()
        layout = QGridLayout(widget)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(10)
        banner = QLabel("📂  DỰ ÁN — lưu/mở cấu hình và việc đã làm")
        banner.setObjectName("section")
        banner.setStyleSheet("color:#94A3B8; font-size:11px; padding:2px 0 6px;")
        layout.addWidget(banner, 0, 0, 1, 2)
        self._add(layout, "Lưu dự án", [
            field("name", "Tên dự án", "media_project"),
            field("note", "Ghi chú", ""),
        ], self._save_project)
        self._add(layout, "Mở dự án", [
            field("path", "File .json", kind="file"),
        ], lambda v, progress_cb=None, cancel_cb=None: json.dumps(
            ams.load_project(self._v(v, "path")), ensure_ascii=False, indent=2)[:2000])
        info = QLabel(
            "Các tác vụ chạy bằng QThread riêng, có progress/hủy. "
            "Cấu hình lưu tại %APPDATA%\\PCNetShare\\media_studio.json."
        )
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)
        return widget

    def _save_project(self, values, progress_cb=None, cancel_cb=None):
        name = self._v(values, "name", "media_project")
        data = {
            "name": name,
            "note": self._v(values, "note"),
            "output": self.output_edit.text(),
            "time": str(Path(name)),
        }
        path = self._out(f"{name}.json")
        ams.save_project(path, data)
        self.settings["recent"] = ([path] + self.settings.get("recent", []))[:10]
        ams.save_settings(self.settings)
        return path
