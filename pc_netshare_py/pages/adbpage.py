"""ADB WiFi — giao diện port từ adb_tools_panel.dart."""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
    QScrollArea, QStackedWidget, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from ..services.android_adb import ADB
from .media_job import MediaJob
from .studio_tools import show_toast

REMOTE_COMMANDS = [
    [("WiFi ON", "svc wifi enable"), ("WiFi OFF", "svc wifi disable"), ("", ""),
     ("Data OFF", "svc data disable"), ("Data ON", "svc data enable")],
    [("Thông báo", "cmd statusbar expand-notifications"), ("", ""),
     ("Cuộn lên", "input swipe 540 400 540 1400 500"), ("", ""),
     ("Cài đặt nhanh", "cmd statusbar expand-settings")],
    [("", ""), ("", ""), ("UP", "input keyevent 19"), ("", ""), ("", "")],
    [("Vuốt trái", "input swipe 900 900 200 900 400"), ("LEFT", "input keyevent 21"),
     ("OK", "input keyevent 66"), ("RIGHT", "input keyevent 22"),
     ("Vuốt phải", "input swipe 200 900 900 900 400")],
    [("", ""), ("", ""), ("DOWN", "input keyevent 20"), ("", ""), ("", "")],
    [("", ""), ("", ""), ("Cuộn xuống", "input swipe 540 1400 540 400 500"), ("", ""), ("", "")],
    [("Sleep", "input keyevent 223"), ("Recent", "input keyevent 187"),
     ("Home", "input keyevent 3"), ("Back", "input keyevent 4"),
     ("Wake", "input keyevent 224")],
    [("Tap $V,$V", "input tap 540 960"), ("Gõ chữ $V", "input text $V"),
     ("Key $V", "input keyevent $V"), ("Mở URL $V", "am start -a android.intent.action.VIEW -d \"$V\""),
     ("Power", "input keyevent 26")],
]

TUNE_COMMANDS = [
    ("DPI reset", "wm density reset"), ("Size reset", "wm size reset"),
    ("Brightness auto", "settings put system screen_brightness_mode 1"),
    ("Brightness manual", "settings put system screen_brightness_mode 0"),
    ("Brightness $V", "settings put system screen_brightness $V"),
    ("Font scale $V", "settings put system font_scale $V"),
    ("DPI $V", "wm density $V"), ("Size $V", "wm size $V"),
    ("Animation OFF", "settings put global window_animation_scale 0;settings put global transition_animation_scale 0;settings put global animator_duration_scale 0"),
    ("Animation ON", "settings put global window_animation_scale 1;settings put global transition_animation_scale 1;settings put global animator_duration_scale 1"),
    ("Show touches ON", "settings put system show_touches 1"),
    ("Show touches OFF", "settings put system show_touches 0"),
    ("Pointer ON", "settings put system pointer_location 1"),
    ("Pointer OFF", "settings put system pointer_location 0"),
    ("Stay awake ON", "settings put global stay_on_while_plugged_in 7"),
    ("Stay awake OFF", "settings put global stay_on_while_plugged_in 0"),
    ("Location ON", "settings put secure location_mode 3"),
    ("Location OFF", "settings put secure location_mode 0"),
]

SYSTEMUI_COMMANDS = [
    ("Night ON", "cmd uimode night yes"), ("Night OFF", "cmd uimode night no"),
    ("Night AUTO", "cmd uimode night auto"),
    ("Night display ON", "settings put secure night_display_activated 1"),
    ("Night display OFF", "settings put secure night_display_activated 0"),
    ("Battery % ON", "settings put system status_bar_show_battery_percent 1"),
    ("Battery % OFF", "settings put system status_bar_show_battery_percent 0"),
    ("DPI 320", "wm density 320"), ("DPI 360", "wm density 360"),
    ("DPI 400", "wm density 400"), ("DPI 420", "wm density 420"),
    ("DPI 480", "wm density 480"), ("DPI reset", "wm density reset"),
    ("Font 0.85", "settings put system font_scale 0.85"),
    ("Font 1.0", "settings put system font_scale 1.0"),
    ("Font 1.15", "settings put system font_scale 1.15"),
    ("Font 1.3", "settings put system font_scale 1.3"),
    ("Status collapse", "cmd statusbar collapse"),
    ("Immersive ON", "settings put global policy_control immersive.full=*"),
    ("Immersive OFF", "settings put global policy_control null"),
    ("Nav keys OFF", "settings put secure system_navigation_keys_enabled 0"),
    ("Nav keys ON", "settings put secure system_navigation_keys_enabled 1"),
]

BATTERY_COMMANDS = [
    ("Doze force", "dumpsys deviceidle force-idle"),
    ("Doze unforce", "dumpsys deviceidle unforce"),
    ("Doze whitelist", "dumpsys deviceidle whitelist"),
    ("Low power ON", "settings put global low_power 1"),
    ("Low power OFF", "settings put global low_power 0"),
    ("Adaptive batt ON", "settings put global adaptive_battery_management_enabled 1"),
    ("Adaptive batt OFF", "settings put global adaptive_battery_management_enabled 0"),
    ("Kill all", "am kill-all"),
    ("Power", "dumpsys power | head -60"),
    ("Battery props", "dumpsys batteryproperties"),
    ("Whitelist +$V", "dumpsys deviceidle whitelist +$V"),
    ("Whitelist -$V", "dumpsys deviceidle whitelist -$V"),
    ("Standby $V", "am set-standby-bucket $V active"),
]

