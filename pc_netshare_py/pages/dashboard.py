import platform

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..services.system import STATE, traffic
from ..ui.widgets import SectionTitle, StatCard, TrafficChart


class TrafficWorker(QThread):
    done = Signal(object)

    def run(self):
        self.done.emit(traffic())


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(12)

        hero = QWidget()
        hero.setObjectName("hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 20, 24, 20)
        text = QVBoxLayout()
        hello = QLabel("Chào mừng đến PC NetShare")
        hello.setStyleSheet("color:#F5F7FF; font-size:24px; font-weight:bold;")
        desc = QLabel(
            "Quản lý máy chủ, chia sẻ file, điều khiển thiết bị và mạng — "
            "tất cả trong một giao diện Python."
        )
        desc.setObjectName("muted")
        desc.setWordWrap(True)
        text.addWidget(hello)
        text.addWidget(desc)
        hero_layout.addLayout(text, 1)

        quick = QVBoxLayout()
        quick.addWidget(QLabel("Truy cập nhanh"))
        row = QHBoxLayout()
        http_btn = QPushButton("HTTP Share")
        http_btn.setObjectName("primary")
        http_btn.clicked.connect(self._toggle_http)
        lan_btn = QPushButton("Quét LAN")
        lan_btn.setObjectName("ghost")
        row.addWidget(http_btn)
        row.addWidget(lan_btn)
        quick.addLayout(row)
        self.quick_status = QLabel("")
        self.quick_status.setObjectName("muted")
        quick.addWidget(self.quick_status)
        hero_layout.addLayout(quick)
        layout.addWidget(hero)

        layout.addWidget(SectionTitle("Tổng quan hệ thống"))
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        layout.addLayout(self.grid)
        self.cards = {}
        definitions = [
            ("ip", "⌁", "IP LAN", "blue"),
            ("admin", "★", "Quyền hệ thống", "green"),
            ("http", "▤", "HTTP Share", "cyan"),
            ("smb", "▣", "SMB Server", "purple"),
            ("ftp", "◫", "FTP Server", "amber"),
            ("public", "◎", "IP public", "green"),
        ]
        for index, (key, icon, title, accent) in enumerate(definitions):
            card = StatCard(icon, title, "—", accent)
            self.cards[key] = card
            self.grid.addWidget(card, index // 3, index % 3)

        bottom = QHBoxLayout()
        chart_box = QWidget()
        chart_box.setObjectName("card")
        chart_layout = QVBoxLayout(chart_box)
        chart_layout.setContentsMargins(14, 12, 14, 12)
        legend = QHBoxLayout()
        legend.addWidget(QLabel("Lưu lượng realtime"))
        legend.addStretch(1)
        down = QLabel("● Download")
        down.setStyleSheet("color:#39FF14; font-weight:bold;")
        up = QLabel("● Upload")
        up.setStyleSheet("color:#22D3EE; font-weight:bold;")
        legend.addWidget(down)
        legend.addWidget(up)
        chart_layout.addLayout(legend)
        self.chart = TrafficChart()
        chart_layout.addWidget(self.chart)
        bottom.addWidget(chart_box, 2)

        info_box = QWidget()
        info_box.setObjectName("card")
        info_layout = QVBoxLayout(info_box)
        info_layout.setContentsMargins(16, 14, 16, 14)
        info_layout.addWidget(QLabel("Thông tin nhanh"))
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        info_layout.addWidget(self.info)
        info_layout.addStretch(1)
        bottom.addWidget(info_box, 1)
        layout.addLayout(bottom)
        layout.addStretch(1)

        self._prev = None
        self._traffic_worker = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.refresh()

    def _toggle_http(self):
        if STATE.http.running:
            STATE.http.stop()
        else:
            STATE.http.start()
        self.refresh()

    def refresh(self):
        status = STATE.status()
        values = {
            "ip": status["ip"],
            "admin": "ADMIN" if status["admin"] else "User",
            "http": "Running" if status["http"] else "Stopped",
            "smb": "Running" if status["smb"] else "Stopped",
            "ftp": "Stopped",
            "public": status["publicIp"] or "—",
        }
        for key, value in values.items():
            card = self.cards[key]
            accent = "green" if value in ("ADMIN", "Running") else None
            card.set_value(value, accent)

        self.quick_status.setText(
            f"HTTP {'đang chạy' if status['http'] else 'đã tắt'} • "
            f"{status['httpUrl']}"
        )
        self.info.setText(
            f"Hostname: {platform.node()}\n"
            f"Hệ điều hành: {platform.platform()}\n"
            f"IP public: {status['publicIp'] or '—'}\n"
            f"UNC SMB: {status['pclinkUnc']}\n"
            f"Số cổng HTTP: 8080"
        )

        # Lấy traffic trong thread nền: PowerShell không block UI.
        if self._traffic_worker is None or not self._traffic_worker.isRunning():
            self._traffic_worker = TrafficWorker(self)
            self._traffic_worker.done.connect(self._on_traffic)
            self._traffic_worker.start()

    def _on_traffic(self, items):
        curr = {i["name"]: i for i in items}
        down = up = 0.0
        if self._prev:
            for name, data in curr.items():
                old = self._prev.get(name)
                if old:
                    down += max(0, data["received"] - old["received"]) / 1024
                    up += max(0, data["sent"] - old["sent"]) / 1024
        self.chart.add(down, up)
        self._prev = curr
