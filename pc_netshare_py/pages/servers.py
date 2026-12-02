import os

from PySide6.QtCore import QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..services import system
from ..services.system import (
    STATE, all_local_ips, interface_ips, local_ip, set_preferred_ip, set_share,
)


class PillSwitch(QWidget):
    """Toggle kiểu pill: track xám nhạt, núm màu (xanh dương/xanh lá)."""

    toggled = Signal(bool)

    def __init__(self, color="#2563EB", parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.setFixedSize(48, 28)
        self.setCursor(Qt.PointingHandCursor)
        self._checked = False
        self._pos = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.valueChanged.connect(self._set_pos)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, emit: bool = True):
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        if emit:
            self.toggled.emit(self._checked)
        self.update()

    def _set_pos(self, value):
        self._pos = float(value)
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        track = QColor("#D9D7EC") if self._checked else QColor("#C9CADA")
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(track))
        painter.drawRoundedRect(QRectF(0, 0, 48, 28), 14, 14)
        x = 2 + self._pos * 20
        painter.setBrush(QBrush(QColor(0, 0, 0, 35)))
        painter.drawEllipse(QRectF(x + 1, 3, 24, 24))
        painter.setBrush(QBrush(self.color if self._checked else QColor("#969DB2")))
        painter.drawEllipse(QRectF(x, 2, 24, 24))
        painter.end()

    def mouseReleaseEvent(self, event):
        self.setChecked(not self._checked)
        event.accept()


