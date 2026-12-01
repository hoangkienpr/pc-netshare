from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QStatusBar, QTextEdit,
    QVBoxLayout, QWidget,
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
from ..services.system import CONFIG_DIR, STATE
from ..services import updater
from .command_palette import CommandPalette
from .widgets import GlowLabel, IconCircle, SidebarButton


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PC NetShare — Python Edition")
        self.resize(1320, 860)
        self.setMinimumSize(1080, 700)

        central = QWidget()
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

        search = QLineEdit()
        search.setReadOnly(True)
        search.setPlaceholderText("⌕   Tìm tool, server hoặc lệnh nhanh…")
        search.setMaximumWidth(420)
        search.setStyleSheet("QLineEdit { background:#111827; border-radius:12px; padding:9px 14px; }")
        top_layout.addWidget(search)

        notify = QPushButton("🔔")
        notify.setFixedWidth(36)
        notify.setToolTip("Lịch sử thông báo")
        notify.clicked.connect(self._show_toasts)
        top_layout.addWidget(notify)

        self.update_btn = QPushButton("⬆ Cập nhật")
        self.update_btn.setStyleSheet(
            "QPushButton{background:#302812;color:#FBBF24;border:1px solid #7A6322;"
            "border-radius:8px;padding:6px 10px;font-size:11px;font-weight:700;}"
        )
        self.update_btn.clicked.connect(self._apply_update)
        self.update_btn.setVisible(False)
        top_layout.addWidget(self.update_btn)

        log_btn = QPushButton("📄 Log")
        log_btn.setToolTip("Xem error_py.log")
        log_btn.clicked.connect(self._show_log)
        top_layout.addWidget(log_btn)

        top_layout.addStretch(1)
        self.top_ip = QLabel("")
        self.top_ip.setObjectName("muted")
        top_layout.addWidget(self.top_ip)
        self.top_dot = QLabel("●")
        self.top_dot.setStyleSheet("color:#39FF14; font-size:16px;")
        top_layout.addWidget(self.top_dot)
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
            ("◎", "Network Tools", NetworkPage()),
            ("▩", "QR Tools", QrPage()),
            ("⇄", "Clients", ClientsPage()),
            ("▧", "File Manager", FileManagerPage()),
            ("▨", "Media Studio", MediaStudioPage()),
            ("▤", "ADB WiFi", AdbPage()),
            ("◉", "Screen Cast", CastPage()),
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
        self.setStatusBar(self.status)
        self.status_label = QLabel("")
        self.status.addWidget(self.status_label)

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
            ("🔔 Lịch sử thông báo", self._show_toasts),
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

    def closeEvent(self, event):
        """Dừng mọi QThread nền trước khi phá hủy widget.

        PySide6 crash (`QThread destroyed while thread is still running`,
        mã 0xC0000409) nếu người dùng đóng app khi còn thread đang chạy
        (TTS, tải file, ping monitor, traffic chart...).
        """
        from ..pages.media_job import _shutdown_running_jobs

        _shutdown_running_jobs()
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

        status_text = (
            f"● Backend {'Online' if info['http'] or info['smb'] else 'Ready'}   "
            f"•   IP LAN: {info['ip']}   •   {info['httpUrl']}   •   "
            f"{'Quyền Admin' if admin else 'Quyền thường'}"
        )
        if self.status_label.text() != status_text:
            self.status_label.setText(status_text)