NETWORK_COMMANDS = [
    ("WiFi ON", "svc wifi enable"), ("WiFi OFF", "svc wifi disable"),
    ("Data ON", "svc data enable"), ("Data OFF", "svc data disable"),
    ("Proxy OFF", "settings put global http_proxy :0"),
    ("Private DNS OFF", "settings put global private_dns_mode off"),
    ("IP addr", "ip addr"), ("WiFi info", "dumpsys wifi | head -40"),
    ("Net info", "echo === IP ===; ip addr; echo === ROUTE ===; ip route"),
    ("Proxy $V", "settings put global http_proxy $V"),
    ("DNS $V", "settings put global private_dns_mode hostname;settings put global private_dns_specifier $V"),
    ("Ping $V", "ping -c 3 $V"),
    ("Airplane ON", "settings put global airplane_mode_on 1;am broadcast -a android.intent.action.AIRPLANE_MODE --ez state true"),
    ("Airplane OFF", "settings put global airplane_mode_on 0;am broadcast -a android.intent.action.AIRPLANE_MODE --ez state false"),
]

DEBLOAT_PREFIXES = [
    "com.miui.", "com.xiaomi.", "com.huawei.", "com.honor.", "com.oppo.",
    "com.coloros.", "com.heytap.", "com.oplus.", "com.vivo.", "com.transsion.",
    "com.tecno.", "com.infinix.", "com.meizu.", "com.baidu.", "com.qihoo.", "com.sogou.",
]
KEEP_PREFIXES = (
    "com.miui.home", "com.miui.packageinstaller", "com.xiaomi.account",
    "com.android.systemui", "com.android.settings", "com.android.launcher", "com.google.",
)

SHELL_COMMANDS = [
    "getprop ro.build.version.release", "getprop ro.build.version.sdk",
    "getprop ro.product.model", "getprop ro.product.brand",
    "getprop ro.product.cpu.abi", "getprop persist.sys.locale",
    "getprop persist.sys.timezone", "getprop ro.serialno", "id",
]

FILE_TOOLS = [
    ("logcat -c", "logcat -c"),
    ("USB devices", "ls /dev/bus/usb"),
    ("Dung lượng", "df -h /sdcard"),
    ("Danh sách Download", "ls -la /sdcard/Download"),
]


