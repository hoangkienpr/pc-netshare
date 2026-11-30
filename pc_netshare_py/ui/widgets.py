from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QGradient, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
    QPushButton, QVBoxLayout, QWidget,
)

from ..theme import ACCENTS


class SidebarButton(QPushButton):
    def __init__(self, icon: str, text: str):
        super().__init__(f"  {icon}   {text}")
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(42)

    def set_active(self, active: bool):
        self.setChecked(active)
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)


class IconCircle(QLabel):
    def __init__(self, symbol: str, accent: str = "green", size: int = 38):
        super().__init__(symbol)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        color = ACCENTS.get(accent, accent)
        self.setStyleSheet(f"""
            QLabel {{
                background: {color}22;
                color: {color};
                border: 1px solid {color}55;
                border-radius: {size // 2}px;
                font-size: {max(12, size // 2)}px;
                font-weight: bold;
            }}
        """)


class StatCard(QFrame):
    def __init__(self, icon: str, title: str, value: str = "—", accent: str = "green"):
        super().__init__()
        self.setObjectName("card")
        self.accent = ACCENTS.get(accent, accent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 13, 14, 11)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(IconCircle(icon, accent, 30))
        label = QLabel(title)
        label.setObjectName("muted")
        head.addWidget(label)
        head.addStretch(1)
        layout.addLayout(head)

        self.value_label = QLabel(value)
        self._shown_accent = self.accent
        self.value_label.setStyleSheet(
            f"color: {self.accent}; font-size: 19px; font-weight: bold;"
        )
        layout.addWidget(self.value_label)

        bar = QFrame()
        bar.setFixedHeight(3)
        bar.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {self.accent}, stop:1 transparent); border-radius: 2px;"
        )
        layout.addWidget(bar)

    def set_value(self, value: str, accent: str | None = None):
        color = ACCENTS.get(accent, accent) if accent else self._shown_accent
        if self.value_label.text() == value and color == self._shown_accent:
            return
        self._shown_accent = color
        self.value_label.setText(value)
        self.value_label.setStyleSheet(
            f"color: {color}; font-size: 19px; font-weight: bold;"
        )


class SectionTitle(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("section")
        self.setContentsMargins(0, 8, 0, 2)


class ToggleSwitch(QWidget):
    """Switch bo tròn có hoạt ảnh — tự quản lý trạng thái, không dùng
    QAbstractButton (tránh toggle hai lần do event press/release)."""

    toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(56, 30)
        self.setCursor(Qt.PointingHandCursor)
        self._checked = False
        self._pos = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.valueChanged.connect(self._on_value)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, emit: bool = True):
        if self._checked == bool(checked):
            return
        self._checked = bool(checked)
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if self._checked else 0.0)
        self._anim.start()
        if emit:
            self.toggled.emit(self._checked)
        self.update()

    def _on_value(self, value):
        self._pos = float(value)
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = self._checked
        track = QColor("#39FF14") if on else QColor("#2A3349")
        painter.setPen(Qt.NoPen if on else QPen(QColor("#3A4666"), 1))
        painter.setBrush(QBrush(track))
        painter.drawRoundedRect(QRectF(1, 3, 54, 24), 12, 12)

        thumb_x = 4 + self._pos * 26
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 90)))
        painter.drawEllipse(QRectF(thumb_x + 1, 6, 22, 18))
        thumb = QLinearGradient(thumb_x, 5, thumb_x + 20, 27)
        if on:
            thumb.setColorAt(0, QColor("#FFFFFF"))
            thumb.setColorAt(1, QColor("#DFFFD8"))
        else:
            thumb.setColorAt(0, QColor("#B8C2D9"))
            thumb.setColorAt(1, QColor("#8692AD"))
        painter.setBrush(QBrush(thumb))
        painter.drawEllipse(QRectF(thumb_x, 5, 20, 20))
        painter.end()

    def mouseReleaseEvent(self, event):
        self.setChecked(not self._checked)
        event.accept()


class GlowLabel(QLabel):
    def __init__(self, text: str, color: str = "#39FF14", size: int = 11):
        super().__init__(text)
        self.setStyleSheet(
            f"color: {color}; font-size: {size}px; font-weight: bold;"
        )
        effect = QGraphicsDropShadowEffect(self)
        effect.setColor(QColor(color))
        effect.setBlurRadius(10)
        effect.setOffset(0, 0)
        self.setGraphicsEffect(effect)


class TrafficChart(QWidget):
    def __init__(self):
        super().__init__()
        self.down: list[float] = []
        self.up: list[float] = []
        self.setMinimumHeight(150)

    def add(self, down: float, up: float):
        self.down.append(max(0.0, down))
        self.up.append(max(0.0, up))
        if len(self.down) > 48:
            self.down.pop(0)
            self.up.pop(0)
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(6, 6, -6, -6)
        painter.setPen(QPen(QColor("#26304A"), 1))
        for i in range(1, 4):
            y = rect.top() + rect.height() * i / 4
            painter.drawLine(rect.left(), y, rect.right(), y)

        if len(self.down) < 2:
            painter.setPen(QColor("#6E7C99"))
            painter.drawText(rect, Qt.AlignCenter, "Đang thu thập lưu lượng...")
            painter.end()
            return

        peak = max(max(self.down), max(self.up), 1.0) * 1.15
        width = rect.width() / (len(self.down) - 1)

        def path_for(values):
            path = QPainterPath()
            path.moveTo(rect.left(), rect.bottom())
            for i, value in enumerate(values):
                x = rect.left() + i * width
                y = rect.bottom() - (value / peak) * rect.height()
                path.lineTo(x, y)
            path.lineTo(rect.right(), rect.bottom())
            path.closeSubpath()
            return path

        for values, color in ((self.down, "#39FF14"), (self.up, "#22D3EE")):
            fill = QLinearGradient(0, rect.top(), 0, rect.bottom())
            fill.setColorAt(0, QColor(color + "90"))
            fill.setColorAt(1, QColor(color + "05"))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawPath(path_for(values))

            pen = QPen(QColor(color), 2)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            previous = None
            for i, value in enumerate(values):
                x = rect.left() + i * width
                y = rect.bottom() - (value / peak) * rect.height()
                if previous is not None:
                    painter.drawLine(previous[0], previous[1], x, y)
                previous = (x, y)
        painter.end()
