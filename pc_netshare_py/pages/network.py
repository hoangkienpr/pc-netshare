import csv
import inspect
import re

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QProgressBar,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from ..services import nettools, system
from ..services.system import STATE, interface_ips, local_ip


class Worker(QThread):
    done = Signal(object)
    error = Signal(str)
    progress = Signal(int)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def cancelled(self):
        return self._cancelled

    def run(self):
        try:
            kwargs = dict(self.kwargs)
            try:
                params = inspect.signature(self.fn).parameters
                if "progress_cb" in params:
                    kwargs["progress_cb"] = self.progress.emit
                if "cancel_cb" in params:
                    kwargs["cancel_cb"] = lambda: self._cancelled
            except Exception:
                pass
            self.done.emit(self.fn(*self.args, **kwargs))
        except Exception as exc:
            self.error.emit(str(exc))


class PingMonitor(QThread):
    sample = Signal(dict)
    error = Signal(str)

    def __init__(self, host, interval_ms=1000, parent=None):
        super().__init__(parent)
        self.host = host
        self.interval = max(200, interval_ms)
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        while not self._stop:
            try:
                self.sample.emit(system.ping(self.host, count=1, timeout_ms=500))
            except Exception as exc:
                self.error.emit(str(exc))
                return
            for _ in range(max(1, self.interval // 100)):
                if self._stop:
                    return
                self.msleep(100)


class Sparkline(QWidget):
    def __init__(self, color="#39FF14", parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.values = []
        self.setFixedHeight(90)

    def set_values(self, values):
        self.values = list(values)[-80:]
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QBrush(QColor("#0B1120")))
        painter.setPen(QPen(QColor("#26304A"), 1))
        painter.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 8, 8)
        if len(self.values) < 2:
            painter.setPen(QColor("#64748B"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Chưa có dữ liệu")
            painter.end()
            return
        low, high = min(self.values), max(self.values)
        span = max(0.001, high - low)
        padding = 8
        width = self.width() - padding * 2
        height = self.height() - padding * 2
        points = []
        for index, value in enumerate(self.values):
            x = padding + index * width / (len(self.values) - 1)
            y = padding + height - (value - low) / span * height
            points.append((x, y))
        from PySide6.QtGui import QPolygonF
        from PySide6.QtCore import QPointF

        points_f = [QPointF(x, y) for x, y in points]
        points_f.extend([
            QPointF(points[-1][0], self.height() - padding),
            QPointF(points[0][0], self.height() - padding),
        ])
        polygon = QPolygonF(points_f)
        painter.setPen(Qt.NoPen)
        fill = QColor(self.color)
        fill.setAlpha(45)
        painter.setBrush(QBrush(fill))
        painter.drawPolygon(polygon + QPolygonF([
            QPointF(points[-1][0], self.height() - padding),
            QPointF(points[0][0], self.height() - padding),
        ]))
        painter.setPen(QPen(self.color, 2))
        painter.setBrush(Qt.NoBrush)
        for i in range(1, len(points)):
            painter.drawLine(
                int(points[i - 1][0]), int(points[i - 1][1]),
                int(points[i][0]), int(points[i][1]),
            )
        painter.end()


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.verticalHeader().setVisible(False)
    return table


def fill_table(table, rows):
    table.setRowCount(0)
    for row in rows:
        index = table.rowCount()
        table.insertRow(index)
        for col, value in enumerate(row):
            table.setItem(index, col, QTableWidgetItem(str(value)))


def export_table(table, parent):
    path, _ = QFileDialog.getSaveFileName(
        parent, "Lưu kết quả", "network_export.csv", "CSV (*.csv)"
    )
    if not path:
        return
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                table.horizontalHeaderItem(col).text()
                for col in range(table.columnCount())
            ])
            for row in range(table.rowCount()):
                writer.writerow([
                    table.item(row, col).text() if table.item(row, col) else ""
                    for col in range(table.columnCount())
                ])
        return path
    except Exception as exc:
        QMessageBox.warning(parent, "Export", str(exc))
        return ""


PORT_PROFILES = {
    "Common ports": [21, 22, 23, 25, 53, 80, 110, 123, 135, 139, 143, 443,
                     445, 993, 995, 1433, 3306, 3389, 8080, 8443, 2121],
    "LAN share": [21, 80, 445, 2121, 8080, 8081, 8888],
    "Custom range": None,
}


class NetworkPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        title = QLabel("Network Tools")
        title.setObjectName("title")
        layout.addWidget(title)
        sub = QLabel("Khám phá thiết bị, chẩn đoán mạng và kiểm tra kết nối.")
        sub.setObjectName("subtitle")
        layout.addWidget(sub)

        self.status_line = QLabel("Sẵn sàng.")
        self.status_line.setObjectName("muted")
        layout.addWidget(self.status_line)

        box = QWidget()
        box.setObjectName("card")
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(12, 12, 12, 12)
        self.tabs = QTabWidget()
        box_layout.addWidget(self.tabs)
        layout.addWidget(box)

        self.tabs.addTab(self._lan_tab(), "LAN Scanner")
        self.tabs.addTab(self._services_tab(), "Dịch vụ LAN")
        self.tabs.addTab(self._ping_tab(), "Ping Monitor")
        self.tabs.addTab(self._ports_tab(), "Ports")
        self.tabs.addTab(self._wifi_tab(), "Wi-Fi")
        self.tabs.addTab(self._trace_tab(), "Traceroute")
        self.tabs.addTab(self._netstat_tab(), "Netstat")
        self.tabs.addTab(self._ip_tab(), "IP Tools")
        self.tabs.addTab(self._wol_tab(), "WoL")
        self.tabs.addTab(self._speed_tab(), "Speed Test")
        self._workers = []
        self.lan_items = []
        self.service_items = []
        self.port_items = []
        self.ping_samples = []
        self.ping_monitor = None

    # ---------------- common ----------------
    def _run(self, fn, callback, *args, progress=None, on_error=None):
        worker = Worker(fn, *args)
        worker.done.connect(callback)
        worker.error.connect(on_error or self._error)
        if progress is not None:
            worker.progress.connect(progress)
        self._workers.append(worker)
        worker.finished.connect(
            lambda w=worker: self._workers.remove(w) if w in self._workers else None
        )
        worker.start()
        return worker

    def _error(self, message):
        self.status_line.setText(f"Lỗi: {message}")
        self.status_line.setStyleSheet("color:#FF6B7A;")

    def _ok(self, message):
        self.status_line.setText(message)
        self.status_line.setStyleSheet("color:#39FF14;")

    def _send_to_clients(self, kind, item):
        window = self.window()
        clients = getattr(window, "stack", None)
        if clients is None:
            return
        page = clients.widget(5)
        tabs = page.findChild(QTabWidget) if page else None
        if tabs is None:
            return
        if kind == "http":
            tabs.widget(0).http_url.setText(item["url"] + "/")
        elif kind == "ftp":
            tabs.widget(1).ftp_host.setText(item["host"])
            tabs.widget(1).ftp_port.setText(str(item["port"]))
        elif kind == "smb":
            tabs.widget(2).smb_host.setText(item["host"])
        self._ok(f"Đã điền {kind} vào tab Clients.")

    # ---------------- LAN ----------------
    def _lan_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.lan_button = QPushButton("Quét mạng LAN")
        self.lan_button.clicked.connect(self._scan_lan)
        row.addWidget(self.lan_button)
        self.lan_sweep = QCheckBox("Ping sweep")
        self.lan_sweep.setChecked(True)
        row.addWidget(self.lan_sweep)
        self.lan_auto = QCheckBox("Auto 30s")
        self.lan_auto.toggled.connect(self._toggle_lan_auto)
        row.addWidget(self.lan_auto)
        export = QPushButton("Export CSV")
        export.setObjectName("ghost")
        export.clicked.connect(lambda: export_table(self.lan_table, self))
        row.addWidget(export)
        row.addStretch(1)
        layout.addLayout(row)

        self.lan_table = make_table(["Tên", "IP", "MAC", "Vendor", "Loại", "Cổng", "Ping(ms)"])
        self.lan_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lan_table.customContextMenuRequested.connect(self._lan_menu)
        self.lan_table.doubleClicked.connect(self._lan_ping)
        layout.addWidget(self.lan_table)
        self.lan_timer = QTimer(self)
        self.lan_timer.timeout.connect(self._scan_lan)
        return widget

    def _toggle_lan_auto(self, enabled):
        if enabled:
            self.lan_timer.start(30000)
            self._ok("Auto quét LAN mỗi 30 giây.")
        else:
            self.lan_timer.stop()

    def _scan_lan(self):
        self.lan_button.setEnabled(False)
        self._ok("Đang quét LAN...")
        self._run(
            nettools.lan_devices, self._on_lan, self.lan_sweep.isChecked()
        )

    def _on_lan(self, devices):
        self.lan_items = devices or []
        fill_table(self.lan_table, [
            [
                d.get("saved") or d.get("hostname") or ("(máy này)" if d["self"] else ""),
                d["ip"], d["mac"], d["vendor"], d["kind"],
                ", ".join(str(p) for p in d["ports"]),
                d["latency"] or "",
            ]
            for d in self.lan_items
        ])
        self.lan_button.setEnabled(True)
        self._ok(f"{len(self.lan_items)} thiết bị trong LAN.")
        self._fill_wol_devices()

    def _lan_row(self, pos):
        index = self.lan_table.indexAt(pos)
        if not index.isValid():
            return None
        return self.lan_items[index.row()] if index.row() < len(self.lan_items) else None

    def _lan_menu(self, pos):
        item = self._lan_row(pos)
        menu = QMenu(self)
        if item:
            ip = item["ip"]
            menu.addAction("Ping", lambda: self._lan_ping_ip(ip))
            ports = item.get("ports") or []
            if ports:
                menu.addAction(
                    "Quét cổng chi tiết",
                    lambda: self._jump_ports(ip, ports),
                )
            if 80 in ports or 8080 in ports:
                menu.addAction(
                    "Mở HTTP share",
                    lambda: self._open_service("http", ip, 8080 if 8080 in ports else 80),
                )
            if 445 in ports:
                menu.addAction("Mở SMB share", lambda: self._open_service("smb", ip, 445))
            menu.addSeparator()
            menu.addAction("Copy IP", lambda: QApplication.clipboard().setText(ip))
            if item["mac"]:
                menu.addAction("Copy MAC", lambda: QApplication.clipboard().setText(item["mac"]))
                menu.addAction("Gửi WoL", lambda: self._jump_wol(item["mac"]))
            menu.addAction("Đặt tên thiết bị", lambda: self._name_device(item))
        else:
            menu.addAction("Quét lại", self._scan_lan)
            menu.addAction("Export CSV", lambda: export_table(self.lan_table, self))
        menu.exec(self.lan_table.viewport().mapToGlobal(pos))

    def _name_device(self, item):
        name, ok = QInputDialog.getText(
            self, "Tên thiết bị", "Tên hiển thị:", text=item.get("saved", "")
        )
        if not ok:
            return
        nettools.set_device_name(item["ip"], name)
        self._scan_lan()

    def _lan_ping(self, index):
        if index.row() < len(self.lan_items):
            self._lan_ping_ip(self.lan_items[index.row()]["ip"])

    def _lan_ping_ip(self, ip):
        self.tabs.setCurrentIndex(2)
        self.ping_host.setText(ip)
        self._do_ping()

    def _jump_ports(self, ip, ports):
        self.tabs.setCurrentIndex(3)
        self.port_host.setText(ip)
        self.port_profile.setCurrentIndex(2)
        self.port_from.setText(str(min(ports)))
        self.port_to.setText(str(max(ports)))

    def _jump_wol(self, mac):
        self.tabs.setCurrentIndex(8)
        self.wol_mac.setText(mac)

    def _open_service(self, kind, host, port):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        if kind == "http":
            QDesktopServices.openUrl(QUrl(f"http://{host}:{port}/"))
        elif kind == "smb":
            import os

            try:
                os.startfile(f"\\\\{host}\\")
            except Exception as exc:
                self._error(str(exc))

    # ---------------- services ----------------
    def _services_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        button = QPushButton("Quét dịch vụ LAN")
        button.clicked.connect(self._scan_services)
        row.addWidget(button)
        copy = QPushButton("Copy link")
        copy.setObjectName("ghost")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(
            "\n".join(x["url"] for x in self.service_items)
        ))
        row.addWidget(copy)
        export = QPushButton("Export CSV")
        export.setObjectName("ghost")
        export.clicked.connect(lambda: export_table(self.svc_table, self))
        row.addWidget(export)
        row.addStretch(1)
        layout.addLayout(row)

        self.svc_table = make_table(["Dịch vụ", "Host", "Port", "Link", "Tiêu đề"])
        self.svc_table.doubleClicked.connect(self._svc_open)
        self.svc_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.svc_table.customContextMenuRequested.connect(self._svc_menu)
        layout.addWidget(self.svc_table)
        return widget

    def _scan_services(self):
        self._ok("Đang tìm HTTP/FTP/SMB trong LAN...")
        self._run(system.discover_servers, self._on_services)

    def _on_services(self, data):
        items = []
        for kind, ports in (data or {}).items():
            for entry in ports or []:
                if kind == "http":
                    url = entry["url"]
                elif kind == "ftp":
                    url = f"ftp://{entry['host']}:{entry['port']}"
                else:
                    url = f"\\\\{entry['host']}\\PCNetShare"
                items.append({
                    "kind": kind, "host": entry["host"],
                    "port": entry["port"], "url": url,
                    "title": entry.get("title", ""),
                })
        self.service_items = items
        fill_table(self.svc_table, [
            [i["kind"].upper(), i["host"], i["port"], i["url"], i["title"]]
            for i in items
        ])
        self._ok(f"Tìm thấy {len(items)} dịch vụ.")

    def _svc_item(self, index):
        return self.service_items[index.row()] if index.row() < len(self.service_items) else None

    def _svc_open(self, index):
        item = self._svc_item(index)
        if not item:
            return
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        if item["kind"] == "http":
            QDesktopServices.openUrl(QUrl(item["url"]))
        else:
            self._send_to_clients(item["kind"], item)

    def _svc_menu(self, pos):
        index = self.svc_table.indexAt(pos)
        item = self._svc_item(index) if index.isValid() else None
        menu = QMenu(self)
        if item:
            menu.addAction("Mở / dùng trong Clients", lambda: self._svc_open(index))
            menu.addAction("Copy link", lambda: QApplication.clipboard().setText(item["url"]))
            menu.addAction("Ping host", lambda: self._lan_ping_ip(item["host"]))
        else:
            menu.addAction("Quét lại", self._scan_services)
        menu.exec(self.svc_table.viewport().mapToGlobal(pos))

    # ---------------- ping ----------------
    def _ping_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.ping_host = QLineEdit("127.0.0.1")
        row.addWidget(self.ping_host)
        row.addWidget(QLabel("Số gói"))
        self.ping_count = QSpinBox()
        self.ping_count.setRange(1, 20)
        self.ping_count.setValue(4)
        row.addWidget(self.ping_count)
        ping_btn = QPushButton("Ping")
        ping_btn.clicked.connect(self._do_ping)
        row.addWidget(ping_btn)
        self.ping_toggle = QPushButton("Bắt đầu liên tục")
        self.ping_toggle.setCheckable(True)
        self.ping_toggle.clicked.connect(self._toggle_ping_monitor)
        row.addWidget(self.ping_toggle)
        row.addWidget(QLabel("ms"))
        self.ping_interval = QSpinBox()
        self.ping_interval.setRange(200, 10000)
        self.ping_interval.setValue(1000)
        row.addWidget(self.ping_interval)
        export = QPushButton("Export log")
        export.setObjectName("ghost")
        export.clicked.connect(self._export_ping)
        row.addWidget(export)
        layout.addLayout(row)

        self.ping_stats = QLabel("Chưa ping.")
        self.ping_stats.setObjectName("muted")
        layout.addWidget(self.ping_stats)
        self.ping_spark = Sparkline("#39FF14")
        layout.addWidget(self.ping_spark)
        self.ping_result = QTextEdit()
        self.ping_result.setReadOnly(True)
        self.ping_result.setMaximumHeight(110)
        layout.addWidget(self.ping_result)
        return widget

    def _do_ping(self):
        host = self.ping_host.text().strip()
        self._run(system.ping, self._on_ping, host, self.ping_count.value())

    def _on_ping(self, result):
        if not result or not result.get("ok"):
            self._error((result or {}).get("error", "Không phản hồi."))
            return
        self._record_ping(result)
        self.ping_result.append(
            f"{result['host']}: {result['received']}/{result['sent']} gói • "
            f"avg {result['avgMs']} ms (min {result['minMs']} / max {result['maxMs']})"
        )

    def _record_ping(self, result):
        if not result.get("ok"):
            return
        self.ping_samples.append({
            "time": system.time.strftime("%H:%M:%S"),
            "host": result.get("host", ""),
            "loss": 100 * (1 - result.get("received", 0) / max(1, result.get("sent", 1))),
            "avg": result.get("avgMs", 0),
            "min": result.get("minMs", 0),
            "max": result.get("maxMs", 0),
        })
        self.ping_samples = self.ping_samples[-200:]
        values = [s["avg"] for s in self.ping_samples]
        self.ping_spark.set_values(values)
        recent = self.ping_samples[-10:]
        loss = sum(s["loss"] for s in recent) / max(1, len(recent))
        avg = sum(s["avg"] for s in recent) / max(1, len(recent))
        color = "#39FF14" if loss < 10 else ("#FFC857" if loss < 50 else "#FF6B7A")
        self.ping_stats.setText(
            f"Mất gói 10 lần gần nhất: {loss:.0f}% • avg {avg:.1f} ms"
        )
        self.ping_stats.setStyleSheet(f"color:{color};")
        self._ok(f"Ping {result.get('host')}: {result.get('avgMs')} ms")

    def _toggle_ping_monitor(self, checked):
        if checked:
            host = self.ping_host.text().strip()
            if not host:
                self.ping_toggle.setChecked(False)
                self._error("Chưa nhập host.")
                return
            self.ping_monitor = PingMonitor(host, self.ping_interval.value(), self)
            self.ping_monitor.sample.connect(self._on_monitor_sample)
            self.ping_monitor.error.connect(self._error)
            self.ping_monitor.finished.connect(
                lambda: self.ping_toggle.setChecked(False)
            )
            self.ping_monitor.start()
            self.ping_toggle.setText("Dừng")
            self._ok(f"Đang ping liên tục {host}...")
        else:
            if self.ping_monitor:
                self.ping_monitor.stop()
                self.ping_monitor.wait(1500)
                self.ping_monitor = None
            self.ping_toggle.setText("Bắt đầu liên tục")

    def _on_monitor_sample(self, result):
        self._record_ping(result)
        if not result.get("ok"):
            self._error(f"Mất kết nối tới {result.get('host')}")
        self.ping_result.append(
            f"{system.time.strftime('%H:%M:%S')}  "
            f"{result.get('avgMs', '-')} ms"
            + ("" if result.get("ok") else "  (mất gói)")
        )

    def _export_ping(self):
        if not self.ping_samples:
            self._error("Chưa có log ping.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Lưu log ping", "ping_log.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["time", "host", "loss", "avg", "min", "max"]
            )
            writer.writeheader()
            writer.writerows(self.ping_samples)
        self._ok(f"Đã lưu {path}")

    # ---------------- ports ----------------
    def _ports_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.port_host = QLineEdit("127.0.0.1")
        row.addWidget(QLabel("Host"))
        row.addWidget(self.port_host)
        self.port_profile = QComboBox()
        self.port_profile.addItems(list(PORT_PROFILES))
        self.port_profile.currentIndexChanged.connect(self._apply_profile)
        row.addWidget(self.port_profile)
        row.addWidget(QLabel("Từ"))
        self.port_from = QLineEdit("1")
        self.port_from.setFixedWidth(60)
        row.addWidget(self.port_from)
        row.addWidget(QLabel("Đến"))
        self.port_to = QLineEdit("1024")
        self.port_to.setFixedWidth(70)
        row.addWidget(self.port_to)
        self.port_scan_btn = QPushButton("Quét")
        self.port_scan_btn.clicked.connect(self._scan_ports)
        row.addWidget(self.port_scan_btn)
        self.port_cancel_btn = QPushButton("Hủy")
        self.port_cancel_btn.setObjectName("danger")
        self.port_cancel_btn.setEnabled(False)
        row.addWidget(self.port_cancel_btn)
        layout.addLayout(row)

        self.port_progress = QProgressBar()
        self.port_progress.setValue(0)
        layout.addWidget(self.port_progress)

        self.port_table = make_table(["Port", "Service", "Banner"])
        self.port_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.port_table.customContextMenuRequested.connect(self._port_menu)
        layout.addWidget(self.port_table)
        export = QPushButton("Export CSV")
        export.setObjectName("ghost")
        export.clicked.connect(lambda: export_table(self.port_table, self))
        layout.addWidget(export)
        return widget

    def _apply_profile(self, index):
        key = self.port_profile.currentText()
        ports = PORT_PROFILES.get(key)
        if ports is None:
            return
        self.port_from.setText(str(min(ports)))
        self.port_to.setText(str(max(ports)))

    def _scan_ports(self):
        try:
            start, end = int(self.port_from.text()), int(self.port_to.text())
        except ValueError:
            self._error("Port phải là số.")
            return
        if end < start or end - start > 65535:
            self._error("Khoảng port không hợp lệ.")
            return
        host = self.port_host.text().strip()
        self.port_items = []
        fill_table(self.port_table, [])
        self.port_progress.setValue(0)
        self.port_scan_btn.setEnabled(False)
        self.port_cancel_btn.setEnabled(True)
        self._ok(f"Đang quét {host}:{start}-{end}...")

        key = self.port_profile.currentText()
        if key == "LAN share":
            fn = nettools.scan_port_list_progress
            args = (host, PORT_PROFILES[key])
        elif key == "Common ports":
            fn = nettools.scan_port_list_progress
            args = (host, PORT_PROFILES[key])
        else:
            fn = nettools.scan_ports_progress
            args = (host, start, end)

        worker = self._run(
            fn, self._on_ports, *args,
            progress=lambda value: self.port_progress.setValue(value),
        )
        worker.finished.connect(lambda: self.port_cancel_btn.setEnabled(False))
        worker.finished.connect(lambda: self.port_scan_btn.setEnabled(True))
        self._port_worker = worker
        self.port_cancel_btn.clicked.connect(worker.cancel, Qt.UniqueConnection)

    def _on_ports(self, ports):
        self.port_items = ports or []
        fill_table(self.port_table, [
            [p["port"], p["service"], p.get("banner", "")] for p in self.port_items
        ])
        self.port_progress.setValue(100)
        self._ok(f"Tìm thấy {len(self.port_items)} cổng mở.")

    def _port_menu(self, pos):
        index = self.port_table.indexAt(pos)
        item = self.port_items[index.row()] if index.isValid() and index.row() < len(self.port_items) else None
        menu = QMenu(self)
        if item:
            port = item["port"]
            host = self.port_host.text().strip()
            menu.addAction("Mở HTTP", lambda: self._open_service("http", host, port))
            menu.addAction("Ping host", lambda: self._lan_ping_ip(host))
            menu.addAction(
                "Copy link",
                lambda: QApplication.clipboard().setText(f"http://{host}:{port}"),
            )
        else:
            menu.addAction("Quét lại", self._scan_ports)
        menu.exec(self.port_table.viewport().mapToGlobal(pos))

    # ---------------- wifi ----------------
    def _wifi_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Hotspot card
        hs_card = QFrame()
        hs_card.setStyleSheet("QFrame{background:#111827;border:1px solid #24304A;border-radius:10px;padding:6px 10px;}")
        hs_layout = QHBoxLayout(hs_card)
        hs_title = QLabel("📡 Wi-Fi Hotspot:")
        hs_title.setStyleSheet("font-weight:700;color:#38BDF8;")
        hs_layout.addWidget(hs_title)

        self.hs_ssid = QLineEdit("PC_NetShare_Hotspot")
        self.hs_ssid.setPlaceholderText("SSID")
        self.hs_ssid.setMaximumWidth(160)
        hs_layout.addWidget(self.hs_ssid)

        self.hs_pass = QLineEdit("12345678")
        self.hs_pass.setPlaceholderText("Mật khẩu (>=8 ký tự)")
        self.hs_pass.setMaximumWidth(140)
        hs_layout.addWidget(self.hs_pass)

        self.hs_toggle = QPushButton("⚡ Bật Hotspot")
        self.hs_toggle.setStyleSheet("QPushButton{background:#0284C7;color:#FFF;font-weight:700;border-radius:6px;padding:6px 12px;}")
        self.hs_toggle.clicked.connect(self._toggle_wifi_hotspot)
        hs_layout.addWidget(self.hs_toggle)

        self.hs_status = QLabel("Trạng thái: Tắt")
        self.hs_status.setStyleSheet("color:#94A3B8;font-size:11px;")
        hs_layout.addWidget(self.hs_status)
        hs_layout.addStretch(1)
        layout.addWidget(hs_card)

        row = QHBoxLayout()
        scan = QPushButton("Quét Wi-Fi")
        scan.clicked.connect(self._scan_wifi)
        row.addWidget(scan)
        password = QPushButton("Copy mật khẩu Wi-Fi")
        password.setObjectName("ghost")
        password.clicked.connect(self._wifi_password)
        row.addWidget(password)
        analyze = QPushButton("Phân tích kênh")
        analyze.setObjectName("ghost")
        analyze.clicked.connect(self._wifi_channels)
        row.addWidget(analyze)
        export = QPushButton("Export CSV")
        export.setObjectName("ghost")
        export.clicked.connect(lambda: export_table(self.wifi_table, self))
        row.addWidget(export)
        row.addStretch(1)
        layout.addLayout(row)

        self.wifi_info = QLabel("")
        self.wifi_info.setObjectName("muted")
        layout.addWidget(self.wifi_info)
        self.wifi_table = make_table(["SSID", "Tín hiệu", "Kênh", "Băng", "BSSID", "Xác thực"])
        self.wifi_table.doubleClicked.connect(self._wifi_password)
        layout.addWidget(self.wifi_table)
        self.wifi_items = []
        return widget

    def _toggle_wifi_hotspot(self):
        is_on = "Tắt" in self.hs_toggle.text()
        new_state = not is_on
        ssid = self.hs_ssid.text().strip() or "PC_NetShare_Hotspot"
        password = self.hs_pass.text().strip() or "12345678"

        ok, msg = nettools.toggle_hotspot(new_state, ssid, password)
        if ok:
            if new_state:
                self.hs_toggle.setText("⏹ Tắt Hotspot")
                self.hs_toggle.setStyleSheet("QPushButton{background:#EF4444;color:#FFF;font-weight:700;border-radius:6px;padding:6px 12px;}")
                self.hs_status.setText(f"Đang phát: {ssid}")
                self.hs_status.setStyleSheet("color:#34D399;font-weight:600;")
            else:
                self.hs_toggle.setText("⚡ Bật Hotspot")
                self.hs_toggle.setStyleSheet("QPushButton{background:#0284C7;color:#FFF;font-weight:700;border-radius:6px;padding:6px 12px;}")
                self.hs_status.setText("Trạng thái: Tắt")
                self.hs_status.setStyleSheet("color:#94A3B8;")
            self._ok(msg)
        else:
            self._warn(msg)

    def _scan_wifi(self):
        self._run(system.wifi_networks, self._on_wifi)

    def _on_wifi(self, data):
        data = data or {}
        self.wifi_items = data.get("networks", [])
        self.wifi_table.setRowCount(0)
        for item in self.wifi_items:
            row = self.wifi_table.rowCount()
            self.wifi_table.insertRow(row)
            signal = int(item.get("signal", 0) or 0)
            bar = ("█" * max(0, signal // 10)).ljust(10, "·")
            values = [
                item["ssid"], f"{bar} {signal}%", item["channel"],
                item["band"], item["bssid"], item.get("auth", ""),
            ]
            for col, value in enumerate(values):
                self.wifi_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.wifi_info.setText(
            f"Đang nối: {data.get('current', '') or '(chưa rõ)'} • {len(self.wifi_items)} mạng"
        )
        self._ok("Đã quét Wi-Fi.")

    def _wifi_password(self, *_args):
        row = self.wifi_table.currentRow()
        ssid = ""
        if 0 <= row < len(self.wifi_items):
            ssid = self.wifi_items[row]["ssid"]
        if not ssid:
            ssid = (self.wifi_info.text().split("Đang nối:")[-1].split("•")[0]).strip()
        if not ssid or ssid.startswith("(chưa"):
            self._error("Chọn SSID để lấy mật khẩu.")
            return
        password = nettools.wifi_password(ssid)
        if password:
            QApplication.clipboard().setText(password)
            QMessageBox.information(self, "Wi-Fi", f"Mật khẩu '{ssid}' đã được copy.")
            self._ok("Đã copy mật khẩu Wi-Fi.")
        else:
            self._error("Không đọc được mật khẩu (profile chưa lưu?).")

    def _wifi_channels(self):
        counts = {"1": 0, "6": 0, "11": 0, "khác": 0}
        for item in self.wifi_items:
            channel = str(item.get("channel", ""))
            if "2.4" in str(item.get("band", "")) or channel.isdigit():
                counts[channel if channel in ("1", "6", "11") else "khác"] += 1
        best = min(("1", "6", "11"), key=lambda ch: counts[ch])
        self.wifi_info.setText(
            f"Kênh 1: {counts['1']} · 6: {counts['6']} · 11: {counts['11']} "
            f"· khác: {counts['khác']} → nên dùng kênh {best}"
        )
        self._ok(f"Gợi ý kênh ít chồng chéo: {best}")

    # ---------------- traceroute ----------------
    def _trace_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.trace_host = QLineEdit("google.com")
        row.addWidget(self.trace_host)
        button = QPushButton("Trace")
        button.clicked.connect(self._do_trace)
        row.addWidget(button)
        export = QPushButton("Copy kết quả")
        export.setObjectName("ghost")
        export.clicked.connect(
            lambda: QApplication.clipboard().setText(self.trace_result.toPlainText())
        )
        row.addWidget(export)
        layout.addLayout(row)
        self.trace_result = QTextEdit()
        self.trace_result.setReadOnly(True)
        layout.addWidget(self.trace_result)
        return widget

    def _do_trace(self):
        self.trace_result.setPlainText("Đang trace...")
        self._run(
            system.traceroute, self._on_trace, self.trace_host.text().strip()
        )

    def _on_trace(self, hops):
        self.trace_result.setPlainText(
            "\n".join(h["line"] for h in (hops or [])) or "Không có kết quả."
        )
        self._ok("Hoàn tất traceroute.")

    # ---------------- netstat ----------------
    def _netstat_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.net_filter = QLineEdit()
        self.net_filter.setPlaceholderText("Lọc port / PID / process / IP...")
        self.net_filter.textChanged.connect(lambda _: self._render_netstat())
        row.addWidget(self.net_filter, 1)
        self.net_group = QCheckBox("Gom theo process")
        row.addWidget(self.net_group)
        self.net_auto = QCheckBox("Auto 3s")
        self.net_auto.toggled.connect(self._toggle_netstat_auto)
        row.addWidget(self.net_auto)
        refresh = QPushButton("Làm mới")
        refresh.clicked.connect(self._do_netstat)
        row.addWidget(refresh)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Ai dùng cổng:"))
        self.net_port = QSpinBox()
        self.net_port.setRange(1, 65535)
        self.net_port.setValue(8080)
        row2.addWidget(self.net_port)
        find = QPushButton("Kiểm tra")
        find.setObjectName("ghost")
        find.clicked.connect(self._find_port_owner)
        row2.addWidget(find)
        kill = QPushButton("Kill PID")
        kill.setObjectName("danger")
        kill.clicked.connect(self._kill_selected)
        row2.addWidget(kill)
        export = QPushButton("Export CSV")
        export.setObjectName("ghost")
        export.clicked.connect(lambda: export_table(self.netstat_table, self))
        row2.addWidget(export)
        row2.addStretch(1)
        layout.addLayout(row2)

        self.netstat_table = make_table(["Port", "State", "PID", "Process", "Remote"])
        self.netstat_table.itemSelectionChanged.connect(self._netstat_selection)
        layout.addWidget(self.netstat_table)
        self.netstat_rows = []
        self.netstat_timer = QTimer(self)
        self.netstat_timer.timeout.connect(self._do_netstat)
        self.net_selected_pid = ""
        return widget

    def _toggle_netstat_auto(self, enabled):
        if enabled:
            self.netstat_timer.start(3000)
        else:
            self.netstat_timer.stop()

    def _do_netstat(self):
        self._run(system.netstat, self._on_netstat)

    def _on_netstat(self, rows):
        self.netstat_rows = rows or []
        self._render_netstat()
        self._ok(f"{len(self.netstat_rows)} kết nối TCP.")

    def _render_netstat(self):
        query = self.net_filter.text().strip().lower()
        rows = [
            row for row in self.netstat_rows
            if not query or any(query in str(v).lower() for v in row.values())
        ]
        if self.net_group.isChecked():
            groups = {}
            for row in rows:
                key = (row["process"], row["pid"])
                groups.setdefault(key, []).append(str(row["port"]))
            display = [
                {"port": ", ".join(ports[:8]), "state": "GROUP",
                 "pid": pid, "process": name, "remote": f"{len(ports)} kết nối"}
                for (name, pid), ports in groups.items()
            ]
        else:
            display = rows
        fill_table(self.netstat_table, [
            [r["port"], r["state"], r["pid"], r["process"], r["remote"]]
            for r in display
        ])
        for row_index, row in enumerate(display):
            if int(str(row["port"]).split(",")[0] or 0) in (8080, 2121, 445):
                for col in range(5):
                    item = self.netstat_table.item(row_index, col)
                    if item:
                        item.setBackground(QBrush(QColor("#143A2B")))

    def _netstat_selection(self):
        row = self.netstat_table.currentRow()
        if 0 <= row < self.netstat_table.rowCount():
            item = self.netstat_table.item(row, 2)
            self.net_selected_pid = item.text() if item else ""

    def _find_port_owner(self):
        port = self.net_port.value()
        owners = [r for r in self.netstat_rows if r["port"] == port]
        if not owners:
            self._ok(f"Không có process nào nghe cổng {port}.")
            return
        text = "\n".join(
            f"PID {r['pid']} · {r['process'] or '(unknown)'} · {r['state']}"
            for r in owners
        )
        QMessageBox.information(self, f"Cổng {port}", text)

    def _kill_selected(self):
        if not self.net_selected_pid or self.net_selected_pid == "PID":
            self._error("Chọn một dòng có PID.")
            return
        answer = QMessageBox.question(
            self, "Kill process", f"Kết thúc PID {self.net_selected_pid}?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        ok, message = nettools.kill_pid(self.net_selected_pid)
        (self._ok if ok else self._error)(message)
        self._do_netstat()

    # ---------------- ip tools ----------------
    def _ip_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.ip_input = QLineEdit(f"{local_ip()}/24")
        row.addWidget(QLabel("IP/CIDR"))
        row.addWidget(self.ip_input)
        calc = QPushButton("Tính subnet")
        calc.clicked.connect(self._calc_subnet)
        row.addWidget(calc)
        layout.addLayout(row)

        self.ip_result = QLabel("")
        self.ip_result.setObjectName("muted")
        self.ip_result.setWordWrap(True)
        layout.addWidget(self.ip_result)

        row2 = QHBoxLayout()
        self.dns_input = QLineEdit("google.com")
        row2.addWidget(QLabel("DNS"))
        row2.addWidget(self.dns_input)
        lookup = QPushButton("Phân giải")
        lookup.clicked.connect(self._dns_lookup)
        row2.addWidget(lookup)
        gateway = QPushButton("Gateway")
        gateway.setObjectName("ghost")
        gateway.clicked.connect(
            lambda: self._ok(f"Default gateway: {nettools.default_gateway()}")
        )
        row2.addWidget(gateway)
        public = QPushButton("Public IP")
        public.setObjectName("ghost")
        public.clicked.connect(self._public_ip)
        row2.addWidget(public)
        layout.addLayout(row2)

        self.adapter_table = make_table(["IP", "Loại", "Adapter"])
        layout.addWidget(self.adapter_table)
        mdn_row = QHBoxLayout()
        self.mdns_button = QPushButton("mDNS: đang bật")
        self.mdns_button.setCheckable(True)
        self.mdns_button.setChecked(STATE.mdns is not None)
        self.mdns_button.clicked.connect(self._toggle_mdns)
        mdn_row.addWidget(self.mdns_button)
        mdn_row.addWidget(QLabel("Truy cập: http://pcnetshare.local:8080"))
        mdn_row.addStretch(1)
        layout.addLayout(mdn_row)
        layout.addWidget(QLabel("Chuột phải vào IP trong bảng để copy."))

        self.adapter_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.adapter_table.customContextMenuRequested.connect(self._adapter_menu)
        self._fill_adapters()
        return widget

    def _fill_adapters(self):
        rows = [[i["ip"], i["kind"], i["name"]] for i in interface_ips()]
        fill_table(self.adapter_table, rows)
        self._adapters = interface_ips()

    def _adapter_menu(self, pos):
        row = self.adapter_table.indexAt(pos)
        if not row.isValid():
            return
        ip = self.adapter_table.item(row.row(), 0).text()
        menu = QMenu(self)
        menu.addAction("Copy IP", lambda: QApplication.clipboard().setText(ip))
        menu.addAction(
            "Copy URL HTTP", lambda: QApplication.clipboard().setText(f"http://{ip}:8080/")
        )
        menu.exec(self.adapter_table.viewport().mapToGlobal(pos))

    def _calc_subnet(self):
        result = nettools.ip_calc(self.ip_input.text())
        if not result.get("ok"):
            self._error(result.get("error", "IP không hợp lệ."))
            return
        self.ip_result.setText(
            f"IP: {result['ip']} · Mask: {result['mask']} (/ {result['prefix']})\n"
            f"Network: {result['network']} · Broadcast: {result['broadcast']}\n"
            f"Range: {result['first']} → {result['last']} · {result['count']} IP"
        )
        self._ok("Đã tính subnet.")

    def _dns_lookup(self):
        host = self.dns_input.text().strip()
        if not host:
            return
        results = nettools.dns_lookup(host)
        if results:
            self._ok(f"{host} → {', '.join(results)}")
            QApplication.clipboard().setText("\n".join(results))
        else:
            self._error("Không phân giải được.")

    def _public_ip(self):
        self._run(
            system.public_ip,
            lambda ip: self._ok(f"Public IP: {ip}") if ip else self._error("Không lấy được public IP."),
        )

    def _toggle_mdns(self, checked):
        STATE.set_mdns(checked)
        active = STATE.mdns is not None
        self.mdns_button.setChecked(active)
        self.mdns_button.setText("mDNS: đang bật" if active else "mDNS: đang tắt")
        (self._ok if active else self._error)(
            "Đã bật pcnetshare.local" if active else "Đã tắt mDNS"
        )

    # ---------------- wol ----------------
    def _wol_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        row.addWidget(QLabel("Thiết bị đã quét:"))
        self.wol_devices = QComboBox()
        self.wol_devices.addItem("(chọn hoặc nhập MAC)")
        row.addWidget(self.wol_devices, 1)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("MAC"))
        self.wol_mac = QLineEdit()
        row2.addWidget(self.wol_mac, 1)
        send = QPushButton("Gửi magic packet")
        send.clicked.connect(self._send_wol)
        row2.addWidget(send)
        layout.addLayout(row2)

        self.wol_log = QTextEdit()
        self.wol_log.setReadOnly(True)
        self.wol_log.setMaximumHeight(120)
        layout.addWidget(self.wol_log)
        layout.addWidget(QLabel(
            "Gửi UDP tới 255.255.255.255:9 và broadcast subnet. "
            "Thiết bị cần bật Wake-on-LAN trong BIOS/driver."
        ))
        return widget

    def _fill_wol_devices(self):
        if not hasattr(self, "wol_devices"):
            return
        current = self.wol_devices.currentText()
        self.wol_devices.clear()
        self.wol_devices.addItem("(chọn hoặc nhập MAC)")
        for item in self.lan_items:
            if item.get("mac"):
                label = item.get("saved") or item.get("hostname") or item["ip"]
                self.wol_devices.addItem(f"{label} · {item['mac']}", item["mac"])
        index = self.wol_devices.findText(current)
        if index >= 0:
            self.wol_devices.setCurrentIndex(index)

    def _send_wol(self):
        mac = self.wol_devices.currentData() or self.wol_mac.text().strip()
        if mac:
            self.wol_mac.setText(mac)
        ok, message = nettools.wake_on_lan(mac)
        self.wol_log.append(message)
        (self._ok if ok else self._error)(message)

    # ---------------- speed ----------------
    def _speed_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        row.addWidget(QLabel("Server"))
        self.speed_url = QLineEdit(f"http://{local_ip()}:8080")
        row.addWidget(self.speed_url, 1)
        row.addWidget(QLabel("MB"))
        self.speed_size = QSpinBox()
        self.speed_size.setRange(1, 64)
        self.speed_size.setValue(8)
        row.addWidget(self.speed_size)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        down = QPushButton("Download")
        down.clicked.connect(self._speed_download)
        row2.addWidget(down)
        up = QPushButton("Upload")
        up.clicked.connect(self._speed_upload)
        row2.addWidget(up)
        row2.addStretch(1)
        layout.addLayout(row2)

        self.speed_progress = QProgressBar()
        self.speed_progress.setRange(0, 0)
        self.speed_progress.setVisible(False)
        layout.addWidget(self.speed_progress)
        self.speed_result = QLabel("Chưa đo.")
        self.speed_result.setObjectName("muted")
        layout.addWidget(self.speed_result)
        self.speed_spark = Sparkline("#22D3EE")
        layout.addWidget(self.speed_spark)
        self.speed_history = []
        layout.addStretch(1)
        return widget

    def _base_speed_url(self):
        value = self.speed_url.text().strip().rstrip("/")
        return value or f"http://{local_ip()}:8080"

    def _speed_start(self):
        self.speed_progress.setVisible(True)
        self._ok("Đang đo tốc độ...")

    def _speed_done(self, data):
        self.speed_progress.setVisible(False)
        megabytes, seconds = data
        mbps = megabytes * 8 / seconds
        self.speed_history.append(mbps)
        self.speed_history = self.speed_history[-80:]
        self.speed_spark.set_values(self.speed_history)
        self.speed_result.setText(
            f"{megabytes:.1f} MB / {seconds:.2f}s → {mbps:.1f} Mbps"
        )
        self._ok(f"Tốc độ: {mbps:.1f} Mbps")

    def _speed_download(self):
        self._speed_start()
        url = f"{self._base_speed_url()}/api/speed?size={self.speed_size.value()}"
        self._run(nettools.download_speed, self._speed_done, url)

    def _speed_upload(self):
        self._speed_start()
        url = f"{self._base_speed_url()}/api/speed"
        self._run(
            lambda: nettools.upload_speed(url, self.speed_size.value()),
            self._speed_done,
        )
