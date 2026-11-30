"""Dựng ảnh & Photo→Video: 1 nguồn, preview rộng, tool áp dụng rồi xuất."""
from __future__ import annotations

import os
import random
import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QSlider, QVBoxLayout, QListView, QWidget,
)

from ..services import ams
from .media_job import MediaJob
from .studio_tools import EXPORT_PRESETS, LayerList, UndoMixin, show_toast
from .videoeditor import VideoCanvas

ACCENT_IMAGE = "#F472B6"
ACCENT_SLIDES = "#A78BFA"

SHAPE_OPTIONS = (
    ("Tròn (mặc định)", "circle"), ("Chữ nhật bo góc", "rounded"),
    ("Vuông", "square"), ("Kim cương", "diamond"), ("Tam giác", "triangle"),
    ("Lục giác", "hexagon"), ("Ngôi sao", "star"), ("Không cắt", "none"),
)
MOTION_OPTIONS = (
    ("Không xoay", "none"), ("Xoay liên tục", "spin"),
    ("Xoay ngược", "spin_reverse"), ("Đung đưa", "sway"),
    ("Nghiêng dần", "tilt"), ("Lắc lư", "wobble"), ("Nhịp pulsing", "pulse"),
)


def _clamp(value, low, high):
    return max(low, min(high, value))


