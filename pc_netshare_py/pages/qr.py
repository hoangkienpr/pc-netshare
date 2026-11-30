import io
import json
import os
import re
import urllib.parse

import qrcode
from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import (
    QColor, QImage, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTextEdit,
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

        # ---------------- chọn loại ----------------
        picker = QFrame()
        picker.setObjectName("card")
        picker_layout = QVBoxLayout(picker)
        picker_layout.setContentsMargins(12, 10, 12, 10)
        picker_layout.setSpacing(6)
        hint = QLabel("CHỌN LOẠI QR")
        hint.setObjectName("section")
        picker_layout.addWidget(hint)

        self.kind = QComboBox()
        self.kind.addItems(self.KINDS)
        self.kind.currentTextChanged.connect(self._rebuild)
        self.kind.setVisible(False)

        chips = QHBoxLayout()
        chips.setSpacing(4)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        for index, kind in enumerate(self.KINDS):
            button = QPushButton(f"{self.ICONS[kind]} {self.SHORT_LABELS[kind]}")
            button.setObjectName("qrChip")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            color = self.COLORS[kind]
            button.setStyleSheet(f"""
                QPushButton#qrChip {{
                    background: {color}1E; border: 1px solid {color}55;
                    color: {color}; border-radius: 9px; padding: 8px 2px;
                    font-size: 11px; font-weight: 600; text-align: center;
                }}
                QPushButton#qrChip:hover {{ border-color: {color}; }}
                QPushButton#qrChip:checked {{
                    background: {color}; color: #0B1120; border-color: {color};
                }}
            """)
            self._chip_group.addButton(button, index)
            chips.addWidget(button, 1)
        picker_layout.addLayout(chips)
        self._chip_group.idClicked.connect(
            lambda index: self.kind.setCurrentIndex(index)
        )
        root.addWidget(picker)

        # ---------------- cài đặt ----------------
        settings_card = QFrame()
        settings_card.setObjectName("card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(12, 8, 12, 10)
        settings_layout.setSpacing(6)

        settings_title = QLabel("CÀI ĐẶT QR")
        settings_title.setObjectName("section")
        settings_layout.addWidget(settings_title)

        compact = QGridLayout()
        compact.setHorizontalSpacing(10)
        compact.setVerticalSpacing(3)

        def small_label(title):
            label = QLabel(title)
            label.setObjectName("muted")
            return label

        # --- nhóm màu ---
        color_box = QVBoxLayout()
        color_box.setSpacing(3)
        color_box.addWidget(small_label("MÀU SẮC"))
        color_row = QHBoxLayout()
        color_row.setSpacing(4)
        self.fg_btn = QPushButton("QR")
        self.fg_btn.setObjectName("qrColor")
        self.fg_btn.setMaximumWidth(70)
        self.fg_btn.clicked.connect(lambda: self._pick_color("fg"))
        color_row.addWidget(self.fg_btn)
        self.bg_btn = QPushButton("Nền")
        self.bg_btn.setObjectName("qrColor")
        self.bg_btn.setMaximumWidth(70)
        self.bg_btn.clicked.connect(lambda: self._pick_color("bg"))
        color_row.addWidget(self.bg_btn)
        reset = QPushButton("↺")
        reset.setObjectName("ghost")
        reset.setMaximumWidth(34)
        reset.setToolTip("Về màu mặc định")
        reset.clicked.connect(self._reset_settings)
        color_row.addWidget(reset)
        self.transparent_check = QCheckBox("Trong suốt")
        self.transparent_check.setChecked(bool(self.settings.get("bg_transparent", False)))
        self.transparent_check.setToolTip("Nền QR trong suốt (file PNG có alpha)")
        self.transparent_check.stateChanged.connect(self._on_transparent)
        color_row.addWidget(self.transparent_check)
        color_row.addStretch(1)
        color_box.addLayout(color_row)
        compact.addLayout(color_box, 0, 0)

        # --- nhóm kiểu dáng ---
        style_box = QVBoxLayout()
        style_box.setSpacing(3)
        style_box.addWidget(small_label("KIỂU DÁNG"))
        eye_row = QHBoxLayout()
        eye_row.setSpacing(4)
        eye_row.addWidget(small_label("Mắt"))
        self.eye_combo = QComboBox()
        self.eye_combo.setMaximumWidth(90)
        self.eye_combo.addItems(SHAPES)
        eye_row.addWidget(self.eye_combo)
        eye_row.addWidget(small_label("Module"))
        self.module_combo = QComboBox()
        self.module_combo.setMaximumWidth(90)
        self.module_combo.addItems(SHAPES)
        eye_row.addWidget(self.module_combo)
        eye_row.addStretch(1)
        style_box.addLayout(eye_row)

        ecc_row = QHBoxLayout()
        ecc_row.setSpacing(4)
        ecc_row.addWidget(small_label("Sửa lỗi"))
        self.ecc_combo = QComboBox()
        self.ecc_combo.setMaximumWidth(120)
        self.ecc_combo.addItems(list(ECC_LEVELS))
        ecc_row.addWidget(self.ecc_combo)
        ecc_row.addStretch(1)
        style_box.addLayout(ecc_row)
        compact.addLayout(style_box, 0, 1)

        # --- nhóm logo ---
        logo_box = QVBoxLayout()
        logo_box.setSpacing(3)
        logo_box.addWidget(small_label("LOGO GIỮA QR"))
        logo_row = QHBoxLayout()
        logo_row.setSpacing(4)
        self.logo_btn = QPushButton("🖼 Chọn ảnh…")
        self.logo_btn.setObjectName("ghost")
        self.logo_btn.clicked.connect(self._pick_logo)
        logo_row.addWidget(self.logo_btn)
        self.clear_logo = QPushButton("Xóa")
        self.clear_logo.setObjectName("ghost")
        self.clear_logo.clicked.connect(self._clear_logo)
        logo_row.addWidget(self.clear_logo)
        logo_box.addLayout(logo_row)

        logo_row2 = QHBoxLayout()
        logo_row2.setSpacing(4)
        logo_row2.addWidget(small_label("Dạng"))
        self.logo_shape = QComboBox()
        self.logo_shape.setMaximumWidth(90)
        self.logo_shape.addItems(SHAPES)
        logo_row2.addWidget(self.logo_shape)
        logo_row2.addWidget(small_label("Size"))
        self.logo_size = QSpinBox()
        self.logo_size.setMaximumWidth(58)
        self.logo_size.setRange(8, 30)
        self.logo_size.setSuffix(" %")
        logo_row2.addWidget(self.logo_size)
        logo_row2.addWidget(small_label("Viền"))
        self.logo_border = QSpinBox()
        self.logo_border.setMaximumWidth(58)
        self.logo_border.setRange(0, 20)
        self.logo_border.setSuffix(" px")
        logo_row2.addWidget(self.logo_border)
        logo_row2.addStretch(1)
        logo_box.addLayout(logo_row2)
        compact.addLayout(logo_box, 0, 2)

        settings_layout.addLayout(compact)
        root.addWidget(settings_card)

        for widget, key in (
            (self.eye_combo, "eye"), (self.module_combo, "module"),
            (self.ecc_combo, "ecc"), (self.logo_shape, "logo_shape"),
            (self.logo_size, "logo_size"), (self.logo_border, "logo_border"),
        ):
            if isinstance(widget, QComboBox):
                index = widget.findText(self.settings.get(key, self.DEFAULTS[key]))
                if index >= 0:
                    widget.setCurrentIndex(index)
                widget.currentTextChanged.connect(
                    lambda _text, k=key: self._set_setting(k, _text)
                )
            else:
                widget.setValue(int(self.settings.get(key, self.DEFAULTS[key])))
                widget.valueChanged.connect(
                    lambda value, k=key: self._set_setting(k, value)
                )
        self._refresh_color_buttons()
        self._refresh_logo_button()

        # ---------------- nội dung + preview ----------------
        content = QHBoxLayout()
        content.setSpacing(8)

        form_card = QFrame()
        form_card.setObjectName("card")
        form_box = QVBoxLayout(form_card)
        form_box.setContentsMargins(14, 12, 14, 12)
        form_box.setSpacing(8)

        form_head = QHBoxLayout()
        form_title = QLabel("THÔNG TIN")
        form_title.setObjectName("section")
        form_head.addWidget(form_title)
        self.kind_badge = QLabel("")
        self.kind_badge.setObjectName("muted")
        form_head.addStretch(1)
        form_head.addWidget(self.kind_badge)
        form_box.addLayout(form_head)

        self.form_layout = QFormLayout()
        self.form_layout.setSpacing(7)
        self.fields = {}
        self._rebuild(self.kind.currentText())
        form_box.addLayout(self.form_layout)
        form_box.addStretch(1)
        content.addWidget(form_card, 1)

        preview_card = QFrame()
        preview_card.setObjectName("card")
        preview_box = QVBoxLayout(preview_card)
        preview_box.setContentsMargins(14, 12, 14, 12)
        preview_box.setSpacing(8)

        self.qr_label = QLabel("QR sẽ hiện ở đây")
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setMinimumSize(240, 240)
        self.qr_label.setMaximumHeight(300)
        self._refresh_preview_background()
        preview_box.addWidget(self.qr_label, 1)

        payload_title = QLabel("NỘI DUNG QR")
        payload_title.setObjectName("section")
        preview_box.addWidget(payload_title)
        self.payload = QTextEdit()
        self.payload.setReadOnly(True)
        self.payload.setMaximumHeight(70)
        preview_box.addWidget(self.payload)

        buttons = QHBoxLayout()
        copy = QPushButton("⧉ Copy")
        copy.setObjectName("ghost")
        copy.clicked.connect(self._copy_payload)
        buttons.addWidget(copy)
        save = QPushButton("💾 Lưu PNG")
        save.setObjectName("primary")
        save.clicked.connect(self._save_png)
        buttons.addWidget(save)
        preview_box.addLayout(buttons)

        self.qr_status = QLabel("Sẵn sàng.")
        self.qr_status.setObjectName("muted")
        preview_box.addWidget(self.qr_status)
        content.addWidget(preview_card, 1)
        root.addLayout(content)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._render_now)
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
            self.qr_status.setText(
                f"Đã tạo QR {self.LABELS.get(kind, kind)} · {len(data)} ký tự · "
                f"mắt {self.settings.get('eye', ROUNDED)}"
                + (" · nền trong suốt" if self.settings.get("bg_transparent", False) else "")
            )
        except Exception as exc:
            self.qr_label.setText(f"Lỗi: {exc}")
            self._qr_image = None
            self.qr_status.setText(str(exc))

    def _copy_payload(self):
        text = self.payload.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self.qr_status.setText("Đã copy nội dung QR.")

    def _save_png(self):
        if self._qr_image is None:
            self.qr_status.setText("Chưa có QR để lưu.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu mã QR", "qr_code.png", "PNG (*.png)"
        )
        if not path:
            return
        try:
            self._qr_image.save(path)
            self.qr_status.setText(f"Đã lưu: {path}")
        except Exception as exc:
            self.qr_status.setText(f"Lỗi lưu: {exc}")
