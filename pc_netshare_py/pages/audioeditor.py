"""Dựng audio: một nguồn nhạc, sóng phổ + timeline, tool áp dụng rồi xuất."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen, QPolygonF
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)

from ..services import ams
from .media_job import MediaJob
from .studio_tools import UndoMixin, show_toast

GREEN = "#39FF14"
AUDIO = "#34D399"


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


def _fmt_time_precise(seconds) -> str:
    try:
        seconds = max(0.0, float(seconds))
    except (TypeError, ValueError):
        seconds = 0.0
    minutes = int(seconds // 60)
    secs = seconds - minutes * 60
    return f"{minutes}:{secs:05.2f}"


class WaveformTimeline(QWidget):
    """Sóng phổ + timeline: click để tua, kéo để chọn đoạn cắt."""

    seekRequested = Signal(float)
    selectionChanged = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.peaks: list[float] = []
        self.duration = 0.0
        self.position = 0.0
        self.sel_start: float | None = None
        self.sel_end: float | None = None
        self._drag: str | None = None
        self._press_x = 0.0
        self._anchor = 0.0

    # ---------- dữ liệu ----------
    def set_data(self, peaks, duration):
        self.peaks = list(peaks or [])
        self.duration = max(0.0, float(duration or 0.0))
        self.position = 0.0
        self.sel_start = None
        self.sel_end = None
        self.update()

    def set_position(self, position):
        self.position = _clamp(float(position or 0.0), 0.0, self.duration)
        self.update()

    def set_selection(self, start, end, emit=False):
        if self.duration <= 0:
            return
        start = _clamp(float(start), 0.0, self.duration)
        end = _clamp(float(end), 0.0, self.duration)
        if end < start:
            start, end = end, start
        if end - start < 0.02:
            self.sel_start = None
            self.sel_end = None
        else:
            self.sel_start = start
            self.sel_end = end
        self.update()
        if emit:
            self.selectionChanged.emit(self.sel_start or 0.0, self.sel_end or 0.0)

    def selection(self):
        if self.sel_start is None or self.sel_end is None:
            return None
        return (self.sel_start, self.sel_end)

    def clear_selection(self, emit=True):
        self.sel_start = None
        self.sel_end = None
        self.update()
        if emit:
            self.selectionChanged.emit(0.0, 0.0)

    # ---------- hình học ----------
    def _wave_rect(self) -> QRectF:
        return QRectF(10, 30, max(1, self.width() - 20), max(10, self.height() - 44))

    def _x_at(self, seconds) -> float:
        rect = self._wave_rect()
        if self.duration <= 0:
            return rect.left()
        return rect.left() + (float(seconds) / self.duration) * rect.width()

    def _time_at(self, x) -> float:
        rect = self._wave_rect()
        if rect.width() <= 0 or self.duration <= 0:
            return 0.0
        return _clamp((x - rect.left()) / rect.width(), 0.0, 1.0) * self.duration

    def _tick_step(self) -> float:
        for step in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600):
            if self.duration / step <= 12:
                return step
        return max(1.0, self.duration / 10)

    # ---------- vẽ ----------
    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#0A1019"))
        rect = self._wave_rect()
        painter.fillRect(rect, QColor("#070C14"))

        if not self.peaks:
            painter.setPen(QColor("#4E5B78"))
            font = QFont("Segoe UI")
            font.setPixelSize(12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignCenter,
                             "CHỌN NHẠC ĐỂ XEM SÓNG PHỔ\nKéo trên sóng để chọn đoạn cần cắt")
            painter.setPen(QPen(QColor("#1F2940"), 1))
            painter.drawRect(rect)
            return

        self._draw_ruler(painter, rect)
        center = rect.center().y()
        self._draw_bars(painter, rect, center, QColor("#2C8FA5"))

        selection = self.selection()
        if selection:
            start_x = self._x_at(selection[0])
            end_x = self._x_at(selection[1])
            painter.fillRect(
                QRectF(rect.left(), rect.top(), max(0.0, start_x - rect.left()), rect.height()),
                QColor(6, 10, 18, 165),
            )
            painter.fillRect(
                QRectF(end_x, rect.top(), max(0.0, rect.right() - end_x), rect.height()),
                QColor(6, 10, 18, 165),
            )
            painter.save()
            painter.setClipRect(QRectF(start_x, rect.top(), max(0.0, end_x - start_x), rect.height()))
            self._draw_bars(painter, rect, center, QColor("#22D3EE"))
            painter.restore()

        play_x = self._x_at(self.position)
        painter.save()
        painter.setClipRect(QRectF(rect.left(), rect.top(),
                                   max(0.0, play_x - rect.left()), rect.height()))
        self._draw_bars(painter, rect, center, QColor(GREEN))
        painter.restore()

        painter.setPen(QPen(QColor("#2A3652"), 1))
        painter.drawRect(rect)

        if selection:
            for value in selection:
                x = self._x_at(value)
                painter.setPen(QPen(QColor("#22D3EE"), 2))
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                painter.setBrush(QColor("#22D3EE"))
                painter.setPen(Qt.NoPen)
                painter.drawRoundedRect(QRectF(x - 4, rect.top() - 4, 8, 12), 3, 3)

        painter.setPen(QPen(QColor(GREEN), 2))
        painter.drawLine(QPointF(play_x, rect.top() - 2), QPointF(play_x, rect.bottom()))
        painter.setBrush(QColor(GREEN))
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(QPolygonF([
            QPointF(play_x - 5, rect.top() - 9),
            QPointF(play_x + 5, rect.top() - 9),
            QPointF(play_x, rect.top() - 1),
        ]))

    def _draw_bars(self, painter, rect, center, color):
        if not self.peaks:
            return
        painter.setPen(QPen(color, 1))
        width = max(1.0, rect.width())
        count = len(self.peaks)
        left = rect.left()
        for x in range(int(rect.left()), int(rect.right()) + 1):
            index = int((x - left) / width * count)
            peak = self.peaks[min(count - 1, max(0, index))]
            half = max(0.6, peak * rect.height() / 2)
            painter.drawLine(QPointF(x, center - half), QPointF(x, center + half))

    def _draw_ruler(self, painter, rect):
        step = self._tick_step()
        font = QFont("Segoe UI")
        font.setPixelSize(9)
        painter.setFont(font)
        value = 0.0
        while value <= self.duration + 0.001:
            x = self._x_at(value)
            painter.setPen(QPen(QColor("#243149"), 1))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.top() + 5))
            if abs(value - round(value)) < 0.001:
                painter.setPen(QColor("#7C89A3"))
                painter.drawText(QRectF(x - 30, 8, 60, 18), Qt.AlignCenter, _fmt_time(value))
            value += step

    # ---------- chuột ----------
    def _handle_at(self, x):
        selection = self.selection()
        if not selection:
            return None
        if abs(x - self._x_at(selection[0])) <= 7:
            return "start"
        if abs(x - self._x_at(selection[1])) <= 7:
            return "end"
        return None

    def mousePressEvent(self, event):
        if not self.peaks:
            return
        position = event.position()
        x = position.x()
        if not self._wave_rect().contains(position):
            return
        handle = self._handle_at(x)
        if handle:
            self._drag = handle
            return
        self._drag = "select"
        self._press_x = x
        self._anchor = self._time_at(x)
        self.seekRequested.emit(self._anchor)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self._drag in ("start", "end"):
            selection = self.selection()
            if selection:
                if self._drag == "start":
                    self.set_selection(self._time_at(x), selection[1], emit=True)
                else:
                    self.set_selection(selection[0], self._time_at(x), emit=True)
            return
        if self._drag == "select":
            if abs(x - self._press_x) > 3:
                self.set_selection(self._anchor, self._time_at(x), emit=True)
            return
        if self._handle_at(x):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, _event):
        self._drag = None

    def mouseDoubleClickEvent(self, _event):
        self.clear_selection(emit=True)

    def leaveEvent(self, _event):
        self.setCursor(Qt.ArrowCursor)


class AudioEditor(UndoMixin, QWidget):
    """Tab Audio: chọn 1 nguồn nhạc → timeline/sóng phổ → tool → xuất."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.src = ""
        self.info = {}
        self.edit = {}
        self.merge_files: list[str] = []
        self._job = None
        self._load_job = None
        self._last_out = ""
        self._syncing = False
        self._init_undo()
        self.setAcceptDrops(True)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.9)
        self.player.setAudioOutput(self.audio)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self._build_source_card())
        left.addWidget(self._build_waveform_card(), 1)
        left.addWidget(self._build_applied_card())
        root.addLayout(left, 1)
        root.addWidget(self._build_tool_panel())

        self.refresh_chips()

    # ---------------- nguồn ----------------
    def _build_source_card(self):
        card = QFrame()
        card.setObjectName("audioSrcCard")
        card.setStyleSheet("""
            QFrame#audioSrcCard { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel#audioTitle { color:#34D399; font-weight:700; font-size:11px; letter-spacing:1px; }
            QLabel#audioMeta { color:#8E9AB5; font-size:11px; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        head = QHBoxLayout()
        title = QLabel("NGUỒN ÂM THANH")
        title.setObjectName("audioTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.src_meta = QLabel("Chưa chọn nhạc")
        self.src_meta.setObjectName("audioMeta")
        head.addWidget(self.src_meta)
        layout.addLayout(head)

        row = QHBoxLayout()
        self.src_edit = QLineEdit()
        self.src_edit.setReadOnly(True)
        self.src_edit.setPlaceholderText("Chọn 1 file nhạc duy nhất cho toàn bộ phiên dựng")
        row.addWidget(self.src_edit, 1)
        pick = QPushButton("🎵  Chọn nhạc")
        pick.setCursor(Qt.PointingHandCursor)
        pick.setStyleSheet(
            "QPushButton{background:#34D399;color:#04140D;border:none;border-radius:8px;"
            "padding:8px 16px;font-weight:700;}"
            "QPushButton:hover{background:#6EE7B7;}"
        )
        pick.clicked.connect(self.choose_source)
        row.addWidget(pick)

        stem_btn = QPushButton("🎙️ Tách Lời/Nhạc AI")
        stem_btn.setCursor(Qt.PointingHandCursor)
        stem_btn.setStyleSheet(
            "QPushButton{background:#1E293B;color:#38BDF8;border:1px solid #0284C7;border-radius:8px;"
            "padding:8px 14px;font-weight:700;}"
            "QPushButton:hover{background:#0284C7;color:#FFFFFF;}"
        )
        stem_btn.clicked.connect(self._separate_stems_ai)
        row.addWidget(stem_btn)

        layout.addLayout(row)
        return card

    # ---------------- sóng phổ ----------------
    def _build_waveform_card(self):
        card = QFrame()
        card.setObjectName("waveCard")
        card.setStyleSheet("""
            QFrame#waveCard { background:#080B12; border:1px solid #1D2637; border-radius:14px; }
            QLabel#waveTitle { color:#94A3B8; font-size:10px; font-weight:700; letter-spacing:1px; }
            QLabel#waveHint { color:#64748B; font-size:10px; }
            QLabel#waveSel { color:#22D3EE; font-size:10px; }
            QPushButton#transport { background:#172033; border:1px solid #2C3855;
                border-radius:8px; padding:4px 10px; color:#E9ECF5; }
            QPushButton#transport:hover { border-color:#34D399; color:#34D399; }
            QPushButton#ghostTiny { background:transparent; border:1px solid #2C3855;
                border-radius:7px; padding:3px 9px; color:#93A0B8; font-size:10px; }
            QPushButton#ghostTiny:hover { color:#E9ECF5; border-color:#4A5A85; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 9, 10, 8)
        layout.setSpacing(7)

        head = QHBoxLayout()
        title = QLabel("SÓNG PHỔ & TIMELINE")
        title.setObjectName("waveTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.sel_label = QLabel("Chưa chọn đoạn")
        self.sel_label.setObjectName("waveSel")
        head.addWidget(self.sel_label)
        clear = QPushButton("Bỏ chọn")
        clear.setObjectName("ghostTiny")
        clear.clicked.connect(lambda: self.waveform.clear_selection(emit=True))
        head.addWidget(clear)
        layout.addLayout(head)

        self.waveform = WaveformTimeline()
        self.waveform.seekRequested.connect(self._seek)
        self.waveform.selectionChanged.connect(self._on_selection)
        layout.addWidget(self.waveform, 1)

        transport = QHBoxLayout()
        transport.setSpacing(8)
        self.play_btn = QPushButton("▶")
        self.play_btn.setObjectName("transport")
        self.play_btn.setFixedWidth(40)
        self.play_btn.clicked.connect(self.toggle_play)
        transport.addWidget(self.play_btn)
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setMinimumWidth(96)
        transport.addWidget(self.time_label)
        hint = QLabel("Sóng nguồn gốc · Click để tua · kéo để chọn đoạn · double-click để bỏ chọn")
        hint.setObjectName("waveHint")
        transport.addWidget(hint, 1)
        layout.addLayout(transport)
        return card

    # ---------------- đã áp dụng ----------------
    def _build_applied_card(self):
        card = QFrame()
        card.setObjectName("audioApplied")
        card.setStyleSheet("""
            QFrame#audioApplied { background:#101725; border:1px solid #24304A; border-radius:12px; }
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
        layout.addWidget(self._section_volume())
        layout.addWidget(self._section_speed())
        layout.addWidget(self._section_normalize())
        layout.addWidget(self._section_fade())
        layout.addWidget(self._section_eq())
        layout.addWidget(self._section_denoise())
        layout.addWidget(self._section_mono())
        layout.addWidget(self._section_reverse())
        layout.addWidget(self._section_merge())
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

    # ---------------- sections ----------------
    def _section_trim(self):
        frame, layout = self._section(
            "CẮT & CHỌN ĐOẠN", "Kéo trên sóng phổ để chọn, số liệu tự điền vào đây.", "#22D3EE"
        )
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Từ"))
        self.trim_start = QLineEdit("0")
        self.trim_start.editingFinished.connect(self._sync_selection_from_fields)
        row.addWidget(self.trim_start)
        row.addWidget(QLabel("đến"))
        self.trim_end = QLineEdit("")
        self.trim_end.setPlaceholderText("hết bài")
        self.trim_end.editingFinished.connect(self._sync_selection_from_fields)
        row.addWidget(self.trim_end)
        row.addWidget(QLabel("giây"))
        layout.addLayout(row)
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("Áp dụng cắt", "#22D3EE", self._apply_trim))
        full = QPushButton("Toàn bộ")
        full.setObjectName("ghostSmall")
        full.clicked.connect(self._trim_full)
        actions.addWidget(full)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _section_volume(self):
        frame, layout = self._section(
            "ÂM LƯỢNG", "Tăng/giảm âm lượng toàn bộ nguồn nhạc.", AUDIO
        )
        self.volume = self._slider_row(layout, "Âm lượng", 0, 200, 100, "%")
        layout.addWidget(self._apply_button("Áp dụng âm lượng", AUDIO, self._apply_volume))
        return frame

    def _section_speed(self):
        frame, layout = self._section(
            "TỐC ĐỘ", "Đổi tốc độ phát, cao độ được giữ ổn định.", "#F472B6"
        )
        self.speed = self._slider_row(layout, "Tốc độ", 50, 200, 100, "%")
        layout.addWidget(self._apply_button("Áp dụng tốc độ", "#F472B6", self._apply_speed))
        return frame

    def _section_normalize(self):
        frame, layout = self._section(
            "CHUẨN HOÁ", "Đưa âm lượng về mức -16 LUFS, không bị vỡ tiếng.", "#FBBF24"
        )
        layout.addWidget(self._apply_button("Áp dụng chuẩn hoá", "#FBBF24", self._apply_normalize))
        return frame

    def _section_fade(self):
        frame, layout = self._section(
            "FADE IN / OUT", "Mở đầu và kết thúc mượt, tính theo giây.", "#60A5FA"
        )
        self.fade_in = self._slider_row(layout, "Fade in", 0, 10, 1, "s")
        self.fade_out = self._slider_row(layout, "Fade out", 0, 10, 1, "s")
        layout.addWidget(self._apply_button("Áp dụng fade", "#60A5FA", self._apply_fade))
        return frame

    def _section_eq(self):
        frame, layout = self._section(
            "EQ BASS / TREBLE", "Cân bằng âm trầm và âm cao.", "#A78BFA"
        )
        self.bass = self._slider_row(layout, "Bass", -12, 12, 3, "dB")
        self.treble = self._slider_row(layout, "Treble", -12, 12, 2, "dB")
        layout.addWidget(self._apply_button("Áp dụng EQ", "#A78BFA", self._apply_eq))
        return frame

    def _section_denoise(self):
        frame, layout = self._section(
            "GIẢM NHIỄU", "Lọc tạp âm nền, phù hợp bản ghi thoại.", "#2DD4BF"
        )
        layout.addWidget(self._apply_button("Áp dụng giảm nhiễu", "#2DD4BF", self._apply_denoise))
        return frame

    def _section_mono(self):
        frame, layout = self._section(
            "STEREO → MONO", "Gộp 2 kênh thành 1 kênh mono.", "#93C5FD"
        )
        layout.addWidget(self._apply_button("Áp dụng mono", "#93C5FD", self._apply_mono))
        return frame

    def _section_reverse(self):
        frame, layout = self._section(
            "ĐẢO NGƯỢC", "Phát ngược toàn bộ nguồn nhạc.", "#F472B6"
        )
        layout.addWidget(self._apply_button("Áp dụng đảo ngược", "#F472B6", self._apply_reverse))
        return frame

    def _section_merge(self):
        frame, layout = self._section(
            "GHÉP NHẠC", "Nối thêm file khác vào cuối nguồn chính, có crossfade.", AUDIO
        )
        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel("File ghép")
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        self.merge_label = QLabel("Chưa chọn file")
        self.merge_label.setObjectName("sectionHint")
        self.merge_label.setWordWrap(True)
        row.addWidget(self.merge_label, 1)
        pick = QPushButton("Chọn")
        pick.setObjectName("pick")
        pick.setFixedWidth(56)
        pick.clicked.connect(self._pick_merge)
        row.addWidget(pick)
        layout.addLayout(row)
        self.crossfade = self._slider_row(layout, "Crossfade", 0, 5, 1, "s")
        actions = QHBoxLayout()
        actions.addWidget(self._apply_button("Áp dụng ghép", AUDIO, self._apply_merge))
        clear = QPushButton("Xóa danh sách")
        clear.setObjectName("ghostSmall")
        clear.clicked.connect(self._clear_merge)
        actions.addWidget(clear)
        actions.addStretch(1)
        layout.addLayout(actions)
        return frame

    def _section_export(self):
        frame, layout = self._section(
            "XUẤT ÂM THANH", "Áp dụng toàn bộ thay đổi trong một lần xuất.", GREEN
        )
        self.format_combo = QComboBox()
        for name, extension in (("MP3", ".mp3"), ("WAV", ".wav"),
                                ("M4A (AAC)", ".m4a"), ("FLAC", ".flac")):
            self.format_combo.addItem(name, extension)
        self.format_combo.currentIndexChanged.connect(self._format_changed)
        self._labeled(layout, "Định dạng", self.format_combo)

        self.bitrate_combo = QComboBox()
        for name, value in (("128 kbps", "128k"), ("192 kbps", "192k"),
                            ("320 kbps", "320k")):
            self.bitrate_combo.addItem(name, value)
        self.bitrate_combo.setCurrentIndex(1)
        self._labeled(layout, "Bitrate", self.bitrate_combo)

        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel("Lưu tại")
        caption.setMinimumWidth(76)
        row.addWidget(caption)
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Chọn nơi lưu file audio")
        row.addWidget(self.out_edit, 1)
        browse = QPushButton("…")
        browse.setObjectName("pick")
        browse.setFixedWidth(34)
        browse.clicked.connect(self._browse_output)
        row.addWidget(browse)
        layout.addLayout(row)

        self.export_btn = QPushButton("⬇  XUẤT ÂM THANH")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setStyleSheet(
            "QPushButton{background:#39FF14;color:#04140A;border:none;border-radius:9px;"
            "padding:11px 14px;font-weight:800;font-size:12px;letter-spacing:0.5px;}"
            "QPushButton:hover{background:#6BFF55;}"
            "QPushButton:disabled{background:#1E2A22;color:#5F7A66;}"
        )
        self.export_btn.clicked.connect(self.export_audio)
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

        self.export_status = QLabel("Chưa xuất âm thanh")
        self.export_status.setObjectName("sectionHint")
        self.export_status.setWordWrap(True)
        layout.addWidget(self.export_status)
        return frame

    # ---------------- nguồn / sóng phổ ----------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path.lower().endswith((".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus")):
                self.load_source(path)

    def choose_source(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn nhạc nguồn", "",
            "Âm thanh (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma);;Tất cả (*.*)",
        )
        if path:
            self.load_source(path)

    def load_source(self, path):
        self.src = path
        self.src_edit.setText(path)
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(path))
        self.waveform.set_data([], 0)
        self.edit.clear()
        self.refresh_chips()
        self.src_meta.setText("Đang phân tích sóng phổ...")
        self.export_btn.setEnabled(False)
        self._load_job = MediaJob(self._prepare_source, path)
        self._load_job.done.connect(self._source_ready)
        self._load_job.error.connect(
            lambda message: self.src_meta.setText("Không đọc được nhạc: " + message[:60])
        )
        self._load_job.start()

    def _prepare_source(self, path):
        info = ams.probe(path)
        peaks, duration = ams.audio_waveform(path)
        if not info.get("duration") and duration:
            info["duration"] = duration
        return info, peaks, duration

    def _source_ready(self, payload):
        if not payload:
            return
        info, peaks, duration = payload
        self.info = info or {}
        total = float(self.info.get("duration") or duration or 0)
        self.waveform.set_data(peaks, total)
        self.waveform.set_position(0)
        codec = (self.info.get("audio_codec") or "audio").upper()
        rate = self.info.get("sample_rate") or 0
        channels = self.info.get("channels") or ""
        parts = [_fmt_time(total), codec]
        if rate:
            parts.append(f"{rate} Hz")
        if channels:
            parts.append(channels)
        self.src_meta.setText("  ·  ".join(parts))
        self.trim_start.setText("0")
        self.trim_end.setText(f"{total:.2f}" if total else "")
        self.sel_label.setText("Chưa chọn đoạn")
        output_dir = self.page.output_edit.text().strip() or self.page.output
        extension = self.format_combo.currentData() or ".mp3"
        stem = Path(self.src).stem
        self.out_edit.setText(str(Path(output_dir) / f"{stem}_edited{extension}"))
        self.export_status.setText("Sẵn sàng xuất âm thanh.")
        self.export_btn.setEnabled(True)

    # ---------------- phát ----------------
    def _seek(self, seconds):
        if self.src:
            self.player.setPosition(int(max(0.0, seconds) * 1000))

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

    def _on_position(self, position):
        self.waveform.set_position(position / 1000)
        self._refresh_time()

    def _on_duration(self, _duration):
        self._refresh_time()

    def _refresh_time(self):
        self.time_label.setText(
            f"{_fmt_time(self.player.position() / 1000)} / "
            f"{_fmt_time(self.player.duration() / 1000)}"
        )

    def hideEvent(self, event):
        self.player.pause()
        super().hideEvent(event)

    # ---------------- chọn đoạn ----------------
    def _on_selection(self, start, end):
        if self._syncing:
            return
        self._syncing = True
        if end <= start:
            total = float(self.info.get("duration") or 0)
            self.trim_start.setText("0")
            self.trim_end.setText(f"{total:.2f}" if total else "")
            self.sel_label.setText("Chưa chọn đoạn")
        else:
            self.trim_start.setText(f"{start:.2f}")
            self.trim_end.setText(f"{end:.2f}")
            self.sel_label.setText(
                f"{_fmt_time_precise(start)} → {_fmt_time_precise(end)}"
            )
        self._syncing = False

    def _sync_selection_from_fields(self):
        if self._syncing or not self.src:
            return
        try:
            start = float(self.trim_start.text().strip() or 0)
            end_text = self.trim_end.text().strip()
            end = float(end_text) if end_text else float(self.info.get("duration") or 0)
        except ValueError:
            return
        if end > start:
            self.waveform.set_selection(start, end)
            self.sel_label.setText(
                f"{_fmt_time_precise(start)} → {_fmt_time_precise(end)}"
            )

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
        total = float(self.info.get("duration") or 0)
        if start <= 0.01 and total and end >= total - 0.05:
            self.edit.pop("trim", None)
        else:
            self.edit["trim"] = (start, end)
            self.waveform.set_selection(start, end)
        self.refresh_chips()

    def _trim_full(self):
        self.push_undo()
        total = float(self.info.get("duration") or 0)
        self.trim_start.setText("0")
        self.trim_end.setText(f"{total:.2f}" if total else "")
        self.edit.pop("trim", None)
        self.waveform.clear_selection(emit=False)
        self.sel_label.setText("Chưa chọn đoạn")
        self.refresh_chips()

    def _apply_volume(self):
        self.push_undo()
        self.edit["volume"] = self.volume.value() / 100
        self.refresh_chips()

    def _apply_speed(self):
        self.push_undo()
        speed = self.speed.value() / 100
        if abs(speed - 1.0) < 0.01:
            self.edit.pop("speed", None)
        else:
            self.edit["speed"] = speed
        self.refresh_chips()

    def _apply_normalize(self):
        self.push_undo()
        self.edit["normalize"] = True
        self.refresh_chips()

    def _apply_fade(self):
        self.push_undo()
        self.edit["fade_in"] = float(self.fade_in.value())
        self.edit["fade_out"] = float(self.fade_out.value())
        self.refresh_chips()

    def _apply_eq(self):
        self.push_undo()
        self.edit["bass"] = float(self.bass.value())
        self.edit["treble"] = float(self.treble.value())
        self.refresh_chips()

    def _apply_denoise(self):
        self.push_undo()
        self.edit["denoise"] = True
        self.refresh_chips()

    def _apply_mono(self):
        self.push_undo()
        self.edit["mono"] = True
        self.refresh_chips()

    def _apply_reverse(self):
        self.push_undo()
        self.edit["reverse"] = True
        self.refresh_chips()

    def _pick_merge(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn file nhạc để ghép", "",
            "Âm thanh (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus);;Tất cả (*.*)",
        )
        if not paths:
            return
        for path in paths:
            if path not in self.merge_files:
                self.merge_files.append(path)
        names = ", ".join(Path(path).name for path in self.merge_files[:3])
        if len(self.merge_files) > 3:
            names += f" (+{len(self.merge_files) - 3})"
        self.merge_label.setText(f"{len(self.merge_files)} file: {names}")

    def _clear_merge(self):
        self.push_undo()
        self.merge_files.clear()
        self.merge_label.setText("Chưa chọn file")
        self.edit.pop("merge", None)
        self.edit.pop("crossfade", None)
        self.refresh_chips()

    def _apply_merge(self):
        self.push_undo()
        if not self.merge_files:
            QMessageBox.warning(self, "Thiếu file", "Chọn ít nhất 1 file nhạc để ghép.")
            return
        self.edit["merge"] = list(self.merge_files)
        self.edit["crossfade"] = float(self.crossfade.value())
        self.refresh_chips()

    # ---------------- chips ----------------
    def _drop(self, *keys):
        self.push_undo()
        for key in keys:
            self.edit.pop(key, None)
        self.refresh_chips()

    def clear_all(self):
        self.push_undo()
        self.edit.clear()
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
            add(f"Cắt {trim[0]:.1f}s → {trim[1]:.1f}s", lambda: self._drop("trim"))
        volume = self.edit.get("volume")
        if volume is not None and abs(volume - 1.0) > 0.01:
            add(f"Âm lượng {int(volume * 100)}%", lambda: self._drop("volume"))
        speed = self.edit.get("speed")
        if speed:
            add(f"Tốc độ {speed:.2f}×", lambda: self._drop("speed"))
        if self.edit.get("normalize"):
            add("Chuẩn hoá", lambda: self._drop("normalize"))
        if self.edit.get("fade_in") or self.edit.get("fade_out"):
            add(f"Fade {int(self.edit.get('fade_in', 0))}s / "
                f"{int(self.edit.get('fade_out', 0))}s",
                lambda: self._drop("fade_in", "fade_out"))
        if self.edit.get("bass") or self.edit.get("treble"):
            add(f"EQ {int(self.edit.get('bass', 0))}/{int(self.edit.get('treble', 0))} dB",
                lambda: self._drop("bass", "treble"))
        if self.edit.get("denoise"):
            add("Giảm nhiễu", lambda: self._drop("denoise"))
        if self.edit.get("mono"):
            add("Mono", lambda: self._drop("mono"))
        if self.edit.get("reverse"):
            add("Đảo ngược", lambda: self._drop("reverse"))
        merge = self.edit.get("merge")
        if merge:
            add(f"Ghép {len(merge)} file",
                lambda: self._drop("merge", "crossfade"))

        self.chips_layout.addStretch(1)
        count = max(0, self.chips_layout.count() - 1)
        self.applied_count.setText(
            f"{count} thay đổi" if count else "Chưa có thay đổi"
        )

    # ---------------- xuất ----------------
    def _format_changed(self, _index):
        extension = self.format_combo.currentData() or ".mp3"
        self.bitrate_combo.setEnabled(extension in (".mp3", ".m4a"))
        current = self.out_edit.text().strip()
        if current:
            self.out_edit.setText(str(Path(current).with_suffix(extension)))

    def _browse_output(self):
        extension = self.format_combo.currentData() or ".mp3"
        label = extension.upper().lstrip(".")
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu âm thanh", self.out_edit.text(),
            f"Âm thanh (*{extension});;Tất cả (*.*)",
        )
        if path:
            if not Path(path).suffix:
                path += extension
            self.out_edit.setText(path)

    def _open_folder(self):
        if self._last_out:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_out).parent)))

    def export_audio(self):
        if not self.src:
            QMessageBox.warning(self, "Thiếu nguồn", "Hãy chọn 1 file nhạc nguồn trước.")
            return
        output = self.out_edit.text().strip()
        if not output:
            QMessageBox.warning(self, "Thiếu output", "Chọn nơi lưu file audio.")
            return
        try:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Không ghi được", str(exc))
            return

        edit = dict(self.edit)
        edit["bitrate"] = self.bitrate_combo.currentData() or "192k"

        self.player.pause()
        self.export_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.open_btn.setEnabled(False)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.export_status.setText("Đang xuất âm thanh...")
        self.export_status.setStyleSheet("color:#8E9AB5; font-size:10px;")

        self._job = MediaJob(ams.render_audio, self.src, output, edit)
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
        show_toast("Đã xuất âm thanh: " + Path(str(result)).name)

    def _export_error(self, message):
        self.progress.setValue(0)
        self.export_status.setText("Lỗi xuất âm thanh: " + str(message)[:160])
        self.export_status.setStyleSheet("color:#FF8B98; font-size:10px;")

    def _export_finished(self):
        self.export_btn.setEnabled(bool(self.src))
        self.cancel_btn.setEnabled(False)

    def _cancel_export(self):
        if self._job and self._job.isRunning():
            self._job.cancel()
            self.export_status.setText("Đang hủy...")

    # ---------------- AI stem separator ----------------
    def _separate_stems_ai(self):
        if not self.src:
            QMessageBox.warning(self, "Thiếu nguồn", "Hãy chọn 1 file nhạc nguồn trước.")
            return
        out_dir = str(Path(self.src).parent / "stems_output")
        self.export_status.setText("Đang tách lời & nhạc bằng AI...")
        self.export_status.setStyleSheet("color:#FBBF24; font-size:10px;")

        def run_stem_sep():
            from ..services.stem_separator import separate_stems
            return separate_stems(self.src, out_dir, stems_mode="2stem")

        self._job = MediaJob(run_stem_sep)
        self._job.done.connect(self._stem_sep_done)
        self._job.error.connect(self._export_error)
        self._job.start()

    def _stem_sep_done(self, results):
        self.export_status.setText("Đã tách lời & nhạc thành công!")
        self.export_status.setStyleSheet("color:#6BFF8F; font-size:10px;")
        inst = results.get("accompaniment")
        vocal = results.get("vocals")
        out_dir = str(Path(self.src).parent / "stems_output")

        msg = QMessageBox(self)
        msg.setWindowTitle("Tách Lời & Nhạc AI")
        msg.setText(
            "Đã tách thành công các track âm thanh:\n"
            f"• Nhạc nền (Accompaniment): {Path(inst).name if inst else 'N/A'}\n"
            f"• Giọng hát (Vocals): {Path(vocal).name if vocal else 'N/A'}\n\n"
            "Bạn muốn chọn track nào làm nguồn âm thanh chính?"
        )
        btn_inst = msg.addButton("🎵 Dùng Nhạc nền", QMessageBox.AcceptRole)
        btn_vocal = msg.addButton("🎙️ Dùng Giọng hát", QMessageBox.AcceptRole)
        btn_folder = msg.addButton("📁 Mở thư mục", QMessageBox.ActionRole)
        msg.addButton("Đóng", QMessageBox.RejectRole)
        msg.exec()

        if msg.clickedButton() == btn_inst and inst:
            self.load_source(inst)
        elif msg.clickedButton() == btn_vocal and vocal:
            self.load_source(vocal)
        elif msg.clickedButton() == btn_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))