class PanelHelpers:
    """Widget dùng chung cho các panel tool bên phải."""

    def _section(self, title, hint, accent):
        frame = QFrame()
        frame.setObjectName("toolSection")
        frame.setStyleSheet(f"""
            QFrame#toolSection {{ background:#111827; border:1px solid #232D45; border-radius:12px; }}
            QLabel#sectionTitle {{ color:{accent}; font-weight:700; font-size:11px; letter-spacing:0.6px; }}
            QLabel#sectionHint {{ color:#77839C; font-size:10px; }}
            QLabel {{ color:#A9B4C9; font-size:11px; }}
            QLineEdit {{ background:#0C1220; border:1px solid #26304A; border-radius:7px;
                padding:5px 8px; color:#E9ECF5; font-size:11px; }}
            QLineEdit:focus {{ border-color:{accent}; }}
            QPushButton#pick {{ background:#1B2437; border:1px solid #2F3B57; border-radius:7px;
                padding:5px 10px; font-size:11px; color:#C4CDDF; }}
            QPushButton#pick:hover {{ border-color:{accent}; color:{accent}; }}
            QPushButton#apply {{ background:{accent}; color:#06121A; border:none;
                border-radius:8px; padding:7px 12px; font-weight:700; font-size:11px; }}
            QPushButton#ghostSmall {{ background:transparent; border:1px solid #2F3B57;
                border-radius:7px; padding:6px 10px; color:#93A0B8; font-size:11px; }}
            QPushButton#ghostSmall:hover {{ color:#E9ECF5; border-color:#4A5A85; }}
            QSlider::groove:horizontal {{ height:4px; background:#1D2638; border-radius:2px; }}
            QSlider::sub-page:horizontal {{ background:{accent}; border-radius:2px; }}
            QSlider::handle:horizontal {{ background:#E9ECF5; width:12px; height:12px;
                margin:-4px 0; border-radius:6px; }}
            QComboBox {{ background:#0C1220; border:1px solid #26304A; border-radius:7px;
                padding:4px 8px; font-size:11px; }}
        """)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 11)
        layout.setSpacing(7)
        head = QLabel(title)
        head.setObjectName("sectionTitle")
        layout.addWidget(head)
        if hint:
            sub = QLabel(hint)
            sub.setObjectName("sectionHint")
            sub.setWordWrap(True)
            layout.addWidget(sub)
        return frame, layout

    def _apply_button(self, text, accent, callback):
        button = QPushButton(text)
        button.setObjectName("apply")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _labeled(self, layout, label, widget):
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        row.addWidget(widget, 1)
        layout.addLayout(row)
        return widget

    def _slider_row(self, layout, label, low, high, value, suffix=""):
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setMinimumWidth(76)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        value_label = QLabel(f"{value}{suffix}")
        value_label.setMinimumWidth(48)
        value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        slider.valueChanged.connect(lambda v: value_label.setText(f"{v}{suffix}"))
        row.addWidget(caption)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        layout.addLayout(row)
        return slider

    def _file_row(self, layout, label, kind, callback=None, button_text="Chọn"):
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setMinimumWidth(76)
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText("Chưa chọn")
        button = QPushButton(button_text)
        button.setObjectName("pick")
        button.setFixedWidth(56)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda: self._pick_file(edit, kind, callback))
        row.addWidget(caption)
        row.addWidget(edit, 1)
        row.addWidget(button)
        layout.addLayout(row)
        return edit

    def _pick_file(self, edit, kind, callback):
        filters = {
            "image": "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;Tất cả (*.*)",
            "audio": "Âm thanh (*.mp3 *.wav *.m4a *.aac *.flac *.ogg);;Tất cả (*.*)",
            "save": "Tất cả (*.*)",
        }
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file", "", filters.get(kind, "Tất cả (*.*)")
        )
        if path:
            edit.setText(path)
            if callback:
                callback(path)

    def _color_row(self, layout, label, initial):
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setMinimumWidth(76)
        button = QPushButton()
        button.setFixedSize(46, 24)
        button.setCursor(Qt.PointingHandCursor)
        state = {"color": initial.upper()}

        def paint():
            button.setStyleSheet(
                f"background:{state['color']}; border:1px solid #4A5A85; border-radius:6px;"
            )

        def choose():
            color = QColorDialog.getColor(QColor(state["color"]), self, "Chọn màu")
            if color.isValid():
                state["color"] = color.name().upper()
                paint()

        paint()
        button.clicked.connect(choose)
        row.addWidget(caption)
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        return state

    def _build_source_card(self, title, meta, button_text, callback, accent):
        card = QFrame()
        card.setObjectName("srcCard")
        card.setStyleSheet(f"""
            QFrame#srcCard {{ background:#101725; border:1px solid #24304A; border-radius:12px; }}
            QLabel#srcTitle {{ color:{accent}; font-weight:700; font-size:11px; letter-spacing:1px; }}
            QLabel#srcMeta {{ color:#8E9AB5; font-size:11px; }}
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        head = QHBoxLayout()
        head.addWidget(QLabel(title))
        head.itemAt(0).widget().setObjectName("srcTitle")
        head.addStretch(1)
        head.addWidget(meta)
        meta.setObjectName("srcMeta")
        layout.addLayout(head)
        row = QHBoxLayout()
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText(button_text)
        row.addWidget(edit, 1)
        pick = QPushButton(button_text)
        pick.setCursor(Qt.PointingHandCursor)
        pick.setStyleSheet(
            f"QPushButton{{background:{accent};color:#08111A;border:none;border-radius:8px;"
            "padding:8px 16px;font-weight:700;}"
            "QPushButton:hover{background:#FFFFFF;}"
        )
        pick.clicked.connect(callback)
        row.addWidget(pick)
        layout.addLayout(row)
        return card, edit

    def _build_preview_card(self, canvas, extra_row=None):
        card = QFrame()
        card.setObjectName("previewCard")
        card.setStyleSheet("""
            QFrame#previewCard { background:#080B12; border:1px solid #1D2637; border-radius:14px; }
            QLabel { color:#8E9AB5; font-size:11px; }
            QPushButton#transport { background:#172033; border:1px solid #2C3855;
                border-radius:8px; padding:4px 10px; color:#E9ECF5; }
            QPushButton#transport:hover { border-color:#A78BFA; color:#A78BFA; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(7)
        layout.addWidget(canvas, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        selection_label = QLabel("Chưa chọn lớp nào")
        row.addWidget(selection_label, 1)
        delete = QPushButton("Xóa mục chọn")
        delete.setObjectName("transport")
        delete.clicked.connect(canvas.remove_selected)
        row.addWidget(delete)
        layout.addLayout(row)
        if extra_row is not None:
            layout.addLayout(extra_row)
        return card, selection_label

    def _build_applied_card(self):
        card = QFrame()
        card.setObjectName("appliedCard")
        card.setStyleSheet("""
            QFrame#appliedCard { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel#appliedTitle { color:#94A3B8; font-size:10px; font-weight:700; letter-spacing:1px; }
            QLabel#appliedCount { color:#64748B; font-size:10px; }
            QPushButton#clearAll { background:transparent; border:1px solid #2C3855;
                border-radius:7px; padding:3px 9px; color:#93A0B8; font-size:10px; }
            QPushButton#clearAll:hover { color:#FF8B98; border-color:#7A3340; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(5)
        head = QHBoxLayout()
        title = QLabel("ĐÃ ÁP DỤNG")
        title.setObjectName("appliedTitle")
        head.addWidget(title)
        count = QLabel("Chưa có thay đổi")
        count.setObjectName("appliedCount")
        head.addWidget(count)
        head.addStretch(1)
        clear = QPushButton("Xóa tất cả")
        clear.setObjectName("clearAll")
        clear.clicked.connect(self.clear_all)
        head.addWidget(clear)
        layout.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(46)
        host = QWidget()
        chips_layout = QHBoxLayout(host)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(6)
        scroll.setWidget(host)
        layout.addWidget(scroll)
        return card, count, chips_layout

    def _add_chip(self, layout, text, remover):
        chip = QPushButton("✕  " + text)
        chip.setCursor(Qt.PointingHandCursor)
        chip.setStyleSheet(
            "QPushButton{background:#182134;border:1px solid #2B3652;border-radius:12px;"
            "padding:4px 10px;font-size:11px;color:#B9C4DA;}"
            "QPushButton:hover{color:#FF8B98;border-color:#7A3340;}"
        )
        chip.clicked.connect(remover)
        layout.addWidget(chip)

    def _finish_chips(self, count_label, chips_layout):
        while chips_layout.count():
            item = chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        return chips_layout

    def _export_section(self, title, hint, accent, format_items, button_text):
        frame, layout = self._section(title, hint, accent)
        self.format_combo = QComboBox()
        for name, value in format_items:
            self.format_combo.addItem(name, value)
        self._labeled(layout, "Định dạng", self.format_combo)

        self.preset_combo = QComboBox()
        for name, preset in EXPORT_PRESETS.items():
            self.preset_combo.addItem(name, preset)
        self._labeled(layout, "Preset xuất", self.preset_combo)
        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel("Lưu tại")
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Chọn nơi lưu")
        row.addWidget(self.out_edit, 1)
        browse = QPushButton("…")
        browse.setObjectName("pick")
        browse.setFixedWidth(34)
        browse.clicked.connect(self._browse_output)
        row.addWidget(browse)
        layout.addLayout(row)

        self.export_btn = QPushButton(button_text)
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setStyleSheet(
            "QPushButton{background:#39FF14;color:#04140A;border:none;border-radius:9px;"
            "padding:11px 14px;font-weight:800;font-size:12px;letter-spacing:0.5px;}"
            "QPushButton:hover{background:#6BFF55;}"
            "QPushButton:disabled{background:#1E2A22;color:#5F7A66;}"
        )
        self.export_btn.setEnabled(False)
        layout.addWidget(self.export_btn)

        row2 = QHBoxLayout()
        self.cancel_btn = QPushButton("Hủy xuất")
        self.cancel_btn.setObjectName("ghostSmall")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_export)
        row2.addWidget(self.cancel_btn)
        self.open_btn = QPushButton("📂 Mở thư mục")
        self.open_btn.setObjectName("ghostSmall")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_folder)
        row2.addWidget(self.open_btn)
        row2.addStretch(1)
        layout.addLayout(row2)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFormat("")
        self.progress.setFixedHeight(6)
        self.progress.setStyleSheet(
            "QProgressBar{background:#1B2436;border:none;border-radius:3px;}"
            "QProgressBar::chunk{background:#39FF14;border-radius:3px;}"
        )
        layout.addWidget(self.progress)
        self.export_status = QLabel("Chưa xuất")
        self.export_status.setObjectName("sectionHint")
        self.export_status.setWordWrap(True)
        layout.addWidget(self.export_status)
        self.format_combo.currentIndexChanged.connect(self._format_changed)
        return frame

    def _format_changed(self, _index=None):
        extension = self.format_combo.currentData()
        current = self.out_edit.text().strip()
        if current and extension:
            self.out_edit.setText(str(Path(current).with_suffix(extension)))

    def _open_folder(self):
        if self._last_out:
            from PySide6.QtCore import QUrl, QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_out).parent)))

    def _set_export_progress(self, value):
        try:
            self.progress.setValue(int(_clamp(float(value), 0.0, 1.0) * 1000))
        except (TypeError, ValueError):
            pass

    def _export_done_common(self, result):
        self._last_out = str(result)
        self.progress.setValue(1000)
        self.export_status.setText("Đã xuất: " + str(result))
        self.export_status.setStyleSheet("color:#6BFF8F; font-size:10px;")
        self.open_btn.setEnabled(True)
        show_toast("Đã xuất: " + Path(str(result)).name)

    def _export_error_common(self, message):
        self.progress.setValue(0)
        self.export_status.setText("Lỗi xuất: " + str(message)[:160])
        self.export_status.setStyleSheet("color:#FF8B98; font-size:10px;")

    def _export_finished_common(self):
        self.export_btn.setEnabled(bool(self.src) if hasattr(self, "src") else bool(self.images))
        self.cancel_btn.setEnabled(False)

    def _cancel_export(self):
        if self._job and self._job.isRunning():
            self._job.cancel()
            self.export_status.setText("Đang hủy...")


class ImageEditor(UndoMixin, PanelHelpers, QWidget):
    """Tab Ảnh: chọn 1 ảnh, preview rộng, tool áp dụng rồi xuất ảnh."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.src = ""
        self.info = {}
        self.edit = {}
        self._job = None
        self._preview_job = None
        self._pending_preview = False
        self._last_out = ""
        self._preview_path = ""
        self._init_undo()
        self.setAcceptDrops(True)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)

        card, self.src_edit = self._build_source_card(
            "NGUỒN ẢNH", QLabel("Chưa chọn ảnh"), "🖼  Chọn ảnh",
            self.choose_source, ACCENT_IMAGE,
        )
        self.src_meta = card.findChildren(QLabel)[-1]
        left.addWidget(card)

        self.canvas = VideoCanvas()
        self.canvas.placeholder = "CHỌN ẢNH ĐỂ BẮT ĐẦU\nCác lớp chữ/logo kéo thả tại đây"
        self.canvas.selectionChanged.connect(self._on_selection)
        self.canvas.layersChanged.connect(self.refresh_chips)
        self.canvas.changed.connect(self.canvas.update)
        preview, self.sel_label = self._build_preview_card(self.canvas)
        left.addWidget(preview, 1)

        applied, self.applied_count, self.chips_layout = self._build_applied_card()
        left.addWidget(applied)
        self.layer_list = LayerList(self.canvas, self.refresh_chips)
        left.addWidget(self.layer_list)
        root.addLayout(left, 1)
        root.addWidget(self._build_tool_panel())
        self.refresh_chips()

    # ---------------- nguồn ----------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        path = urls[0].toLocalFile()
        if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")):
            self.load_source(path)

    def choose_source(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh nguồn", "",
            "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;Tất cả (*.*)",
        )
        if path:
            self.load_source(path)

    def load_source(self, path):
        self.src = path
        self.src_edit.setText(path)
        self.canvas.set_frame(None)
        self.canvas.set_poster(None)
        self.canvas.clear_overlays()
        self.edit.clear()
        self.refresh_chips()
        self.src_meta.setText("Đang chuẩn bị preview...")
        self.export_btn.setEnabled(False)
        try:
            width, height = ams.image_size(path)
        except Exception:
            width = height = 0
        self.info = {"width": width, "height": height}
        self.src_meta.setText(
            f"{width}×{height} · {Path(path).suffix.upper().lstrip('.')}"
            if width else "Không đọc được ảnh"
        )
        self.canvas.set_aspect(width / height if height else 1)
        self.canvas.set_output_aspect(None)
        format_items = self._format_items()
        extension = self.format_combo.currentData() or ".png"
        output_dir = self.page.output_edit.text().strip() or self.page.output
        stem = Path(path).stem
        self.out_edit.setText(str(Path(output_dir) / f"{stem}_edited{extension}"))
        self.trim_start.setText("0")
        self.trim_end.setText(str(width))
        self.trim_top.setText("0")
        self.trim_bottom.setText(str(height))
        self._refresh_preview()

    def _render_preview(self, edit):
        path = os.path.join(tempfile.gettempdir(), f"ms_img_preview_{os.getpid()}.png")
        ams.render_image(self.src, path, edit)
        width, height = ams.image_size(path)
        return path, width, height

    def _refresh_preview(self):
        if not self.src:
            return
        if self._preview_job and self._preview_job.isRunning():
            self._pending_preview = True
            return
        base = dict(self.edit)
        base["overlays"] = []
        self._preview_job = MediaJob(self._render_preview, base)
        self._preview_job.done.connect(self._preview_ready)
        self._preview_job.error.connect(
            lambda message: self.src_meta.setText("Preview lỗi: " + message[:60])
        )
        self._preview_job.start()

    def _preview_ready(self, payload):
        if not payload:
            return
        path, width, height = payload
        self._preview_path = path
        self.canvas.set_poster(path)
        self.canvas.set_aspect(width / height if height else 1)
        self.canvas.set_output_aspect(None)
        self.export_btn.setEnabled(True)
        self.export_status.setText("Sẵn sàng xuất ảnh.")
        if self._pending_preview:
            self._pending_preview = False
            self._refresh_preview()

    def _on_selection(self, overlay):
        if overlay is None:
            self.sel_label.setText("Chưa chọn lớp nào")
        elif overlay.kind == "text":
            self.sel_label.setText("Đang chọn chữ: " + overlay.text[:24])
        else:
            self.sel_label.setText("Đang chọn logo: " + Path(overlay.path).name[:24])

    # ---------------- panel tool ----------------
    def _build_tool_panel(self):
        wrapper = QWidget()
        wrapper.setMinimumWidth(392)
        wrapper.setMaximumWidth(438)
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)
        layout.addWidget(self._section_crop())
        layout.addWidget(self._section_resize())
        layout.addWidget(self._section_transform())
        layout.addWidget(self._section_adjust())
        layout.addWidget(self._section_filter())
        layout.addWidget(self._section_auto())
        layout.addWidget(self._section_text())
        layout.addWidget(self._section_logo())
        layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._build_export())
        return wrapper

    def _section_crop(self):
        frame, layout = self._section("CẮT ẢNH", "Tọa độ tính bằng pixel trên ảnh gốc.", ACCENT_IMAGE)
        row = QHBoxLayout()
        row.setSpacing(5)
        for label, attr in (("Trái", "trim_start"), ("Trên", "trim_top"),
                            ("Phải", "trim_end"), ("Dưới", "trim_bottom")):
            row.addWidget(QLabel(label))
            edit = QLineEdit("0")
            edit.setMaximumWidth(70)
            setattr(self, attr, edit)
            row.addWidget(edit)
        layout.addLayout(row)
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("Áp dụng cắt", ACCENT_IMAGE, self._apply_crop))
        full = QPushButton("Toàn bộ")
        full.setObjectName("ghostSmall")
        full.clicked.connect(self._crop_full)
        actions.addWidget(full)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _section_resize(self):
        frame, layout = self._section("RESIZE", "Đổi kích thước ảnh trước khi xuất.", "#60A5FA")
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Rộng"))
        self.resize_w = QLineEdit("")
        self.resize_w.setMaximumWidth(80)
        row.addWidget(self.resize_w)
        row.addWidget(QLabel("Cao"))
        self.resize_h = QLineEdit("")
        self.resize_h.setMaximumWidth(80)
        row.addWidget(self.resize_h)
        layout.addLayout(row)
        self.keep_aspect = QCheckBox("Giữ tỉ lệ")
        self.keep_aspect.setChecked(True)
        layout.addWidget(self.keep_aspect)
        layout.addWidget(self._apply_button("Áp dụng resize", "#60A5FA", self._apply_resize))
        return frame

    def _section_transform(self):
        frame, layout = self._section("XOAY / LẬT", "Áp dụng cho toàn bộ ảnh.", "#93C5FD")
        self.rotate_combo = QComboBox()
        for name, value in (("Không", 0), ("90°", 90), ("180°", 180), ("270°", 270)):
            self.rotate_combo.addItem(name, value)
        self._labeled(layout, "Xoay", self.rotate_combo)
        self.flip_combo = QComboBox()
        for name, value in (("Không", ""), ("Ngang", "h"), ("Dọc", "v")):
            self.flip_combo.addItem(name, value)
        self._labeled(layout, "Lật", self.flip_combo)
        layout.addWidget(self._apply_button("Áp dụng biến đổi", "#93C5FD", self._apply_transform))
        return frame

    def _section_adjust(self):
        frame, layout = self._section("MÀU SẮC", "Sáng, tương phản, bão hoà, sắc nét.", "#FBBF24")
        self.preset = QComboBox()
        for name, values in (
            ("Gốc", (1.0, 1.0, 1.0, 1.0)),
            ("Tươi sáng", (1.12, 1.08, 1.25, 1.1)),
            ("Ấm áp", (1.05, 1.05, 1.15, 1.0)),
            ("Đen trắng", (1.0, 1.1, 0.0, 1.1)),
            ("Mờ mịn", (1.05, 0.95, 0.9, 0.7)),
        ):
            self.preset.addItem(name, values)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        self._labeled(layout, "Preset", self.preset)
        self.bright = self._slider_row(layout, "Độ sáng", 50, 180, 100, "%")
        self.contrast = self._slider_row(layout, "Tương phản", 50, 180, 100, "%")
        self.saturation = self._slider_row(layout, "Bão hoà", 0, 200, 100, "%")
        self.sharpness = self._slider_row(layout, "Sắc nét", 0, 200, 100, "%")
        layout.addWidget(self._apply_button("Áp dụng màu", "#FBBF24", self._apply_adjust))
        return frame

    def _section_filter(self):
        frame, layout = self._section("FILTER", "Hiệu ứng nhanh áp dụng lên toàn ảnh.", "#A78BFA")
        self.filter_combo = QComboBox()
        for name, value in (
            ("Không", "none"), ("Đen trắng", "grayscale"), ("Sepia", "sepia"),
            ("Sketch", "sketch"), ("Emboss", "emboss"), ("Blur", "blur"),
            ("Posterize", "posterize"),
        ):
            self.filter_combo.addItem(name, value)
        self._labeled(layout, "Hiệu ứng", self.filter_combo)
        layout.addWidget(self._apply_button("Áp dụng filter", "#A78BFA", self._apply_filter))
        return frame

    def _section_auto(self):
        frame, layout = self._section("AUTO LEVELS", "Tự động cân bằng sáng tối.", "#34D399")
        layout.addWidget(self._apply_button("Áp dụng auto levels", "#34D399", self._apply_auto))
        return frame

    def _section_text(self):
        frame, layout = self._section("CHỮ / WATERMARK", "Thêm chữ vào preview rồi kéo tới vị trí.", ACCENT_IMAGE)
        self.text_input = QLineEdit("PC NetShare")
        self._labeled(layout, "Nội dung", self.text_input)
        self.text_size = self._slider_row(layout, "Cỡ chữ", 1, 15, 5, "%")
        self.text_color = self._color_row(layout, "Màu", "#FFFFFF")
        self.text_opacity = self._slider_row(layout, "Độ đậm", 20, 100, 100, "%")
        self.text_bold = QCheckBox("In đậm")
        self.text_bold.setChecked(True)
        layout.addWidget(self.text_bold)
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("＋ Thêm chữ", ACCENT_IMAGE, self._add_text))
        update = QPushButton("Cập nhật mục chọn")
        update.setObjectName("ghostSmall")
        update.clicked.connect(self._update_selected_text)
        actions.addWidget(update)
        actions.addStretch(1)
        layout.addLayout(actions)
        hint = QLabel("Kéo để di chuyển · lăn chuột đổi cỡ · Delete xóa.")
        hint.setObjectName("sectionHint")
        layout.addWidget(hint)
        return frame

    def _section_logo(self):
        frame, layout = self._section("LOGO / ẢNH", "Chọn ảnh riêng làm logo, kéo trên preview.", "#F472B6")
        self.logo_edit = self._file_row(layout, "Ảnh logo", "image", self._logo_picked)
        self.logo_preview = QLabel("Chưa chọn ảnh")
        self.logo_preview.setAlignment(Qt.AlignCenter)
        self.logo_preview.setFixedHeight(52)
        self.logo_preview.setStyleSheet(
            "border:1px dashed #2F3B57;border-radius:8px;color:#64748B;font-size:10px;"
        )
        layout.addWidget(self.logo_preview)
        self.logo_scale = self._slider_row(layout, "Tỉ lệ", 3, 60, 18, "%")
        self.logo_opacity = self._slider_row(layout, "Độ đậm", 20, 100, 100, "%")
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("＋ Thêm logo", "#F472B6", self._add_logo))
        update = QPushButton("Cập nhật mục chọn")
        update.setObjectName("ghostSmall")
        update.clicked.connect(self._update_selected_logo)
        actions.addWidget(update)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    @staticmethod
    def _format_items():
        return [("PNG", ".png"), ("JPG", ".jpg"), ("WEBP", ".webp"), ("BMP", ".bmp")]

    def _build_export(self):
        frame = self._export_section(
            "XUẤT ẢNH", "Toàn bộ thay đổi được áp dụng khi lưu ảnh.", "#39FF14",
            self._format_items(), "⬇  XUẤT ẢNH",
        )
        self.export_btn.clicked.connect(self.export_image)
        return frame

    # ---------------- áp dụng tool ----------------
    def _preset_changed(self, _index):
        values = self.preset.currentData()
        if not values:
            return
        for slider, value in zip((self.bright, self.contrast, self.saturation, self.sharpness), values):
            slider.setValue(int(round(value * 100)))

    def _apply_crop(self):
        self.push_undo()
        try:
            crop = (int(float(self.trim_start.text() or 0)), int(float(self.trim_top.text() or 0)),
                    int(float(self.trim_end.text() or 0)), int(float(self.trim_bottom.text() or 0)))
        except ValueError:
            QMessageBox.warning(self, "Sai toạ độ", "Toạ độ cắt phải là số nguyên.")
            return
        if crop[2] <= crop[0] or crop[3] <= crop[1]:
            QMessageBox.warning(self, "Sai toạ độ", "Phải > trái và dưới > trên.")
            return
        width = self.info.get("width") or crop[2]
        height = self.info.get("height") or crop[3]
        if crop[0] == 0 and crop[1] == 0 and crop[2] >= width and crop[3] >= height:
            self.edit.pop("crop", None)
        else:
            self.edit["crop"] = crop
        self._refresh_preview()
        self.refresh_chips()

    def _crop_full(self):
        self.push_undo()
        width = self.info.get("width") or 0
        height = self.info.get("height") or 0
        self.trim_start.setText("0")
        self.trim_top.setText("0")
        self.trim_end.setText(str(width))
        self.trim_bottom.setText(str(height))
        self.edit.pop("crop", None)
        self._refresh_preview()
        self.refresh_chips()

    def _apply_resize(self):
        self.push_undo()
        try:
            width = int(float(self.resize_w.text().strip() or 0))
            height = int(float(self.resize_h.text().strip() or 0))
        except ValueError:
            QMessageBox.warning(self, "Sai kích thước", "Nhập số nguyên.")
            return
        if width <= 0 or height <= 0:
            self.edit.pop("width", None)
            self.edit.pop("height", None)
        else:
            self.edit["width"] = width
            self.edit["height"] = height
            self.edit["keep_aspect"] = self.keep_aspect.isChecked()
        self._refresh_preview()
        self.refresh_chips()

    def _apply_transform(self):
        self.push_undo()
        rotate = int(self.rotate_combo.currentData() or 0)
        flip = self.flip_combo.currentData() or ""
        if rotate:
            self.edit["rotate"] = rotate
        else:
            self.edit.pop("rotate", None)
        if flip:
            self.edit["flip"] = flip
        else:
            self.edit.pop("flip", None)
        self._refresh_preview()
        self.refresh_chips()

    def _apply_adjust(self):
        self.push_undo()
        self.edit["adjust"] = {
            "brightness": self.bright.value() / 100,
            "contrast": self.contrast.value() / 100,
            "saturation": self.saturation.value() / 100,
            "sharpness": self.sharpness.value() / 100,
        }
        self._refresh_preview()
        self.refresh_chips()

    def _apply_filter(self):
        self.push_undo()
        value = self.filter_combo.currentData()
        if value == "none":
            self.edit.pop("filter", None)
        else:
            self.edit["filter"] = value
        self._refresh_preview()
        self.refresh_chips()

    def _apply_auto(self):
        self.push_undo()
        self.edit["auto_level"] = True
        self._refresh_preview()
        self.refresh_chips()

    def _add_text(self):
        self.push_undo()
        text = self.text_input.text().strip()
        if not text:
            QMessageBox.warning(self, "Thiếu nội dung", "Nhập chữ trước.")
            return
        self.canvas.add_text(text, self.text_size.value() / 100,
                             self.text_color["color"], self.text_opacity.value() / 100,
                             self.text_bold.isChecked())
        self.canvas.setFocus()

    def _update_selected_text(self):
        self.push_undo()
        item = self.canvas.current()
        if not item or item.kind != "text":
            return
        item.text = self.text_input.text().strip() or item.text
        item.size = self.text_size.value() / 100
        item.color = self.text_color["color"]
        item.opacity = self.text_opacity.value() / 100
        item.bold = self.text_bold.isChecked()
        self.canvas.update()
        self.refresh_chips()

    def _logo_picked(self, path):
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.logo_preview.setText("Không đọc được ảnh")
            return
        self.logo_preview.setPixmap(
            pixmap.scaled(120, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def _add_logo(self):
        self.push_undo()
        path = self.logo_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu ảnh", "Chọn ảnh logo trước.")
            return
        item = self.canvas.add_image(path, self.logo_scale.value() / 100,
                                     self.logo_opacity.value() / 100)
        if item is None:
            QMessageBox.warning(self, "Ảnh lỗi", "Không đọc được file ảnh này.")
            return
        self.canvas.setFocus()

    def _update_selected_logo(self):
        self.push_undo()
        item = self.canvas.current()
        if not item or item.kind != "image":
            return
        item.size = self.logo_scale.value() / 100
        item.opacity = self.logo_opacity.value() / 100
        self.canvas.update()
        self.refresh_chips()

    # ---------------- chips ----------------
    def _drop(self, *keys):
        self.push_undo()
        for key in keys:
            self.edit.pop(key, None)
        self._refresh_preview()
        self.refresh_chips()

    def _remove_overlay(self, item):
        self.canvas.remove_overlay(item)

    def clear_all(self):
        self.push_undo()
        self.edit.clear()
        self.canvas.clear_overlays()
        self.refresh_chips()
        self._refresh_preview()

    def refresh_chips(self):
        self._finish_chips(self.applied_count, self.chips_layout)
        if not self.src:
            self.chips_layout.addStretch(1)
            self.applied_count.setText("Chưa có thay đổi")
            return
        if self.edit.get("crop"):
            self._add_chip(self.chips_layout, "Cắt ảnh", lambda: self._drop("crop"))
        if self.edit.get("width"):
            self._add_chip(self.chips_layout,
                           f"Resize {self.edit['width']}×{self.edit['height']}",
                           lambda: self._drop("width", "height", "keep_aspect"))
        if self.edit.get("rotate") or self.edit.get("flip"):
            label = "Xoay/lật"
            self._add_chip(self.chips_layout, label,
                           lambda: self._drop("rotate", "flip"))
        if self.edit.get("adjust"):
            self._add_chip(self.chips_layout, "Chỉnh màu", lambda: self._drop("adjust"))
        if self.edit.get("filter"):
            self._add_chip(self.chips_layout, "Filter: " + self.edit["filter"],
                           lambda: self._drop("filter"))
        if self.edit.get("auto_level"):
            self._add_chip(self.chips_layout, "Auto levels", lambda: self._drop("auto_level"))
        for item in self.canvas.overlays:
            if item.kind == "text":
                self._add_chip(self.chips_layout, "Chữ: " + item.text[:16],
                               lambda target=item: self._remove_overlay(target))
            else:
                self._add_chip(self.chips_layout, "Logo: " + Path(item.path).name[:16],
                               lambda target=item: self._remove_overlay(target))
        self.chips_layout.addStretch(1)
        count = max(0, self.chips_layout.count() - 1)
        self.applied_count.setText(f"{count} thay đổi" if count else "Chưa có thay đổi")

    # ---------------- xuất ----------------
    def _browse_output(self):
        extension = self.format_combo.currentData() or ".png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu ảnh", self.out_edit.text(), f"Ảnh (*{extension});;Tất cả (*.*)"
        )
        if path:
            if not Path(path).suffix:
                path += extension
            self.out_edit.setText(path)

    def export_image(self):
        if not self.src:
            QMessageBox.warning(self, "Thiếu nguồn", "Hãy chọn ảnh nguồn trước.")
            return
        output = self.out_edit.text().strip()
        if not output:
            QMessageBox.warning(self, "Thiếu output", "Chọn nơi lưu ảnh.")
            return
        try:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Không ghi được", str(exc))
            return
        edit = dict(self.edit)
        edit["overlays"] = self.canvas.overlays_data()
        if self.format_combo.currentData() in (".jpg", ".webp"):
            edit["quality"] = 92
        self.export_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.open_btn.setEnabled(False)
        self.progress.setValue(0)
        self.export_status.setText("Đang xuất ảnh...")
        self._job = MediaJob(ams.render_image, self.src, output, edit)
        self._job.progress.connect(self._set_export_progress)
        self._job.done.connect(self._export_done_common)
        self._job.error.connect(self._export_error_common)
        self._job.finished.connect(self._export_finished_common)
        self._job.start()


class PhotoVideoEditor(UndoMixin, PanelHelpers, QWidget):
    """Tab Photo→Video: nhiều ảnh, timeline thumbnail, tool rồi xuất video."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.src = ""
        self.images: list[str] = []
        self.original_order: list[str] = []
        self.current_index = 0
        self.edit = {}
        self._job = None
        self._last_out = ""
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self._next_image)
        self._fx_timer = QTimer(self)
        self._fx_timer.timeout.connect(self._cycle_effect)
        self._fx_frames: list[QPixmap] = []
        self._fx_index = 0
        self._fx_job = None
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._advance_animation)
        self._anim_timer.start(33)
        self._init_undo()
        self.setAcceptDrops(True)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)

        card, self.src_edit = self._build_source_card(
            "DANH SÁCH ẢNH", QLabel("Chưa chọn ảnh"), "＋  Chọn ảnh",
            self.choose_images, ACCENT_SLIDES,
        )
        self.src_meta = card.findChildren(QLabel)[-1]
        left.addWidget(card)

        transport = QHBoxLayout()
        self.play_btn = QPushButton("▶ Phát")
        self.play_btn.setObjectName("transport")
        self.play_btn.setMaximumWidth(92)
        self.play_btn.clicked.connect(self.toggle_play)
        transport.addWidget(self.play_btn)
        self.index_label = QLabel("0 / 0")
        transport.addWidget(self.index_label)
        self.render_status = QLabel("Sẵn sàng")
        self.render_status.setStyleSheet(
            "color:#6BFF8F; font-size:11px; font-weight:700; min-width:190px;"
        )
        transport.addWidget(self.render_status, 1)
        self.canvas = VideoCanvas()
        self.canvas.placeholder = "CHỌN NHỮNG ẢNH ĐỂ DỰNG SLIDESHOW"
        self.canvas.selectionChanged.connect(self._on_selection)
        self.canvas.layersChanged.connect(self.refresh_chips)
        self.canvas.changed.connect(self.canvas.update)
        preview, self.sel_label = self._build_preview_card(self.canvas, transport)
        left.addWidget(preview, 1)

        self.photo_list = QListWidget()
        self.photo_list.setViewMode(QListView.IconMode)
        self.photo_list.setFlow(QListView.LeftToRight)
        self.photo_list.setWrapping(False)
        self.photo_list.setMovement(QListView.Static)
        self.photo_list.setResizeMode(QListView.Adjust)
        self.photo_list.setIconSize(QSize(96, 62))
        self.photo_list.setGridSize(QSize(116, 88))
        self.photo_list.setFixedHeight(104)
        self.photo_list.currentRowChanged.connect(self.show_image)
        left.addWidget(self.photo_list)

        order_row = QHBoxLayout()
        for text, callback in (("↑ Lên", self._move_up), ("↓ Xuống", self._move_down),
                               ("✕ Xóa ảnh", self._remove_image),
                               ("↺ Thứ tự gốc", self._restore_order)):
            button = QPushButton(text)
            button.setObjectName("transport")
            button.clicked.connect(callback)
            order_row.addWidget(button)
        order_row.addStretch(1)
        left.addLayout(order_row)

        applied, self.applied_count, self.chips_layout = self._build_applied_card()
        left.addWidget(applied)
        self.layer_list = LayerList(self.canvas, self.refresh_chips)
        left.addWidget(self.layer_list)
        root.addLayout(left, 1)
        root.addWidget(self._build_tool_panel())
        self.refresh_chips()

    # ---------------- nguồn / timeline ----------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()]
        images = [path for path in paths
                  if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"))]
        if images:
            self.add_images(images)

    def add_images(self, paths):
        for path in paths:
            if path not in self.images:
                self.images.append(path)
        self.original_order = list(self.images)
        self.src = self.images[0]
        self.src_edit.setText(f"{len(self.images)} ảnh đã chọn")
        self.src_meta.setText(f"{len(self.images)} ảnh")
        self.canvas.clear_overlays()
        self._rebuild_list()
        self.current_index = min(self.current_index, len(self.images) - 1)
        self.show_image(self.current_index)
        output_dir = self.page.output_edit.text().strip() or self.page.output
        self.out_edit.setText(str(Path(output_dir) / "slideshow.mp4"))
        self.export_btn.setEnabled(True)
        self.render_status.setText("Sẵn sàng")
        self._refresh_duration_hint()
        self.refresh_chips()

    def choose_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn các ảnh", "",
            "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;Tất cả (*.*)",
        )
        if paths:
            self.add_images(paths)

    def _rebuild_list(self):
        previous = self.photo_list.currentRow()
        self.photo_list.clear()
        for path in self.images:
            item = QListWidgetItem(QPixmap(path).scaled(96, 62, Qt.KeepAspectRatio,
                                                       Qt.SmoothTransformation),
                                   Path(path).name)
            item.setToolTip(path)
            self.photo_list.addItem(item)
        self.photo_list.setCurrentRow(max(0, min(previous, len(self.images) - 1)))

    def show_image(self, row):
        if row < 0 or row >= len(self.images):
            return
        self.current_index = row
        path = self.images[row]
        self.src = path
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            self.canvas.set_aspect(pixmap.width() / max(1, pixmap.height()))
            self._apply_preview_aspect()
            self.canvas.set_poster(path)
        self.index_label.setText(f"Ảnh {row + 1}/{len(self.images)}")

    def _next_image(self):
        if not self.images:
            self.timer.stop()
            return
        self.photo_list.setCurrentRow((self.current_index + 1) % len(self.images))

    def toggle_play(self):
        if not self.images:
            return
        if self.timer.isActive():
            self.timer.stop()
            self.play_btn.setText("▶ Phát")
        else:
            self.timer.start()
            self.play_btn.setText("⏸ Dừng")

    def _move_up(self):
        self.push_undo()
        index = self.photo_list.currentRow()
        if index <= 0:
            return
        self.images[index - 1], self.images[index] = self.images[index], self.images[index - 1]
        self._rebuild_list()
        self.photo_list.setCurrentRow(index - 1)
        self._order_changed()

    def _move_down(self):
        self.push_undo()
        index = self.photo_list.currentRow()
        if index < 0 or index >= len(self.images) - 1:
            return
        self.images[index + 1], self.images[index] = self.images[index], self.images[index + 1]
        self._rebuild_list()
        self.photo_list.setCurrentRow(index + 1)
        self._order_changed()

    def _remove_image(self):
        self.push_undo()
        index = self.photo_list.currentRow()
        if index < 0 or index >= len(self.images):
            return
        self.images.pop(index)
        self.timer.stop()
        self.play_btn.setText("▶ Phát")
        self._rebuild_list()
        self.src_meta.setText(f"{len(self.images)} ảnh")
        self._refresh_duration_hint()
        self.refresh_chips()

    def _restore_order(self):
        self.push_undo()
        self.images = list(self.original_order)
        self._rebuild_list()
        self.edit.pop("order_changed", None)
        self.refresh_chips()

    def _order_changed(self):
        self.edit["order_changed"] = True
        self.refresh_chips()

    def _on_selection(self, overlay):
        if overlay is None:
            self.sel_label.setText("Chưa chọn lớp nào")
        elif overlay.kind == "text":
            self.sel_label.setText("Đang chọn chữ: " + overlay.text[:24])
        else:
            self.sel_label.setText("Đang chọn logo: " + Path(overlay.path).name[:24])

    # ---------------- panel tool ----------------
    def _build_tool_panel(self):
        wrapper = QWidget()
        wrapper.setMinimumWidth(392)
        wrapper.setMaximumWidth(438)
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)
        layout.addWidget(self._section_timing())
        layout.addWidget(self._section_resolution())
        layout.addWidget(self._section_slideshow())
        layout.addWidget(self._section_effect())
        layout.addWidget(self._section_music())
        layout.addWidget(self._section_text())
        layout.addWidget(self._section_logo())
        layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._build_export())
        return wrapper

    def _section_timing(self):
        frame, layout = self._section(
            "THỜI GIAN CHIẾU", "Tổng thời lượng video xuất, tự chia đều cho các ảnh.", ACCENT_SLIDES
        )
        self.seconds = self._slider_row(layout, "Giây / ảnh", 1, 10, 3, "s")
        self.seconds.valueChanged.connect(self._seconds_changed)
        self.fps_combo = QComboBox()
        for value in ("24", "30", "60"):
            self.fps_combo.addItem(value + " fps", value)
        self._labeled(layout, "FPS", self.fps_combo)
        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel("Tổng thời lượng")
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        self.total_edit = QLineEdit("9")
        self.total_edit.setMaximumWidth(86)
        self.total_edit.editingFinished.connect(self._total_changed)
        row.addWidget(self.total_edit)
        row.addWidget(QLabel("giây"))
        layout.addLayout(row)
        self.duration_hint = QLabel("Chưa chọn ảnh")
        self.duration_hint.setObjectName("sectionHint")
        layout.addWidget(self.duration_hint)
        layout.addWidget(self._apply_button("Áp dụng thời gian", ACCENT_SLIDES, self._apply_timing))
        return frame

    def _section_resolution(self):
        frame, layout = self._section("ĐỘ PHÂN GIẢI", "Khung hình video đầu ra.", "#60A5FA")
        self.res_combo = QComboBox()
        for name, value in (
            ("1080p · 1920×1080", (1920, 1080)),
            ("720p · 1280×720", (1280, 720)),
            ("480p · 854×480", (854, 480)),
            ("Dọc · 1080×1920", (1080, 1920)),
            ("Vuông · 1080×1080", (1080, 1080)),
        ):
            self.res_combo.addItem(name, value)
        self.res_combo.currentIndexChanged.connect(self._apply_preview_aspect)
        self._labeled(layout, "Khung hình", self.res_combo)
        layout.addWidget(self._apply_button("Áp dụng độ phân giải", "#60A5FA", self._apply_resolution))
        return frame

    def _section_slideshow(self):
        frame, layout = self._section(
            "CHUYỂN CẢNH & KEN BURNS", "Hiệu ứng chuyển giữa các ảnh, tự áp dụng khi xuất.", "#22D3EE"
        )
        self.transition_combo = QComboBox()
        for name, value in (
            ("Fade", "fade"), ("Dissolve", "dissolve"), ("Wipe trái", "wipeleft"),
            ("Wipe phải", "wiperight"), ("Slide lên", "slideup"),
            ("Slide xuống", "slidedown"), ("Circle open", "circleopen"),
            ("Không", "none"),
        ):
            self.transition_combo.addItem(name, value)
        self._labeled(layout, "Chuyển cảnh", self.transition_combo)
        self.transition_length = self._slider_row(layout, "Thời lượng", 1, 15, 4, "×0.1s")
        self.kenburns = QCheckBox("Ken Burns (phóng to ảnh)")
        layout.addWidget(self.kenburns)
        self.caption_input = QLineEdit("")
        self.caption_input.setPlaceholderText("Caption cho ảnh đang chọn")
        self._labeled(layout, "Caption", self.caption_input)
        cap_row = QHBoxLayout()
        set_cap = QPushButton("Gán caption")
        set_cap.setObjectName("ghostSmall")
        set_cap.clicked.connect(self._set_caption)
        cap_row.addWidget(set_cap)
        layout.addLayout(cap_row)
        layout.addWidget(self._apply_button("Áp dụng chuyển cảnh", "#22D3EE",
                                            self._apply_slideshow))
        return frame

    def _section_effect(self):
        frame, layout = self._section(
            "LỚP PHỦ ĐỘNG", "Mưa, tuyết, khói, cánh hoa, visualizer theo nhạc…", "#FBBF24"
        )
        self.effect_combo = QComboBox()
        for name, value in (
            ("Không", ""), ("Mưa rơi", "rain"), ("Tuyết rơi", "snow"),
            ("Khói", "smoke"), ("Cánh hoa bay", "petals"),
            ("🎚 Cột phổ 2D", "visualizer"),
            ("〰 Sóng dao động", "visualizer_wave"),
            ("⭕ Vòng tròn spectrum", "visualizer_circle"),
            ("🌈 Cột cầu vồng", "visualizer_rainbow"),
            ("▦ Cột 3D", "visualizer_3d"),
            ("⛛ Vòng trụ 3D", "visualizer_3d_cylinder"),
            ("🕳 Đường hầm 3D", "visualizer_3d_tunnel"),
            ("✨ Hạt phát sáng", "visualizer_particles"),
            ("⚡ Dải neon", "visualizer_lines"),
            ("Bụi bay", "dust"),
            ("Lá rơi", "leaves"),
        ):
            self.effect_combo.addItem(name, value)
        self._labeled(layout, "Hiệu ứng", self.effect_combo)
        self.effect_intensity = self._slider_row(layout, "Cường độ", 10, 100, 70, "%")
        self.effect_speed = self._slider_row(layout, "Tốc độ", 50, 200, 100, "%")
        layout.addWidget(self._apply_button("Áp dụng lớp phủ", "#FBBF24", self._apply_effect))
        hint = QLabel("Lớp phủ chạy ngay trên preview và được burn vào video khi xuất.")
        hint.setObjectName("sectionHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return frame

    def _section_music(self):
        frame, layout = self._section("NHẠC NỀN", "Chọn file nhạc riêng, tự lặp đủ video.", "#34D399")
        self.music_edit = self._file_row(layout, "File nhạc", "audio")
        self.music_volume = self._slider_row(layout, "Âm lượng", 0, 100, 35, "%")
        layout.addWidget(self._apply_button("Áp dụng nhạc nền", "#34D399", self._apply_music))
        return frame

    def _section_text(self):
        frame, layout = self._section("CHỮ CỐ ĐỊNH", "Hiện suốt video, kéo vị trí trên preview.", ACCENT_SLIDES)
        self.text_input = QLineEdit("PC NetShare")
        self._labeled(layout, "Nội dung", self.text_input)
        self.text_size = self._slider_row(layout, "Cỡ chữ", 1, 12, 5, "%")
        self.text_color = self._color_row(layout, "Màu", "#FFFFFF")
        self.text_opacity = self._slider_row(layout, "Độ đậm", 20, 100, 100, "%")
        self.text_bold = QCheckBox("In đậm")
        self.text_bold.setChecked(True)
        layout.addWidget(self.text_bold)
        self.text_motion = QComboBox()
        for name, value in MOTION_OPTIONS:
            self.text_motion.addItem(name, value)
        self._labeled(layout, "Chuyển động", self.text_motion)
        self.text_speed = self._slider_row(layout, "Tốc độ xoay", 20, 300, 100, "%")
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("＋ Thêm chữ", ACCENT_SLIDES, self._add_text))
        update = QPushButton("Cập nhật mục chọn")
        update.setObjectName("ghostSmall")
        update.clicked.connect(self._update_selected_text)
        actions.addWidget(update)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _section_logo(self):
        frame, layout = self._section("LOGO CỐ ĐỊNH", "Chọn ảnh logo riêng, kéo trên preview.", "#F472B6")
        self.logo_edit = self._file_row(layout, "Ảnh logo", "image", self._logo_picked)
        self.logo_shape = QComboBox()
        for name, value in SHAPE_OPTIONS:
            self.logo_shape.addItem(name, value)
        self._labeled(layout, "Hình dạng", self.logo_shape)
        self.logo_motion = QComboBox()
        for name, value in MOTION_OPTIONS:
            self.logo_motion.addItem(name, value)
        self._labeled(layout, "Chuyển động", self.logo_motion)
        self.logo_speed = self._slider_row(layout, "Tốc độ xoay", 20, 300, 100, "%")
        self.logo_scale = self._slider_row(layout, "Tỉ lệ", 3, 60, 18, "%")
        self.logo_opacity = self._slider_row(layout, "Độ đậm", 20, 100, 100, "%")
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("＋ Thêm logo", "#F472B6", self._add_logo))
        update = QPushButton("Cập nhật mục chọn")
        update.setObjectName("ghostSmall")
        update.clicked.connect(self._update_selected_logo)
        actions.addWidget(update)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    @staticmethod
    def _format_items():
        return [("MP4", ".mp4"), ("MKV", ".mkv"), ("MOV", ".mov"), ("WEBM", ".webm")]

    def _build_export(self):
        frame = self._export_section(
            "XUẤT VIDEO", "Toàn bộ ảnh + tool được dựng thành 1 video.", "#39FF14",
            self._format_items(), "⬇  XUẤT VIDEO",
        )
        self.export_btn.clicked.connect(self.export_video)
        return frame

    # ---------------- áp dụng tool ----------------
    def _apply_preview_aspect(self, *_args):
        data = self.res_combo.currentData() if hasattr(self, "res_combo") else None
        if data:
            self.canvas.set_output_aspect(data[0] / data[1])
        else:
            self.canvas.set_output_aspect(None)

    def _seconds_changed(self, value):
        self.timer.setInterval(max(200, int(value) * 1000))
        if not self.images:
            self.duration_hint.setText("Chưa chọn ảnh")
            return
        self.total_edit.setText(f"{len(self.images) * int(value):.1f}")
        self.edit.pop("total_duration", None)
        self._refresh_duration_hint()

    def _total_changed(self):
        try:
            total = float(self.total_edit.text().strip() or 0)
        except ValueError:
            total = 0
        if total > 0 and self.images:
            each = total / len(self.images)
            self.duration_hint.setText(
                f"{len(self.images)} ảnh × {each:.2f}s = {total:.1f}s"
            )
        else:
            self._refresh_duration_hint()

    def _refresh_duration_hint(self):
        if not self.images:
            self.duration_hint.setText("Chưa chọn ảnh")
            return
        total = float(self.edit.get("total_duration") or 0)
        if total > 0:
            each = total / len(self.images)
            self.duration_hint.setText(
                f"{len(self.images)} ảnh × {each:.2f}s = {total:.1f}s"
            )
        else:
            seconds = self.seconds.value()
            self.duration_hint.setText(
                f"{len(self.images)} ảnh × {seconds}s = {len(self.images) * seconds}s"
            )
            if not self.total_edit.hasFocus():
                self.total_edit.setText(f"{len(self.images) * seconds:.1f}")

    def _apply_slideshow(self):
        self.push_undo()
        if not self.images:
            show_toast("Chưa chọn ảnh", "#FF8B98")
            return
        value = self.transition_combo.currentData()
        if value == "none":
            self.edit.pop("transitions", None)
        else:
            self.edit["transitions"] = [value] * len(self.images)
        self.edit["transition_duration"] = self.transition_length.value() / 10
        self.edit["kenburns"] = self.kenburns.isChecked()
        self.refresh_chips()

    def _set_caption(self):
        if not self.images:
            return
        self.push_undo()
        captions = list(self.edit.get("captions") or [])
        while len(captions) < len(self.images):
            captions.append("")
        captions[self.current_index] = self.caption_input.text().strip()
        self.edit["captions"] = captions
        self.refresh_chips()

    def _apply_timing(self):
        self.push_undo()
        self.edit["seconds"] = float(self.seconds.value())
        self.edit["fps"] = self.fps_combo.currentData()
        try:
            total = float(self.total_edit.text().strip() or 0)
        except ValueError:
            total = 0
        if total > 0:
            self.edit["total_duration"] = total
        else:
            self.edit.pop("total_duration", None)
        self._refresh_duration_hint()
        self.refresh_chips()

    def _apply_resolution(self):
        self.push_undo()
        width, height = self.res_combo.currentData()
        self.edit["width"] = width
        self.edit["height"] = height
        self._apply_preview_aspect()
        self.refresh_chips()

    def _apply_music(self):
        self.push_undo()
        path = self.music_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu nhạc", "Chọn file nhạc trước.")
            return
        self.edit["music"] = {"path": path, "volume": self.music_volume.value() / 100}
        self.refresh_chips()

    def _apply_effect(self):
        self.push_undo()
        kind = self.effect_combo.currentData()
        if not kind:
            self.edit.pop("effect", None)
            self._clear_effect_preview()
            self.refresh_chips()
            return
        self.edit["effect"] = {
            "kind": kind,
            "intensity": self.effect_intensity.value() / 100,
            "speed": self.effect_speed.value() / 100,
        }
        self.refresh_chips()
        self._prepare_effect_preview()

    def _prepare_effect_preview(self):
        kind = self.effect_combo.currentData()
        if not kind:
            return
        peaks = None
        music_path = self.music_edit.text().strip()
        if music_path and os.path.exists(music_path):
            try:
                peaks, _ = ams.audio_waveform(music_path, buckets=256)
            except Exception:
                peaks = None
        self._fx_job = MediaJob(
            self._effect_preview_frames, kind,
            self.effect_intensity.value() / 100, self.effect_speed.value() / 100, peaks,
        )
        self._fx_job.done.connect(self._effect_preview_ready)
        self._fx_job.start()

    @staticmethod
    def _effect_preview_frames(kind, intensity, speed, peaks):
        folder = tempfile.mkdtemp(prefix="msfxprev_")
        count = ams.generate_effect_frames(
            kind, folder, fps=12, duration=4, width=480, height=270,
            intensity=intensity, speed=speed, peaks=peaks,
        )
        return [str(Path(folder) / f"e_{index:04d}.png") for index in range(count)]

    def _effect_preview_ready(self, paths):
        self._fx_frames = [QPixmap(path) for path in (paths or [])]
        self._fx_frames = [pixmap for pixmap in self._fx_frames if not pixmap.isNull()]
        self._fx_index = 0
        if not self._fx_frames:
            self._clear_effect_preview()
            return
        self.canvas.set_effect_pixmap(self._fx_frames[0])
        self._fx_timer.start(83)

    def _advance_animation(self):
        if any(item.motion and item.motion != "none" for item in self.canvas.overlays):
            self.canvas.advance_anim(0.033)

    def _cycle_effect(self):
        if not self._fx_frames:
            return
        self._fx_index = (self._fx_index + 1) % len(self._fx_frames)
        self.canvas.set_effect_pixmap(self._fx_frames[self._fx_index])

    def _clear_effect_preview(self):
        self._fx_timer.stop()
        self._fx_frames.clear()
        self._fx_index = 0
        self.canvas.set_effect_pixmap(None)

    def _add_text(self):
        self.push_undo()
        text = self.text_input.text().strip()
        if not text:
            QMessageBox.warning(self, "Thiếu nội dung", "Nhập chữ trước.")
            return
        item = self.canvas.add_text(text, self.text_size.value() / 100,
                                    self.text_color["color"], self.text_opacity.value() / 100,
                                    self.text_bold.isChecked())
        item.motion = self.text_motion.currentData() or "none"
        item.speed = self.text_speed.value() / 100
        self.canvas.setFocus()

    def _update_selected_text(self):
        self.push_undo()
        item = self.canvas.current()
        if not item or item.kind != "text":
            return
        item.text = self.text_input.text().strip() or item.text
        item.size = self.text_size.value() / 100
        item.color = self.text_color["color"]
        item.opacity = self.text_opacity.value() / 100
        item.bold = self.text_bold.isChecked()
        item.motion = self.text_motion.currentData() or "none"
        item.speed = self.text_speed.value() / 100
        self.canvas.update()
        self.refresh_chips()

    def _logo_picked(self, path):
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return

    def _add_logo(self):
        self.push_undo()
        path = self.logo_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu ảnh", "Chọn ảnh logo trước.")
            return
        item = self.canvas.add_image(path, self.logo_scale.value() / 100,
                                     self.logo_opacity.value() / 100)
        if item is None:
            QMessageBox.warning(self, "Ảnh lỗi", "Không đọc được file ảnh này.")
            return
        item.shape = self.logo_shape.currentData() or "circle"
        item.motion = self.logo_motion.currentData() or "none"
        item.speed = self.logo_speed.value() / 100
        self.canvas.setFocus()

    def _update_selected_logo(self):
        self.push_undo()
        item = self.canvas.current()
        if not item or item.kind != "image":
            return
        item.size = self.logo_scale.value() / 100
        item.opacity = self.logo_opacity.value() / 100
        item.shape = self.logo_shape.currentData() or "circle"
        item.motion = self.logo_motion.currentData() or "none"
        item.speed = self.logo_speed.value() / 100
        self.canvas.update()
        self.refresh_chips()

    # ---------------- chips ----------------
    def _drop(self, *keys):
        self.push_undo()
        for key in keys:
            self.edit.pop(key, None)
        if "effect" in keys:
            self._clear_effect_preview()
        if "total_duration" in keys:
            self._refresh_duration_hint()
        self.refresh_chips()

    def _remove_overlay(self, item):
        self.canvas.remove_overlay(item)

    def clear_all(self):
        self.push_undo()
        self.edit.clear()
        self.canvas.clear_overlays()
        self._clear_effect_preview()
        self.refresh_chips()

    def refresh_chips(self):
        self._finish_chips(self.applied_count, self.chips_layout)
        if not self.images:
            self.chips_layout.addStretch(1)
            self.applied_count.setText("Chưa có thay đổi")
            return
        if self.edit.get("seconds") or self.edit.get("fps"):
            self._add_chip(self.chips_layout,
                           f"{self.edit.get('seconds', 3):.0f}s / {self.edit.get('fps', '24')} fps",
                           lambda: self._drop("seconds", "fps"))
        if self.edit.get("total_duration"):
            self._add_chip(self.chips_layout,
                           f"Thời lượng {self.edit['total_duration']:.1f}s",
                           lambda: self._drop("total_duration"))
        if self.edit.get("transitions") or self.edit.get("kenburns"):
            self._add_chip(self.chips_layout,
                           f"Chuyển cảnh {self.edit.get('transition_duration', 0.4):.1f}s"
                           + (" + Ken Burns" if self.edit.get("kenburns") else ""),
                           lambda: self._drop("transitions", "transition_duration", "kenburns"))
        if any(self.edit.get("captions") or []):
            self._add_chip(self.chips_layout, "Caption ảnh",
                           lambda: self._drop("captions"))
        if self.edit.get("width"):
            self._add_chip(self.chips_layout, "Độ phân giải",
                           lambda: self._drop("width", "height"))
        if self.edit.get("order_changed"):
            self._add_chip(self.chips_layout, "Đã sắp xếp",
                           lambda: self._restore_order())
        if self.edit.get("music"):
            self._add_chip(self.chips_layout,
                           "Nhạc: " + Path(self.edit["music"]["path"]).name[:16],
                           lambda: self._drop("music"))
        effect = self.edit.get("effect")
        if effect:
            names = {
                "rain": "Mưa", "snow": "Tuyết", "smoke": "Khói",
                "petals": "Cánh hoa", "dust": "Bụi bay", "leaves": "Lá rơi",
                "visualizer": "Cột phổ 2D", "visualizer_wave": "Sóng dao động",
                "visualizer_circle": "Vòng spectrum",
                "visualizer_rainbow": "Cột cầu vồng",
                "visualizer_3d": "Cột 3D",
                "visualizer_3d_cylinder": "Trụ 3D",
                "visualizer_3d_tunnel": "Hầm 3D",
                "visualizer_particles": "Hạt sáng",
                "visualizer_lines": "Dải neon",
            }
            self._add_chip(self.chips_layout,
                           "Phủ: " + names.get(effect["kind"], effect["kind"]),
                           lambda: self._drop("effect"))
        for item in self.canvas.overlays:
            if item.kind == "text":
                label = "Chữ: " + item.text[:14]
                if item.motion and item.motion != "none":
                    label += " ↻"
                self._add_chip(self.chips_layout, label,
                               lambda target=item: self._remove_overlay(target))
            else:
                label = "Logo: " + Path(item.path).name[:12]
                if item.shape and item.shape != "circle":
                    label += f" [{item.shape}]"
                if item.motion and item.motion != "none":
                    label += " ↻"
                self._add_chip(self.chips_layout, label,
                               lambda target=item: self._remove_overlay(target))
        self.chips_layout.addStretch(1)
        count = max(0, self.chips_layout.count() - 1)
        self.applied_count.setText(f"{count} thay đổi" if count else "Chưa có thay đổi")

    # ---------------- xuất ----------------
    def _browse_output(self):
        extension = self.format_combo.currentData() or ".mp4"
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu video", self.out_edit.text(), f"Video (*{extension});;Tất cả (*.*)"
        )
        if path:
            if not Path(path).suffix:
                path += extension
            self.out_edit.setText(path)

    def export_video(self):
        if not self.images:
            QMessageBox.warning(self, "Thiếu ảnh", "Chọn ít nhất 1 ảnh trước.")
            return
        output = self.out_edit.text().strip()
        if not output:
            QMessageBox.warning(self, "Thiếu output", "Chọn nơi lưu video.")
            return
        try:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Không ghi được", str(exc))
            return
        edit = dict(self.preset_combo.currentData() or {})
        edit.update(self.edit)
        edit.setdefault("seconds", float(self.seconds.value()))
        edit.setdefault("fps", self.fps_combo.currentData())
        data = self.res_combo.currentData()
        edit.setdefault("width", data[0])
        edit.setdefault("height", data[1])
        edit["overlays"] = self.canvas.overlays_data()

        self.timer.stop()
        self.play_btn.setText("▶ Phát")
        self.export_btn.setEnabled(False)
        self.export_btn.setText("⏳ Đang xuất…")
        self.cancel_btn.setEnabled(True)
        self.open_btn.setEnabled(False)
        self.progress.setValue(0)
        self.render_status.setText("Đang xuất video…")
        self.render_status.setStyleSheet(
            "color:#FBBF24; font-size:11px; font-weight:700; min-width:190px;"
        )
        self.export_status.setText("Đang dựng video từ ảnh… vui lòng đợi")
        self.export_status.setStyleSheet("color:#FBBF24; font-size:10px;")
        self._job = MediaJob(ams.slideshow_edit, list(self.images), output, edit)
        self._job.progress.connect(self._export_progress)
        self._job.done.connect(self._export_done)
        self._job.error.connect(self._export_error)
        self._job.finished.connect(self._export_finished)
        self._job.start()

    def _export_progress(self, value):
        self._set_export_progress(value)
        try:
            percent = int(_clamp(float(value), 0.0, 1.0) * 100)
        except (TypeError, ValueError):
            percent = 0
        self.render_status.setText(f"Đang xuất… {percent}%")

    def _export_done(self, result):
        self._export_done_common(result)
        self.render_status.setText("✅ Đã xuất xong video")
        self.render_status.setStyleSheet(
            "color:#6BFF8F; font-size:11px; font-weight:700; min-width:190px;"
        )

    def _export_error(self, message):
        self._export_error_common(message)
        self.render_status.setText("❌ Lỗi khi xuất video")
        self.render_status.setStyleSheet(
            "color:#FF8B98; font-size:11px; font-weight:700; min-width:190px;"
        )
        QMessageBox.warning(self, "Lỗi xuất video", str(message)[:500])

    def _export_finished(self):
        self._export_finished_common()
        self.export_btn.setText("⬇  XUẤT VIDEO")

    def _cancel_export(self):
        super()._cancel_export()
        self.render_status.setText("Đang hủy xuất…")