class ServerCard(QFrame):
    """Card dịch vụ kiểu mobile: icon tile, tiêu đề, switch, thanh link."""

    def __init__(
        self, glyph, title, subtitle, color, tint, url,
        switch_color=None, settings_widget=None,
    ):
        super().__init__()
        self.setObjectName("serverCard")
        self.url = url
        self._color = color
        self._tint = tint
        self._deep = "#1F3A5F" if color.lower() in ("#2563eb", "#3b82f6") else "#1E6B3A"
        deep = self._deep

        self.setStyleSheet(f"""
            QFrame#serverCard {{
                background: #F1EFFB;
                border-radius: 16px;
                border: none;
            }}
            QLabel#scTitle {{ color: #191C2E; font-size: 14px; font-weight: 700; }}
            QLabel#scSub {{ color: {color}; font-size: 11px; font-weight: 600; }}
            QLabel#scGlyph {{
                background: {color}; color: #FFFFFF; border-radius: 10px;
                font-size: 20px; font-weight: bold;
            }}
            QFrame#scBar {{ background: {tint}; border-radius: 10px; }}
            QLabel#scLink {{ color: {deep}; font-size: 12px; }}
            QPushButton#scTool {{
                background: transparent; border: none; color: {deep};
                font-size: 15px; padding: 2px 5px;
            }}
            QPushButton#scTool:hover {{ background: {tint}; border-radius: 6px; }}
            QLineEdit#scPath {{
                background: #FFFFFF; border: 1px solid #D6D3EA; border-radius: 8px;
                padding: 5px 8px; color: #191C2E; font-size: 11px;
            }}
            QPushButton#scSmall {{
                background: {color}; color: #FFFFFF; border: none;
                border-radius: 8px; padding: 6px 10px; font-size: 11px;
            }}
            QLabel#scInfo {{ color: #596078; font-size: 11px; }}
            QComboBox#scCombo {{
                background: #FFFFFF; border: 1px solid #D6D3EA;
                border-radius: 8px; padding: 4px 6px; color: #191C2E;
            }}
            QFrame#scAltBar {{ background: #EAE8F6; border-radius: 8px; }}
            QLabel#scAlt {{ color: #5B647B; font-size: 10px; }}
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 11, 12, 11)
        outer.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        glyph_label = QLabel(glyph)
        glyph_label.setObjectName("scGlyph")
        glyph_label.setFixedSize(40, 40)
        glyph_label.setAlignment(Qt.AlignCenter)
        head.addWidget(glyph_label)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("scTitle")
        texts.addWidget(self.title_label)
        self.sub_label = QLabel(subtitle)
        self.sub_label.setObjectName("scSub")
        texts.addWidget(self.sub_label)
        head.addLayout(texts, 1)

        self.settings_btn = QPushButton("☷")
        self.settings_btn.setObjectName("scTool")
        self.settings_btn.setToolTip("Cài đặt")
        head.addWidget(self.settings_btn)

        self.switch = PillSwitch(switch_color or color)
        head.addWidget(self.switch)
        outer.addLayout(head)

        self.settings_area = None
        if settings_widget is not None:
            self.settings_area = settings_widget
            self.settings_area.setVisible(False)
            outer.addWidget(self.settings_area)
            self.settings_btn.clicked.connect(self._toggle_settings)

        bar = QFrame()
        bar.setObjectName("scBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(10, 4, 8, 4)
        bar_layout.setSpacing(4)
        self.url_label = QLabel()
        self.url_label.setObjectName("scLink")
        self.url_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.set_url(url)
        bar_layout.addWidget(self.url_label, 1)

        copy = QPushButton("⧉")
        copy.setObjectName("scTool")
        copy.setToolTip("Copy link")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.url))
        bar_layout.addWidget(copy)

        qr = QPushButton("▦")
        qr.setObjectName("scTool")
        qr.setToolTip("Mã QR")
        qr.clicked.connect(lambda: self._show_qr())
        bar_layout.addWidget(qr)
        outer.addWidget(bar)

        self.alt_urls = []
        self.alt_bar = QFrame()
        self.alt_bar.setObjectName("scAltBar")
        alt_layout = QHBoxLayout(self.alt_bar)
        alt_layout.setContentsMargins(10, 3, 8, 3)
        alt_layout.setSpacing(4)
        self.alt_label = QLabel("")
        self.alt_label.setObjectName("scAlt")
        self.alt_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        alt_layout.addWidget(self.alt_label, 1)
        alt_copy = QPushButton("⧉")
        alt_copy.setObjectName("scTool")
        alt_copy.setToolTip("Copy các IP khác")
        alt_copy.clicked.connect(
            lambda: QApplication.clipboard().setText("\n".join(self.alt_urls))
        )
        alt_layout.addWidget(alt_copy)
        self.alt_bar.setVisible(False)
        outer.addWidget(self.alt_bar)

    def set_alt_urls(self, urls):
        self.alt_urls = list(urls or [])
        self.alt_label.setText("IP khác: " + "  ·  ".join(self.alt_urls))
        self.alt_bar.setVisible(bool(self.alt_urls))

    def _toggle_settings(self):
        visible = not self.settings_area.isVisible()
        self.settings_area.setVisible(visible)
        self.settings_btn.setText("✕" if visible else "☷")

    def set_url(self, url: str):
        self.url = url or ""
        if self.url.lower().startswith(("http://", "https://", "ftp://")):
            self.url_label.setText(
                f'<a href="{self.url}" style="color:{self._deep}; '
                f'text-decoration:none;">{self.url}</a>'
            )
            self.url_label.setOpenExternalLinks(True)
            self.url_label.setTextFormat(Qt.RichText)
        else:
            self.url_label.setTextFormat(Qt.PlainText)
            self.url_label.setText(self.url or "(chưa cấu hình)")

    def set_running(self, running: bool, subtitle: str = ""):
        self.switch.setChecked(running, emit=False)
        if subtitle:
            self.sub_label.setText(subtitle)

    def _show_qr(self):
        if not self.url:
            QMessageBox.information(self, "QR", "Chưa có link để tạo mã QR.")
            return
        try:
            import qrcode

            qr = qrcode.QRCode(border=2, box_size=5)
            qr.add_data(self.url)
            qr.make(fit=True)
            image = qr.make_image(fill_color="#111827", back_color="white").convert("RGB")
            from io import BytesIO
            buf = BytesIO()
            image.save(buf, format="PNG")
            pix = QPixmap()
            pix.loadFromData(buf.getvalue(), "PNG")

            dialog = QDialog(self)
            dialog.setWindowTitle("QR · " + self.url[:40])
            layout = QVBoxLayout(dialog)
            picture = QLabel()
            picture.setPixmap(pix.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            picture.setAlignment(Qt.AlignCenter)
            layout.addWidget(picture)
            caption = QLabel(self.url)
            caption.setAlignment(Qt.AlignCenter)
            caption.setWordWrap(True)
            caption.setStyleSheet("color:#94A3B8; font-size:10px;")
            layout.addWidget(caption)
            dialog.resize(340, 360)
            dialog.exec()
        except Exception as exc:
            QMessageBox.warning(self, "QR", f"Không tạo được mã QR: {exc}")


def _ftp_clients() -> int:
    server = getattr(STATE.ftp, "_server", None)
    if server is None:
        return 0
    try:
        return max(0, len(server._map) - 1)
    except Exception:
        return 0


class ServersPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        section_row = QHBoxLayout()
        section_row.setContentsMargins(0, 0, 0, 0)
        section = QPushButton("SERVERS   ●")
        section.setObjectName("serversSection")
        section.setStyleSheet(
            "QPushButton#serversSection { background: transparent; border: none; "
            "color: #94A3B8; font-size: 12px; font-weight: 700; "
            "letter-spacing: 2px; text-align: left; padding: 4px 0; }"
            "QPushButton#serversSection:hover { color: #FFFFFF; }"
        )
        section.clicked.connect(self._toggle_section)
        section_row.addWidget(section, 1)
        self.chevron_btn = QPushButton("▾")
        self.chevron_btn.setObjectName("serversSection")
        self.chevron_btn.clicked.connect(self._toggle_section)
        section_row.addWidget(self.chevron_btn)
        layout.addLayout(section_row)
        self.section_btn = section

        # ---- Share center summary ----
        summary = QFrame()
        summary.setObjectName("serverCard")
        summary.setStyleSheet("""
            QFrame#serverCard { background:#F1EFFB; border-radius:16px; border:none; }
            QLabel#scInfo { color:#596078; font-size:11px; }
            QLabel#scTitle { color:#191C2E; font-size:13px; font-weight:700; }
            QPushButton#scSmall { background:#2563EB; color:#FFFFFF; border:none; border-radius:8px; padding:6px 10px; font-size:11px; }
            QPushButton#scSmall:hover { background:#1D4ED8; }
            QComboBox#scCombo { background:#FFFFFF; border:1px solid #D6D3EA; border-radius:8px; padding:4px 6px; color:#191C2E; }
        """)
        sum_layout = QVBoxLayout(summary)
        sum_layout.setContentsMargins(12, 10, 12, 10)
        sum_layout.setSpacing(6)
        sum_title = QLabel("Trung tâm chia sẻ")
        sum_title.setObjectName("scTitle")
        sum_layout.addWidget(sum_title)

        ip_row_top = QHBoxLayout()
        ip_row_top.addWidget(QLabel("IP ưu tiên:"))
        self.ip_combo = QComboBox()
        self.ip_combo.setObjectName("scCombo")
        self.ip_combo.addItem("Tự động", "")
        ip = local_ip()
        for address in all_local_ips():
            self.ip_combo.addItem(address, address)
        if ip and ip not in all_local_ips():
            self.ip_combo.addItem(ip, ip)
        preferred = getattr(STATE, "_preferred_ip", "") or ""
        try:
            import json
            from ..services.system import CONFIG_FILE
            preferred = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("preferred_ip", "")
        except Exception:
            pass
        index = self.ip_combo.findData(preferred)
        if index >= 0 and preferred in all_local_ips():
            self.ip_combo.setCurrentIndex(index)
        self.ip_combo.currentIndexChanged.connect(self._change_ip)
        ip_row_top.addWidget(self.ip_combo, 1)
        copy_ip = QPushButton("Copy IP")
        copy_ip.setObjectName("scSmall")
        copy_ip.clicked.connect(lambda: QApplication.clipboard().setText(local_ip()))
        ip_row_top.addWidget(copy_ip)
        qr_ip = QPushButton("QR HTTP")
        qr_ip.setObjectName("scSmall")
        qr_ip.clicked.connect(self._show_share_qr)
        ip_row_top.addWidget(qr_ip)
        sum_layout.addLayout(ip_row_top)

        self.share_status = QLabel("")
        self.share_status.setObjectName("scInfo")
        self.share_status.setWordWrap(True)
        sum_layout.addWidget(self.share_status)
        layout.addWidget(summary)

        self.cards_box = QWidget()
        cards_layout = QVBoxLayout(self.cards_box)
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(10)

        http_settings = QWidget()
        http_row = QHBoxLayout(http_settings)
        http_row.setContentsMargins(0, 2, 0, 2)
        http_row.addWidget(QLabel("Thư mục:"), 0)
        self.http_path = QLineEdit(STATE.http_root)
        self.http_path.setObjectName("scPath")
        self.http_path.editingFinished.connect(
            lambda: self._set_http_root(self.http_path.text())
        )
        http_row.addWidget(self.http_path, 1)
        browse_http = QPushButton("Chọn")
        browse_http.setObjectName("scSmall")
        browse_http.clicked.connect(lambda: self._browse(self.http_path, self._set_http_root))
        http_row.addWidget(browse_http)

        smb_settings = QWidget()
        smb_row = QHBoxLayout(smb_settings)
        smb_row.setContentsMargins(0, 2, 0, 2)
        smb_row.addWidget(QLabel("Share:"), 0)
        self.smb_path_edit = QLineEdit(STATE.smb_path)
        self.smb_path_edit.setObjectName("scPath")
        self.smb_path_edit.editingFinished.connect(
            lambda: self._set_smb_path(self.smb_path_edit.text())
        )
        smb_row.addWidget(self.smb_path_edit, 1)
        browse_smb = QPushButton("Chọn")
        browse_smb.setObjectName("scSmall")
        browse_smb.clicked.connect(lambda: self._browse(self.smb_path_edit, self._set_smb_path))
        smb_row.addWidget(browse_smb)
        elevate = QPushButton("⚡ Admin")
        elevate.setObjectName("scSmall")
        elevate.clicked.connect(self._elevate)
        smb_row.addWidget(elevate)

        ftp_settings = QWidget()
        ftp_layout = QVBoxLayout(ftp_settings)
        ftp_layout.setContentsMargins(2, 2, 0, 2)
        ftp_info = QLabel("Port 2121 · user admin · pass admin · pyftpdlib")
        ftp_info.setObjectName("scInfo")
        ftp_layout.addWidget(ftp_info)

        media_settings = QLabel("UPnP ContentDirectory:1 · DLNA")
        media_settings.setObjectName("scInfo")
        media_settings.setContentsMargins(2, 2, 0, 2)

        self.ftp_card = ServerCard(
            "▣", "FTP Server", "Port 2121 • 0 clients",
            "#16A34A", "#E6F4EA", f"ftp://{ip}:2121",
            settings_widget=ftp_settings,
        )
        self.http_card = ServerCard(
            "⌁", "HTTP Server", "Port 8080 • 0 hits",
            "#2563EB", "#E7EDFF", f"http://{ip}:8080",
            settings_widget=http_settings,
        )
        self.smb_card = ServerCard(
            "▤", "SMB Server", "Windows net share",
            "#7C3AED", "#F0EAFB", f"\\\\{ip}\\PCNetShare",
            settings_widget=smb_settings,
        )
        self.media_card = ServerCard(
            "▶", "Media Server", "UPnP ContentDirectory:1",
            "#0891B2", "#E4F5F8", f"http://{ip}:8080/mediaserver.xml",
            settings_widget=media_settings,
        )

        self.ftp_card.switch.toggled.connect(self._toggle_ftp)
        self.http_card.switch.toggled.connect(self._toggle_http)
        self.smb_card.switch.toggled.connect(self._toggle_smb)
        self.media_card.switch.toggled.connect(self._toggle_media)

        for card in (self.ftp_card, self.http_card, self.smb_card, self.media_card):
            cards_layout.addWidget(card)
        layout.addWidget(self.cards_box)
        layout.addStretch(1)
        self.refresh()

    def _toggle_section(self):
        visible = not self.cards_box.isVisible()
        self.cards_box.setVisible(visible)
        self.chevron_btn.setText("▾" if visible else "▸")

    def _browse(self, line_edit, callback):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục", line_edit.text() or "C:\\")
        if folder:
            line_edit.setText(folder)
            callback(folder)

    def _set_http_root(self, path):
        if os.path.isdir(path):
            STATE.http_root = path
            STATE.http.root = path
            STATE.save()

    def _set_smb_path(self, path):
        if os.path.isdir(path):
            STATE.smb_path = path
            STATE.save()

    def _change_ip(self, _index):
        set_preferred_ip(self.ip_combo.currentData() or "")
        STATE.save()
        ip = local_ip()
        self.ftp_card.set_url(f"ftp://{ip}:2121")
        self.http_card.set_url(f"http://{ip}:8080")
        self.smb_card.set_url(f"\\\\{ip}\\PCNetShare")
        self.media_card.set_url(f"http://{ip}:8080/mediaserver.xml")

    def _elevate(self):
        import ctypes
        import sys

        executable = sys.executable
        params = "" if getattr(sys, "frozen", False) else "main_py.py"
        try:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
        except Exception as exc:
            QMessageBox.warning(self, "Elevate", str(exc))

    def _port_owner(self, port):
        for row in system.netstat():
            if row["port"] == int(port) and row["state"] == "LISTENING":
                return row["pid"], row["process"] or "(unknown)"
        return None

    def _toggle_http(self, checked):
        try:
            if checked and not STATE.http.running:
                STATE.http.start()
            elif not checked and STATE.http.running:
                STATE.http.stop()
        except OSError as exc:
            owner = self._port_owner(STATE.http.port)
            detail = ""
            if owner:
                detail = f"\nCổng {STATE.http.port} đang bị {owner[1]} (PID {owner[0]}) chiếm."
            answer = QMessageBox.question(
                self, "HTTP Share",
                f"Không bật được HTTP: {exc}{detail}\n\nKết thúc process đó rồi thử lại?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer == QMessageBox.Yes and owner:
                system.run(["taskkill", "/PID", str(owner[0]), "/F"], timeout=8)
                try:
                    STATE.http.start()
                except Exception as retry_exc:
                    QMessageBox.warning(self, "HTTP Share", f"Vẫn lỗi: {retry_exc}")
            else:
                QMessageBox.warning(self, "HTTP Share", f"Không bật được: {exc}")
        except Exception as exc:
            QMessageBox.warning(self, "HTTP Share", f"Không bật được: {exc}")
        self.refresh()

    def _toggle_ftp(self, checked):
        try:
            if checked and not STATE.ftp.running:
                STATE.ftp.start()
            elif not checked and STATE.ftp.running:
                STATE.ftp.stop()
        except Exception as exc:
            QMessageBox.warning(self, "FTP Server", f"Không bật được: {exc}")
        self.refresh()

    def _toggle_smb(self, checked):
        ok, message = set_share(checked, STATE.smb_path)
        if ok:
            STATE.smb_running = checked
        if not ok:
            answer = QMessageBox.question(
                self,
                "SMB Server",
                f"{message}\n\nChạy lại ứng dụng với quyền Admin?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer == QMessageBox.Yes:
                self._elevate()
        self.refresh()

    def _toggle_media(self, checked):
        STATE.media_enabled = checked
        STATE.save()
        self.refresh()

    def on_show(self):
        self.refresh()

    def _show_share_qr(self):
        url = f"http://{local_ip()}:{STATE.http.port}"
        try:
            import qrcode
            qr = qrcode.QRCode(border=2, box_size=5)
            qr.add_data(url)
            qr.make(fit=True)
            image = qr.make_image(fill_color="#111827", back_color="white").convert("RGB")
            from io import BytesIO
            buf = BytesIO()
            image.save(buf, format="PNG")
            pix = QPixmap()
            pix.loadFromData(buf.getvalue(), "PNG")
            dialog = QDialog(self)
            dialog.setWindowTitle("QR HTTP Share")
            layout = QVBoxLayout(dialog)
            pic = QLabel()
            pic.setPixmap(pix.scaled(280, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            pic.setAlignment(Qt.AlignCenter)
            layout.addWidget(pic)
            cap = QLabel(url)
            cap.setAlignment(Qt.AlignCenter)
            cap.setWordWrap(True)
            cap.setStyleSheet("color:#94A3B8; font-size:10px;")
            layout.addWidget(cap)
            dialog.resize(340, 360)
            dialog.exec()
        except Exception as exc:
            QMessageBox.warning(self, "QR", f"Không tạo được QR: {exc}")

    def refresh(self):
        info = STATE.status()
        primary = local_ip()
        others = [
            item["ip"] for item in interface_ips()
            if item["ip"] != primary
        ]
        self.http_card.set_alt_urls([f"http://{ip}:{STATE.http.port}" for ip in others])
        self.ftp_card.set_alt_urls([f"ftp://{ip}:{STATE.ftp.port}" for ip in others])
        self.smb_card.set_alt_urls([f"\\\\{ip}\\PCNetShare" for ip in others])
        self.media_card.set_alt_urls([f"http://{ip}:8080/mediaserver.xml" for ip in others])
        self.ftp_card.set_running(
            info["ftp"], f"Port {STATE.ftp.port} • {_ftp_clients()} clients"
        )
        self.http_card.set_running(
            info["http"], f"Port {STATE.http.port} • {STATE.http.hits} hits"
        )
        self.smb_card.set_running(
            info["smb"], f"Windows net share • {STATE.smb_path}"
        )
        self.media_card.set_running(info["media"], "UPnP ContentDirectory:1")
        if hasattr(self, "share_status"):
            self.share_status.setText(
                f"IP: {primary}  |  HTTP:{STATE.http.port} {'ON' if info['http'] else 'OFF'}"
                f"  •  FTP:{STATE.ftp.port} {'ON' if info['ftp'] else 'OFF'}"
                f"  •  SMB {'ON' if info['smb'] else 'OFF'}"
                f"  •  Media {'ON' if info['media'] else 'OFF'}"
            )