class AdbPage(QWidget):
    def __init__(self):
        super().__init__()
        self.serial = ""
        self.devices = []
        self.album: list[str] = []
        self._job = None
        self._last_screen = ""
        self._log_timer = QTimer(self)
        self._log_timer.timeout.connect(self._live_log)
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.refresh_status)
        self._status_timer.start(15000)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)
        root.addWidget(self._build_connect_card())
        body = QHBoxLayout()
        body.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(self._build_quick_card())
        left.addWidget(self._build_screen_card(), 1)
        body.addLayout(left, 3)
        body.addWidget(self._build_output_card(), 2)
        root.addLayout(body, 1)
        self.refresh_status()

    # ---------------- kết nối ----------------
    def _build_connect_card(self):
        card = QFrame()
        card.setObjectName("adbCard")
        card.setStyleSheet("""
            QFrame#adbCard { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel { color:#A9B4C9; font-size:11px; }
            QLabel#muted { color:#8E9AB5; font-size:10px; }
            QLineEdit, QComboBox { background:#0C1220; border:1px solid #2A3349;
                border-radius:8px; padding:6px 9px; color:#E9ECF5; font-size:11px; }
            QPushButton { background:#182134; border:1px solid #2F3B57; border-radius:8px;
                padding:6px 10px; font-size:11px; color:#C4CDDF; }
            QPushButton:hover { border-color:#34D399; color:#34D399; }
            QPushButton#primary { background:#34D399; color:#04140D; border:none; font-weight:700; }
            QPushButton#segment { background:#121B2D; border:1px solid #283650; border-radius:8px;
                padding:6px 12px; font-size:11px; color:#9FB0CC; }
            QPushButton#segment:checked { background:#173B32; border-color:#34D399; color:#34D399; font-weight:700; }
            QFrame#panel { background:#0D1524; border:1px solid #22314A; border-radius:10px; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("ADB WIFI — KẾT NỐI")
        title.setStyleSheet("color:#34D399; font-size:12px; font-weight:700;")
        head.addWidget(title)
        head.addStretch(1)
        self.adb_info = QLabel("Đang kiểm tra adb…")
        self.adb_info.setObjectName("muted")
        head.addWidget(self.adb_info)
        layout.addLayout(head)

        # Thanh thiết bị: luôn hiển thị, tách khỏi form ghép nối.
        dev_row = QHBoxLayout()
        dev_row.setSpacing(6)
        dev_row.addWidget(QLabel("Thiết bị"))
        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        dev_row.addWidget(self.device_combo, 1)
        scan_btn = QPushButton("🔍 Quét")
        scan_btn.setToolTip("Quét thiết bị ADB WiFi (mDNS/LAN)")
        scan_btn.clicked.connect(self.scan_devices)
        dev_row.addWidget(scan_btn)
        disconnect = QPushButton("Ngắt")
        disconnect.clicked.connect(self.disconnect_device)
        dev_row.addWidget(disconnect)
        self.device_meta = QLabel("Chưa có thiết bị")
        self.device_meta.setObjectName("muted")
        dev_row.addWidget(self.device_meta)
        layout.addLayout(dev_row)

        # Đích kết nối dùng chung (kết nối nhanh / ghép đôi thủ công đều dùng IP).
        target_row = QHBoxLayout()
        target_row.setSpacing(6)
        target_row.addWidget(QLabel("IP"))
        self.host = QLineEdit("192.168.1.50")
        self.host.setPlaceholderText("IP điện thoại, vd 192.168.1.50")
        target_row.addWidget(self.host, 2)
        target_row.addWidget(QLabel("Port"))
        self.port = QLineEdit("5555")
        self.port.setMaximumWidth(80)
        self.port.setPlaceholderText("5555")
        target_row.addWidget(self.port)
        connect_btn = QPushButton("→ Kết nối WiFi")
        connect_btn.setObjectName("primary")
        connect_btn.clicked.connect(self.connect_device)
        target_row.addWidget(connect_btn)
        layout.addLayout(target_row)

        # Segmented tabs gọn cho từng luồng.
        seg_row = QHBoxLayout()
        seg_row.setSpacing(6)
        self._adb_segments = QButtonGroup(self)
        self._adb_segments.setExclusive(True)
        segment_defs = [
            ("Kết nối", 0),
            ("Ghép đôi QR", 1),
            ("Ghép đôi thủ công", 2),
            ("Nâng cao", 3),
        ]
        for text, idx in segment_defs:
            btn = QPushButton(text)
            btn.setObjectName("segment")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self._adb_segments.addButton(btn, idx)
            seg_row.addWidget(btn)
            if idx == 0:
                btn.setChecked(True)
        seg_row.addStretch(1)
        layout.addLayout(seg_row)

        self._adb_stack = QStackedWidget()
        self._adb_stack.setContentsMargins(0, 0, 0, 0)
        self._adb_stack.addWidget(self._adb_connect_panel())
        self._adb_stack.addWidget(self._adb_qr_panel())
        self._adb_stack.addWidget(self._adb_manual_pair_panel())
        self._adb_stack.addWidget(self._adb_advanced_panel())
        self._adb_segments.idClicked.connect(self._adb_stack.setCurrentIndex)
        layout.addWidget(self._adb_stack)
        return card

    def _adb_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        lay = QHBoxLayout(panel)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        return panel, lay

    def _adb_connect_panel(self):
        panel, lay = self._adb_panel()
        hint = QLabel("Thiết bị đã ghép đôi: nhập IP + Port ở hàng trên rồi bấm Kết nối WiFi.")
        hint.setObjectName("muted")
        lay.addWidget(hint, 1)
        return panel

    def _adb_qr_panel(self):
        panel, lay = self._adb_panel()
        hint = QLabel(
            "Android 11+: Cài đặt → Tùy chọn nhà phát triển → Gỡ lỗi không dây → "
            "Ghép đôi bằng mã QR. PC sẽ tự tạo QR và tự bắt ghép đôi."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        lay.addWidget(hint, 1)
        btn = QPushButton("🔲 Mở QR ghép đôi")
        btn.setObjectName("primary")
        btn.clicked.connect(self._pair_qr)
        lay.addWidget(btn)
        return panel

    def _adb_manual_pair_panel(self):
        panel, lay = self._adb_panel()
        lay.addWidget(QLabel("Pair port"))
        self.pair_port = QLineEdit("4444")
        self.pair_port.setMaximumWidth(90)
        self.pair_port.setPlaceholderText("4444")
        lay.addWidget(self.pair_port)
        lay.addWidget(QLabel("Mã"))
        self.pair_code = QLineEdit("")
        self.pair_code.setPlaceholderText("Mã ghép đôi 6 số")
        self.pair_code.setMinimumWidth(160)
        lay.addWidget(self.pair_code, 1)
        btn = QPushButton("🔐 Ghép đôi")
        btn.setObjectName("primary")
        btn.clicked.connect(self.pair_device)
        lay.addWidget(btn)
        return panel

    def _adb_advanced_panel(self):
        panel, lay = self._adb_panel()
        hint = QLabel("Tác vụ ít dùng / cần cáp USB hoặc ADB server:")
        hint.setObjectName("muted")
        lay.addWidget(hint)
        for text, callback in (
            ("▶ Start server", lambda: self._simple(ADB.server, "start")),
            ("⏹ Stop server", lambda: self._simple(ADB.server, "stop")),
            ("📱 TCP/IP 5555", lambda: self._simple(ADB.tcpip, 5555)),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            lay.addWidget(button)
        lay.addStretch(1)
        return panel

    def refresh_status(self):
        status = ADB.status()
        if not status.get("success"):
            self.adb_info.setText(status.get("error", "Không tìm thấy adb.exe"))
            return
        self.adb_info.setText(f"{Path(status.get('path','')).name} · {status.get('version','')[:40]}")
        previous = self.serial
        self.devices = status.get("devices") or []
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for device in self.devices:
            label = f"{device['serial']}  ·  {device.get('model') or device.get('state','')}"
            self.device_combo.addItem(label, device["serial"])
        self.device_combo.blockSignals(False)
        if self.devices:
            serials = [item["serial"] for item in self.devices]
            self.serial = previous if previous in serials else serials[0]
            index = serials.index(self.serial)
            self.device_combo.setCurrentIndex(index)
            self.device_meta.setText(
                f"{len(self.devices)} thiết bị · "
                + ", ".join(f"{d['serial']}({d['state']})" for d in self.devices[:3])
            )
        else:
            self.serial = ""
            self.device_meta.setText("Chưa có thiết bị")

    def _device_changed(self, index):
        if 0 <= index < len(self.devices):
            self.serial = self.devices[index]["serial"]
            if hasattr(self, "app_list"):
                self.load_apps()

    def _simple(self, fn, *args):
        self._call(fn, *args)

    def _call(self, fn, *args):
        self._log(f"> {getattr(fn, '__name__', 'adb')} {args}")
        self._job = MediaJob(fn, *args)
        self._job.done.connect(lambda result: self._log(str(result)[:1500]))
        self._job.error.connect(lambda error: self._log("LỖI: " + error[:400]))
        self._job.start()

    def connect_device(self):
        self._call(ADB.connect, self.host.text(), int(self.port.text() or 5555))
        QTimer.singleShot(1200, self.refresh_status)

    def pair_device(self):
        self._call(ADB.pair, self.host.text(), int(self.pair_port.text() or 4444),
                   self.pair_code.text())

    def _pair_qr(self):
        from .studio_tools import qr_pixmap
        import secrets

        status = ADB.status()
        if not status.get("adb"):
            show_toast("Chưa tìm thấy adb. Kiểm tra ADB trong máy.", "#FF6B7A")
            return

        # Định dạng QR mà Android Wireless Debugging ("Ghép đôi bằng mã QR") chấp nhận.
        # S = tên dịch vụ, P = mã 6 chữ số. Điện thoại quảng bá _adb-tls-pairing._tcp qua mDNS.
        service = f"pcnetshare-{secrets.token_hex(4)}"
        password = f"{secrets.randbelow(1_000_000):06d}"
        payload = f"WIFI:T:ADB;S:{service};P:{password};;"

        dialog = QDialog(self)
        dialog.setWindowTitle("Ghép đôi ADB bằng mã QR")
        dialog.setMinimumWidth(460)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(10)

        hint = QLabel(
            "Điện thoại: Cài đặt → Tùy chọn nhà phát triển → Gỡ lỗi qua Wi-Fi → "
            "Ghép đôi thiết bị bằng mã QR, rồi quét mã này."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#B9C4DA; font-size:12px;")
        layout.addWidget(hint)

        qr_label = QLabel()
        qr_label.setPixmap(qr_pixmap(payload, 10))
        qr_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(qr_label)

        info = QLabel(f"Dịch vụ: {service}  ·  Mã: {password}")
        info.setAlignment(Qt.AlignCenter)
        info.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(info)

        status_label = QLabel("Đang chờ điện thoại quét mã…")
        status_label.setWordWrap(True)
        status_label.setAlignment(Qt.AlignCenter)
        status_label.setStyleSheet("color:#FBBF24; font-size:12px; font-weight:600;")
        layout.addWidget(status_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Đóng")
        close_btn.setObjectName("ghost")
        close_btn.clicked.connect(dialog.close)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        state = {"busy": False, "done": False}

        def poll():
            if state["busy"] or state["done"] or not dialog.isVisible():
                return
            state["busy"] = True
            job = MediaJob(ADB.scan)

            def on_done(result):
                state["busy"] = False
                if state["done"] or not dialog.isVisible():
                    return
                services = result.get("services", []) if isinstance(result, dict) else []
                # Tìm dịch vụ ghép đôi theo tên hoặc bất kỳ _adb-tls-pairing.
                pair_svc = None
                for svc in services:
                    stype = str(svc.get("type", "")).lower()
                    sname = str(svc.get("name", ""))
                    if "_adb-tls-pairing" in stype or sname == service:
                        pair_svc = svc
                        break
                if pair_svc is None:
                    for svc in services:
                        if "_adb-tls-pairing" in str(svc.get("type", "")).lower():
                            pair_svc = svc
                            break
                if pair_svc is None:
                    return
                endpoint = str(pair_svc.get("endpoint") or "")
                if not endpoint:
                    return
                status_label.setText(f"Thấy {endpoint}, đang ghép đôi…")
                state["busy"] = True
                pair_job = MediaJob(ADB.pair, pair_svc.get("host", ""), pair_svc.get("port", 0), password)

                def on_paired(res):
                    state["busy"] = False
                    if isinstance(res, dict) and res.get("success"):
                        state["done"] = True
                        status_label.setStyleSheet("color:#34D399; font-size:12px; font-weight:600;")
                        status_label.setText("Ghép đôi thành công! Đang kết nối…")
                        show_toast("Ghép đôi ADB thành công")
                        # Thử kết nối tới dịch vụ _adb-tls-connect nếu có.
                        connect_ep = None
                        for svc in services:
                            stype = str(svc.get("type", "")).lower()
                            if "_adb-tls-connect" in stype:
                                connect_ep = str(svc.get("endpoint") or "")
                                break
                        if connect_ep and ":" in connect_ep:
                            h, p = connect_ep.rsplit(":", 1)
                            self.host.setText(h)
                            try:
                                self.port.setText(str(int(p)))
                            except ValueError:
                                pass
                            self._call(ADB.connect, h, int(p) if p.isdigit() else 5555)
                        self.refresh_status()
                        QTimer.singleShot(900, dialog.accept)
                    else:
                        msg = (res.get("error") or res.get("message") or "Lỗi") if isinstance(res, dict) else str(res)
                        status_label.setStyleSheet("color:#FF6B7A; font-size:12px; font-weight:600;")
                        status_label.setText(f"Ghép đôi thất bại: {msg[:120]}")

                def on_pair_err(err):
                    state["busy"] = False
                    status_label.setStyleSheet("color:#FF6B7A; font-size:12px; font-weight:600;")
                    status_label.setText(f"Lỗi ghép đôi: {str(err)[:120]}")

                pair_job.done.connect(on_paired)
                pair_job.error.connect(on_pair_err)
                pair_job.start()

            def on_err(err):
                state["busy"] = False
                if not state["done"] and dialog.isVisible():
                    status_label.setText(f"Lỗi quét: {str(err)[:100]}")

            job.done.connect(on_done)
            job.error.connect(on_err)
            job.start()

        timer = QTimer(dialog)
        timer.setInterval(2500)
        timer.timeout.connect(poll)
        dialog.finished.connect(lambda *_: timer.stop())
        timer.start()
        QTimer.singleShot(400, poll)
        dialog.exec()

    def disconnect_device(self):
        if self.serial:
            self._call(ADB.disconnect, self.serial)
            QTimer.singleShot(1200, self.refresh_status)

    def scan_devices(self):
        self._log("> Đang quét mDNS + cổng 5555…")
        self._job = MediaJob(ADB.scan)
        self._job.done.connect(self._show_scan)
        self._job.error.connect(lambda error: self._log("LỖI: " + error[:400]))
        self._job.start()

    def _show_scan(self, result):
        services = result.get("services", []) if isinstance(result, dict) else []
        self._log(f"Tìm thấy {len(services)} thiết bị ADB WiFi")
        if not services:
            return
        items = [f"{item['endpoint']}  ·  {item['source']}  ·  {item['name']}" for item in services]
        item, ok = QInputDialog.getItem(self, "Thiết bị WiFi", "Chọn thiết bị:", items, 0, False)
        if ok:
            endpoint = item.split()[0]
            self.host.setText(endpoint.split(":")[0])
            self.port.setText(endpoint.split(":")[1] if ":" in endpoint else "5555")
            self.connect_device()

    # ---------------- quick + screen ----------------
    def _build_quick_card(self):
        card = QFrame()
        card.setObjectName("adbCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(5)
        for text, callback in (
            ("📷 Chụp ảnh", self.take_screenshot),
            ("🌙 Night", lambda: self.run_command("cmd uimode night yes" )),
            ("☀️ Light", lambda: self.run_command("cmd uimode night no")),
            ("📦 Cài APK", self.install_apk),
            ("📜 Script .sh", self.run_script),
            ("📊 Stats", self.show_stats),
            ("💾 Backup APK", self.backup_apks),
            ("📥 CàiAPK hàng loạt", self.install_batch),
            ("🖥 Scrcpy nhúng", self.scrcpy_embed),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            layout.addWidget(button)
        layout.addStretch(1)
        return card

    def _build_screen_card(self):
        card = QFrame()
        card.setObjectName("adbCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel("SCREEN & ALBUM"))
        head.addStretch(1)
        refresh = QPushButton("⟳ Làm mới")
        refresh.clicked.connect(self.take_screenshot)
        head.addWidget(refresh)
        clear = QPushButton("Xóa album")
        clear.clicked.connect(self._clear_album)
        head.addWidget(clear)
        layout.addLayout(head)
        self.screen_label = QLabel("Chưa có ảnh chụp")
        self.screen_label.setAlignment(Qt.AlignCenter)
        self.screen_label.setMinimumHeight(200)
        self.screen_label.setStyleSheet(
            "background:#070B12; border:1px solid #1F2940; border-radius:10px; color:#64748B;"
        )
        layout.addWidget(self.screen_label, 1)
        self.album_list = QListWidget()
        self.album_list.setMaximumHeight(70)
        self.album_list.setViewMode(QListWidget.IconMode)
        self.album_list.setIconSize(QSize(72, 56))
        self.album_list.itemClicked.connect(self._show_album_item)
        layout.addWidget(self.album_list)
        return card

    def _clear_album(self):
        self.album.clear()
        self.album_list.clear()

    def _show_album_item(self, item):
        index = self.album_list.row(item)
        if 0 <= index < len(self.album):
            self._set_screen(self.album[index])

    def _set_screen(self, uri):
        self._last_screen = uri
        data = uri.split(",", 1)[-1] if "," in uri else uri
        pixmap = QPixmap()
        pixmap.loadFromData(base64.b64decode(data))
        if not pixmap.isNull():
            self.screen_label.setPixmap(
                pixmap.scaled(self.screen_label.size(), Qt.KeepAspectRatio,
                              Qt.SmoothTransformation)
            )
        else:
            self.screen_label.setText("Không hiển thị được ảnh")

    def take_screenshot(self):
        if not self.serial:
            show_toast("Chưa chọn thiết bị", "#FF8B98")
            return
        self._job = MediaJob(ADB.screenshot, self.serial)
        self._job.done.connect(self._screenshot_done)
        self._job.error.connect(lambda error: self._log("LỖI: " + error[:400]))
        self._job.start()

    def _screenshot_done(self, result):
        if not isinstance(result, dict) or not result.get("success"):
            self._log("Chụp màn hình lỗi: " + str(result)[:300])
            return
        uri = result["image"]
        self.album.append(uri)
        item = QListWidgetItem(time.strftime("%H:%M:%S"))
        item.setToolTip(str(len(self.album) - 1))
        self.album_list.addItem(item)
        self.album_list.setCurrentRow(self.album_list.count() - 1)
        self._set_screen(uri)

    def show_stats(self):
        if not self.serial:
            return
        self._job = MediaJob(ADB.stats, self.serial)
        self._job.done.connect(
            lambda result: self._log("THIẾT BỊ: " + " · ".join(
                f"{key}={value}" for key, value in result.items() if key != "success"
            ))
        )
        self._job.start()

    def install_apk(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn APK", "", "APK (*.apk *.apks)")
        if path:
            self._call(ADB.install, self.serial, path)

    def run_script(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn script", "", "Shell (*.sh *.bash)")
        if path:
            self._call(ADB.script, self.serial, path)

    def backup_apks(self):
        if not self.serial:
            show_toast("Chưa chọn thiết bị", "#FF8B98")
            return
        folder = QFileDialog.getExistingDirectory(self, "Thư mục backup APK")
        if not folder:
            return
        self._job = MediaJob(self._backup_worker, self.serial, folder)
        self._job.done.connect(
            lambda count: show_toast(f"Đã backup {count} APK")
        )
        self._job.error.connect(lambda error: show_toast(str(error)[:120], "#FF8B98"))
        self._job.start()

    @staticmethod
    def _backup_worker(serial, folder):
        result = ADB.shell(serial, "pm list packages -3")
        packages = [
            line.replace("package:", "").strip()
            for line in result.get("output", "").splitlines()
            if line.startswith("package:")
        ]
        done = 0
        for package in packages:
            path_result = ADB.shell(serial, f"pm path {package}")
            match = re.search(r"package:(.+\.apk)", path_result.get("output", ""))
            if match:
                ADB.pull(serial, match.group(1), folder)
                done += 1
        return done

    def install_batch(self):
        if not self.serial:
            show_toast("Chưa chọn thiết bị", "#FF8B98")
            return
        folder = QFileDialog.getExistingDirectory(self, "Thư mục APK cần cài")
        if not folder:
            return
        self._job = MediaJob(self._install_worker, self.serial, folder)
        self._job.done.connect(
            lambda count: show_toast(f"Đã cài {count} APK")
        )
        self._job.start()

    @staticmethod
    def _install_worker(serial, folder):
        files = [
            str(path) for path in Path(folder).iterdir()
            if path.suffix.lower() in (".apk", ".apks")
        ]
        done = 0
        for path in files:
            result = ADB.install(serial, path)
            if result.get("success"):
                done += 1
        return done

    def scrcpy_embed(self):
        import ctypes
        import subprocess
        from PySide6.QtGui import QWindow
        from PySide6.QtWidgets import QApplication, QDialog

        if not self.serial:
            show_toast("Chưa chọn thiết bị", "#FF8B98")
            return
        exe = ADB.find_scrcpy()
        if not exe:
            show_toast("Không tìm thấy scrcpy.exe. Cài scrcpy hoặc đặt scrcpy.exe vào PATH / C:\\scrcpy / cạnh adb.", "#FF8B98")
            return
        title = "PCNetShareScrcpy"
        args = [exe, "-s", self.serial, "--window-title", title, "--no-audio"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._scrcpy_proc = subprocess.Popen(args, creationflags=flags)
        hwnd = 0
        for _ in range(60):
            hwnd = ctypes.windll.user32.FindWindowW(None, title)
            if hwnd:
                break
            QApplication.processEvents()
            time.sleep(0.1)
        if not hwnd:
            self._scrcpy_proc.terminate()
            show_toast("Không tìm thấy cửa sổ scrcpy", "#FF8B98")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Scrcpy — " + self.serial)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        container = QWidget.createWindowContainer(QWindow.fromWinId(int(hwnd)), dialog)
        layout.addWidget(container)
        dialog.resize(720, 1280)
        self._scrcpy_dialog = dialog
        dialog.show()

    # ---------------- output ----------------
    def _build_output_card(self):
        card = QFrame()
        card.setObjectName("adbCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tham số $V"))
        self.param = QLineEdit("")
        self.param.setPlaceholderText("giá trị dùng chung")
        row.addWidget(self.param, 1)
        layout.addLayout(row)

        tabs = QTabWidget()
        tabs.addTab(self._tab_remote(), "Remote")
        tabs.addTab(self._tab_apps(), "App")
        tabs.addTab(self._grid_tab("Tinh chỉnh", TUNE_COMMANDS), "Tinh chỉnh")
        tabs.addTab(self._tab_files(), "File/Log")
        tabs.addTab(self._tab_scrcpy(), "Scrcpy")
        tabs.addTab(self._grid_tab("SystemUI", SYSTEMUI_COMMANDS), "SystemUI")
        tabs.addTab(self._grid_tab("Pin", BATTERY_COMMANDS), "Pin")
        tabs.addTab(self._grid_tab("Mạng", NETWORK_COMMANDS), "Mạng")
        tabs.addTab(self._tab_debloat(), "Debloat")
        tabs.addTab(self._grid_tab("Shell", [(name, name) for name in SHELL_COMMANDS]), "Shell")
        layout.addWidget(tabs, 1)
        self._result_edit = QTextEdit()
        self._result_edit.setReadOnly(True)
        self._result_edit.setMaximumHeight(150)
        self._result_edit.setPlaceholderText("Kết quả lệnh…")
        self._result_edit.setStyleSheet(
            "QTextEdit{background:#0A101D;border:1px solid #1F2940;border-radius:9px;"
            "color:#C4CDDF;font-size:11px;}"
        )
        layout.addWidget(self._result_edit)
        return card

    def _button_grid(self, rows, columns=5):
        widget = QWidget()
        layout = QGridLayout(widget)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setHorizontalSpacing(5)
        layout.setVerticalSpacing(5)
        index = 0
        for row in rows:
            for label, command in row:
                if not label:
                    index += 1
                    continue
                button = QPushButton(label)
                button.setToolTip(command)
                button.clicked.connect(lambda _checked=False, command=command: self.run_command(command))
                layout.addWidget(button, index // columns, index % columns)
                index += 1
        layout.setRowStretch(layout.rowCount(), 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _grid_tab(self, title, commands, columns=3):
        rows = [commands[index:index + columns] for index in range(0, len(commands), columns)]
        return self._button_grid(rows, columns)

    def _tab_remote(self):
        return self._button_grid(REMOTE_COMMANDS, 5)

    def _tab_apps(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)

        row_top = QHBoxLayout()
        batch_install = QPushButton("📦 Cài đặt APK hàng loạt")
        batch_install.setStyleSheet("background:#0284C7;color:#FFF;font-weight:700;")
        batch_install.clicked.connect(self._batch_install_apk)
        row_top.addWidget(batch_install)

        backup_btn = QPushButton("📥 Backup APK về PC")
        backup_btn.clicked.connect(self._backup_selected_apk)
        row_top.addWidget(backup_btn)
        row_top.addStretch(1)
        layout.addLayout(row_top)

        row = QHBoxLayout()
        self.app_filter = QLineEdit()
        self.app_filter.setPlaceholderText("Lọc package…")
        self.app_filter.textChanged.connect(self._filter_apps)
        row.addWidget(self.app_filter, 1)
        reload = QPushButton("⟳ Tải lại")
        reload.clicked.connect(self.load_apps)
        row.addWidget(reload)
        layout.addLayout(row)
        self.app_list = QListWidget()
        self.app_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.app_list.customContextMenuRequested.connect(self._app_menu)
        layout.addWidget(self.app_list, 1)
        row2 = QHBoxLayout()
        for text, command in (
            ("Mở", "monkey -p {pkg} -c android.intent.category.LAUNCHER 1"),
            ("Dừng", "am force-stop {pkg}"),
            ("Xóa data", "pm clear {pkg}"),
            ("❄️ Đóng băng", "pm disable-user --user 0 {pkg}"),
            ("🔥 Mở lại", "pm enable {pkg}"),
            ("Gỡ", "pm uninstall -k --user 0 {pkg}"),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _c=False, command=command: self._app_action(command))
            row2.addWidget(button)
        layout.addLayout(row2)
        return widget

    def _batch_install_apk(self):
        if not self.serial:
            show_toast("Vui lòng kết nối thiết bị ADB trước", "#FBBF24")
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn các file APK để cài đặt hàng loạt", "", "APK Files (*.apk)")
        if not files:
            return
        show_toast(f"Đang cài đặt {len(files)} file APK...")

        def run_batch():
            return ADB.install_apks_batch(self.serial, files)

        self._job = MediaJob(run_batch)
        self._job.done.connect(lambda results: show_toast(f"Đã hoàn thành cài đặt {len(results)} APK!"))
        self._job.start()

    def _backup_selected_apk(self):
        item = self.app_list.currentItem()
        if not item or not self.serial:
            show_toast("Vui lòng chọn 1 ứng dụng trong danh sách", "#FBBF24")
            return
        package = item.text()
        directory = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu file APK")
        if not directory:
            return
        show_toast(f"Đang sao lưu APK {package}...")
        self._job = MediaJob(ADB.backup_apk, self.serial, package, directory)
        self._job.done.connect(lambda res: show_toast("Đã lưu: " + Path(res.get("savedPath", "")).name if res.get("success") else "Lỗi sao lưu"))
        self._job.start()

    def _app_menu(self, position):
        item = self.app_list.itemAt(position)
        if item is None:
            return
        package = item.text()
        menu = QMenu(self)
        for text, command in (
            ("Thông tin", "am start -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:{pkg}"),
            ("Phiên bản", "dumpsys package {pkg} | grep -E \"versionName|versionCode\""),
            ("Quyền", "__permissions__"),
            ("Xuất APK", "__export__"),
            ("Copy package", "__copy__"),
        ):
            menu.addAction(text, lambda command=command, package=package: self._app_action(command, package))
        menu.exec(self.app_list.mapToGlobal(position))

    def _app_action(self, command, package=None):
        if package is None:
            item = self.app_list.currentItem()
            if item is None:
                return
            package = item.text()
        if command == "__copy__":
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(package)
            return
        if command == "__export__":
            self._job = MediaJob(ADB.shell, self.serial, f"pm path {package}")
            self._job.done.connect(lambda result: self._export_apk(package, result))
            self._job.start()
            return
        if command == "__permissions__":
            self._job = MediaJob(ADB.permissions, self.serial, package)
            self._job.done.connect(lambda result: self._show_permissions(package, result))
            self._job.start()
            return
        self.run_command(command.replace("{pkg}", package))

    def _export_apk(self, package, result):
        output = result.get("output", "") if isinstance(result, dict) else str(result)
        match = re.search(r"package:(.+\.apk)", output)
        if not match:
            self._log("Không tìm thấy APK: " + output[:200])
            return
        directory = QFileDialog.getExistingDirectory(self, "Thư mục lưu APK")
        if directory:
            self._call(ADB.pull, self.serial, match.group(1), directory)

    def _show_permissions(self, package, result):
        permissions = result.get("permissions", []) if isinstance(result, dict) else []
        if not permissions:
            self._log(f"{package}: không đọc được quyền")
            return
        text = "\n".join(f"{'✓' if item['granted'] else '✗'} {item['permission']}"
                         for item in permissions)
        self.result.setText(text)

    def load_apps(self):
        if not self.serial:
            return
        self._job = MediaJob(ADB.packages, self.serial)
        self._job.done.connect(self._show_apps)
        self._job.start()

    def _show_apps(self, result):
        packages = result.get("packages", []) if isinstance(result, dict) else []
        self.app_list.clear()
        for package in packages:
            self.app_list.addItem(package)
        self._log(f"Đã tải {len(packages)} app")

    def _filter_apps(self, text):
        for index in range(self.app_list.count()):
            item = self.app_list.item(index)
            item.setHidden(bool(text) and text.lower() not in item.text().lower())

    def _tab_files(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        row = QHBoxLayout()
        for text, command in FILE_TOOLS:
            button = QPushButton(text)
            button.clicked.connect(lambda _c=False, command=command: self.run_command(command))
            row.addWidget(button)
        layout.addLayout(row)
        self.file_path = QLineEdit("/sdcard")
        layout.addWidget(self.file_path)
        self.file_list = QListWidget()
        self.file_list.itemDoubleClicked.connect(self._open_file_item)
        layout.addWidget(self.file_list, 1)
        row2 = QHBoxLayout()
        self.log_lines = QLineEdit("200")
        self.log_lines.setMaximumWidth(70)
        row2.addWidget(self.log_lines)
        self.log_filter = QLineEdit("")
        self.log_filter.setPlaceholderText("Lọc log (package/từ khóa)")
        row2.addWidget(self.log_filter, 1)
        read = QPushButton("Đọc log")
        read.clicked.connect(self.read_log)
        row2.addWidget(read)
        live = QPushButton("Live log 3s")
        live.setCheckable(True)
        live.toggled.connect(self._toggle_live)
        row2.addWidget(live)
        layout.addLayout(row2)
        self.load_files()
        return widget

    def _open_file_item(self, item):
        name = item.text()
        base = self.file_path.text().rstrip("/")
        path = f"{base}/{name}"
        self._job = MediaJob(ADB.shell, self.serial, f'ls -la "{path}"')
        self._job.done.connect(lambda result: self._show_dir(path, result))
        self._job.start()

    def _show_dir(self, path, result):
        output = result.get("output", "") if isinstance(result, dict) else str(result)
        if "No such file" in output:
            self._log(output[:300])
            return
        self.file_path.setText(path)
        self.file_list.clear()
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 2 or parts[0] in (".", ".."):
                continue
            name = parts[-1]
            item = QListWidgetItem(("📁 " if parts[0].startswith("d") else "📄 ") + name)
            item.setToolTip(line)
            self.file_list.addItem(item)

    def load_files(self):
        if not self.serial:
            return
        path = self.file_path.text() or "/sdcard"
        self._job = MediaJob(ADB.shell, self.serial, f'ls -la "{path}"')
        self._job.done.connect(lambda result: self._show_dir(path, result))
        self._job.start()

    def read_log(self):
        if not self.serial:
            return
        self._job = MediaJob(ADB.logcat, self.serial, int(self.log_lines.text() or 200))
        self._job.done.connect(self._show_log)
        self._job.start()

    def _show_log(self, result):
        text = result.get("output", "") if isinstance(result, dict) else str(result)
        keyword = self.log_filter.text().strip().lower()
        if keyword:
            text = "\n".join(
                line for line in text.splitlines() if keyword in line.lower()
            )
        self.result.setText(text)

    def _toggle_live(self, checked):
        if checked:
            self._log_timer.start(3000)
        else:
            self._log_timer.stop()

    def _live_log(self):
        if self.serial:
            self.read_log()

    def _tab_scrcpy(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        for text, callback in (
            ("🎥 Scrcpy (có âm thanh)", lambda: self._call(ADB.scrcpy, self.serial, True)),
            ("🎥 Scrcpy (không âm)", lambda: self._call(ADB.scrcpy, self.serial, False)),
            ("📷 Chụp ảnh", self.take_screenshot),
            ("🎞 Ghi hình về PC", self.record_screen),
            ("dumpsys audio", lambda: self.run_command("dumpsys audio")),
            ("STREAM_MUSIC", lambda: self.run_command("dumpsys audio | grep -i STREAM_MUSIC")),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            layout.addWidget(button)
        seconds = QHBoxLayout()
        seconds.addWidget(QLabel("Giây"))
        self.record_seconds = QLineEdit("10")
        self.record_seconds.setMaximumWidth(70)
        seconds.addWidget(self.record_seconds)
        seconds.addStretch(1)
        layout.addLayout(seconds)
        layout.addStretch(1)
        return widget

    def record_screen(self):
        if not self.serial:
            return
        directory = QFileDialog.getExistingDirectory(self, "Thư mục lưu video")
        if directory:
            self._call(ADB.screenrecord, self.serial, int(self.record_seconds.text() or 10), directory)

    def _tab_debloat(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        row = QHBoxLayout()
        scan = QPushButton("🔍 Quét app rác")
        scan.clicked.connect(self.scan_bloat)
        row.addWidget(scan)
        remove = QPushButton("🗑 Gỡ đã chọn")
        remove.clicked.connect(self.remove_bloat)
        row.addWidget(remove)
        layout.addLayout(row)
        self.bloat_list = QListWidget()
        layout.addWidget(self.bloat_list, 1)
        for text, command in (
            ("DND OFF", "cmd notification set_dnd off"),
            ("Locale vi-VN", "setprop persist.sys.locale vi-VN;setprop persist.sys.language vi;setprop persist.sys.region VN"),
            ("VoLTE ON", "settings put global volte_on 1"),
            ("WiFi ON", "svc wifi enable"),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _c=False, command=command: self.run_command(command))
            layout.addWidget(button)
        return widget

    def scan_bloat(self):
        if not self.serial:
            return
        self._job = MediaJob(ADB.shell, self.serial, "pm list packages")
        self._job.done.connect(self._show_bloat)
        self._job.start()

    def _show_bloat(self, result):
        output = result.get("output", "") if isinstance(result, dict) else str(result)
        self.bloat_list.clear()
        for line in output.splitlines():
            package = line.replace("package:", "").strip()
            if not package or package.startswith(KEEP_PREFIXES):
                continue
            if any(package.startswith(prefix) for prefix in DEBLOAT_PREFIXES):
                item = QListWidgetItem(package)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                self.bloat_list.addItem(item)
        self._log(f"Tìm thấy {self.bloat_list.count()} app rác")

    def remove_bloat(self):
        packages = []
        for index in range(self.bloat_list.count()):
            item = self.bloat_list.item(index)
            if item.checkState() == Qt.Checked:
                packages.append(item.text())
        if not packages:
            show_toast("Chưa chọn app nào", "#FBBF24")
            return
        for package in packages:
            self.run_command(f"pm uninstall -k --user 0 {package}")

    # ---------------- chạy lệnh ----------------
    @property
    def result(self):
        return self._result_edit

    def run_command(self, command):
        if not self.serial:
            show_toast("Chưa chọn thiết bị", "#FF8B98")
            return
        value = self.param.text().strip()
        command = command.replace("$V", value) if value else command.replace("$V", "")
        if "Tap $V," in command:
            coordinates = value.split(",")
            if len(coordinates) >= 2:
                command = f"input tap {coordinates[0]} {coordinates[1]}"
            else:
                command = "input tap 540 960"
        self._log("> " + command)
        self._job = MediaJob(ADB.shell, self.serial, command, 30)
        self._job.done.connect(self._command_done)
        self._job.error.connect(lambda error: self._log("LỖI: " + error[:400]))
        self._job.start()

    def _command_done(self, result):
        output = result.get("output", "") if isinstance(result, dict) else str(result)
        self._log(output)

    def _log(self, text):
        self._result_edit.append(str(text))
        self._result_edit.moveCursor(QTextCursor.MoveOperation.End)
