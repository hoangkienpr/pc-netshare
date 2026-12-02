import json
import os
import sys
import winreg
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..services.system import CONFIG_DIR, STATE, all_local_ips, local_ip, set_preferred_ip


class SettingsPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)
        title = QLabel("Cài đặt"); title.setObjectName("title"); root.addWidget(title)
        sub = QLabel("Cài đặt trung tâm - gọn, áp dụng ngay."); sub.setObjectName("subtitle"); root.addWidget(sub)

        card = QFrame(); card.setObjectName("card")
        lay = QVBoxLayout(card); lay.setContentsMargins(14,12,14,12); lay.setSpacing(8)

        self.chk_tray = QCheckBox("Thu nhỏ vào khay khi đóng cửa sổ")
        self.chk_tray.toggled.connect(self._set_tray)
        lay.addWidget(self.chk_tray)

        self.chk_startup = QCheckBox("Khởi động cùng Windows (HKCU Run)")
        self.chk_startup.toggled.connect(self._set_startup)
        lay.addWidget(self.chk_startup)

        row = QHBoxLayout()
        row.addWidget(QLabel("IP ưu tiên:"))
        self.ip_combo = QComboBox()
        self.ip_combo.currentIndexChanged.connect(self._set_ip)
        row.addWidget(self.ip_combo, 1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        for txt, fn in [("Mở thư mục config", self._open_config), ("Export cài đặt", self._export), ("Import cài đặt", self._import), ("Xóa cache cast", self._clear_cast_cache)]:
            b = QPushButton(txt); b.setObjectName("ghost"); b.clicked.connect(fn); row2.addWidget(b)
        row2.addStretch(1)
        lay.addLayout(row2)

        self.status = QLabel(""); self.status.setObjectName("muted"); self.status.setWordWrap(True)
        lay.addWidget(self.status)
        root.addWidget(card)
        root.addStretch(1)
        self.refresh()

    def _ui_path(self):
        return CONFIG_DIR / "ui_settings.json"

    def _load_ui(self):
        try: return json.loads(self._ui_path().read_text(encoding="utf-8"))
        except Exception: return {}

    def _save_ui(self, data):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._ui_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def refresh(self):
        ui = self._load_ui()
        self.chk_tray.blockSignals(True); self.chk_tray.setChecked(bool(ui.get("minimize_to_tray", True))); self.chk_tray.blockSignals(False)
        self.chk_startup.blockSignals(True); self.chk_startup.setChecked(self._startup_enabled()); self.chk_startup.blockSignals(False)
        self.ip_combo.blockSignals(True)
        self.ip_combo.clear(); self.ip_combo.addItem("Tự động", "")
        cur = local_ip()
        for ip in all_local_ips():
            self.ip_combo.addItem(ip, ip)
        pref = ""
        try:
            from ..services.system import CONFIG_FILE
            pref = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("preferred_ip", "")
        except Exception: pass
        i = self.ip_combo.findData(pref)
        self.ip_combo.setCurrentIndex(i if i >= 0 else 0)
        self.ip_combo.blockSignals(False)
        self.status.setText(f"Config: {CONFIG_DIR} | IP hiện tại: {cur}")

    def on_show(self):
        self.refresh()

    def _set_tray(self, v):
        ui = self._load_ui(); ui["minimize_to_tray"] = bool(v); self._save_ui(ui)
        self.status.setText("Đã lưu cài đặt khay hệ thống.")

    def _startup_enabled(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
                winreg.QueryValueEx(k, "PCNetShare")
                return True
        except Exception:
            return False

    def _set_startup(self, v):
        try:
            key = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                if v:
                    exe = sys.executable if getattr(sys, "frozen", False) else f'"{sys.executable}" "{Path(__file__).resolve().parents[2] / "main_py.py"}"'
                    winreg.SetValueEx(k, "PCNetShare", 0, winreg.REG_SZ, exe)
                else:
                    try: winreg.DeleteValue(k, "PCNetShare")
                    except FileNotFoundError: pass
            self.status.setText("Đã cập nhật khởi động cùng Windows.")
        except Exception as e:
            QMessageBox.warning(self, "Startup", str(e))

    def _set_ip(self, _):
        set_preferred_ip(self.ip_combo.currentData() or "")
        try: STATE.save()
        except Exception: pass
        self.status.setText(f"IP ưu tiên: {self.ip_combo.currentData() or 'Tự động'}")

    def _open_config(self):
        try: os.startfile(str(CONFIG_DIR))
        except Exception as e: QMessageBox.warning(self, "Config", str(e))

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export cài đặt", "pcnetshare_settings.json", "JSON (*.json)")
        if not path: return
        data = {}
        for f in sorted(CONFIG_DIR.glob("*.json")):
            try: data[f.name] = json.loads(f.read_text(encoding="utf-8"))
            except Exception: pass
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.status.setText(f"Đã export: {path}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import cài đặt", "", "JSON (*.json)")
        if not path: return
        try: data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as e: QMessageBox.warning(self, "Import", str(e)); return
        for name, content in (data or {}).items():
            try: (CONFIG_DIR / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception: pass
        self.status.setText("Đã import. Một số cài đặt cần khởi động lại app.")

    def _clear_cast_cache(self):
        p = CONFIG_DIR / "cast_cache"
        n = 0
        if p.exists():
            for f in p.rglob("*"):
                if f.is_file():
                    try: f.unlink(); n += 1
                    except Exception: pass
        self.status.setText(f"Đã xóa cache cast: {n} file.")
