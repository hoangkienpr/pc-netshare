"""Dựng video: một nguồn nhập, preview rộng, tool overlay đồng bộ vị trí khi xuất."""
from __future__ import annotations

import math
import os
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen,
    QPixmap,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSlider,
    QVBoxLayout, QWidget,
)

from ..services import ams
from .media_job import MediaJob
from .studio_tools import LayerList, TimelineDialog, UndoMixin, show_toast

ACCENT = "#22D3EE"
GREEN = "#39FF14"


def _clamp(value, low, high):
    return max(low, min(high, value))


def _fmt_time(seconds) -> str:
    try:
        seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        seconds = 0
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


@dataclass
class Overlay:
    kind: str
    text: str = ""
    path: str = ""
    fx: float = 0.5
    fy: float = 0.5
    size: float = 0.05
    color: str = "#FFFFFF"
    opacity: float = 1.0
    bold: bool = True
    pixmap: QPixmap | None = None
    shape: str = "circle"
    motion: str = "none"
    speed: float = 1.0
    hidden: bool = False
    locked: bool = False
    keyframes: list[dict] | None = None


class VideoCanvas(QWidget):
    """Khung preview: vẽ frame video + các lớp overlay kéo thả được."""

    changed = Signal()
    layersChanged = Signal()
    selectionChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.frame: QImage | None = None
        self.poster: QPixmap | None = None
        self.aspect = 16 / 9
        self.frame_aspect = 16 / 9
        self._output_locked = False
        self.overlays: list[Overlay] = []
        self.selected = -1
        self.subtitle: tuple[str, int, str] | None = None
        self._drag: tuple[int, float, float] | None = None
        self.placeholder = "CHỌN VIDEO ĐỂ BẮT ĐẦU\nPreview hiển thị đúng vị trí khi xuất"
        self.effect_pixmap: QPixmap | None = None
        self.effect_opacity = 1.0
        self.anim_time = 0.0

    # ---------- dữ liệu ----------
    def set_effect_pixmap(self, pixmap):
        self.effect_pixmap = pixmap
        self.update()
    def set_aspect(self, ratio):
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            ratio = 16 / 9
        if ratio > 0:
            self.frame_aspect = ratio
            if not self._output_locked:
                self.aspect = ratio
        self.update()

    def set_output_aspect(self, ratio):
        if ratio:
            try:
                self.aspect = float(ratio)
                self._output_locked = True
            except (TypeError, ValueError):
                self.aspect = self.frame_aspect
                self._output_locked = False
        else:
            self.aspect = self.frame_aspect
            self._output_locked = False
        self.update()

    def set_frame(self, image):
        self.frame = image
        self.update()

    def set_poster(self, path):
        if path and os.path.exists(path):
            pixmap = QPixmap(str(path))
            self.poster = pixmap if not pixmap.isNull() else None
        else:
            self.poster = None
        self.update()

    def set_subtitle(self, text=None, size=44, color="#FFFFFF"):
        self.subtitle = (text, int(size), color) if text else None
        self.update()

    def current(self) -> Overlay | None:
        if 0 <= self.selected < len(self.overlays):
            return self.overlays[self.selected]
        return None

    def add_text(self, text, size, color, opacity=1.0, bold=True):
        item = Overlay(kind="text", text=str(text), fx=0.5, fy=0.5,
                       size=float(size), color=color, opacity=float(opacity), bold=bool(bold))
        self.overlays.append(item)
        self.selected = len(self.overlays) - 1
        self.selectionChanged.emit(item)
        self.layersChanged.emit()
        self.update()
        return item

    def add_image(self, path, scale=0.18, opacity=1.0):
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return None
        item = Overlay(kind="image", path=str(path), fx=0.82, fy=0.12,
                       size=float(scale), opacity=float(opacity), pixmap=pixmap)
        self.overlays.append(item)
        self.selected = len(self.overlays) - 1
        self.selectionChanged.emit(item)
        self.layersChanged.emit()
        self.update()
        return item

    def remove_overlay(self, item):
        for index, existing in enumerate(self.overlays):
            if existing is item:
                self.overlays.pop(index)
                self.selected = min(self.selected, len(self.overlays) - 1)
                self.selectionChanged.emit(self.current())
                self.layersChanged.emit()
                self.update()
                return

    def remove_selected(self):
        if 0 <= self.selected < len(self.overlays):
            self.remove_overlay(self.overlays[self.selected])

    def move_layer(self, item, direction):
        for index, existing in enumerate(self.overlays):
            if existing is item:
                target = index + direction
                if 0 <= target < len(self.overlays):
                    self.overlays[index], self.overlays[target] = (
                        self.overlays[target], self.overlays[index]
                    )
                    self.selected = target
                    self.layersChanged.emit()
                    self.update()
                return

    def toggle_hidden(self, item):
        item.hidden = not item.hidden
        self.layersChanged.emit()
        self.update()

    def toggle_locked(self, item):
        item.locked = not item.locked
        self.layersChanged.emit()
        self.update()

    def align(self, item, mode):
        rect = self.content_rect()
        target = self.item_rect(item)
        width, height = target.width(), target.height()
        positions = {
            "left": (0.0, item.fy), "center": (0.5, item.fy),
            "right": (1.0, item.fy), "top": (item.fx, 0.0),
            "middle": (item.fx, 0.5), "bottom": (item.fx, 1.0),
        }
        if mode in positions:
            item.fx, item.fy = positions[mode]
            item.keyframes = None
            self.layersChanged.emit()
            self.update()

    def add_keyframe(self, item):
        if item is None:
            return
        keyframes = list(item.keyframes or [])
        entry = {
            "t": round(self.anim_time, 3),
            "fx": item.fx, "fy": item.fy,
            "size": item.size, "opacity": item.opacity,
            "angle": self._motion_angle(item),
        }
        keyframes = [
            key for key in keyframes
            if abs(float(key.get("t", 0)) - entry["t"]) > 0.05
        ]
        keyframes.append(entry)
        item.keyframes = sorted(keyframes, key=lambda key: key["t"])
        self.layersChanged.emit()

    def serialize(self):
        return self.overlays_data()

    def restore(self, data):
        self.overlays.clear()
        for spec in data or []:
            if spec.get("kind") == "text":
                item = Overlay(
                    kind="text", text=spec.get("text", ""),
                    fx=float(spec.get("fx", 0.5)), fy=float(spec.get("fy", 0.5)),
                    size=float(spec.get("size", 0.05)),
                    color=spec.get("color", "#FFFFFF"),
                    opacity=float(spec.get("opacity", 1.0)),
                    bold=bool(spec.get("bold", True)),
                )
            else:
                path = spec.get("path", "")
                pixmap = QPixmap(path) if path and os.path.exists(path) else QPixmap()
                item = Overlay(
                    kind="image", path=path, pixmap=pixmap,
                    fx=float(spec.get("fx", 0.5)), fy=float(spec.get("fy", 0.5)),
                    size=float(spec.get("scale", spec.get("size", 0.18))),
                    opacity=float(spec.get("opacity", 1.0)),
                    shape=spec.get("shape", "circle"),
                )
            item.motion = spec.get("motion", "none")
            item.speed = float(spec.get("speed", 1.0))
            item.hidden = bool(spec.get("hidden", False))
            item.locked = bool(spec.get("locked", False))
            item.keyframes = list(spec.get("keyframes") or [])
            self.overlays.append(item)
        self.selected = -1
        self.layersChanged.emit()
        self.update()

    def clear_overlays(self):
        self.overlays.clear()
        self.selected = -1
        self.selectionChanged.emit(None)
        self.layersChanged.emit()
        self.update()

    def overlays_data(self):
        data = []
        for item in self.overlays:
            if item.kind == "text":
                data.append({
                    "kind": "text", "text": item.text, "fx": item.fx, "fy": item.fy,
                    "size": item.size, "color": item.color, "opacity": item.opacity,
                    "bold": item.bold, "motion": item.motion, "speed": item.speed,
                    "hidden": item.hidden, "locked": item.locked,
                    "keyframes": item.keyframes or [],
                })
            else:
                data.append({
                    "kind": "image", "path": item.path, "fx": item.fx, "fy": item.fy,
                    "scale": item.size, "opacity": item.opacity,
                    "shape": item.shape, "motion": item.motion, "speed": item.speed,
                    "hidden": item.hidden, "locked": item.locked,
                    "keyframes": item.keyframes or [],
                })
        return data

    # ---------- hình học ----------
    def video_rect(self) -> QRectF:
        area = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        if area.width() <= 0 or area.height() <= 0:
            return QRectF()
        width = area.width()
        height = width / self.aspect
        if height > area.height():
            height = area.height()
            width = height * self.aspect
        x = area.x() + (area.width() - width) / 2
        y = area.y() + (area.height() - height) / 2
        return QRectF(x, y, width, height)

    def content_rect(self) -> QRectF:
        outer = self.video_rect()
        if outer.isEmpty():
            return outer
        width = outer.width()
        height = width / self.frame_aspect
        if height > outer.height():
            height = outer.height()
            width = height * self.frame_aspect
        x = outer.x() + (outer.width() - width) / 2
        y = outer.y() + (outer.height() - height) / 2
        return QRectF(x, y, width, height)

    def _kf(self, item, name, default):
        keyframes = item.keyframes or []
        if not keyframes:
            return default
        time = self.anim_time
        ordered = sorted(keyframes, key=lambda entry: float(entry.get("t", 0)))
        if time <= float(ordered[0].get("t", 0)):
            return ordered[0].get(name, default)
        if time >= float(ordered[-1].get("t", 0)):
            return ordered[-1].get(name, default)
        for first, second in zip(ordered, ordered[1:]):
            t0 = float(first.get("t", 0))
            t1 = float(second.get("t", 0))
            if t0 <= time <= t1:
                a = float(first.get(name, default))
                b = float(second.get(name, default))
                ratio = (time - t0) / max(0.0001, t1 - t0)
                return a + (b - a) * ratio
        return default

    def text_font(self, item, rect=None) -> QFont:
        rect = rect or self.content_rect()
        font = QFont("Segoe UI")
        size = float(self._kf(item, "size", item.size))
        font.setPixelSize(max(6, int(round(size * rect.height()))))
        font.setBold(item.bold)
        return font

    def item_rect(self, item, rect=None) -> QRectF:
        rect = rect or self.content_rect()
        fx = float(self._kf(item, "fx", item.fx))
        fy = float(self._kf(item, "fy", item.fy))
        scale = float(self._kf(item, "size", item.size))
        if item.kind == "text":
            metrics = QFontMetrics(self.text_font(item, rect))
            width = max(10.0, float(metrics.horizontalAdvance(item.text)))
            height = float(metrics.height())
        else:
            if item.pixmap and not item.pixmap.isNull():
                width = max(8.0, scale * rect.width())
                height = width * item.pixmap.height() / max(1, item.pixmap.width())
            else:
                width = height = 10.0
        x = rect.x() + (rect.width() - width) * fx
        y = rect.y() + (rect.height() - height) * fy
        return QRectF(x, y, width, height)

    # ---------- vẽ ----------
    def advance_anim(self, dt):
        self.anim_time += float(dt)
        self.update()

    def _motion_angle(self, item):
        time = self.anim_time
        speed = max(0.2, float(item.speed or 1.0))
        motion = item.motion or "none"
        if motion == "spin":
            return (time * 110 * speed) % 360
        if motion == "spin_reverse":
            return -(time * 110 * speed) % 360
        if motion == "sway":
            return 14 * math.sin(time * 2 * speed)
        if motion == "tilt":
            return min(45.0, time * 12 * speed)
        if motion == "wobble":
            return 9 * math.sin(time * 6 * speed)
        return 0.0

    def _motion_scale(self, item):
        if item.motion == "pulse":
            return 1 + 0.09 * math.sin(self.anim_time * 4 * max(0.2, item.speed or 1.0))
        return 1.0

    @staticmethod
    def _shape_path(rect, shape):
        path = QPainterPath()
        if shape == "circle" or shape == "ellipse":
            path.addEllipse(rect)
        elif shape == "rounded":
            path.addRoundedRect(rect, rect.width() / 5, rect.height() / 5)
        elif shape == "diamond":
            path.moveTo(rect.center().x(), rect.top())
            path.lineTo(rect.right(), rect.center().y())
            path.lineTo(rect.center().x(), rect.bottom())
            path.lineTo(rect.left(), rect.center().y())
            path.closeSubpath()
        elif shape == "triangle":
            path.moveTo(rect.center().x(), rect.top())
            path.lineTo(rect.right(), rect.bottom())
            path.lineTo(rect.left(), rect.bottom())
            path.closeSubpath()
        elif shape == "hexagon":
            width = rect.width()
            for index in range(6):
                angle = math.radians(60 * index)
                point = QPointF(
                    rect.center().x() + width / 2 * math.cos(angle),
                    rect.center().y() + rect.height() / 2 * math.sin(angle),
                )
                if index == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            path.closeSubpath()
        elif shape == "star":
            for index in range(10):
                angle = math.radians(-90 + 36 * index)
                radius = 0.5 if index % 2 == 0 else 0.22
                point = QPointF(
                    rect.center().x() + rect.width() * radius * math.cos(angle),
                    rect.center().y() + rect.height() * radius * math.sin(angle),
                )
                if index == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            path.closeSubpath()
        else:
            path.addRect(rect)
        return path

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#070A11"))
        rect = self.video_rect()
        if rect.isEmpty():
            return
        painter.fillRect(rect, QColor("#000000"))
        content = self.content_rect()

        image = self.frame
        if image is not None and not image.isNull():
            painter.drawImage(content, image, QRectF(image.rect()))
        elif self.poster is not None and not self.poster.isNull():
            painter.drawPixmap(content.toRect(), self.poster)
        else:
            painter.setPen(QColor("#4E5B78"))
            font = QFont("Segoe UI")
            font.setPixelSize(13)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignCenter, self.placeholder)

        painter.setPen(QPen(QColor("#1F2940"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)
        if content != rect:
            painter.setPen(QPen(QColor("#2A3652"), 1, Qt.DotLine))
            painter.drawRect(content)

        self._draw_subtitle(painter, content)

        if self.effect_pixmap is not None and not self.effect_pixmap.isNull():
            painter.setOpacity(self.effect_opacity)
            painter.drawPixmap(rect.toRect(), self.effect_pixmap)
            painter.setOpacity(1.0)

        for index, item in enumerate(self.overlays):
            if item.hidden:
                continue
            target = self.item_rect(item, content)
            center = target.center()
            local = QRectF(-target.width() / 2, -target.height() / 2,
                           target.width(), target.height())
            painter.save()
            painter.translate(center)
            angle = self._motion_angle(item)
            if angle:
                painter.rotate(angle)
            scale = self._motion_scale(item)
            if abs(scale - 1.0) > 0.001:
                painter.scale(scale, scale)
            painter.setOpacity(float(self._kf(item, "opacity", item.opacity)))
            if item.kind == "text":
                painter.setFont(self.text_font(item, content))
                painter.setPen(QColor(item.color))
                painter.drawText(local, Qt.AlignCenter, item.text)
            elif item.pixmap and not item.pixmap.isNull():
                if item.shape and item.shape != "none":
                    painter.setClipPath(self._shape_path(local, item.shape))
                painter.drawPixmap(local.toRect(), item.pixmap)
            if index == self.selected:
                painter.setPen(QPen(QColor(GREEN), 1.4, Qt.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(local.adjusted(-5, -5, 5, 5))
                painter.setBrush(QColor(GREEN))
                painter.setPen(Qt.NoPen)
                for corner in (local.topLeft(), local.topRight(),
                               local.bottomLeft(), local.bottomRight()):
                    painter.drawRect(QRectF(corner.x() - 3, corner.y() - 3, 6, 6))
            painter.restore()

    def _draw_subtitle(self, painter, rect):
        if not self.subtitle:
            return
        text, size, color = self.subtitle
        font = QFont("Segoe UI")
        font.setPixelSize(max(9, int(round(size / 1080 * rect.height()))))
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        wrapped = textwrap.fill(text, 42)
        flags = Qt.AlignCenter | Qt.TextWordWrap
        bound = metrics.boundingRect(
            QRect(0, 0, int(rect.width() * 0.9), 10000), flags, wrapped
        )
        margin = rect.height() * 0.05
        box = QRectF(
            rect.center().x() - bound.width() / 2 - 10,
            rect.bottom() - bound.height() - margin - 10,
            bound.width() + 20,
            bound.height() + 20,
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 130))
        painter.drawRoundedRect(box, 7, 7)
        painter.setPen(QColor(color))
        painter.drawText(box.adjusted(10, 10, -10, -10),
                         Qt.AlignCenter | Qt.TextWordWrap, wrapped)

    # ---------- chuột / phím ----------
    def mousePressEvent(self, event):
        position = event.position()
        for index in range(len(self.overlays) - 1, -1, -1):
            item = self.overlays[index]
            if item.hidden:
                continue
            rect = self.item_rect(item).adjusted(-6, -6, 6, 6)
            if rect.contains(position):
                self.selected = index
                if item.locked:
                    self.selectionChanged.emit(item)
                    self.update()
                    return
                top_left = self.item_rect(item).topLeft()
                self._drag = (index, position.x() - top_left.x(), position.y() - top_left.y())
                self.selectionChanged.emit(self.overlays[index])
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
                return
        self.selected = -1
        self._drag = None
        self.selectionChanged.emit(None)
        self.setCursor(Qt.CrossCursor)
        self.update()

    def mouseMoveEvent(self, event):
        position = event.position()
        if self._drag and event.buttons() & Qt.LeftButton:
            index, dx, dy = self._drag
            item = self.overlays[index]
            rect = self.content_rect()
            target = self.item_rect(item)
            left = position.x() - dx - rect.x()
            top = position.y() - dy - rect.y()
            item.fx = _clamp(left / max(1.0, rect.width() - target.width()), 0.0, 1.0)
            item.fy = _clamp(top / max(1.0, rect.height() - target.height()), 0.0, 1.0)
            item.keyframes = None
            self.update()
            self.changed.emit()
            return
        for index in range(len(self.overlays) - 1, -1, -1):
            if self.item_rect(self.overlays[index]).adjusted(-6, -6, 6, 6).contains(position):
                self.setCursor(Qt.OpenHandCursor)
                return
        self.setCursor(Qt.CrossCursor)

    def mouseReleaseEvent(self, _event):
        self._drag = None
        self.setCursor(Qt.CrossCursor)

    def wheelEvent(self, event):
        item = self.current()
        if item is None:
            return
        factor = 1.08 if event.angleDelta().y() > 0 else 1 / 1.08
        if item.kind == "text":
            item.size = _clamp(item.size * factor, 0.015, 0.20)
        else:
            item.size = _clamp(item.size * factor, 0.03, 0.90)
        self.update()
        self.changed.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.remove_selected()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, _event):
        if not self._drag:
            self.setCursor(Qt.CrossCursor)


class EditorTab(UndoMixin, QWidget):
    """Trang dựng video: 1 nguồn nhập → tool → preview → xuất."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.src = ""
        self.info = {}
        self.edit = {}
        self._job = None
        self._load_job = None
        self._poster_path = ""
        self._last_out = ""
        self._init_undo()
        self.setAcceptDrops(True)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.85)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.sink.videoFrameChanged.connect(self._on_frame)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self._build_source_card())
        left.addWidget(self._build_preview_card(), 1)
        left.addWidget(self._build_applied_card())
        self.layer_list = LayerList(self.canvas, self.refresh_chips)
        left.addWidget(self.layer_list)
        root.addLayout(left, 1)

        root.addWidget(self._build_tool_panel())

        self.refresh_chips()

    # ---------------- khung nguồn ----------------
    def _build_source_card(self):
        card = QFrame()
        card.setObjectName("srcCard")
        card.setStyleSheet("""
            QFrame#srcCard { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel#srcTitle { color:#22D3EE; font-weight:700; font-size:11px; letter-spacing:1px; }
            QLabel#srcMeta { color:#8E9AB5; font-size:11px; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        head = QHBoxLayout()
        title = QLabel("NGUỒN VIDEO")
        title.setObjectName("srcTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.src_meta = QLabel("Chưa chọn video")
        self.src_meta.setObjectName("srcMeta")
        head.addWidget(self.src_meta)
        layout.addLayout(head)

        row = QHBoxLayout()
        self.src_edit = QLineEdit()
        self.src_edit.setReadOnly(True)
        self.src_edit.setPlaceholderText("Chọn 1 video duy nhất cho toàn bộ phiên dựng")
        row.addWidget(self.src_edit, 1)
        pick = QPushButton("🎞  Chọn video")
        pick.setCursor(Qt.PointingHandCursor)
        pick.setStyleSheet(
            "QPushButton{background:#22D3EE;color:#04161C;border:none;border-radius:8px;"
            "padding:8px 16px;font-weight:700;}"
            "QPushButton:hover{background:#5BE4F5;}"
        )
        pick.clicked.connect(self.choose_source)
        row.addWidget(pick)
        timeline = QPushButton("🎬 Timeline")
        timeline.setObjectName("ghost")
        timeline.clicked.connect(self._open_timeline)
        row.addWidget(timeline)
        layout.addLayout(row)
        return card

    # ---------------- preview ----------------
    def _build_preview_card(self):
        card = QFrame()
        card.setObjectName("previewCard")
        card.setStyleSheet("""
            QFrame#previewCard { background:#080B12; border:1px solid #1D2637; border-radius:14px; }
            QLabel { color:#8E9AB5; font-size:11px; }
            QPushButton#transport { background:#172033; border:1px solid #2C3855;
                border-radius:8px; padding:4px 10px; color:#E9ECF5; }
            QPushButton#transport:hover { border-color:#22D3EE; color:#22D3EE; }
            QSlider::groove:horizontal { height:4px; background:#1D2638; border-radius:2px; }
            QSlider::sub-page:horizontal { background:#22D3EE; border-radius:2px; }
            QSlider::handle:horizontal { background:#E9ECF5; width:12px; height:12px;
                margin:-4px 0; border-radius:6px; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(7)

        self.canvas = VideoCanvas()
        self.canvas.changed.connect(self._canvas_changed)
        self.canvas.layersChanged.connect(self.refresh_chips)
        self.canvas.selectionChanged.connect(self._on_selection)
        layout.addWidget(self.canvas, 1)

        transport = QHBoxLayout()
        transport.setSpacing(8)
        self.play_btn = QPushButton("▶")
        self.play_btn.setObjectName("transport")
        self.play_btn.setFixedWidth(40)
        self.play_btn.clicked.connect(self.toggle_play)
        transport.addWidget(self.play_btn)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setMinimumWidth(92)
        transport.addWidget(self.time_label)

        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.sliderMoved.connect(self.player.setPosition)
        transport.addWidget(self.seek, 1)

        self.sel_label = QLabel("Chưa chọn lớp nào")
        self.sel_label.setMinimumWidth(150)
        transport.addWidget(self.sel_label)

        delete_btn = QPushButton("Xóa mục chọn")
        delete_btn.setObjectName("transport")
        delete_btn.clicked.connect(self.canvas.remove_selected)
        transport.addWidget(delete_btn)
        layout.addLayout(transport)
        return card

    # ---------------- đã áp dụng ----------------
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
        self.applied_count = QLabel("Chưa có thay đổi")
        self.applied_count.setObjectName("appliedCount")
        head.addWidget(self.applied_count)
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
        self.chips_layout = QHBoxLayout(host)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        scroll.setWidget(host)
        layout.addWidget(scroll)
        return card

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

        layout.addWidget(self._section_trim())
        layout.addWidget(self._section_text())
        layout.addWidget(self._section_logo())
        layout.addWidget(self._section_subtitle())
        layout.addWidget(self._section_music())
        layout.addWidget(self._section_ducking())
        layout.addWidget(self._section_audio())
        layout.addWidget(self._section_color())
        layout.addWidget(self._section_chroma())
        layout.addWidget(self._section_lut())
        layout.addWidget(self._section_template())
        layout.addWidget(self._section_transform())
        layout.addWidget(self._section_speed())
        layout.addStretch(1)
        scroll.setWidget(body)

        outer.addWidget(scroll, 1)
        outer.addWidget(self._section_export())
        return wrapper

    # ---------------- helper UI ----------------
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
            QPushButton#apply:hover {{ background:{accent}; }}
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

    def _file_row(self, layout, label, kind, callback=None):
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setMinimumWidth(76)
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText("Chưa chọn")
        button = QPushButton("Chọn")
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
            "image": "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp);;Tất cả (*.*)",
            "srt": "Phụ đề (*.srt *.ass);;Tất cả (*.*)",
            "audio": "Âm thanh (*.mp3 *.wav *.m4a *.aac *.flac *.ogg);;Tất cả (*.*)",
            "video": "Video (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.ts);;Tất cả (*.*)",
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

    # ---------------- sections ----------------
    def _section_trim(self):
        frame, layout = self._section(
            "CẮT & THỜI LƯỢNG", "Chọn đoạn cần dựng từ nguồn video duy nhất.", ACCENT
        )
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Từ"))
        self.trim_start = QLineEdit("0")
        self.trim_start.setPlaceholderText("0")
        row.addWidget(self.trim_start)
        row.addWidget(QLabel("đến"))
        self.trim_end = QLineEdit("")
        self.trim_end.setPlaceholderText("hết video")
        row.addWidget(self.trim_end)
        row.addWidget(QLabel("giây"))
        layout.addLayout(row)
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("Áp dụng cắt", ACCENT, self._apply_trim))
        full = QPushButton("Toàn bộ")
        full.setObjectName("ghostSmall")
        full.clicked.connect(self._trim_full)
        actions.addWidget(full)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _section_text(self):
        frame, layout = self._section(
            "CHỮ / TIÊU ĐỀ", "Thêm chữ lên preview rồi kéo tới vị trí mong muốn.", "#A78BFA"
        )
        self.text_input = QLineEdit("PC NetShare")
        self._labeled(layout, "Nội dung", self.text_input)
        self.text_size = self._slider_row(layout, "Cỡ chữ", 1, 12, 5, "%")
        self.text_color = self._color_row(layout, "Màu chữ", "#FFFFFF")
        self.text_opacity = self._slider_row(layout, "Độ đậm", 20, 100, 100, "%")
        self.text_bold = QCheckBox("In đậm")
        self.text_bold.setChecked(True)
        layout.addWidget(self.text_bold)
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("＋ Thêm chữ", "#A78BFA", self._add_text))
        update = QPushButton("Cập nhật mục chọn")
        update.setObjectName("ghostSmall")
        update.clicked.connect(self._update_selected_text)
        actions.addWidget(update)
        actions.addStretch(1)
        layout.addLayout(actions)
        hint = QLabel("Kéo để di chuyển · lăn chuột để đổi cỡ · Delete để xóa.")
        hint.setObjectName("sectionHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return frame

    def _section_logo(self):
        frame, layout = self._section(
            "LOGO / ẢNH", "Chọn ảnh riêng cho lớp logo, kéo vị trí trên preview.", "#F472B6"
        )
        self.logo_edit = self._file_row(layout, "Ảnh logo", "image", self._logo_picked)
        self.logo_preview = QLabel("Chưa chọn ảnh")
        self.logo_preview.setAlignment(Qt.AlignCenter)
        self.logo_preview.setFixedHeight(56)
        self.logo_preview.setStyleSheet(
            "border:1px dashed #2F3B57; border-radius:8px; color:#64748B; font-size:10px;"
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

    def _section_subtitle(self):
        frame, layout = self._section(
            "PHỤ ĐỀ", "Burn phụ đề SRT vào video, canh giữa phía dưới.", "#60A5FA"
        )
        self.sub_edit = self._file_row(layout, "File SRT", "srt", self._subtitle_picked)
        self.sub_info = QLabel("Chưa chọn phụ đề")
        self.sub_info.setObjectName("sectionHint")
        layout.addWidget(self.sub_info)
        self.sub_size = self._slider_row(layout, "Cỡ chữ", 20, 80, 44, "px")
        self.sub_color = self._color_row(layout, "Màu chữ", "#FFFFFF")
        layout.addWidget(self._apply_button("Áp dụng phụ đề", "#60A5FA", self._apply_subtitle))
        return frame

    def _section_music(self):
        frame, layout = self._section(
            "NHẠC NỀN", "Chọn file nhạc riêng, tự lặp cho đủ độ dài video.", GREEN
        )
        self.music_edit = self._file_row(layout, "File nhạc", "audio")
        self.music_volume = self._slider_row(layout, "Âm lượng", 0, 100, 35, "%")
        layout.addWidget(self._apply_button("Áp dụng nhạc nền", GREEN, self._apply_music))
        return frame

    def _section_ducking(self):
        frame, layout = self._section(
            "AUDIO DUCKING", "Giảm nhạc nền khi có giọng nói (file audio điều khiển).", "#2DD4BF"
        )
        self.duck_edit = self._file_row(layout, "Audio điều khiển", "file")
        self.duck_threshold = self._slider_row(layout, "Ngưỡng", 1, 50, 5, "%")
        self.duck_ratio = self._slider_row(layout, "Tỷ lệ", 1, 20, 4, "×")
        layout.addWidget(self._apply_button("Áp dụng ducking", "#2DD4BF", self._apply_ducking))
        return frame

    def _section_audio(self):
        frame, layout = self._section(
            "ÂM THANH GỐC", "Chỉnh âm lượng hoặc tắt tiếng video nguồn.", "#34D399"
        )
        self.volume = self._slider_row(layout, "Âm lượng", 0, 200, 100, "%")
        self.mute = QCheckBox("Tắt tiếng video gốc")
        layout.addWidget(self.mute)
        layout.addWidget(self._apply_button("Áp dụng âm thanh", "#34D399", self._apply_audio))
        return frame

    def _section_color(self):
        frame, layout = self._section(
            "MÀU SẮC / FILTER", "Áp dụng đồng bộ cho toàn bộ video khi xuất.", "#FBBF24"
        )
        self.preset = QComboBox()
        presets = [
            ("Gốc", (0.0, 1.0, 1.0)),
            ("Điện ảnh", (0.02, 1.12, 0.92)),
            ("Tươi sáng", (0.06, 1.05, 1.25)),
            ("Cổ điển", (0.0, 1.18, 0.80)),
            ("Lạnh", (-0.02, 1.05, 0.90)),
            ("Đậm", (0.0, 1.25, 1.15)),
        ]
        for name, values in presets:
            self.preset.addItem(name, values)
        self._labeled(layout, "Preset", self.preset)
        self.bright = self._slider_row(layout, "Độ sáng", 50, 150, 100, "%")
        self.contrast = self._slider_row(layout, "Tương phản", 50, 150, 100, "%")
        self.saturation = self._slider_row(layout, "Bão hòa", 0, 200, 100, "%")
        self.preset.currentIndexChanged.connect(self._preset_changed)
        layout.addWidget(self._apply_button("Áp dụng màu", "#FBBF24", self._apply_color))
        return frame

    def _section_chroma(self):
        frame, layout = self._section(
            "XÓA NỀN MÀU (CHROMA)", "Green screen / blue screen, áp dụng khi xuất.", "#34D399"
        )
        self.chroma_color = self._color_row(layout, "Màu nền", "#00FF00")
        self.chroma_similarity = self._slider_row(layout, "Độ giống", 1, 50, 12, "%")
        self.chroma_blend = self._slider_row(layout, "Bo cạnh", 0, 50, 5, "%")
        layout.addWidget(self._apply_button("Áp dụng xóa nền", "#34D399", self._apply_chroma))
        return frame

    def _section_lut(self):
        frame, layout = self._section("LUT 3D", "Áp file .cube để color grading.", "#FBBF24")
        self.lut_edit = self._file_row(layout, "File .cube", "file")
        layout.addWidget(self._apply_button("Áp dụng LUT", "#FBBF24", self._apply_lut))
        return frame

    def _section_template(self):
        frame, layout = self._section("TEMPLATE", "Áp bộ preset cho video nhanh.", "#A78BFA")
        self.template_combo = QComboBox()
        for name, value in (
            ("Tùy chỉnh", ""), ("TikTok caption", "tiktok"),
            ("Điện ảnh", "cinema"), ("Tươi sáng", "bright"), ("Đen trắng", "mono"),
        ):
            self.template_combo.addItem(name, value)
        self._labeled(layout, "Template", self.template_combo)
        layout.addWidget(self._apply_button("Áp dụng template", "#A78BFA", self._apply_template))
        return frame

    def _section_transform(self):
        frame, layout = self._section(
            "BIẾN ĐỔI", "Xoay hoặc lật video trước khi xuất.", "#60A5FA"
        )
        self.rotate = QComboBox()
        for name, value in (("Không xoay", 0), ("Xoay 90°", 90),
                            ("Xoay 180°", 180), ("Xoay 270°", 270)):
            self.rotate.addItem(name, value)
        self._labeled(layout, "Xoay", self.rotate)
        self.flip = QComboBox()
        for name, value in (("Không lật", ""), ("Lật ngang", "h"), ("Lật dọc", "v")):
            self.flip.addItem(name, value)
        self._labeled(layout, "Lật", self.flip)
        layout.addWidget(self._apply_button("Áp dụng biến đổi", "#60A5FA", self._apply_transform))
        return frame

    def _section_speed(self):
        frame, layout = self._section(
            "TỐC ĐỘ", "Tăng/giảm tốc độ video và âm thanh cùng lúc.", "#F472B6"
        )
        self.speed = self._slider_row(layout, "Tốc độ", 50, 200, 100, "%")
        layout.addWidget(self._apply_button("Áp dụng tốc độ", "#F472B6", self._apply_speed))
        return frame

    def _section_export(self):
        frame, layout = self._section(
            "XUẤT VIDEO", "Toàn bộ thay đổi được áp dụng trong một lần xuất.", GREEN
        )
        self.res_combo = QComboBox()
        for name, value in (
            ("Giữ độ phân giải gốc", None),
            ("1080p · 1920×1080", (1920, 1080)),
            ("720p · 1280×720", (1280, 720)),
            ("480p · 854×480", (854, 480)),
            ("Dọc · 1080×1920", (1080, 1920)),
            ("Vuông · 1080×1080", (1080, 1080)),
        ):
            self.res_combo.addItem(name, value)
        self.res_combo.currentIndexChanged.connect(self._resolution_changed)
        self._labeled(layout, "Độ phân giải", self.res_combo)

        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel("Lưu tại")
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Chọn nơi lưu video")
        row.addWidget(self.out_edit, 1)
        browse = QPushButton("…")
        browse.setObjectName("pick")
        browse.setFixedWidth(34)
        browse.clicked.connect(self._browse_output)
        row.addWidget(browse)
        layout.addLayout(row)

        self.export_btn = QPushButton("⬇  XUẤT VIDEO")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setStyleSheet(
            "QPushButton{background:#39FF14;color:#04140A;border:none;border-radius:9px;"
            "padding:11px 14px;font-weight:800;font-size:12px;letter-spacing:0.5px;}"
            "QPushButton:hover{background:#6BFF55;}"
            "QPushButton:disabled{background:#1E2A22;color:#5F7A66;}"
        )
        self.export_btn.clicked.connect(self.export_video)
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

        self.export_status = QLabel("Chưa xuất video")
        self.export_status.setObjectName("sectionHint")
        self.export_status.setWordWrap(True)
        layout.addWidget(self.export_status)
        return frame

    # ---------------- nguồn ----------------
    def _open_timeline(self):
        if not self.src:
            QMessageBox.warning(self, "Thiếu nguồn", "Chọn video nguồn trước.")
            return
        self.push_undo()
        duration = float(self.info.get("duration") or 10)
        clips = self.edit.get("clips") or [
            {"path": self.src, "start": 0.0, "duration": duration}
        ]
        dialog = TimelineDialog(clips, self.src, duration, self)
        if dialog.exec():
            values = dialog.values()
            self.edit["clips"] = values["clips"]
            self.edit["transition"] = values["transition"]
            self.edit["transition_duration"] = values["transition_duration"]
            self.refresh_chips()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        path = urls[0].toLocalFile()
        if path.lower().endswith((".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".flv")):
            self.load_source(path)

    def choose_source(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn video nguồn", "",
            "Video (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.ts *.flv);;Tất cả (*.*)",
        )
        if path:
            self.load_source(path)

    def load_source(self, path):
        self.src = path
        self.src_edit.setText(path)
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(path))
        self.canvas.set_frame(None)
        self.canvas.set_poster(None)
        self.canvas.clear_overlays()
        self.canvas.set_subtitle(None)
        self.edit.clear()
        self.refresh_chips()
        self.src_meta.setText("Đang đọc thông tin video...")
        self.export_btn.setEnabled(False)
        self._load_job = MediaJob(self._prepare_source, path)
        self._load_job.done.connect(self._source_ready)
        self._load_job.error.connect(
            lambda message: self.src_meta.setText("Không đọc được video: " + message[:60])
        )
        self._load_job.start()

    def _prepare_source(self, path):
        info = ams.probe(path)
        poster = ""
        try:
            handle, poster = tempfile.mkstemp(prefix="ms_poster_", suffix=".jpg")
            os.close(handle)
            ams.video_thumbnail(path, poster, "1")
        except Exception:
            poster = ""
        return info, poster

    def _source_ready(self, payload):
        if not payload:
            return
        info, poster = payload
        self.info = info or {}
        width = info.get("width") or 16
        height = info.get("height") or 9
        self.canvas.set_aspect(width / height if height else 16 / 9)
        self._resolution_changed(self.res_combo.currentIndex())
        if poster:
            if self._poster_path and self._poster_path != poster:
                try:
                    os.remove(self._poster_path)
                except OSError:
                    pass
            self._poster_path = poster
            self.canvas.set_poster(poster)
        duration = info.get("duration") or 0
        self.src_meta.setText(
            f"{width}×{height}  ·  {_fmt_time(duration)}  ·  "
            f"{Path(self.src).suffix.upper().lstrip('.')}"
        )
        self.trim_start.setText("0")
        self.trim_end.setText(f"{duration:.1f}" if duration else "")
        output_dir = self.page.output_edit.text().strip() or self.page.output
        stem = Path(self.src).stem
        self.out_edit.setText(str(Path(output_dir) / f"{stem}_edited.mp4"))
        self.export_status.setText("Sẵn sàng xuất video.")
        self.export_btn.setEnabled(True)

    # ---------------- phát video ----------------
    def toggle_play(self):
        if not self.src:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            return
        if self.player.duration() and self.player.position() >= self.player.duration() - 50:
            self.player.setPosition(0)
        self.player.play()

    def _on_state(self, state):
        self.play_btn.setText("⏸" if state == QMediaPlayer.PlayingState else "▶")

    def _on_frame(self, frame):
        if frame is None or not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            self.canvas.set_frame(image)

    def _on_duration(self, duration):
        self.seek.setRange(0, max(0, duration))
        self._refresh_time()

    def _on_position(self, position):
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self._refresh_time()

    def _refresh_time(self):
        self.time_label.setText(
            f"{_fmt_time(self.player.position() / 1000)} / "
            f"{_fmt_time(self.player.duration() / 1000)}"
        )

    def _resolution_changed(self, _index):
        data = self.res_combo.currentData()
        self.canvas.set_output_aspect((data[0] / data[1]) if data else None)

    def _browse_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu video", self.out_edit.text(), "Video MP4 (*.mp4)"
        )
        if path:
            self.out_edit.setText(path)

    def _open_folder(self):
        if self._last_out:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_out).parent)))

    def _canvas_changed(self):
        self.canvas.update()

    def _on_selection(self, overlay):
        if overlay is None:
            self.sel_label.setText("Chưa chọn lớp nào")
        elif overlay.kind == "text":
            self.sel_label.setText("Đang chọn chữ: " + overlay.text[:22])
        else:
            self.sel_label.setText("Đang chọn logo: " + Path(overlay.path).name[:22])

    def hideEvent(self, event):
        self.player.pause()
        super().hideEvent(event)

    # ---------------- áp dụng tool ----------------
    def _apply_trim(self):
        self.push_undo()
        try:
            start = float(self.trim_start.text().strip() or 0)
            end_text = self.trim_end.text().strip()
            end = float(end_text) if end_text else float(self.info.get("duration") or 0)
        except ValueError:
            QMessageBox.warning(self, "Sai thời gian", "Thời gian phải là số giây.")
            return
        if end <= start:
            QMessageBox.warning(self, "Sai thời gian", "Điểm kết thúc phải lớn hơn điểm bắt đầu.")
            return
        duration = float(self.info.get("duration") or 0)
        if start <= 0.01 and duration and end >= duration - 0.05:
            self.edit.pop("trim", None)
        else:
            self.edit["trim"] = (start, end)
        self.refresh_chips()

    def _trim_full(self):
        self.push_undo()
        self.trim_start.setText("0")
        self.trim_end.setText(f"{self.info.get('duration') or 0:.1f}")
        self.edit.pop("trim", None)
        self.refresh_chips()

    def _add_text(self):
        self.push_undo()
        text = self.text_input.text().strip()
        if not text:
            QMessageBox.warning(self, "Thiếu nội dung", "Nhập nội dung chữ trước.")
            return
        self.canvas.add_text(
            text,
            self.text_size.value() / 100,
            self.text_color["color"],
            self.text_opacity.value() / 100,
            self.text_bold.isChecked(),
        )
        self.canvas.setFocus()

    def _update_selected_text(self):
        self.push_undo()
        item = self.canvas.current()
        if item is None or item.kind != "text":
            return
        item.text = self.text_input.text().strip() or item.text
        item.size = self.text_size.value() / 100
        item.color = self.text_color["color"]
        item.opacity = self.text_opacity.value() / 100
        item.bold = self.text_bold.isChecked()
        self.canvas.update()
        self._on_selection(item)
        self.refresh_chips()

    def _logo_picked(self, path):
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.logo_preview.setText("Không đọc được ảnh")
            return
        self.logo_preview.setPixmap(
            pixmap.scaled(120, 50, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def _add_logo(self):
        self.push_undo()
        path = self.logo_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu ảnh", "Chọn ảnh logo trước.")
            return
        item = self.canvas.add_image(
            path, self.logo_scale.value() / 100, self.logo_opacity.value() / 100
        )
        if item is None:
            QMessageBox.warning(self, "Ảnh lỗi", "Không đọc được file ảnh này.")
            return
        self.canvas.setFocus()

    def _update_selected_logo(self):
        self.push_undo()
        item = self.canvas.current()
        if item is None or item.kind != "image":
            return
        item.size = self.logo_scale.value() / 100
        item.opacity = self.logo_opacity.value() / 100
        self.canvas.update()
        self.refresh_chips()

    def _subtitle_picked(self, path):
        try:
            cues = ams.parse_srt(path)
        except Exception:
            cues = []
        self.sub_info.setText(f"{len(cues)} dòng phụ đề" if cues else "Không đọc được phụ đề")

    def _apply_subtitle(self):
        self.push_undo()
        path = self.sub_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu phụ đề", "Chọn file SRT trước.")
            return
        cues = ams.parse_srt(path)
        if not cues:
            QMessageBox.warning(self, "Phụ đề trống", "File SRT không có dòng nào đọc được.")
            return
        self.edit["subtitles"] = {
            "path": path,
            "size": self.sub_size.value(),
            "color": self.sub_color["color"],
        }
        self.canvas.set_subtitle(cues[0][2], self.sub_size.value(), self.sub_color["color"])
        self.refresh_chips()

    def _apply_ducking(self):
        self.push_undo()
        path = self.duck_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu audio", "Chọn file audio điều khiển trước.")
            return
        self.edit["ducking"] = {
            "path": path,
            "threshold": self.duck_threshold.value() / 100,
            "ratio": self.duck_ratio.value(),
        }
        self.refresh_chips()

    def _apply_music(self):
        self.push_undo()
        path = self.music_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu nhạc", "Chọn file nhạc trước.")
            return
        self.edit["music"] = {"path": path, "volume": self.music_volume.value() / 100}
        self.refresh_chips()

    def _apply_audio(self):
        self.push_undo()
        self.edit["volume"] = self.volume.value() / 100
        self.edit["mute"] = self.mute.isChecked()
        self.refresh_chips()

    def _preset_changed(self, _index):
        values = self.preset.currentData()
        if not values:
            return
        brightness, contrast, saturation = values
        self.bright.setValue(int(round(100 + brightness * 100)))
        self.contrast.setValue(int(round(contrast * 100)))
        self.saturation.setValue(int(round(saturation * 100)))

    def _apply_chroma(self):
        self.push_undo()
        self.edit["chroma"] = {
            "enabled": True,
            "color": self.chroma_color["color"],
            "similarity": self.chroma_similarity.value() / 100,
            "blend": self.chroma_blend.value() / 100,
        }
        self.refresh_chips()

    def _apply_lut(self):
        self.push_undo()
        path = self.lut_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Thiếu LUT", "Chọn file .cube trước.")
            return
        self.edit["lut"] = path
        self.refresh_chips()

    def _apply_template(self):
        self.push_undo()
        value = self.template_combo.currentData()
        if value == "tiktok":
            self.edit["speed"] = 1.0
            self.edit["eq"] = {"brightness": 0.04, "contrast": 1.12, "saturation": 1.18}
            self.edit["watermark_text"] = "PC NetShare"
        elif value == "cinema":
            self.edit["eq"] = {"brightness": -0.02, "contrast": 1.18, "saturation": 0.88}
        elif value == "bright":
            self.edit["eq"] = {"brightness": 0.08, "contrast": 1.06, "saturation": 1.25}
        elif value == "mono":
            self.edit["eq"] = {"brightness": 0.0, "contrast": 1.15, "saturation": 0.0}
        self.refresh_chips()

    def _apply_color(self):
        self.push_undo()
        self.edit["eq"] = {
            "brightness": (self.bright.value() - 100) / 100,
            "contrast": self.contrast.value() / 100,
            "saturation": self.saturation.value() / 100,
        }
        self.refresh_chips()

    def _apply_transform(self):
        self.push_undo()
        rotate = int(self.rotate.currentData() or 0)
        flip = self.flip.currentData() or ""
        if rotate:
            self.edit["rotate"] = rotate
        else:
            self.edit.pop("rotate", None)
        if flip:
            self.edit["flip"] = flip
        else:
            self.edit.pop("flip", None)
        self.refresh_chips()

    def _apply_speed(self):
        self.push_undo()
        speed = self.speed.value() / 100
        if abs(speed - 1.0) < 0.01:
            self.edit.pop("speed", None)
        else:
            self.edit["speed"] = speed
        self.refresh_chips()

    # ---------------- chips ----------------
    def _drop(self, key):
        self.push_undo()
        self.edit.pop(key, None)
        if key == "subtitles":
            self.canvas.set_subtitle(None)
        self.refresh_chips()

    def _remove_overlay(self, item):
        self.canvas.remove_overlay(item)

    def clear_all(self):
        self.push_undo()
        self.edit.clear()
        self.canvas.clear_overlays()
        self.canvas.set_subtitle(None)
        self.refresh_chips()

    def refresh_chips(self):
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        def add(text, remover):
            chip = QPushButton("✕  " + text)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setStyleSheet(
                "QPushButton{background:#182134;border:1px solid #2B3652;border-radius:12px;"
                "padding:4px 10px;font-size:11px;color:#B9C4DA;}"
                "QPushButton:hover{color:#FF8B98;border-color:#7A3340;}"
            )
            chip.clicked.connect(remover)
            self.chips_layout.addWidget(chip)

        trim = self.edit.get("trim")
        if trim:
            add(f"Cắt {trim[0]:.1f}s → {trim[1]:.1f}s",
                lambda: self._drop("trim"))
        clips = self.edit.get("clips")
        if clips:
            add(f"Timeline {len(clips)} clip",
                lambda: self._drop("clips", "transition", "transition_duration"))
        speed = self.edit.get("speed")
        if speed:
            add(f"Tốc độ {speed:.2f}×", lambda: self._drop("speed"))
        rotate = self.edit.get("rotate")
        if rotate:
            add(f"Xoay {rotate}°", lambda: self._drop("rotate"))
        flip = self.edit.get("flip")
        if flip:
            add("Lật " + ("ngang" if flip == "h" else "dọc"),
                lambda: self._drop("flip"))
        if self.edit.get("eq"):
            add("Màu / filter", lambda: self._drop("eq"))
        if self.edit.get("chroma"):
            add("Xóa nền", lambda: self._drop("chroma"))
        if self.edit.get("lut"):
            add("LUT", lambda: self._drop("lut"))
        if self.edit.get("ducking"):
            add("Ducking", lambda: self._drop("ducking"))
        if self.edit.get("watermark_text"):
            add("Template", lambda: self._drop("watermark_text", "eq"))
        if self.edit.get("mute"):
            add("Tắt tiếng gốc", lambda: self._drop("mute"))
        elif self.edit.get("volume") is not None and abs(self.edit["volume"] - 1.0) > 0.01:
            add(f"Âm lượng {int(self.edit['volume'] * 100)}%",
                lambda: self._drop("volume"))
        music = self.edit.get("music")
        if music:
            add("Nhạc: " + Path(music["path"]).name[:16],
                lambda: self._drop("music"))
        subtitles = self.edit.get("subtitles")
        if subtitles:
            add("Phụ đề: " + Path(subtitles["path"]).name[:16],
                lambda: self._drop("subtitles"))
        for item in self.canvas.overlays:
            if item.kind == "text":
                add("Chữ: " + item.text[:16],
                    lambda target=item: self._remove_overlay(target))
            else:
                add("Logo: " + Path(item.path).name[:16],
                    lambda target=item: self._remove_overlay(target))

        self.chips_layout.addStretch(1)
        count = max(0, self.chips_layout.count() - 1)
        self.applied_count.setText(
            f"{count} thay đổi" if count else "Chưa có thay đổi"
        )

    # ---------------- xuất ----------------
    def export_video(self):
        if not self.src:
            QMessageBox.warning(self, "Thiếu nguồn", "Hãy chọn 1 video nguồn trước.")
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

        edit = dict(self.edit)
        edit["overlays"] = self.canvas.overlays_data()
        resolution = self.res_combo.currentData()
        if resolution:
            edit["width"], edit["height"] = resolution

        self.player.pause()
        self.export_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.open_btn.setEnabled(False)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.export_status.setText("Đang xuất video...")
        self.export_status.setStyleSheet("color:#8E9AB5; font-size:10px;")

        if edit.get("clips"):
            self._job = MediaJob(ams.render_timeline, edit["clips"], output, edit)
        else:
            self._job = MediaJob(ams.render_edit, self.src, output, edit)
        self._job.progress.connect(self._export_progress)
        self._job.done.connect(self._export_done)
        self._job.error.connect(self._export_error)
        self._job.finished.connect(self._export_finished)
        self._job.start()

    def _export_progress(self, value):
        try:
            self.progress.setValue(int(max(0.0, min(1.0, float(value))) * 1000))
        except (TypeError, ValueError):
            pass

    def _export_done(self, result):
        self._last_out = str(result)
        self.progress.setValue(1000)
        self.export_status.setText("Đã xuất: " + str(result))
        self.export_status.setStyleSheet("color:#6BFF8F; font-size:10px;")
        self.open_btn.setEnabled(True)
        show_toast("Đã xuất video: " + Path(str(result)).name)

    def _export_error(self, message):
        self.progress.setValue(0)
        self.export_status.setText("Lỗi xuất video: " + str(message)[:160])
        self.export_status.setStyleSheet("color:#FF8B98; font-size:10px;")

    def _export_finished(self):
        self.export_btn.setEnabled(bool(self.src))
        self.cancel_btn.setEnabled(False)

    def _cancel_export(self):
        if self._job and self._job.isRunning():
            self._job.cancel()
            self.export_status.setText("Đang hủy...")
