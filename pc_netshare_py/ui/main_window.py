import os
import subprocess
import sys
from ctypes import wintypes

from PySide6.QtCore import Qt, QTimer, QPoint, QRect
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QIcon, QAction
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QStatusBar, QTextEdit,
    QVBoxLayout, QWidget, QSizePolicy, QSystemTrayIcon, QMenu, QApplication,
)

import json
from pathlib import Path

from ..pages.clients import ClientsPage
from ..pages.adbpage import AdbPage
from ..pages.castpage import CastPage
from ..pages.dashboard import DashboardPage
from ..pages.filemanager import FileManagerPage
from ..pages.mediastudio import MediaStudioPage
from ..pages.media import MediaPage
from ..pages.network import NetworkPage
from ..pages.qr import QrPage
from ..pages.servers import ServersPage
from ..pages.tweaks import TweaksPage
from ..pages.settingspage import SettingsPage
from ..services.system import CONFIG_DIR, STATE
from ..services import updater
from .command_palette import CommandPalette
from .widgets import GlowLabel, IconCircle, SidebarButton


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.resize(1320, 860)
        self.setMinimumSize(1080, 700)
        self._drag_pos = None
        self._resize_margin = 6
        self._really_quit = False
        self._tray = None

        central = QWidget()
        central.setObjectName("centralRoot")
        central.setStyleSheet("#centralRoot { background: #0B1220; border: 1px solid #24304A; }")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------------------------------------------------- top bar
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(66)
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(20, 0, 20, 0)

        brand = QLabel("PC NetShare")
        brand.setObjectName("brand")
        top_layout.addWidget(brand)
        badge = QLabel("PYTHON EDITION")
        badge.setObjectName("brandSub")
        top_layout.addWidget(badge)
        top_layout.addSpacing(28)

        self.update_btn = QPushButton("⬆ Cập nhật")
        self.update_btn.setStyleSheet(
            "QPushButton{background:#302812;color:#FBBF24;border:1px solid #7A6322;"
            "border-radius:8px;padding:6px 10px;font-size:11px;font-weight:700;}"
        )
        self.update_btn.clicked.connect(self._apply_update)
        self.update_btn.setVisible(False)
        top_layout.addWidget(self.update_btn)

        top_layout.addStretch(1)
        self.top_ip = QLabel("")
        self.top_ip.setObjectName("muted")
        top_layout.addWidget(self.top_ip)
        self.top_dot = QLabel("●")
        self.top_dot.setStyleSheet("color:#39FF14; font-size:16px;")
        top_layout.addWidget(self.top_dot)
        top_layout.addSpacing(10)

        winbtn_style = """
            QPushButton { background: transparent; color: #C4CDDF; border: none; border-radius: 8px; font-size: 14px; font-weight: 700; }
            QPushButton:hover { background: #1B2438; color: #FFFFFF; }
        """
        self.btn_min = QPushButton("—")
        self.btn_min.setFixedSize(36, 30)
        self.btn_min.setStyleSheet(winbtn_style)
        self.btn_min.clicked.connect(self.showMinimized)
        top_layout.addWidget(self.btn_min)
        self.btn_max = QPushButton("□")
        self.btn_max.setFixedSize(36, 30)
        self.btn_max.setStyleSheet(winbtn_style)
        self.btn_max.clicked.connect(self._toggle_max_restore)
        top_layout.addWidget(self.btn_max)
        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(36, 30)
        self.btn_close.setStyleSheet(winbtn_style + "QPushButton:hover { background:#7A1F2B; color:#FFFFFF; }")
        self.btn_close.clicked.connect(self.close)
        top_layout.addWidget(self.btn_close)

        self.topbar = top
        root.addWidget(top)

        # ---------------------------------------------------------- body
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 18, 16, 16)
        side_layout.setSpacing(5)

        logo_row = QHBoxLayout()
        logo_row.addWidget(IconCircle("◈", "green", 40))
        logo_text = QVBoxLayout()
        name = QLabel("PC NetShare")
        name.setObjectName("brand")
        version = QLabel("control center v2.0")
        version.setObjectName("brandSub")
        logo_text.addWidget(name)
        logo_text.addWidget(version)
        logo_row.addLayout(logo_text)
        side_layout.addLayout(logo_row)
        side_layout.addSpacing(20)

        cap = QLabel("ĐIỀU KHIỂN")
        cap.setObjectName("brandSub")
        side_layout.addWidget(cap)

        self.stack = QStackedWidget()
        self.nav_buttons = []
        self.page_labels = []
        pages = [
            ("▦", "Dashboard", DashboardPage()),
            ("▤", "Servers", ServersPage()),
            ("▥", "Network Tools", NetworkPage()),
            ("▩", "QR Tools", QrPage()),
            ("⇄", "Clients", ClientsPage()),
            ("▧", "File Manager", FileManagerPage()),
            ("▨", "Media Studio", MediaStudioPage()),
            ("▤", "ADB WiFi", AdbPage()),
            ("◉", "Screen Cast", CastPage()),
            ("▣", "Windows Tweaks", TweaksPage()),
            ("▢", "Cài đặt", SettingsPage()),
        ]
        for index, (icon, label, page) in enumerate(pages):
            button = SidebarButton(icon, label)
            button.clicked.connect(lambda _, i=index: self.select(i))
            side_layout.addWidget(button)
            self.nav_buttons.append(button)
            self.stack.addWidget(page)
            self.page_labels.append(label)

        side_layout.addStretch(1)
        cap2 = QLabel("TRẠNG THÁI")
        cap2.setObjectName("brandSub")
        side_layout.addWidget(cap2)
        self.side_admin = GlowLabel("")
        side_layout.addWidget(self.side_admin)
        self.side_status = QLabel("")
        self.side_status.setObjectName("muted")
        side_layout.addWidget(self.side_status)

        content = QFrame()
        content.setObjectName("content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.addWidget(self.stack)

        body.addWidget(sidebar)
        body.addSpacing(12)
        body.addWidget(content)
        body.setContentsMargins(12, 12, 12, 8)
        root.addLayout(body)

        self.status = QStatusBar()
        self.status.setStyleSheet("QStatusBar{background:#0F1626;border-top:1px solid #24304A;} QStatusBar::item{border:none;}")
        self.setStatusBar(self.status)

        def _mk_footer_btn(text, tip, slot):
            b = QPushButton(text)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.setStyleSheet("QPushButton{background:transparent;color:#A9B4C9;border:none;padding:2px 8px;font-size:11px;} QPushButton:hover{color:#FFFFFF;background:#182134;border-radius:6px;}")
            b.clicked.connect(slot)
            return b

        self.ft_http = _mk_footer_btn("HTTP: ●", "Mở tab Servers", lambda: self._goto_page("Servers"))
        self.ft_ftp = _mk_footer_btn("FTP: ●", "Mở tab Servers", lambda: self._goto_page("Servers"))
        self.ft_smb = _mk_footer_btn("SMB: ●", "Mở tab Servers", lambda: self._goto_page("Servers"))
        self.ft_adb = _mk_footer_btn("ADB: ●", "Mở tab ADB WiFi", lambda: self._goto_page("ADB WiFi"))
        self.ft_cast = _mk_footer_btn("Cast: ●", "Mở tab Screen Cast", lambda: self._goto_page("Screen Cast"))
        self.ft_clients = _mk_footer_btn("Clients: 0", "Mở tab Clients", lambda: self._goto_page("Clients"))
        self.ft_ip = QLabel("IP: -")
        self.ft_ip.setStyleSheet("color:#A9B4C9;padding:2px 8px;font-size:11px;")
        for w in (self.ft_http, self.ft_ftp, self.ft_smb, self.ft_adb, self.ft_cast, self.ft_clients):
            self.status.addWidget(w)
        self.status.addPermanentWidget(self.ft_ip)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_status)
        self.timer.start(2000)
        self.select(0)
        self._refresh_status()
        self._setup_shortcuts()
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self._check_update)
        self._update_timer.start(180000)
        QTimer.singleShot(3000, self._check_update)
        self._setup_tray()

    def _check_update(self):
        try:
            from ..services import updater
            info = updater.check_update()
        except Exception:
            return
        if not info:
            return
        self._pending_update = info
        self.update_btn.setVisible(True)
        from ..pages.studio_tools import show_toast
        show_toast("Co ban moi v" + str(info["version"]) + " - bam ^ Cap nhat")

    def _apply_update(self):
        info = getattr(self, "_pending_update", None)
        if not info:
            return
        if QMessageBox.question(
            self, "Cap nhat", "Cai ban v" + str(info["version"]) + " va khoi dong lai?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        ) != QMessageBox.Yes:
            return
        try:
            from ..services import updater
            path = updater.apply_update(info)
        except Exception as exc:
            QMessageBox.warning(self, "Loi", str(exc))
            return
        os.execv(path, [path])

    def _show_log(self):
        path = Path("error_py.log")
        if not path.exists():
            path = CONFIG_DIR / "error_py.log"
        text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else "Khong co log."
        dialog = QDialog(self)
        dialog.setWindowTitle("Crash / error log")
        dialog.resize(760, 520)
        layout = QVBoxLayout(dialog)
        edit = QTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        layout.addWidget(edit)
        row = QHBoxLayout()
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.clipboard().setText(text))
        row.addWidget(copy)
        clear = QPushButton("Don log")
        clear.clicked.connect(lambda: (path.write_text("", encoding="utf-8") if path.exists() else None, edit.setPlainText("")))
        row.addWidget(clear)
        close = QPushButton("Dong")
        close.clicked.connect(dialog.close)
        row.addWidget(close)
        row.addStretch(1)
        layout.addLayout(row)
        dialog.exec()

        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self._check_update)
        self._update_timer.start(180000)
        QTimer.singleShot(3000, self._check_update)

    def _check_update(self):
        try:
            from ..services import updater
            info = updater.check_update()
        except Exception:
            return
        if not info:
            return
        self._pending_update = info
        self.update_btn.setVisible(True)
        from ..pages.studio_tools import show_toast
        show_toast("Co ban moi v" + str(info["version"]) + " - bam ^ Cap nhat")

    def _apply_update(self):
        info = getattr(self, "_pending_update", None)
        if not info:
            return
        if QMessageBox.question(
            self, "Cap nhat", "Cai ban v" + str(info["version"]) + " va khoi dong lai?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        ) != QMessageBox.Yes:
            return
        try:
            from ..services import updater
            path = updater.apply_update(info)
        except Exception as exc:
            QMessageBox.warning(self, "Loi", str(exc))
            return
        os.execv(path, [path])

    def _show_log(self):
        path = Path("error_py.log")
        if not path.exists():
            path = CONFIG_DIR / "error_py.log"
        text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else "Khong co log."
        dialog = QDialog(self)
        dialog.setWindowTitle("Crash / error log")
        dialog.resize(760, 520)
        layout = QVBoxLayout(dialog)
        edit = QTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        layout.addWidget(edit)
        row = QHBoxLayout()
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.clipboard().setText(text))
        row.addWidget(copy)
        clear = QPushButton("Don log")
        clear.clicked.connect(lambda: (path.write_text("", encoding="utf-8") if path.exists() else None, edit.setPlainText("")))
        row.addWidget(clear)
        close = QPushButton("Dong")
        close.clicked.connect(dialog.close)
        row.addWidget(close)
        row.addStretch(1)
        layout.addLayout(row)
        dialog.exec()


    def _setup_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+K"), self, self._open_palette)
        for index in range(min(9, self.stack.count())):
            QShortcut(
                QKeySequence(f"Ctrl+{index + 1}"), self,
                lambda _, idx=index: self.select(idx),
            )
        QShortcut(QKeySequence("F5"), self, self._refresh_current)
        self.setAcceptDrops(True)
        central = self.centralWidget()
        if central is not None:
            central.setAcceptDrops(True)

    def _refresh_current(self):
        page = self.stack.currentWidget()
        if page is None:
            return
        for name in ("on_show", "refresh", "refresh_status"):
            method = getattr(page, name, None)
            if callable(method):
                method()
                break
        self._refresh_status()

    def _page_by_label(self, label):
        for index, name in enumerate(self.page_labels):
            if name == label:
                return self.stack.widget(index), index
        return None, -1

    def _open_palette(self):
        commands = []
        for index, label in enumerate(self.page_labels):
            commands.append((f"➜ Đi tới {label}", lambda _, idx=index: self.select(idx)))
        commands += [
            ("💾 Export cài đặt", self._export_settings),
            ("📂 Import cài đặt", self._import_settings),
        ]
        adb, adb_index = self._page_by_label("ADB WiFi")
        if adb is not None:
            commands += [
                ("📱 Quét thiết bị ADB WiFi",
                 lambda: (self.select(adb_index), adb.scan_devices())),
                ("💾 Backup APK từ điện thoại",
                 lambda: (self.select(adb_index), adb.backup_apks())),
            ]
        cast, cast_index = self._page_by_label("Screen Cast")
        if cast is not None:
            commands += [
                ("▶ Bật/Tắt Screen Cast receiver",
                 lambda: (self.select(cast_index), cast.toggle_receiver())),
                ("📤 Cast file từ PC",
                 lambda: (self.select(cast_index), cast._cast_local_file())),
            ]
        twpage, tw_index = self._page_by_label("Windows Tweaks")
        if twpage is not None:
            commands += [
                ("🛡 Tạo Restore Point", lambda: (self.select(tw_index), twpage._restore_point())),
                ("↩ Undo tweak gần nhất", lambda: (self.select(tw_index), twpage._undo_last())),
                ("🧹 Preview dọn dẹp", lambda: (self.select(tw_index), twpage._cleanup_preview())),
                ("📤 Export diagnostics", lambda: (self.select(tw_index), twpage._export_diagnostics())),
                ("🔄 Refresh Windows Tweaks", lambda: (self.select(tw_index), twpage.refresh_all())),
                ("🧰 Mở tab Startup Tweaks", lambda: (self.select(tw_index), twpage.tabs.setCurrentIndex(1), twpage._load_startup())),
                ("🧰 Mở tab Services Tweaks", lambda: (self.select(tw_index), twpage.tabs.setCurrentIndex(2), twpage._load_services())),
                ("📜 Mở lịch sử Tweaks", lambda: (self.select(tw_index), twpage.tabs.setCurrentIndex(3), twpage._load_history())),
            ]
        commands += [
            ("📄 Mở app.log", self._open_app_log),
            ("⬆ Kiểm tra cập nhật GitHub", self._check_update_manual),
            ("🧪 Chạy smoke check", self._run_smoke_check),
        ]
        dialog = CommandPalette(commands, self)
        dialog.exec()

    def _show_toasts(self):
        from ..pages.studio_tools import TOAST_HISTORY

        dialog = QDialog(self)
        dialog.setWindowTitle("Lịch sử thông báo")
        dialog.resize(560, 420)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        for stamp, message, color in TOAST_HISTORY:
            item = QListWidgetItem(f"[{stamp}] {message}")
            item.setForeground(QColor(color))
            listing.addItem(item)
        layout.addWidget(listing)
        clear = QPushButton("Xóa lịch sử")
        clear.clicked.connect(lambda: (TOAST_HISTORY.clear(), listing.clear()))
        layout.addWidget(clear)
        dialog.exec()


    def _open_app_log(self):
        try:
            from ..services.app_log import LOG_FILE
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            LOG_FILE.touch(exist_ok=True)
            os.startfile(str(LOG_FILE))
        except Exception as e:
            QMessageBox.warning(self, "Log", str(e))

    def _check_update_manual(self):
        import json as _json, urllib.request, urllib.error, webbrowser
        release_url = "https://github.com/hoangkienpr/pc-netshare/releases/latest"
        api_url = "https://api.github.com/repos/hoangkienpr/pc-netshare/releases/latest"
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "PCNetShare"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = _json.loads(r.read().decode("utf-8", errors="replace"))
            tag = data.get("tag_name", "")
            url = data.get("html_url", release_url)
            if QMessageBox.question(self, "Cập nhật", f"Release mới nhất: {tag}\n{url}\n\nMở trang release?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                webbrowser.open(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                msg = "Repo đang ở chế độ riêng tư hoặc API không công khai."
            else:
                msg = f"HTTP {e.code}"
            if QMessageBox.question(self, "Cập nhật", f"Không kiểm tra qua API được: {msg}\n\nMở trang Release trong trình duyệt?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                webbrowser.open(release_url)
        except Exception as e:
            QMessageBox.warning(self, "Cập nhật", f"Không kiểm tra được: {e}")

    def _run_smoke_check(self):
        try:
            script = Path(__file__).resolve().parents[2] / "smoke_check.py"
            if not script.exists():
                QMessageBox.warning(self, "Smoke check", f"Không tìm thấy {script}")
                return
            subprocess.Popen([sys.executable, str(script)], cwd=str(script.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            QMessageBox.information(self, "Smoke check", "Đã chạy smoke_check.py ở nền.")
        except Exception as e:
            QMessageBox.warning(self, "Smoke check", str(e))

    def _export_settings(self):
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(
            self, "Export cài đặt", "pcnetshare_settings.json", "JSON (*.json)"
        )
        if not path:
            return
        data = {}
        for file in sorted(CONFIG_DIR.glob("*.json")):
            try:
                data[file.name] = json.loads(file.read_text(encoding="utf-8"))
            except Exception:
                pass
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        from ..pages.studio_tools import show_toast
        show_toast("Đã export cài đặt")

    def _import_settings(self):
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self, "Import cài đặt", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            QMessageBox.warning(self, "Lỗi", str(exc))
            return
        for name, value in data.items():
            if not name.endswith(".json"):
                continue
            (CONFIG_DIR / name).write_text(
                json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        from ..pages.studio_tools import show_toast
        show_toast("Đã import cài đặt — khởi động lại app để áp dụng")

    def _toggle_max_restore(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_max_icon()

    def _update_max_icon(self):
        if hasattr(self, "btn_max"):
            self.btn_max.setText("❐" if self.isMaximized() else "□")

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self._update_max_icon()
            if self.isMaximized():
                screen = self.screen()
                if screen:
                    self.setGeometry(screen.availableGeometry())
            self._drag_pos = None

    def _titlebar_hit(self, pos):
        tb = getattr(self, "topbar", None)
        if tb is None:
            return False
        if not tb.geometry().contains(pos):
            return False
        child = self.childAt(pos)
        # don't drag when clicking interactive controls
        while child is not None and child is not tb:
            if isinstance(child, (QPushButton, QLineEdit, QListWidget)):
                return False
            child = child.parentWidget()
        return True

    def mousePressEvent(self, event):
        if os.name != "nt":
            if event.button() == Qt.LeftButton and self._titlebar_hit(event.position().toPoint()):
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if os.name != "nt":
            if event.buttons() & Qt.LeftButton and self._drag_pos and not self.isMaximized():
                self.move(event.globalPosition().toPoint() - self._drag_pos)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if os.name != "nt":
            if event.button() == Qt.LeftButton and self._titlebar_hit(event.position().toPoint()):
                self._toggle_max_restore()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def nativeEvent(self, eventType, message):
        # Windows resize edges + snap for frameless window
        if os.name == "nt":
            try:
                if eventType in ("windows_generic_MSG", "windows_dispatcher_MSG"):
                    import ctypes
                    msg = wintypes.MSG.from_address(int(message))
                    WM_NCHITTEST = 0x0084
                    if msg.message == WM_NCHITTEST:
                        x = ctypes.c_short(msg.lParam & 0xFFFF).value
                        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                        pt = self.mapFromGlobal(QPoint(x, y))
                        w, h = self.width(), self.height()
                        m = self._resize_margin
                        if not self.isMaximized():
                            left = pt.x() < m
                            right = pt.x() >= w - m
                            top = pt.y() < m
                            bottom = pt.y() >= h - m
                            if top and left: return True, 13  # HTTOPLEFT
                            if top and right: return True, 14  # HTTOPRIGHT
                            if bottom and left: return True, 16  # HTBOTTOMLEFT
                            if bottom and right: return True, 17  # HTBOTTOMRIGHT
                            if left: return True, 10  # HTLEFT
                            if right: return True, 11  # HTRIGHT
                            if top: return True, 12  # HTTOP
                            if bottom: return True, 15  # HTBOTTOM
                        if self._titlebar_hit(pt):
                            # HTCAPTION enables native drag + Windows snap
                            child = self.childAt(pt)
                            while child is not None and child is not getattr(self, "topbar", None):
                                if isinstance(child, (QPushButton, QLineEdit, QListWidget)):
                                    break
                                child = child.parentWidget()
                            else:
                                return True, 2  # HTCAPTION
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    # ---------------- system tray ----------------
    def _ui_settings_path(self):
        return CONFIG_DIR / "ui_settings.json"

    def _load_ui_settings(self):
        try:
            return json.loads(self._ui_settings_path().read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_ui_settings(self, data):
        try:
            self._ui_settings_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _minimize_to_tray_enabled(self):
        return bool(self._load_ui_settings().get("minimize_to_tray", True))

    def _set_minimize_to_tray(self, enabled):
        data = self._load_ui_settings()
        data["minimize_to_tray"] = bool(enabled)
        self._save_ui_settings(data)

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.windowIcon()
        if icon.isNull():
            icon = QApplication.instance().windowIcon()
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("PC NetShare")
        menu = QMenu(self)

        act_show = QAction("Mở PC NetShare", self)
        act_show.triggered.connect(self._tray_show)
        menu.addAction(act_show)
        menu.addSeparator()

        self._tray_act_http = QAction("HTTP server", self, checkable=True)
        self._tray_act_http.triggered.connect(self._tray_toggle_http)
        menu.addAction(self._tray_act_http)
        self._tray_act_ftp = QAction("FTP server", self, checkable=True)
        self._tray_act_ftp.triggered.connect(self._tray_toggle_ftp)
        menu.addAction(self._tray_act_ftp)
        self._tray_act_smb = QAction("SMB share", self, checkable=True)
        self._tray_act_smb.triggered.connect(self._tray_toggle_smb)
        menu.addAction(self._tray_act_smb)
        self._tray_act_cast = QAction("Cast receiver", self, checkable=True)
        self._tray_act_cast.triggered.connect(self._tray_toggle_cast)
        menu.addAction(self._tray_act_cast)
        menu.addSeparator()

        self._tray_act_min = QAction("Thu nhỏ vào tray khi đóng", self, checkable=True)
        self._tray_act_min.setChecked(self._minimize_to_tray_enabled())
        self._tray_act_min.toggled.connect(self._set_minimize_to_tray)
        menu.addAction(self._tray_act_min)
        menu.addSeparator()

        act_quit = QAction("Thoát hẳn", self)
        act_quit.triggered.connect(self._quit_from_tray)
        menu.addAction(act_quit)

        menu.aboutToShow.connect(self._sync_tray_actions)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        tray.show()
        self._tray = tray

    def _tray_show(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self._tray_show()

    def _sync_tray_actions(self):
        try:
            st = STATE.status()
            self._tray_act_http.setChecked(bool(st.get("http")))
            self._tray_act_ftp.setChecked(bool(st.get("ftp")))
            self._tray_act_smb.setChecked(bool(st.get("smb")))
        except Exception:
            pass
        try:
            from ..services.cast_service import CAST
            self._tray_act_cast.setChecked(bool(getattr(CAST, "started", False)))
        except Exception:
            pass
        if hasattr(self, "_tray_act_min"):
            self._tray_act_min.setChecked(self._minimize_to_tray_enabled())

    def _tray_toggle_http(self, checked):
        try:
            if checked:
                STATE.http.start()
            else:
                STATE.http.stop()
        except Exception:
            pass
        self._refresh_status()

    def _tray_toggle_ftp(self, checked):
        try:
            if checked:
                STATE.ftp.start()
            else:
                STATE.ftp.stop()
        except Exception:
            pass
        self._refresh_status()

    def _tray_toggle_smb(self, checked):
        try:
            if checked:
                if hasattr(STATE, "start_smb"):
                    STATE.start_smb()
                elif hasattr(STATE, "smb_start"):
                    STATE.smb_start()
            else:
                if hasattr(STATE, "stop_smb"):
                    STATE.stop_smb()
                elif hasattr(STATE, "smb_stop"):
                    STATE.smb_stop()
        except Exception:
            pass
        self._refresh_status()

    def _tray_toggle_cast(self, checked):
        try:
            from ..services.cast_service import CAST
            if checked:
                CAST.start()
            else:
                CAST.stop()
        except Exception:
            pass
        self._refresh_status()

    def _quit_from_tray(self):
        self._really_quit = True
        self.close()

    def closeEvent(self, event):
        """Dừng mọi QThread nền trước khi phá hủy widget.

        PySide6 crash (`QThread destroyed while thread is still running`,
        mã 0xC0000409) nếu người dùng đóng app khi còn thread đang chạy
        (TTS, tải file, ping monitor, traffic chart...).
        """
        if not self._really_quit and self._minimize_to_tray_enabled() and getattr(self, "_tray", None) is not None:
            event.ignore()
            self.hide()
            try:
                self._tray.showMessage("PC NetShare", "Ứng dụng vẫn đang chạy trong khay hệ thống.", QSystemTrayIcon.MessageIcon.Information, 2000)
            except Exception:
                pass
            return

        from ..pages.media_job import _shutdown_running_jobs

        _shutdown_running_jobs()
        try:
            if getattr(self, "_tray", None) is not None:
                self._tray.hide()
        except Exception:
            pass
        super().closeEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        from ..pages.studio_tools import show_toast

        urls = event.mimeData().urls()
        if not urls:
            return
        path = urls[0].toLocalFile()
        if not path:
            return
        page = self.stack.currentWidget()
        if hasattr(page, "load_source"):
            page.load_source(path)
            show_toast("Đã nạp file vào editor")
            return
        show_toast("Kéo file vào tab Media Studio để nạp vào editor", "#FBBF24")

    def select(self, index):
        for i, button in enumerate(self.nav_buttons):
            button.set_active(i == index)
        self.stack.setCurrentIndex(index)
        page = self.stack.widget(index)
        if page is not None and hasattr(page, "on_show"):
            page.on_show()

    def _goto_page(self, label):
        for i, name in enumerate(self.page_labels):
            if name == label:
                self.select(i)
                return

    def _refresh_status(self):
        info = STATE.status()
        admin = info["admin"]

        # Chỉ đổi widget khi giá trị thay đổi: tránh repaint/layout liên tục.
        admin_text = "● ADMIN" if admin else ""
        if self.side_admin.text() != admin_text:
            self.side_admin.setText(admin_text)
            self.side_admin.setVisible(admin)
        if self.top_ip.text() != info["ip"]:
            self.top_ip.setText(info["ip"])

        dot_color = "#39FF14" if admin else "#FFC857"
        if getattr(self, "_dot_color", None) != dot_color:
            self._dot_color = dot_color
            self.top_dot.setStyleSheet(f"color:{dot_color}; font-size:16px;")

        side_text = (
            f"{'Admin' if admin else 'User'} • "
            f"{'Online' if info['http'] else 'Ready'}"
        )
        if self.side_status.text() != side_text:
            self.side_status.setText(side_text)

        # Footer status
        def _set_btn(btn, name, ok, extra=""):
            color = "#39FF14" if ok else "#FF8B98"
            txt = f"{name}: {'●' if ok else '○'}{extra}"
            if btn.text() != txt:
                btn.setText(txt)
            style = f"QPushButton{{background:transparent;color:{color};border:none;padding:2px 8px;font-size:11px;}} QPushButton:hover{{color:#FFFFFF;background:#182134;border-radius:6px;}}"
            if btn.styleSheet() != style:
                btn.setStyleSheet(style)

        _set_btn(self.ft_http, "HTTP", bool(info.get("http")))
        _set_btn(self.ft_ftp, "FTP", bool(info.get("ftp")))
        _set_btn(self.ft_smb, "SMB", bool(info.get("smb")))

        # ADB (cheap: read cached devices from adb page)
        adb_ok = False
        try:
            adb_page = None
            for i, name in enumerate(self.page_labels):
                if name == "ADB WiFi":
                    adb_page = self.stack.widget(i)
                    break
            devs = getattr(adb_page, "devices", None) if adb_page else None
            if isinstance(devs, list):
                adb_ok = any(str(d.get("state", "")).lower() == "device" for d in devs)
        except Exception:
            pass
        _set_btn(self.ft_adb, "ADB", adb_ok)

        # Cast
        cast_ok = False
        cast_clients = 0
        try:
            from ..services.cast_service import CAST
            cast_ok = bool(getattr(CAST, "started", False))
            cast_clients = int(getattr(CAST, "clients", 0) or 0)
        except Exception:
            pass
        _set_btn(self.ft_cast, "Cast", cast_ok, f" {cast_clients}" if cast_ok and cast_clients else "")

        # Clients count (FTP+Cast best-effort)
        ftp_clients = 0
        try:
            srv = getattr(STATE.ftp, "_server", None)
            if srv is not None and hasattr(srv, "ip_map"):
                ftp_clients = len(getattr(srv, "ip_map") or {})
        except Exception:
            pass
        total_clients = ftp_clients + cast_clients
        c_txt = f"Clients: {total_clients}"
        if self.ft_clients.text() != c_txt:
            self.ft_clients.setText(c_txt)

        ip_txt = f"IP: {info.get('ip', '-')}"
        if self.ft_ip.text() != ip_txt:
            self.ft_ip.setText(ip_txt)
