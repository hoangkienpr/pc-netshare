import io
import json
import os
import re
import urllib.parse

import qrcode
from PySide6.QtCore import Qt, QTimer, QRect, QRectF, QPoint, QSize
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget,
)

from ..services.system import CONFIG_DIR


def tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def crc16(data: str) -> str:
    crc = 0xFFFF
    for byte in data.encode():
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def vietqr(bin_code, account, name, amount, content):
    merchant = tlv("00", "AID") + tlv("01", f"{bin_code}{account}")
    body = (tlv("00", "02") + tlv("01", "12") + tlv("38", merchant) +
            tlv("52", "0000") + tlv("53", "704"))
    if amount.strip():
        body += tlv("54", amount.strip())
    body += tlv("58", "VN") + tlv("59", name or "NGUOI NHAN") + tlv("60", "HO CHI MINH")
    if content.strip():
        body += tlv("62", tlv("01", content.strip()))
    body += "6304"
    return body + crc16(body)


CLASSIC = "Vuông"
ROUNDED = "Bo góc"
CIRCLE = "Tròn"
SHAPES = [CLASSIC, ROUNDED, CIRCLE]
ECC_LEVELS = {
    "L (thấp)": qrcode.constants.ERROR_CORRECT_L,
    "M (trung bình)": qrcode.constants.ERROR_CORRECT_M,
    "Q (cao)": qrcode.constants.ERROR_CORRECT_Q,
    "H (rất cao)": qrcode.constants.ERROR_CORRECT_H,
}


class QrExportCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 280)
        self.setMouseTracking(True)
        self.export_size = (1080, 1080)
        self.bg_color = QColor("#FFFFFF")
        self.bg_image_path = ""
        self._bg_pixmap = None
        self.qr_image = None
        self.qr_rotation = 0
        self.qr_scale = 0.62  # relative to min(export w,h)
        self.qr_center = (0.5, 0.5)  # relative
        self.overlays = []  # list of dicts
        self.selected = -1
        self._dragging = False
        self._drag_offset = QPoint(0, 0)
        self._qr_dragging = False
        self._qr_resizing = False
        self._qr_drag_offset = QPoint(0, 0)
        self.export_margin_px = 0

    def set_qr_image(self, image):
        self.qr_image = image
        self.update()

    def set_bg_image(self, path):
        self.bg_image_path = path or ""
        self._bg_pixmap = QPixmap(self.bg_image_path) if self.bg_image_path and os.path.exists(self.bg_image_path) else None
        self.update()

    def set_bg_color(self, color):
        self.bg_color = QColor(color)
        self.update()

    def _canvas_rect(self):
        # fit export aspect into widget
        ew, eh = self.export_size
        ww, wh = self.width(), self.height()
        if ew <= 0 or eh <= 0:
            return QRect(0, 0, ww, wh)
        scale = min(ww / ew, wh / eh)
        cw, ch = int(ew * scale), int(eh * scale)
        x = (ww - cw) // 2
        y = (wh - ch) // 2
        return QRect(x, y, cw, ch)

    def _to_canvas(self, pos):
        r = self._canvas_rect()
        if r.width() <= 0 or r.height() <= 0:
            return None
        ew, eh = self.export_size
        x = (pos.x() - r.x()) * ew / r.width()
        y = (pos.y() - r.y()) * eh / r.height()
        return QPoint(int(x), int(y))

    def _overlay_rect(self, ov, painter=None):
        font = QFont(ov.get("font_family", "Arial"), int(ov.get("font_size", 32)))
        font.setBold(bool(ov.get("bold", False)))
        font.setItalic(bool(ov.get("italic", False)))
        fm = QFontMetrics(font)
        text = str(ov.get("text", ""))
        lines = text.splitlines() or [""]
        w = max((fm.horizontalAdvance(line) for line in lines), default=10) + 20
        h = fm.height() * max(1, len(lines)) + 16
        x = int(ov.get("x", 0))
        y = int(ov.get("y", 0))
        return QRect(x, y, w, h)

    def _qr_draw_rect(self, ew=None, eh=None):
        ew = int(ew or self.export_size[0])
        eh = int(eh or self.export_size[1])
        qr_size = int(min(ew, eh) * float(self.qr_scale))
        qr_size = max(40, qr_size)
        cx = int(ew * float(self.qr_center[0]))
        cy = int(eh * float(self.qr_center[1]))
        return QRect(cx - qr_size // 2, cy - qr_size // 2, qr_size, qr_size)

    def _map_qr_point(self, pt, rect, rot):
        if not rot:
            return pt
        cx, cy = rect.center().x(), rect.center().y()
        inv, ok = QTransform().translate(cx, cy).rotate(rot).inverted()
        return inv.map(pt) if ok else pt

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0B1220"))
        r = self._canvas_rect()
        # draw export canvas
        ew, eh = self.export_size
        # background
        canvas_img = self.render_export_image(preview=True)
        pix = QPixmap.fromImage(canvas_img).scaled(r.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap(r.topLeft(), pix)
        # selection border
        if 0 <= self.selected < len(self.overlays):
            ov = self.overlays[self.selected]
            orc = self._overlay_rect(ov)
            sx = r.width() / ew
            sy = r.height() / eh
            sr = QRect(int(r.x() + orc.x() * sx), int(r.y() + orc.y() * sy), int(orc.width() * sx), int(orc.height() * sy))
            pen = QPen(QColor("#7CE7A7"), 2, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            rot = float(ov.get("rotation", 0) or 0)
            if rot:
                p.save()
                p.translate(sr.center().x(), sr.center().y())
                p.rotate(rot)
                p.drawRect(QRect(-sr.width() // 2, -sr.height() // 2, sr.width(), sr.height()))
                p.restore()
            else:
                p.drawRect(sr)
        p.setPen(QPen(QColor("#24304A"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.end()

    def render_export_image(self, preview=False):
        ew, eh = self.export_size
        margin = int(getattr(self, "export_margin_px", 0) or 0)
        img = QImage(ew, eh, QImage.Format_ARGB32)
        img.fill(self.bg_color)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        # bg image
        if self._bg_pixmap and not self._bg_pixmap.isNull():
            scaled_bg = self._bg_pixmap.scaled(ew, eh, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            bx = (ew - scaled_bg.width()) // 2
            by = (eh - scaled_bg.height()) // 2
            painter.drawPixmap(bx, by, scaled_bg)
        # content inset by margin
        painter.save()
        if margin > 0:
            painter.setClipRect(margin, margin, max(1, ew - margin * 2), max(1, eh - margin * 2))
        # QR
        if self.qr_image is not None and not self.qr_image.isNull():
            qr_size = int(min(ew, eh) * float(self.qr_scale))
            qr_size = max(40, qr_size)
            qr_pix = QPixmap.fromImage(self.qr_image).scaled(qr_size, qr_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.save()
            cx = int(ew * float(self.qr_center[0]))
            cy = int(eh * float(self.qr_center[1]))
            painter.translate(cx, cy)
            painter.rotate(float(self.qr_rotation))
            painter.drawPixmap(-qr_pix.width() // 2, -qr_pix.height() // 2, qr_pix)
            painter.restore()
        # overlays
        for i, ov in enumerate(self.overlays):
            if not ov.get("visible", True):
                continue
            text = str(ov.get("text", ""))
            if not text:
                continue
            font = QFont(ov.get("font_family", "Arial"), int(ov.get("font_size", 32)))
            font.setBold(bool(ov.get("bold", False)))
            font.setItalic(bool(ov.get("italic", False)))
            painter.setFont(font)
            painter.setPen(QColor(ov.get("color", "#111827")))
            rect = self._overlay_rect(ov)
            rot = float(ov.get("rotation", 0) or 0)
            if rot:
                painter.save()
                ocx = rect.center().x()
                ocy = rect.center().y()
                painter.translate(ocx, ocy)
                painter.rotate(rot)
                r2 = QRect(-rect.width() // 2, -rect.height() // 2, rect.width(), rect.height())
                painter.drawText(r2, int(Qt.AlignLeft | Qt.AlignVCenter), text)
                painter.restore()
            else:
                painter.drawText(rect, int(Qt.AlignLeft | Qt.AlignVCenter), text)
        painter.restore()
        painter.end()
        return img

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        pt = self._to_canvas(event.position().toPoint())
        if pt is None:
            return
        # hit test topmost first
        hit = -1
        for i in range(len(self.overlays) - 1, -1, -1):
            ov = self.overlays[i]
            rect = self._overlay_rect(ov)
            rot = float(ov.get("rotation", 0) or 0)
            test_pt = pt
            if rot:
                cx, cy = rect.center().x(), rect.center().y()
                inv, ok = QTransform().translate(cx, cy).rotate(rot).inverted()
                if ok:
                    test_pt = inv.map(pt)
            if rect.contains(test_pt):
                hit = i
                break
        self.selected = hit
        self._dragging = False
        self._qr_dragging = False
        self._qr_resizing = False
        if hit >= 0:
            ov = self.overlays[hit]
            if not ov.get("locked", False):
                self._dragging = True
                self._drag_offset = pt - QPoint(int(ov.get("x", 0)), int(ov.get("y", 0)))
        else:
            # QR hit test
            qr = self._qr_draw_rect(*self.export_size)
            qr_rot = float(self.qr_rotation or 0)
            test_pt = self._map_qr_point(pt, qr, qr_rot)
            handle = max(12, qr.width() // 10)
            handle_rect = QRect(qr.right() - handle, qr.bottom() - handle, handle * 2, handle * 2)
            if handle_rect.contains(test_pt):
                self._qr_resizing = True
            elif qr.contains(test_pt):
                self._qr_dragging = True
                self._qr_drag_offset = pt - QPoint(qr.center().x(), qr.center().y())
        self.update()
        if self.parent():
            cb = getattr(self.parent(), "_on_overlay_selected", None)
            if callable(cb):
                cb(self.selected)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.LeftButton):
            return super().mouseMoveEvent(event)
        pt = self._to_canvas(event.position().toPoint())
        if pt is None:
            return
        if self._dragging and 0 <= self.selected < len(self.overlays):
            ov = self.overlays[self.selected]
            ov["x"] = int(pt.x() - self._drag_offset.x())
            ov["y"] = int(pt.y() - self._drag_offset.y())
            self.update()
            return
        if self._qr_dragging:
            ew, eh = self.export_size
            cx = pt.x() - self._qr_drag_offset.x()
            cy = pt.y() - self._qr_drag_offset.y()
            self.qr_center = (max(0.05, min(0.95, cx / ew)), max(0.05, min(0.95, cy / eh)))
            self._notify_qr_changed()
            self.update()
            return
        if self._qr_resizing:
            ew, eh = self.export_size
            qr = self._qr_draw_rect(ew, eh)
            cx, cy = qr.center().x(), qr.center().y()
            dx = abs(pt.x() - cx)
            dy = abs(pt.y() - cy)
            size = max(40, min(min(ew, eh), int(max(dx, dy) * 2)))
            self.qr_scale = max(0.2, min(0.95, size / max(1, min(ew, eh))))
            self._notify_qr_changed()
            self.update()
            return
        super().mouseMoveEvent(event)

    def _notify_qr_changed(self):
        cb = getattr(self.parent(), "_on_qr_canvas_changed", None)
        if callable(cb):
            try:
                cb()
            except Exception:
                pass

    def mouseReleaseEvent(self, event):
        self._dragging = False
        self._qr_dragging = False
        self._qr_resizing = False
        super().mouseReleaseEvent(event)


class QrPage(QWidget):
    KINDS = [
        "text", "wifi", "contact", "vcard", "location", "phone", "sms",
        "email", "bank", "vietqr", "calendar", "crypto",
    ]
    ICONS = {
        "text": "📝", "wifi": "📶", "contact": "👤", "vcard": "🪪",
        "location": "📍", "phone": "📞", "sms": "💬", "email": "✉️",
        "bank": "🏦", "vietqr": "🇻🇳", "calendar": "📅", "crypto": "₿",
    }
    COLORS = {
        "text": "#22D3EE", "wifi": "#34D399", "contact": "#A78BFA",
        "vcard": "#F472B6", "location": "#FB7185", "phone": "#60A5FA",
        "sms": "#2DD4BF", "email": "#FBBF24", "bank": "#818CF8",
        "vietqr": "#4ADE80", "calendar": "#F59E0B", "crypto": "#FCD34D",
    }
    LABELS = {
        "text": "Văn bản / Link", "wifi": "WiFi", "contact": "Danh thiếp",
        "vcard": "vCard", "location": "Vị trí", "phone": "Điện thoại",
        "sms": "Tin nhắn", "email": "Email", "bank": "Ngân hàng",
        "vietqr": "VietQR", "calendar": "Lịch", "crypto": "Crypto",
    }
    SHORT_LABELS = {
        "text": "Text", "wifi": "WiFi", "contact": "Contact", "vcard": "vCard",
        "location": "Location", "phone": "Phone", "sms": "SMS", "email": "Email",
        "bank": "Bank", "vietqr": "VietQR", "calendar": "Date", "crypto": "Crypto",
    }
    SETTINGS_FILE = CONFIG_DIR / "qr_settings.json"
    DEFAULTS = {
        "fg": "#111827",
        "bg": "#FFFFFF",
        "bg_transparent": False,
        "eye": ROUNDED,
        "module": CLASSIC,
        "logo": "",
        "logo_shape": CIRCLE,
        "logo_size": 20,
        "logo_border": 6,
        "ecc": "H (rất cao)",
    }

    def __init__(self):
        super().__init__()
        self.settings = self._load_settings()
        self._qr_image = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

        title = QLabel("QR Tools")
        title.setObjectName("title")
        root.addWidget(title)
        sub = QLabel("Tạo QR có màu, kiểu mắt, module bo tròn và logo ở giữa.")
        sub.setObjectName("subtitle")
        root.addWidget(sub)

        # ---------------- tabs ----------------
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        root.addWidget(self.tabs, 1)

        tab_create = QWidget()
        tab_export = QWidget()
        self.tabs.addTab(tab_create, "Tạo QR")
        self.tabs.addTab(tab_export, "Xuất ảnh")

        # ===================== TAB: TẠO QR =====================
        tc = QHBoxLayout(tab_create)
        tc.setContentsMargins(0, 0, 0, 0)
        tc.setSpacing(8)

        left = QVBoxLayout()
        left.setSpacing(8)

        # -- loại QR --
        picker = QFrame(); picker.setObjectName("card")
        picker_layout = QVBoxLayout(picker)
        picker_layout.setContentsMargins(12, 10, 12, 10); picker_layout.setSpacing(6)
        hint = QLabel("CHỌN LOẠI QR"); hint.setObjectName("section")
        picker_layout.addWidget(hint)

        self.kind = QComboBox(); self.kind.addItems(self.KINDS)
        self.kind.currentTextChanged.connect(self._rebuild)
        self.kind.setVisible(False)

        chips = QGridLayout(); chips.setSpacing(4)
        self._chip_group = QButtonGroup(self); self._chip_group.setExclusive(True)
        for index, kind in enumerate(self.KINDS):
            button = QPushButton(f"{self.ICONS[kind]} {self.SHORT_LABELS[kind]}")
            button.setObjectName("qrChip")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.setStyleSheet("""
                QPushButton#qrChip {
                    background: #182134; border: 1px solid #2F3B57;
                    color: #C4CDDF; border-radius: 8px; padding: 7px 4px;
                    font-size: 11px; font-weight: 600; text-align: center;
                }
                QPushButton#qrChip:hover { border-color: #7C8DB5; color: #FFFFFF; }
                QPushButton#qrChip:checked {
                    background: #22314D; color: #7CE7A7; border-color: #7CE7A7;
                }
            """)
            self._chip_group.addButton(button, index)
            chips.addWidget(button, index // 6, index % 6)
        picker_layout.addLayout(chips)
        self._chip_group.idClicked.connect(lambda index: self.kind.setCurrentIndex(index))
        left.addWidget(picker)

        # -- form --
        form_card = QFrame(); form_card.setObjectName("card")
        form_box = QVBoxLayout(form_card)
        form_box.setContentsMargins(14, 12, 14, 12); form_box.setSpacing(8)
        form_head = QHBoxLayout()
        form_title = QLabel("THÔNG TIN"); form_title.setObjectName("section")
        form_head.addWidget(form_title)
        self.kind_badge = QLabel(""); self.kind_badge.setObjectName("muted")
        form_head.addStretch(1); form_head.addWidget(self.kind_badge)
        form_box.addLayout(form_head)
        self.form_layout = QFormLayout(); self.form_layout.setSpacing(7)
        self.fields = {}
        self._rebuild(self.kind.currentText())
        form_box.addLayout(self.form_layout)
        form_box.addStretch(1)
        left.addWidget(form_card, 1)

        # -- settings --
        settings_card = QFrame(); settings_card.setObjectName("card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(12, 8, 12, 10); settings_layout.setSpacing(6)
        settings_title = QLabel("CÀI ĐẶT QR"); settings_title.setObjectName("section")
        settings_layout.addWidget(settings_title)

        compact = QGridLayout(); compact.setHorizontalSpacing(10); compact.setVerticalSpacing(4)

        def small_label(title):
            label = QLabel(title); label.setObjectName("muted"); return label

        color_box = QVBoxLayout(); color_box.setSpacing(3)
        color_box.addWidget(small_label("MÀU SẮC"))
        color_row = QHBoxLayout(); color_row.setSpacing(4)
        self.fg_btn = QPushButton("QR"); self.fg_btn.setObjectName("qrColor"); self.fg_btn.setMaximumWidth(70)
        self.fg_btn.clicked.connect(lambda: self._pick_color("fg")); color_row.addWidget(self.fg_btn)
        self.bg_btn = QPushButton("Nền"); self.bg_btn.setObjectName("qrColor"); self.bg_btn.setMaximumWidth(70)
        self.bg_btn.clicked.connect(lambda: self._pick_color("bg")); color_row.addWidget(self.bg_btn)
        reset = QPushButton("↺"); reset.setObjectName("ghost"); reset.setMaximumWidth(34)
        reset.setToolTip("Về màu mặc định"); reset.clicked.connect(self._reset_settings)
        color_row.addWidget(reset)
        self.transparent_check = QCheckBox("Trong suốt")
        self.transparent_check.setChecked(bool(self.settings.get("bg_transparent", False)))
        self.transparent_check.setToolTip("Nền QR trong suốt (file PNG có alpha)")
        self.transparent_check.stateChanged.connect(self._on_transparent)
        color_row.addWidget(self.transparent_check)
        color_row.addStretch(1)
        color_box.addLayout(color_row)
        compact.addLayout(color_box, 0, 0)

        style_box = QVBoxLayout(); style_box.setSpacing(3)
        style_box.addWidget(small_label("KIỂU DÁNG"))
        eye_row = QHBoxLayout(); eye_row.setSpacing(4)
        eye_row.addWidget(small_label("Mắt"))
        self.eye_combo = QComboBox(); self.eye_combo.setMaximumWidth(90); self.eye_combo.addItems(SHAPES); eye_row.addWidget(self.eye_combo)
        eye_row.addWidget(small_label("Module"))
        self.module_combo = QComboBox(); self.module_combo.setMaximumWidth(90); self.module_combo.addItems(SHAPES); eye_row.addWidget(self.module_combo)
        eye_row.addStretch(1); style_box.addLayout(eye_row)
        ecc_row = QHBoxLayout(); ecc_row.setSpacing(4)
        ecc_row.addWidget(small_label("Sửa lỗi"))
        self.ecc_combo = QComboBox(); self.ecc_combo.setMaximumWidth(120); self.ecc_combo.addItems(list(ECC_LEVELS)); ecc_row.addWidget(self.ecc_combo)
        ecc_row.addStretch(1); style_box.addLayout(ecc_row)
        compact.addLayout(style_box, 0, 1)

        logo_box = QVBoxLayout(); logo_box.setSpacing(3)
        logo_box.addWidget(small_label("LOGO GIỮA QR"))
        logo_row = QHBoxLayout(); logo_row.setSpacing(4)
        self.logo_btn = QPushButton("🖼 Chọn ảnh…"); self.logo_btn.setObjectName("ghost"); self.logo_btn.clicked.connect(self._pick_logo)
        logo_row.addWidget(self.logo_btn)
        self.clear_logo = QPushButton("Xóa"); self.clear_logo.setObjectName("ghost"); self.clear_logo.clicked.connect(self._clear_logo)
        logo_row.addWidget(self.clear_logo)
        logo_box.addLayout(logo_row)
        logo_row2 = QHBoxLayout(); logo_row2.setSpacing(4)
        logo_row2.addWidget(small_label("Dạng"))
        self.logo_shape = QComboBox(); self.logo_shape.setMaximumWidth(90); self.logo_shape.addItems(SHAPES); logo_row2.addWidget(self.logo_shape)
        logo_row2.addWidget(small_label("Size"))
        self.logo_size = QSpinBox(); self.logo_size.setMaximumWidth(58); self.logo_size.setRange(8, 30); self.logo_size.setSuffix(" %"); logo_row2.addWidget(self.logo_size)
        logo_row2.addWidget(small_label("Viền"))
        self.logo_border = QSpinBox(); self.logo_border.setMaximumWidth(58); self.logo_border.setRange(0, 20); self.logo_border.setSuffix(" px"); logo_row2.addWidget(self.logo_border)
        logo_row2.addStretch(1); logo_box.addLayout(logo_row2)
        compact.addLayout(logo_box, 0, 2)

        settings_layout.addLayout(compact)
        left.addWidget(settings_card)

        for widget, key in (
            (self.eye_combo, "eye"), (self.module_combo, "module"),
            (self.ecc_combo, "ecc"), (self.logo_shape, "logo_shape"),
            (self.logo_size, "logo_size"), (self.logo_border, "logo_border"),
        ):
            if isinstance(widget, QComboBox):
                index = widget.findText(self.settings.get(key, self.DEFAULTS[key]))
                if index >= 0:
                    widget.setCurrentIndex(index)
                widget.currentTextChanged.connect(lambda _text, k=key: self._set_setting(k, _text))
            else:
                widget.setValue(int(self.settings.get(key, self.DEFAULTS[key])))
                widget.valueChanged.connect(lambda value, k=key: self._set_setting(k, value))
        self._refresh_color_buttons()
        self._refresh_logo_button()

        tc.addLayout(left, 4)

        # -- right preview --
        preview_card = QFrame(); preview_card.setObjectName("card")
        preview_box = QVBoxLayout(preview_card)
        preview_box.setContentsMargins(14, 12, 14, 12); preview_box.setSpacing(8)
        pv_title = QLabel("PREVIEW QR"); pv_title.setObjectName("section")
        preview_box.addWidget(pv_title)

        self.qr_label = QLabel("QR sẽ hiện ở đây")
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setMinimumSize(260, 260)
        self._refresh_preview_background()
        preview_box.addWidget(self.qr_label, 1)

        payload_title = QLabel("NỘI DUNG QR"); payload_title.setObjectName("section")
        preview_box.addWidget(payload_title)
        self.payload = QTextEdit(); self.payload.setReadOnly(True); self.payload.setMaximumHeight(70)
        preview_box.addWidget(self.payload)

        buttons = QHBoxLayout()
        copy = QPushButton("⧉ Copy nội dung"); copy.setObjectName("ghost"); copy.clicked.connect(self._copy_payload)
        buttons.addWidget(copy)
        save_qr = QPushButton("💾 Lưu QR PNG"); save_qr.setObjectName("primary"); save_qr.clicked.connect(self._save_qr_png)
        buttons.addWidget(save_qr)
        preview_box.addLayout(buttons)

        self.qr_status = QLabel("Sẵn sàng."); self.qr_status.setObjectName("muted")
        preview_box.addWidget(self.qr_status)
        tc.addWidget(preview_card, 3)

        # ===================== TAB: XUẤT ẢNH =====================
        te = QHBoxLayout(tab_export)
        te.setContentsMargins(0, 0, 0, 0); te.setSpacing(8)

        # canvas
        canvas_card = QFrame(); canvas_card.setObjectName("card")
        canvas_box = QVBoxLayout(canvas_card)
        canvas_box.setContentsMargins(12, 10, 12, 10); canvas_box.setSpacing(8)
        ctitle = QLabel("CANVAS XUẤT ẢNH"); ctitle.setObjectName("section")
        canvas_box.addWidget(ctitle)
        self.export_canvas = QrExportCanvas(self)
        self.export_canvas.setMinimumSize(360, 360)
        canvas_box.addWidget(self.export_canvas, 1)

        act_row = QHBoxLayout()
        reset_ex = QPushButton("Reset"); reset_ex.setObjectName("ghost"); reset_ex.clicked.connect(self._reset_export)
        act_row.addWidget(reset_ex)
        copy_img = QPushButton("Copy ảnh"); copy_img.setObjectName("ghost"); copy_img.clicked.connect(self._copy_export_image)
        act_row.addWidget(copy_img)
        act_row.addStretch(1)
        self.export_info = QLabel("1080x1080 · 0 layer")
        self.export_info.setObjectName("muted")
        act_row.addWidget(self.export_info)
        save = QPushButton("💾 Lưu PNG"); save.setObjectName("primary"); save.clicked.connect(self._save_png)
        act_row.addWidget(save)
        canvas_box.addLayout(act_row)
        te.addWidget(canvas_card, 3)

        # right controls
        right_scroll = QScrollArea(); right_scroll.setWidgetResizable(True); right_scroll.setFrameShape(QFrame.NoFrame)
        right_w = QWidget(); right_col = QVBoxLayout(right_w)
        right_col.setContentsMargins(0,0,0,0); right_col.setSpacing(8)
        right_scroll.setWidget(right_w)
        right_scroll.setMinimumWidth(340); right_scroll.setMaximumWidth(480)
        te.addWidget(right_scroll, 3)

        # size/bg group
        sz_card = QFrame(); sz_card.setObjectName("card")
        sz = QVBoxLayout(sz_card); sz.setContentsMargins(12,10,12,10); sz.setSpacing(6)
        sz.addWidget(self._section_label("KÍCH THƯỚC & NỀN"))
        size_row = QHBoxLayout()
        self.export_w = QSpinBox(); self.export_w.setRange(256, 4096); self.export_w.setValue(1080); self.export_w.setSuffix(" w")
        self.export_h = QSpinBox(); self.export_h.setRange(256, 4096); self.export_h.setValue(1080); self.export_h.setSuffix(" h")
        self.export_w.valueChanged.connect(self._apply_export_settings)
        self.export_h.valueChanged.connect(self._apply_export_settings)
        size_row.addWidget(self.export_w); size_row.addWidget(self.export_h)
        sz.addLayout(size_row)
        preset_row = QHBoxLayout()
        for label, w, h in [("1:1",1080,1080),("16:9",1920,1080),("4:5",1080,1350)]:
            b = QPushButton(label); b.setObjectName("ghost")
            b.clicked.connect(lambda _=False, W=w, H=h: self._set_export_preset(W,H))
            preset_row.addWidget(b)
        sz.addLayout(preset_row)
        bg_row = QHBoxLayout()
        self.export_bg_btn = QPushButton("Màu nền"); self.export_bg_btn.setObjectName("ghost"); self.export_bg_btn.clicked.connect(self._pick_export_bg)
        self.export_bgimg_btn = QPushButton("Ảnh nền"); self.export_bgimg_btn.setObjectName("ghost"); self.export_bgimg_btn.clicked.connect(self._pick_export_bg_image)
        self.export_bgimg_clear = QPushButton("Xóa ảnh"); self.export_bgimg_clear.setObjectName("ghost"); self.export_bgimg_clear.clicked.connect(self._clear_export_bg_image)
        bg_row.addWidget(self.export_bg_btn); bg_row.addWidget(self.export_bgimg_btn); bg_row.addWidget(self.export_bgimg_clear)
        sz.addLayout(bg_row)

        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Xuất"))
        self.export_format = QComboBox(); self.export_format.addItems(["PNG", "JPG", "WEBP"])
        fmt_row.addWidget(self.export_format)
        fmt_row.addWidget(QLabel("Scale"))
        self.export_scale = QSpinBox(); self.export_scale.setRange(1, 4); self.export_scale.setValue(1); self.export_scale.setSuffix("x")
        fmt_row.addWidget(self.export_scale)
        fmt_row.addWidget(QLabel("Lề"))
        self.export_margin = QSpinBox(); self.export_margin.setRange(0, 200); self.export_margin.setValue(0); self.export_margin.setSuffix(" px")
        self.export_margin.valueChanged.connect(self._apply_export_settings)
        fmt_row.addWidget(self.export_margin)
        sz.addLayout(fmt_row)

        preset_io = QHBoxLayout()
        save_preset = QPushButton("Lưu preset"); save_preset.setObjectName("ghost"); save_preset.clicked.connect(self._save_export_preset)
        load_preset = QPushButton("Tải preset"); load_preset.setObjectName("ghost"); load_preset.clicked.connect(self._load_export_preset)
        preset_io.addWidget(save_preset); preset_io.addWidget(load_preset)
        sz.addLayout(preset_io)
        right_col.addWidget(sz_card)

        # QR group
        qr_card = QFrame(); qr_card.setObjectName("card")
        ql = QVBoxLayout(qr_card); ql.setContentsMargins(12,10,12,10); ql.setSpacing(6)
        ql.addWidget(self._section_label("QR"))
        rot_row = QHBoxLayout(); rot_row.addWidget(QLabel("Xoay"))
        self.qr_rot = QSlider(Qt.Horizontal); self.qr_rot.setRange(-180,180); self.qr_rot.setValue(0)
        self.qr_rot.valueChanged.connect(self._apply_export_settings)
        rot_row.addWidget(self.qr_rot,1)
        self.qr_rot_spin = QSpinBox(); self.qr_rot_spin.setRange(-180,180); self.qr_rot_spin.setValue(0); self.qr_rot_spin.setSuffix("°")
        self.qr_rot_spin.valueChanged.connect(self.qr_rot.setValue)
        self.qr_rot.valueChanged.connect(self.qr_rot_spin.setValue)
        rot_row.addWidget(self.qr_rot_spin)
        ql.addLayout(rot_row)
        scale_row = QHBoxLayout(); scale_row.addWidget(QLabel("Cỡ"))
        self.qr_scale = QSlider(Qt.Horizontal); self.qr_scale.setRange(20,95); self.qr_scale.setValue(62)
        self.qr_scale.valueChanged.connect(self._apply_export_settings)
        scale_row.addWidget(self.qr_scale,1)
        self.qr_scale_lbl = QLabel("62%"); scale_row.addWidget(self.qr_scale_lbl)
        ql.addLayout(scale_row)
        center_row = QHBoxLayout()
        center_btn = QPushButton("Căn giữa QR"); center_btn.setObjectName("ghost"); center_btn.clicked.connect(self._center_qr_export)
        center_row.addWidget(center_btn); center_row.addStretch(1)
        ql.addLayout(center_row)
        right_col.addWidget(qr_card)

        # Text/layer group
        txt_card = QFrame(); txt_card.setObjectName("card")
        tl = QVBoxLayout(txt_card); tl.setContentsMargins(12,10,12,10); tl.setSpacing(6)
        tl.addWidget(self._section_label("CHỮ & LAYER"))
        add_row = QHBoxLayout()
        self.overlay_text = QLineEdit(); self.overlay_text.setPlaceholderText("Nhập chữ / thông tin...")
        self.overlay_text.editingFinished.connect(self._apply_overlay_style)
        add_row.addWidget(self.overlay_text,1)
        add_txt = QPushButton("+ Thêm"); add_txt.setObjectName("ghost"); add_txt.clicked.connect(self._add_overlay_text)
        add_row.addWidget(add_txt)
        tl.addLayout(add_row)

        self.layer_list = QListWidget()
        self.layer_list.setMaximumHeight(120)
        self.layer_list.currentRowChanged.connect(self._on_layer_selected)
        tl.addWidget(self.layer_list)

        layer_btns = QHBoxLayout()
        dup_btn = QPushButton("Nhân bản"); dup_btn.setObjectName("ghost"); dup_btn.clicked.connect(self._duplicate_overlay)
        del_txt = QPushButton("Xóa"); del_txt.setObjectName("ghost"); del_txt.clicked.connect(self._delete_overlay)
        up_txt = QPushButton("Lên"); up_txt.setObjectName("ghost"); up_txt.clicked.connect(lambda: self._move_overlay(-1))
        down_txt = QPushButton("Xuống"); down_txt.setObjectName("ghost"); down_txt.clicked.connect(lambda: self._move_overlay(1))
        vis_btn = QPushButton("Ẩn/Hiện"); vis_btn.setObjectName("ghost"); vis_btn.clicked.connect(self._toggle_overlay_visibility)
        for b in (dup_btn, del_txt, up_txt, down_txt, vis_btn): layer_btns.addWidget(b)
        tl.addLayout(layer_btns)

        layer_btns2 = QHBoxLayout()
        ren_btn = QPushButton("Đổi tên"); ren_btn.setObjectName("ghost"); ren_btn.clicked.connect(self._rename_overlay)
        lock_btn = QPushButton("Khóa/Mở"); lock_btn.setObjectName("ghost"); lock_btn.clicked.connect(self._toggle_overlay_lock)
        al = QPushButton("Trái"); al.setObjectName("ghost"); al.clicked.connect(lambda: self._align_overlay("left"))
        ac = QPushButton("Giữa"); ac.setObjectName("ghost"); ac.clicked.connect(lambda: self._align_overlay("center"))
        ar = QPushButton("Phải"); ar.setObjectName("ghost"); ar.clicked.connect(lambda: self._align_overlay("right"))
        snap = QPushButton("Snap giữa"); snap.setObjectName("ghost"); snap.clicked.connect(self._snap_overlay_center)
        for b in (ren_btn, lock_btn, al, ac, ar, snap): layer_btns2.addWidget(b)
        tl.addLayout(layer_btns2)

        style_row = QHBoxLayout()
        self.overlay_font = QComboBox(); self.overlay_font.addItems(["Arial","Segoe UI","Times New Roman","Tahoma","Verdana","Courier New"])
        self.overlay_font.currentTextChanged.connect(self._apply_overlay_style)
        style_row.addWidget(self.overlay_font,1)
        self.overlay_size = QSpinBox(); self.overlay_size.setRange(10,200); self.overlay_size.setValue(32)
        self.overlay_size.valueChanged.connect(self._apply_overlay_style)
        style_row.addWidget(self.overlay_size)
        self.overlay_color_btn = QPushButton("Màu"); self.overlay_color_btn.setObjectName("ghost"); self.overlay_color_btn.clicked.connect(self._pick_overlay_color)
        style_row.addWidget(self.overlay_color_btn)
        tl.addLayout(style_row)
        style2 = QHBoxLayout()
        self.overlay_bold = QCheckBox("Đậm"); self.overlay_bold.toggled.connect(self._apply_overlay_style)
        self.overlay_italic = QCheckBox("Nghiêng"); self.overlay_italic.toggled.connect(self._apply_overlay_style)
        style2.addWidget(self.overlay_bold); style2.addWidget(self.overlay_italic); style2.addStretch(1)
        tl.addLayout(style2)

        rot_row2 = QHBoxLayout(); rot_row2.addWidget(QLabel("Xoay"))
        self.overlay_rot = QSlider(Qt.Horizontal); self.overlay_rot.setRange(-180, 180); self.overlay_rot.setValue(0)
        self.overlay_rot.valueChanged.connect(self._apply_overlay_style)
        rot_row2.addWidget(self.overlay_rot, 1)
        self.overlay_rot_spin = QSpinBox(); self.overlay_rot_spin.setRange(-180, 180); self.overlay_rot_spin.setValue(0); self.overlay_rot_spin.setSuffix("°")
        self.overlay_rot_spin.valueChanged.connect(self.overlay_rot.setValue)
        self.overlay_rot.valueChanged.connect(self.overlay_rot_spin.setValue)
        rot_row2.addWidget(self.overlay_rot_spin)
        tl.addLayout(rot_row2)
        right_col.addWidget(txt_card, 1)
        right_col.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._render_now)
        self._overlay_color = "#111827"
        self._apply_export_settings()
        self.kind.setCurrentIndex(0)

    # ---------------- settings helpers ----------------
    def _load_settings(self):
        try:
            data = json.loads(self.SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged = dict(self.DEFAULTS)
                merged.update(data)
                return merged
        except Exception:
            pass
        return dict(self.DEFAULTS)

    def _save_settings(self):
        try:
            self.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.SETTINGS_FILE.write_text(
                json.dumps(self.settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _set_setting(self, key, value):
        self.settings[key] = value
        self._save_settings()
        self._queue_render()

    def _on_transparent(self, _state=None):
        self._set_setting("bg_transparent", self.transparent_check.isChecked())
        self._refresh_color_buttons()
        self._refresh_preview_background()

    def _background_color(self):
        if self.settings.get("bg_transparent", False):
            return QColor(Qt.transparent)
        return QColor(self.settings.get("bg", "#FFFFFF"))

    def _refresh_preview_background(self):
        if self.settings.get("bg_transparent", False):
            self.qr_label.setStyleSheet(
                "QLabel { background: #DCE3EC; border-radius: 16px; "
                "border: 2px solid #2A3349; color: #64748B; font-size: 13px; }"
            )
        else:
            self.qr_label.setStyleSheet(
                "QLabel { background: #FFFFFF; border-radius: 16px; "
                "border: 2px solid #2A3349; color: #94A3B8; font-size: 13px; }"
            )

    def _refresh_color_buttons(self):
        self.bg_btn.setEnabled(not self.settings.get("bg_transparent", False))
        for button, key in ((self.fg_btn, "fg"), (self.bg_btn, "bg")):
            color = self.settings.get(key, self.DEFAULTS[key])
            button.setStyleSheet(
                f"QPushButton#qrColor {{ background: {color}; color: "
                f"{'#FFFFFF' if key == 'fg' else '#111827'}; "
                f"border: 2px solid #33405F; border-radius: 9px; padding: 7px 12px; "
                f"font-weight: 600; }}"
            )

    def _refresh_logo_button(self):
        logo = self.settings.get("logo", "")
        self.logo_btn.setText(f"🖼 {os.path.basename(logo) if logo else 'Chọn ảnh…'}")

    def _pick_color(self, key):
        initial = QColor(self.settings.get(key, self.DEFAULTS[key]))
        color = QColorDialog.getColor(initial, self, "Chọn màu")
        if color.isValid():
            self._set_setting(key, color.name())
            self._refresh_color_buttons()

    def _reset_settings(self):
        self.settings = dict(self.DEFAULTS)
        self._save_settings()
        self.eye_combo.setCurrentText(self.settings["eye"])
        self.module_combo.setCurrentText(self.settings["module"])
        self.ecc_combo.setCurrentText(self.settings["ecc"])
        self.logo_shape.setCurrentText(self.settings["logo_shape"])
        self.logo_size.setValue(self.settings["logo_size"])
        self.logo_border.setValue(self.settings["logo_border"])
        self.transparent_check.setChecked(bool(self.settings.get("bg_transparent", False)))
        self._refresh_color_buttons()
        self._refresh_logo_button()
        self._refresh_preview_background()
        self._queue_render()

    def _pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh logo", "", "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if path:
            self._set_setting("logo", path)
            self._refresh_logo_button()

    def _clear_logo(self):
        self._set_setting("logo", "")
        self._refresh_logo_button()

    # ---------------- fields ----------------
    def _rebuild(self, kind):
        for field in self.fields.values():
            field.setParent(None)
        self.fields.clear()
        while self.form_layout.rowCount() > 0:
            self.form_layout.removeRow(0)
        keys = {
            "text": ["text"],
            "wifi": ["ssid", "password", "auth"],
            "contact": ["name", "phone", "email", "org"],
            "vcard": ["name", "phone", "email", "org", "title", "address", "website"],
            "location": ["lat", "lng", "label"],
            "phone": ["phone"],
            "sms": ["phone", "message"],
            "email": ["to", "subject", "body"],
            "bank": ["bank", "account", "holder", "amount", "content"],
            "vietqr": ["bin", "account", "holder", "amount", "content"],
            "calendar": ["title", "start", "end", "location"],
            "crypto": ["coin", "address", "amount"],
        }.get(kind, ["text"])
        for key in keys:
            field = QLineEdit()
            if key == "text":
                field.setText("http://localhost:8080")
            if key == "auth":
                field.setText("WPA")
            if key == "bin":
                field.setText("970422")
            if key == "coin":
                field.setText("BTC")
            self.fields[key] = field
            field.setObjectName(key)
            field.textChanged.connect(self._queue_render)
            self.form_layout.addRow(key, field)

        index = max(0, self.KINDS.index(kind) if kind in self.KINDS else 0)
        if self._chip_group.buttons():
            self._chip_group.buttons()[index].setChecked(True)
        color = self.COLORS.get(kind, "#22D3EE")
        self.kind_badge.setText(
            f"<b style='color:{color}'>● {self.LABELS.get(kind, kind)}</b>"
        )
        self._queue_render()

    def _value(self, key, default=""):
        field = self.fields.get(key)
        return field.text().strip() if field else default

    def _payload(self):
        kind = self.kind.currentText()
        v = self._value
        if kind == "wifi":
            esc = lambda s: re.sub(r"([\\;,:\"])", r"\\\1", s)
            return f"WIFI:T:{v('auth', 'WPA')};S:{esc(v('ssid'))};P:{esc(v('password'))};;"
        if kind == "contact":
            return f"MECARD:N:{v('name')};TEL:{v('phone')};EMAIL:{v('email')};ORG:{v('org')};"
        if kind == "vcard":
            return "\n".join([
                "BEGIN:VCARD", "VERSION:3.0", f"FN:{v('name')}", f"ORG:{v('org')}",
                f"TITLE:{v('title')}", f"TEL;TYPE=CELL:{v('phone')}", f"EMAIL:{v('email')}",
                f"ADR;TYPE=WORK:;;{v('address')};;;;", f"URL:{v('website')}", "END:VCARD",
            ])
        if kind == "location":
            q = f"?q={urllib.parse.quote(v('label'))}" if v("label") else ""
            return f"geo:{v('lat')},{v('lng')}{q}"
        if kind == "phone":
            return f"tel:{v('phone')}"
        if kind == "sms":
            return f"SMSTO:{v('phone')}:{v('message')}"
        if kind == "email":
            params = []
            if v("subject"):
                params.append("subject=" + urllib.parse.quote(v("subject")))
            if v("body"):
                params.append("body=" + urllib.parse.quote(v("body")))
            return f"mailto:{v('to')}" + ("?" + "&".join(params) if params else "")
        if kind == "bank":
            return (f"BANK:{v('bank')};ACC:{v('account')};NAME:{v('holder')};"
                    f"AMOUNT:{v('amount')};CONTENT:{v('content')};")
        if kind == "vietqr":
            return vietqr(v("bin"), v("account"), v("holder"), v("amount"), v("content"))
        if kind == "calendar":
            return "\n".join([
                "BEGIN:VEVENT", f"SUMMARY:{v('title')}", f"DTSTART:{v('start')}",
                f"DTEND:{v('end')}", f"LOCATION:{v('location')}", "END:VEVENT",
            ])
        if kind == "crypto":
            coin = v("coin", "BTC")
            scheme = {"ETH": "ethereum", "USDT": "tron"}.get(coin, "bitcoin")
            amount = f"?amount={v('amount')}" if v("amount") else ""
            return f"{scheme}:{v('address')}{amount}"
        return v("text")

    # ---------------- drawing ----------------
    @staticmethod
    def _draw_shape(painter, rect, shape, color):
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        if shape == CIRCLE:
            painter.drawEllipse(rect)
        elif shape == ROUNDED:
            painter.drawRoundedRect(rect, rect.width() * 0.28, rect.height() * 0.28)
        else:
            painter.drawRect(rect)

    @staticmethod
    def _path_for(rect, shape):
        path = QPainterPath()
        if shape == CIRCLE:
            path.addEllipse(rect)
        elif shape == ROUNDED:
            path.addRoundedRect(rect, rect.width() * 0.2, rect.height() * 0.2)
        else:
            path.addRect(rect)
        return path

    def _draw_eye(self, painter, row, col, unit, foreground, background, style):
        x, y = col * unit, row * unit
        outer = QRectF(x, y, 7 * unit, 7 * unit)
        # Phần gap 5x5 và tâm 3x3 luôn vuông chuẩn để máy đọc QR.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(foreground))
        if style == ROUNDED:
            painter.drawRoundedRect(outer, unit, unit)
        else:
            painter.drawRect(outer)

        gap_color = QColor(background) if isinstance(background, str) else background
        if gap_color is None or not gap_color.isValid():
            gap_color = QColor(Qt.transparent)
        gap_rect = QRectF(x + unit, y + unit, 5 * unit, 5 * unit)
        if gap_color.alpha() == 0:
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.drawRect(gap_rect)
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        else:
            painter.setBrush(gap_color)
            painter.drawRect(gap_rect)

        painter.setBrush(QColor(foreground))
        painter.drawRect(QRectF(x + 2 * unit, y + 2 * unit, 3 * unit, 3 * unit))

        if style == CIRCLE:
            # Vòng tròn trang trí vẽ sau cùng để không bị vùng gap xóa mất.
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(foreground), max(1, unit * 0.35)))
            painter.drawEllipse(outer.adjusted(unit * 0.12, unit * 0.12,
                                                -unit * 0.12, -unit * 0.12))
            painter.setPen(Qt.NoPen)

    def _draw_logo(self, painter, image):
        path = self.settings.get("logo", "")
        if not path:
            return
        try:
            source = QPixmap(path)
        except Exception:
            return
        if source.isNull():
            return

        side = min(source.width(), source.height())
        if side <= 0:
            return
        cropped = source.copy(
            (source.width() - side) // 2, (source.height() - side) // 2, side, side
        )
        target = int(image.width() * int(self.settings.get("logo_size", 20)) / 100)
        target = max(24, target)
        scaled = cropped.scaled(target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        border = int(self.settings.get("logo_border", 6)) * max(1, image.width() // 300)
        shape = self.settings.get("logo_shape", CIRCLE)
        rect = QRectF(
            (image.width() - target) / 2,
            (image.height() - target) / 2,
            target,
            target,
        )
        background = self._background_color()
        layer = QImage(image.size(), QImage.Format_ARGB32)
        layer.fill(Qt.transparent)
        painter_layer = QPainter(layer)
        painter_layer.setRenderHint(QPainter.Antialiasing)
        outer = rect.adjusted(-border, -border, border, border)
        painter_layer.setClipPath(self._path_for(outer, shape))
        painter_layer.fillRect(outer, background)
        painter_layer.setClipPath(self._path_for(rect, shape))
        painter_layer.drawPixmap(rect.toRect(), scaled)
        painter_layer.end()
        painter.drawImage(0, 0, layer)

    # ---------------- export / customize ----------------
    def _section_label(self, text):
        lbl = QLabel(text)
        lbl.setObjectName("section")
        return lbl

    def _set_export_preset(self, w, h):
        self.export_w.setValue(int(w))
        self.export_h.setValue(int(h))

    def _center_qr_export(self):
        if hasattr(self, "export_canvas"):
            self.export_canvas.qr_center = (0.5, 0.5)
            self.export_canvas.update()

    def _on_qr_canvas_changed(self):
        if not hasattr(self, "export_canvas"):
            return
        self.qr_scale.blockSignals(True)
        val = int(round(self.export_canvas.qr_scale * 100))
        self.qr_scale.setValue(max(20, min(95, val)))
        self.qr_scale.blockSignals(False)
        self.qr_scale_lbl.setText(f"{self.qr_scale.value()}%")
        self._update_export_info()

    def _reset_export(self):
        self.export_w.setValue(1080); self.export_h.setValue(1080)
        self.qr_rot.setValue(0); self.qr_scale.setValue(62)
        self.export_canvas.bg_color = QColor("#FFFFFF")
        self.export_canvas.set_bg_image("")
        self.export_canvas.qr_center = (0.5, 0.5)
        self.export_canvas.overlays.clear()
        self.export_canvas.selected = -1
        self._refresh_layer_list()
        self._apply_export_settings()

    def _copy_export_image(self):
        if not hasattr(self, "export_canvas"):
            return
        self._apply_export_settings()
        img = self.export_canvas.render_export_image(preview=False)
        scale = int(self.export_scale.value()) if hasattr(self, "export_scale") else 1
        if scale > 1:
            img = img.scaled(img.width() * scale, img.height() * scale, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        QApplication.clipboard().setImage(img)
        self.qr_status.setText("Đã copy ảnh xuất.")

    def _save_export_preset(self):
        if not hasattr(self, "export_canvas"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Lưu preset xuất QR", "qr_export_preset.json", "JSON (*.json)")
        if not path:
            return
        data = {
            "export_w": int(self.export_w.value()),
            "export_h": int(self.export_h.value()),
            "qr_rotation": int(self.qr_rot.value()),
            "qr_scale": int(self.qr_scale.value()),
            "qr_center": list(self.export_canvas.qr_center),
            "bg_color": self.export_canvas.bg_color.name(),
            "bg_image_path": self.export_canvas.bg_image_path,
            "margin": int(self.export_margin.value()),
            "format": self.export_format.currentText(),
            "scale": int(self.export_scale.value()),
            "overlays": self.export_canvas.overlays,
        }
        try:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self.qr_status.setText(f"Đã lưu preset: {path}")
        except Exception as exc:
            self.qr_status.setText(f"Lỗi lưu preset: {exc}")

    def _load_export_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Tải preset xuất QR", "", "JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            self.qr_status.setText(f"Lỗi đọc preset: {exc}")
            return
        self.export_w.setValue(int(data.get("export_w", 1080)))
        self.export_h.setValue(int(data.get("export_h", 1080)))
        self.qr_rot.setValue(int(data.get("qr_rotation", 0)))
        self.qr_scale.setValue(int(data.get("qr_scale", 62)))
        self.export_margin.setValue(int(data.get("margin", 0)))
        fmt = str(data.get("format", "PNG")).upper()
        i = self.export_format.findText(fmt)
        if i >= 0:
            self.export_format.setCurrentIndex(i)
        self.export_scale.setValue(int(data.get("scale", 1)))
        c = self.export_canvas
        c.bg_color = QColor(str(data.get("bg_color", "#FFFFFF")))
        c.set_bg_image(str(data.get("bg_image_path", "")))
        center = data.get("qr_center", [0.5, 0.5])
        if isinstance(center, (list, tuple)) and len(center) == 2:
            c.qr_center = (float(center[0]), float(center[1]))
        ovs = data.get("overlays", [])
        c.overlays = ovs if isinstance(ovs, list) else []
        c.selected = -1
        self._refresh_layer_list()
        self._apply_export_settings()
        self.qr_status.setText(f"Đã tải preset: {path}")

    def _save_qr_png(self):
        if self._qr_image is None:
            self.qr_status.setText("Chưa có QR để lưu.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Lưu mã QR", "qr_code.png", "PNG (*.png)")
        if not path:
            return
        try:
            self._qr_image.save(path)
            self.qr_status.setText(f"Đã lưu: {path}")
        except Exception as exc:
            self.qr_status.setText(f"Lỗi lưu: {exc}")

    def _refresh_layer_list(self):
        if not hasattr(self, "layer_list"):
            return
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        for i, ov in enumerate(getattr(self.export_canvas, "overlays", [])):
            vis = "👁" if ov.get("visible", True) else "🚫"
            lock = " 🔒" if ov.get("locked") else ""
            name = str(ov.get("name") or ov.get("text", ""))[:24]
            self.layer_list.addItem(f"{vis}{lock} {i+1}. {name}")
        idx = getattr(self.export_canvas, "selected", -1)
        if 0 <= idx < self.layer_list.count():
            self.layer_list.setCurrentRow(idx)
        self.layer_list.blockSignals(False)
        self._update_export_info()

    def _update_export_info(self):
        if not hasattr(self, "export_info"):
            return
        n = len(getattr(self.export_canvas, "overlays", []))
        self.export_info.setText(f"{self.export_w.value()}x{self.export_h.value()} · {n} layer")

    def _on_layer_selected(self, row):
        if not hasattr(self, "export_canvas"):
            return
        if 0 <= row < len(self.export_canvas.overlays):
            self.export_canvas.selected = row
            self.export_canvas.update()
            self._sync_overlay_controls(row)

    def _duplicate_overlay(self):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        import copy
        ov = copy.deepcopy(self.export_canvas.overlays[idx])
        ov["x"] = int(ov.get("x", 0)) + 20
        ov["y"] = int(ov.get("y", 0)) + 20
        self.export_canvas.overlays.insert(idx + 1, ov)
        self.export_canvas.selected = idx + 1
        self._refresh_layer_list()
        self.export_canvas.update()

    def _toggle_overlay_visibility(self):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        ov["visible"] = not ov.get("visible", True)
        self._refresh_layer_list()
        self.export_canvas.update()

    def _toggle_overlay_lock(self):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        ov["locked"] = not ov.get("locked", False)
        self._refresh_layer_list()
        self.export_canvas.update()

    def _rename_overlay(self):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        name, ok = QInputDialog.getText(self, "Đổi tên layer", "Tên:", text=str(ov.get("name") or ov.get("text", "")))
        if not ok:
            return
        ov["name"] = str(name).strip()
        self._refresh_layer_list()

    def _align_overlay(self, mode):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        rect = self.export_canvas._overlay_rect(ov)
        ew, eh = self.export_canvas.export_size
        if mode == "left":
            ov["x"] = int(ew * 0.05)
        elif mode == "center":
            ov["x"] = int((ew - rect.width()) / 2)
        elif mode == "right":
            ov["x"] = int(ew * 0.95 - rect.width())
        self._refresh_layer_list()
        self.export_canvas.update()

    def _snap_overlay_center(self):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        rect = self.export_canvas._overlay_rect(ov)
        ew, eh = self.export_canvas.export_size
        ov["x"] = int((ew - rect.width()) / 2)
        ov["y"] = int((eh - rect.height()) / 2)
        self._refresh_layer_list()
        self.export_canvas.update()

    def _apply_export_settings(self, *_):
        if not hasattr(self, "export_canvas"):
            return
        self.export_canvas.export_size = (int(self.export_w.value()), int(self.export_h.value()))
        self.export_canvas.qr_rotation = int(self.qr_rot.value())
        self.export_canvas.qr_scale = max(0.2, min(0.95, self.qr_scale.value() / 100.0))
        self.export_canvas.export_margin_px = int(self.export_margin.value()) if hasattr(self, "export_margin") else 0
        self.qr_scale_lbl.setText(f"{self.qr_scale.value()}%")
        self._update_export_info()
        self.export_canvas.update()

    def _pick_export_bg(self):
        color = QColorDialog.getColor(self.export_canvas.bg_color, self, "Màu nền xuất ảnh")
        if not color.isValid():
            return
        self.export_canvas.set_bg_color(color)

    def _pick_export_bg_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh nền", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not path:
            return
        self.export_canvas.set_bg_image(path)

    def _clear_export_bg_image(self):
        self.export_canvas.set_bg_image("")

    def _add_overlay_text(self):
        text = self.overlay_text.text().strip()
        if not text:
            return
        ov = {
            "text": text,
            "x": 60, "y": 60 + 40 * len(self.export_canvas.overlays),
            "font_family": self.overlay_font.currentText(),
            "font_size": int(self.overlay_size.value()),
            "color": getattr(self, "_overlay_color", "#111827"),
            "bold": bool(self.overlay_bold.isChecked()),
            "italic": bool(self.overlay_italic.isChecked()),
            "rotation": int(getattr(self, "overlay_rot", None).value()) if hasattr(self, "overlay_rot") else 0,
            "visible": True,
        }
        self.export_canvas.overlays.append(ov)
        self.export_canvas.selected = len(self.export_canvas.overlays) - 1
        self._refresh_layer_list()
        self.export_canvas.update()
        self.overlay_text.clear()

    def _on_overlay_selected(self, idx):
        if hasattr(self, "layer_list"):
            self.layer_list.blockSignals(True)
            if 0 <= idx < self.layer_list.count():
                self.layer_list.setCurrentRow(idx)
            else:
                self.layer_list.clearSelection()
            self.layer_list.blockSignals(False)
        self._sync_overlay_controls(idx)

    def _sync_overlay_controls(self, idx):
        ok = 0 <= idx < len(self.export_canvas.overlays)
        if not ok:
            return
        ov = self.export_canvas.overlays[idx]
        self.overlay_text.setText(str(ov.get("text", "")))
        self.overlay_font.setCurrentText(str(ov.get("font_family", "Arial")))
        self.overlay_size.setValue(int(ov.get("font_size", 32)))
        self._overlay_color = str(ov.get("color", "#111827"))
        self.overlay_bold.setChecked(bool(ov.get("bold", False)))
        self.overlay_italic.setChecked(bool(ov.get("italic", False)))
        if hasattr(self, "overlay_rot"):
            self.overlay_rot.blockSignals(True)
            self.overlay_rot.setValue(int(ov.get("rotation", 0)))
            self.overlay_rot.blockSignals(False)
            if hasattr(self, "overlay_rot_spin"):
                self.overlay_rot_spin.blockSignals(True)
                self.overlay_rot_spin.setValue(int(ov.get("rotation", 0)))
                self.overlay_rot_spin.blockSignals(False)

    def _apply_overlay_style(self, *_):
        idx = self.export_canvas.selected
        if not (0 <= idx < len(self.export_canvas.overlays)):
            return
        ov = self.export_canvas.overlays[idx]
        txt = self.overlay_text.text()
        if txt.strip():
            ov["text"] = txt
        ov["font_family"] = self.overlay_font.currentText()
        ov["font_size"] = int(self.overlay_size.value())
        ov["color"] = getattr(self, "_overlay_color", "#111827")
        ov["bold"] = bool(self.overlay_bold.isChecked())
        ov["italic"] = bool(self.overlay_italic.isChecked())
        if hasattr(self, "overlay_rot"):
            ov["rotation"] = int(self.overlay_rot.value())
        self._refresh_layer_list()
        self.export_canvas.update()

    def _pick_overlay_color(self):
        cur = QColor(getattr(self, "_overlay_color", "#111827"))
        color = QColorDialog.getColor(cur, self, "Màu chữ")
        if not color.isValid():
            return
        self._overlay_color = color.name()
        self._apply_overlay_style()

    def _delete_overlay(self):
        idx = self.export_canvas.selected
        if 0 <= idx < len(self.export_canvas.overlays):
            self.export_canvas.overlays.pop(idx)
            self.export_canvas.selected = min(idx, len(self.export_canvas.overlays) - 1)
            self._refresh_layer_list()
            self.export_canvas.update()

    def _move_overlay(self, direction):
        idx = self.export_canvas.selected
        n = idx + int(direction)
        ovs = self.export_canvas.overlays
        if 0 <= idx < len(ovs) and 0 <= n < len(ovs):
            ovs[idx], ovs[n] = ovs[n], ovs[idx]
            self.export_canvas.selected = n
            self._refresh_layer_list()
            self.export_canvas.update()

    # ---------------- render / actions ----------------
    def _queue_render(self, *_):
        if hasattr(self, "_timer"):
            self._timer.start()

    def _render_now(self):
        data = self._payload()
        self.payload.setPlainText(data)
        if not data:
            self.qr_label.setText("Nhập thông tin để tạo QR")
            self._qr_image = None
            if hasattr(self, "export_canvas"):
                self.export_canvas.set_qr_image(None)
            self.qr_status.setText("Chưa có nội dung.")
            return
        kind = self.kind.currentText()
        try:
            level = ECC_LEVELS.get(
                self.settings.get("ecc", "H (rất cao)"),
                qrcode.constants.ERROR_CORRECT_H,
            )
            code = qrcode.QRCode(error_correction=level, box_size=10, border=4)
            code.add_data(data)
            code.make(fit=True)
            matrix = code.get_matrix()
            count = len(matrix)
            border = 4
            unit = 14 if count <= 45 else 10
            image = QImage(count * unit, count * unit, QImage.Format_ARGB32)
            background = self._background_color()
            foreground = self.settings.get("fg", "#111827")
            image.fill(background)

            painter = QPainter(image)
            painter.setRenderHint(QPainter.Antialiasing)
            size = count - 2 * border
            eyes = (
                (border, border),
                (border + size - 7, border),
                (border, border + size - 7),
            )
            module_style = self.settings.get("module", CLASSIC)
            for row_index, row in enumerate(matrix):
                for col_index, enabled in enumerate(row):
                    if not enabled:
                        continue
                    if any(
                        er <= row_index < er + 7 and ec <= col_index < ec + 7
                        for er, ec in eyes
                    ):
                        continue
                    rect = QRectF(
                        col_index * unit - 0.15,
                        row_index * unit - 0.15,
                        unit + 0.3,
                        unit + 0.3,
                    )
                    self._draw_shape(painter, rect, module_style, foreground)

            for eye_row, eye_col in eyes:
                self._draw_eye(
                    painter, eye_row, eye_col, unit,
                    foreground, background,
                    self.settings.get("eye", ROUNDED),
                )
            self._draw_logo(painter, image)
            painter.end()

            self._qr_image = image
            self.qr_label.setPixmap(
                QPixmap.fromImage(image).scaled(
                    236, 236, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )
            if hasattr(self, "export_canvas"):
                self.export_canvas.set_qr_image(image)
            self.qr_status.setText(
                f"Đã tạo QR {self.LABELS.get(kind, kind)} · {len(data)} ký tự · "
                f"mắt {self.settings.get('eye', ROUNDED)}"
                + (" · nền trong suốt" if self.settings.get("bg_transparent", False) else "")
            )
        except Exception as exc:
            self.qr_label.setText(f"Lỗi: {exc}")
            self._qr_image = None
            if hasattr(self, "export_canvas"):
                self.export_canvas.set_qr_image(None)
            self.qr_status.setText(str(exc))

    def _copy_payload(self):
        text = self.payload.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self.qr_status.setText("Đã copy nội dung QR.")

    def _save_png(self):
        if self._qr_image is None and not (hasattr(self, "export_canvas") and self.export_canvas.overlays):
            self.qr_status.setText("Chưa có QR để lưu.")
            return
        fmt = self.export_format.currentText() if hasattr(self, "export_format") else "PNG"
        ext = fmt.lower()
        if ext == "jpg":
            ext = "jpg"
        filt = {"PNG": "PNG (*.png)", "JPG": "JPEG (*.jpg *.jpeg)", "WEBP": "WebP (*.webp)"}.get(fmt, "PNG (*.png)")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu ảnh QR", f"qr_export.{ext}", filt)
        if not path:
            return
        try:
            if hasattr(self, "export_canvas"):
                self._apply_export_settings()
                img = self.export_canvas.render_export_image(preview=False)
                scale = int(self.export_scale.value()) if hasattr(self, "export_scale") else 1
                if scale > 1:
                    img = img.scaled(img.width() * scale, img.height() * scale, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            else:
                img = self._qr_image
            ok = img.save(path)
            if not ok:
                raise RuntimeError("Không thể lưu file")
            self.qr_status.setText(f"Đã lưu: {path}")
        except Exception as exc:
            self.qr_status.setText(f"Lỗi lưu: {exc}")
