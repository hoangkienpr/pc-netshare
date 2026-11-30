"""Tiện ích dùng chung cho Media Studio nâng cao: layer list, undo, toast, preset, project."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

import qrcode


def qr_pixmap(data, box=8):
    code = qrcode.QRCode(
        version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box, border=3,
    )
    code.add_data(str(data))
    code.make(fit=True)
    buffer = io.BytesIO()
    code.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(buffer.getvalue())
    return pixmap


EXPORT_PRESETS = {
    "Tùy chỉnh": None,
    "TikTok 1080×1920 · 30fps": {"width": 1080, "height": 1920, "fps": 30, "crf": 20},
    "YouTube 1080p · 30fps": {"width": 1920, "height": 1080, "fps": 30, "crf": 19},
    "Instagram 1080×1080": {"width": 1080, "height": 1080, "fps": 30, "crf": 20},
    "YouTube 720p · 30fps": {"width": 1280, "height": 720, "fps": 30, "crf": 21},
    "Web nhẹ 480p": {"width": 854, "height": 480, "fps": 24, "crf": 25},
}


class Toast(QFrame):
    def __init__(self, message, color="#39FF14", parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(f"""
            QFrame {{ background:#14202B; border:1px solid {color};
                border-radius:10px; color:#E9ECF5; font-size:12px; padding:10px 16px; }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        label = QLabel(message)
        label.setWordWrap(True)
        label.setMaximumWidth(460)
        layout.addWidget(label)
        self.adjustSize()

    def place(self, parent):
        if parent is None:
            return
        point = parent.mapToGlobal(parent.rect().bottomRight())
        self.move(point.x() - self.width() - 28, point.y() - self.height() - 42)
        self.show()


from collections import deque

TOAST_HISTORY = deque(maxlen=80)


def show_toast(message, color="#39FF14"):
    from PySide6.QtWidgets import QApplication

    TOAST_HISTORY.appendleft((time.strftime("%H:%M:%S"), str(message), color))
    app = QApplication.instance()
    if app is None:
        return
    parent = None
    for widget in app.topLevelWidgets():
        if widget.isVisible() and hasattr(widget, "centralWidget"):
            parent = widget
            break
    toast = Toast(message, color, parent)
    toast.place(parent)
    QTimer.singleShot(4200, toast.close)


class UndoMixin:
    """Lưu/khôi phục edit + layer, hỗ trợ Ctrl+Z / Ctrl+Y."""

    UNDO_LIMIT = 40

    def _init_undo(self):
        self._undo_stack = []
        self._redo_stack = []
        for sequence, callback in (
            (QKeySequence.Undo, self.undo),
            (QKeySequence.Redo, self.redo),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.activated.connect(callback)

    def _snapshot(self):
        edit = json.loads(json.dumps(getattr(self, "edit", {}), default=str))
        layers = self.canvas.serialize() if hasattr(self, "canvas") else []
        return {"edit": edit, "layers": layers}

    def push_undo(self):
        state = self._snapshot()
        if not self._undo_stack or self._undo_stack[-1] != state:
            self._undo_stack.append(state)
            self._undo_stack = self._undo_stack[-self.UNDO_LIMIT:]
        self._redo_stack.clear()

    def _restore_state(self, state):
        self.edit = json.loads(json.dumps(state.get("edit") or {}))
        if hasattr(self, "canvas"):
            self.canvas.restore(state.get("layers") or [])
        if hasattr(self, "refresh_chips"):
            self.refresh_chips()

    def undo(self):
        if not self._undo_stack:
            return
        self._redo_stack.append(self._snapshot())
        self._restore_state(self._undo_stack.pop())
        show_toast("Đã hoàn tác", "#60A5FA")

    def redo(self):
        if not self._redo_stack:
            return
        self._undo_stack.append(self._snapshot())
        self._restore_state(self._redo_stack.pop())
        show_toast("Đã làm lại", "#60A5FA")

    def serialize(self):
        data = {"edit": self._snapshot()["edit"]}
        if hasattr(self, "src_edit"):
            data["source"] = self.src_edit.text()
        if hasattr(self, "images"):
            data["images"] = list(self.images)
        if hasattr(self, "canvas"):
            data["layers"] = self.canvas.serialize()
        return data

    def restore(self, data):
        if not data:
            return
        self._restore_state(data)
        if hasattr(self, "src_edit") and data.get("source"):
            self.src_edit.setText(data["source"])
        if hasattr(self, "images") and data.get("images"):
            self.images = list(data["images"])
            self.original_order = list(self.images)
            if hasattr(self, "_rebuild_list"):
                self._rebuild_list()
            if hasattr(self, "show_image"):
                self.show_image(0)


class LayerList(QFrame):
    """Danh sách layer dùng chung: chọn, ẩn/khoá, đổi z-order, căn chỉnh, keyframe."""

    def __init__(self, canvas, on_change=None, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.on_change = on_change
        self.setObjectName("layerListCard")
        self.setStyleSheet("""
            QFrame#layerListCard { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel#layerTitle { color:#A78BFA; font-size:10px; font-weight:700; letter-spacing:1px; }
            QListWidget { background:#0C1220; border:1px solid #26304A; border-radius:8px;
                color:#C4CDDF; font-size:11px; padding:2px; }
            QListWidget::item:selected { background:#2A3550; color:#FFFFFF; }
            QPushButton { background:#182134; border:1px solid #2F3B57; border-radius:6px;
                padding:3px 7px; font-size:11px; color:#B9C4DA; }
            QPushButton:hover { color:#FFFFFF; border-color:#A78BFA; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(5)
        head = QHBoxLayout()
        title = QLabel("LỚP")
        title.setObjectName("layerTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.count_label = QLabel("0 lớp")
        self.count_label.setStyleSheet("color:#64748B; font-size:10px;")
        head.addWidget(self.count_label)
        layout.addLayout(head)

        self.list = QListWidget()
        self.list.setMaximumHeight(94)
        self.list.currentRowChanged.connect(self._select)
        layout.addWidget(self.list)

        row = QHBoxLayout()
        row.setSpacing(4)
        buttons = [
            ("▲", self._up, "Đưa lên"),
            ("▼", self._down, "Đưa xuống"),
            ("👁", self._hide, "Ẩn/hiện"),
            ("🔒", self._lock, "Khoá/mở khoá"),
            ("⇤", lambda: self._align("left"), "Căn trái"),
            ("⇥", lambda: self._align("right"), "Căn phải"),
            ("◆", self._keyframe, "Thêm keyframe"),
            ("✕", self._delete, "Xóa layer"),
        ]
        for text, callback, tooltip in buttons:
            button = QPushButton(text)
            button.setToolTip(tooltip)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.canvas.layersChanged.connect(self.refresh)
        self.canvas.selectionChanged.connect(self._sync_selection)
        self.refresh()

    def _current(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.canvas.overlays):
            return None
        return self.canvas.overlays[row]

    def refresh(self):
        current = self.list.currentRow()
        self.list.clear()
        for item in reversed(self.canvas.overlays):
            label = ("Chữ: " + item.text[:16]) if item.kind == "text" else (
                "Logo: " + Path(item.path).name[:16]
            )
            flags = []
            if item.hidden:
                flags.append("ẩn")
            if item.locked:
                flags.append("khoá")
            if item.keyframes:
                flags.append(f"{len(item.keyframes)} kf")
            if flags:
                label += "  [" + ", ".join(flags) + "]"
            self.list.addItem(QListWidgetItem(label))
        if current >= 0 and current < self.list.count():
            self.list.setCurrentRow(current)
        self.count_label.setText(f"{self.list.count()} lớp")
        if self.on_change:
            self.on_change()

    def _select(self, row):
        if row < 0:
            return
        index = len(self.canvas.overlays) - 1 - row
        if 0 <= index < len(self.canvas.overlays):
            self.canvas.selected = index
            self.canvas.selectionChanged.emit(self.canvas.overlays[index])
            self.canvas.update()

    def _sync_selection(self, item):
        if item is None:
            return
        try:
            index = self.canvas.overlays.index(item)
            row = len(self.canvas.overlays) - 1 - index
            if row != self.list.currentRow():
                self.list.setCurrentRow(row)
        except ValueError:
            pass

    def _up(self):
        item = self._current()
        if item:
            self.canvas.move_layer(item, 1)
            self.refresh()

    def _down(self):
        item = self._current()
        if item:
            self.canvas.move_layer(item, -1)
            self.refresh()

    def _hide(self):
        item = self._current()
        if item:
            self.canvas.toggle_hidden(item)
            self.refresh()

    def _lock(self):
        item = self._current()
        if item:
            self.canvas.toggle_locked(item)
            self.refresh()

    def _align(self, mode):
        item = self._current()
        if item:
            self.canvas.align(item, mode)
            self.refresh()

    def _keyframe(self):
        item = self._current()
        if item:
            self.canvas.add_keyframe(item)
            self.refresh()

    def _delete(self):
        item = self._current()
        if item:
            self.canvas.remove_overlay(item)
            self.refresh()


class TimelineDialog(QDialog):
    """Timeline đơn giản: nhiều clip, tách đoạn, transition giữa clip."""

    def __init__(self, clips, source="", duration=10.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Timeline dựng video")
        self.resize(620, 460)
        self.clips = [dict(clip) for clip in (clips or [])]
        if not self.clips and source:
            self.clips = [{"path": source, "start": 0.0, "duration": float(duration or 10)}]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        hint = QLabel("Kéo thả thời gian bằng ô Start/Duration. Chọn clip rồi bấm Tách để cắt tại thời điểm.")
        hint.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(hint)

        self.list = QListWidget()
        layout.addWidget(self.list, 1)

        edit_row = QHBoxLayout()
        edit_row.addWidget(QLabel("Start"))
        self.start_edit = QLineEdit("0")
        self.start_edit.setMaximumWidth(90)
        edit_row.addWidget(self.start_edit)
        edit_row.addWidget(QLabel("Duration"))
        self.duration_edit = QLineEdit("5")
        self.duration_edit.setMaximumWidth(90)
        edit_row.addWidget(self.duration_edit)
        split = QPushButton("✂ Tách tại")
        split.clicked.connect(self._split)
        edit_row.addWidget(split)
        edit_row.addStretch(1)
        layout.addLayout(edit_row)

        row = QHBoxLayout()
        add = QPushButton("＋ Thêm clip")
        add.clicked.connect(self._add_clip)
        row.addWidget(add)
        remove = QPushButton("✕ Xóa clip")
        remove.clicked.connect(self._remove_clip)
        row.addWidget(remove)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Transition"))
        self.transition = QComboBox()
        for name, value in (
            ("Fade", "fade"), ("Dissolve", "dissolve"),
            ("Wipe trái", "wipeleft"), ("Wipe phải", "wiperight"),
            ("Slide trái", "slideleft"), ("Slide phải", "slideright"),
            ("Circle open", "circleopen"), ("None", "none"),
        ):
            self.transition.addItem(name, value)
        row2.addWidget(self.transition)
        row2.addWidget(QLabel("Thời lượng"))
        self.transition_duration = QLineEdit("0.4")
        self.transition_duration.setMaximumWidth(60)
        row2.addWidget(self.transition_duration)
        layout.addLayout(row2)

        buttons = QHBoxLayout()
        ok = QPushButton("Áp dụng timeline")
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        cancel = QPushButton("Hủy")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._refresh()

    def _refresh(self):
        self.list.clear()
        for clip in self.clips:
            item = QListWidgetItem(
                f"{Path(clip['path']).name}   {clip['start']:.1f}s → "
                f"{clip['start'] + clip['duration']:.1f}s"
            )
            item.setToolTip(clip["path"])
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
            self._load_current()

    def _load_current(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.clips):
            clip = self.clips[row]
            self.start_edit.setText(f"{clip['start']:.2f}")
            self.duration_edit.setText(f"{clip['duration']:.2f}")

    def _save_current(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.clips):
            try:
                self.clips[row]["start"] = float(self.start_edit.text() or 0)
                self.clips[row]["duration"] = max(0.2, float(self.duration_edit.text() or 1))
            except ValueError:
                pass

    def _add_clip(self):
        self._save_current()
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn clip", "", "Video (*.mp4 *.mkv *.mov *.avi *.webm *.m4v);;Tất cả (*.*)"
        )
        if path:
            self.clips.append({"path": path, "start": 0.0, "duration": 5.0})
            self._refresh()

    def _remove_clip(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.clips):
            self.clips.pop(row)
            self._refresh()

    def _split(self):
        self._save_current()
        row = self.list.currentRow()
        if 0 <= row < len(self.clips):
            try:
                at = float(self.start_edit.text() or 0)
            except ValueError:
                return
            clip = self.clips[row]
            first = max(0.2, at - clip["start"])
            second = clip["duration"] - first
            if second <= 0.2:
                return
            self.clips[row]["duration"] = first
            self.clips.insert(row + 1, {
                "path": clip["path"], "start": at, "duration": second,
            })
            self._refresh()

    def values(self):
        self._save_current()
        return {
            "clips": self.clips,
            "transition": self.transition.currentData(),
            "transition_duration": float(self.transition_duration.text() or 0.4),
        }
