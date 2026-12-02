import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from ..services import tweaks as tw


class ActionWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            ok, msg = self.fn()
            self.done.emit(bool(ok), str(msg))
        except Exception as e:
            self.done.emit(False, str(e))


class TweakCard(QFrame):
    def __init__(self, tweak: tw.Tweak, on_log, on_refresh):
        super().__init__()
        self.tweak = tweak
        self.on_log = on_log
        self.on_refresh = on_refresh
        self.worker = None
        self.setObjectName("card")
        self.setStyleSheet("""
            QFrame#card { background: #151C2C; border: 1px solid #24304A; border-radius: 12px; }
            QLabel#tname { color: #E6EDF7; font-size: 13px; font-weight: 700; }
            QLabel#tdesc { color: #94A3B8; font-size: 11px; }
            QLabel#badge { border-radius: 8px; padding: 2px 8px; font-size: 10px; font-weight: 700; }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        top = QHBoxLayout()
        name = QLabel(tweak.name)
        name.setObjectName("tname")
        top.addWidget(name, 1)

        risk_colors = {"safe": ("#1E3A2A", "#7CE7A7"), "advanced": ("#3A331E", "#F8D477"), "risky": ("#3A1F2A", "#FF6B7A")}
        bg, fg = risk_colors.get(tweak.risk, ("#22314D", "#C4CDDF"))
        badge = QLabel({"safe": "An toàn", "advanced": "Nâng cao", "risky": "Rủi ro"}.get(tweak.risk, tweak.risk))
        badge.setObjectName("badge")
        badge.setStyleSheet(f"QLabel#badge {{ background:{bg}; color:{fg}; }}")
        top.addWidget(badge)
        if tweak.admin:
            ab = QLabel("Admin")
            ab.setObjectName("badge")
            ab.setStyleSheet("QLabel#badge { background:#22314D; color:#93C5FD; }")
            top.addWidget(ab)
        lay.addLayout(top)

        desc = QLabel(tweak.desc)
        desc.setObjectName("tdesc")
        desc.setWordWrap(True)
        lay.addWidget(desc)

        bottom = QHBoxLayout()
        self.status = QLabel("...")
        self.status.setObjectName("tdesc")
        bottom.addWidget(self.status, 1)

        self.apply_btn = QPushButton("Áp dụng")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self._apply)
        bottom.addWidget(self.apply_btn)

        self.revert_btn = QPushButton("Hoàn tác")
        self.revert_btn.setObjectName("ghost")
        self.revert_btn.clicked.connect(self._revert)
        bottom.addWidget(self.revert_btn)
        lay.addLayout(bottom)

        self.refresh_status()

    def refresh_status(self):
        try:
            state = self.tweak.check()
        except Exception:
            state = None
        if state is True:
            self.status.setText("Trạng thái: ĐANG BẬT")
            self.status.setStyleSheet("color:#7CE7A7; font-size:11px;")
        elif state is False:
            self.status.setText("Trạng thái: đang tắt/mặc định")
            self.status.setStyleSheet("color:#94A3B8; font-size:11px;")
        else:
            self.status.setText("Trạng thái: chưa xác định")
            self.status.setStyleSheet("color:#F8D477; font-size:11px;")

    def _guard_admin(self):
        if self.tweak.admin and not tw.is_admin():
            QMessageBox.warning(self, "Cần Admin", "Tweak này cần chạy ứng dụng với quyền Administrator.")
            return False
        return True

    def _run(self, fn, label):
        if self.worker and self.worker.isRunning():
            return
        self.apply_btn.setEnabled(False)
        self.revert_btn.setEnabled(False)
        self.status.setText(f"Đang {label}...")
        self.worker = ActionWorker(fn)
        self.worker.done.connect(lambda ok, msg: self._done(ok, msg, label))
        self.worker.finished.connect(lambda: (self.apply_btn.setEnabled(True), self.revert_btn.setEnabled(True)))
        self.worker.start()

    def _done(self, ok, msg, label):
        self.on_log(("✅" if ok else "❌") + f" {self.tweak.name}: {msg}")
        self.refresh_status()
        self.on_refresh()

    def _confirm_diff(self, action):
        try:
            cur = self.tweak.check()
        except Exception:
            cur = None
        target = True if action == "apply" else False
        msg = f"{self.tweak.name}\nHành động: {'Áp dụng' if target else 'Hoàn tác'}\nTrạng thái: {cur} -> {target}\nRủi ro: {self.tweak.risk}\nAdmin: {'Có' if self.tweak.admin else 'Không'}"
        if self.tweak.risk in ("advanced", "risky") or self.tweak.admin:
            msg += "\n\nKhuyến nghị tạo Restore Point trước."
        return QMessageBox.question(self, "Xác nhận thay đổi", msg, QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes

    def _run_with_history(self, fn, label, action):
        def wrapped():
            try:
                before = self.tweak.check()
            except Exception:
                before = None
            ok, msg = fn()
            try:
                after = self.tweak.check()
            except Exception:
                after = None
            tw.record_history(self.tweak.id, self.tweak.name, action, ok, msg, before=before, after=after)
            return ok, msg
        self._run(wrapped, label)

    def _apply(self):
        if not self._guard_admin():
            return
        if not self._confirm_diff("apply"):
            return
        self._run_with_history(self.tweak.apply, "áp dụng", "apply")

    def _revert(self):
        if not self._guard_admin():
            return
        if not self._confirm_diff("revert"):
            return
        self._run_with_history(self.tweak.revert, "hoàn tác", "revert")


class TweaksPage(QWidget):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.workers = []
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        title = QLabel("Windows Tweaks")
        title.setObjectName("title")
        root.addWidget(title)
        sub = QLabel("Tweak an toàn, có Apply/Revert, backup, lịch sử. Tạo Restore Point trước khi đổi nâng cao.")
        sub.setObjectName("subtitle"); sub.setWordWrap(True)
        root.addWidget(sub)

        top = QHBoxLayout()
        self.admin_label = QLabel()
        top.addWidget(self.admin_label, 1)
        self.filter = QComboBox(); self.filter.addItems(["Tất cả", "An toàn", "Nâng cao"])
        self.filter.currentIndexChanged.connect(self._rebuild)
        top.addWidget(self.filter)
        self.profile_combo = QComboBox()
        self._refresh_profiles()
        top.addWidget(self.profile_combo)
        for txt, fn in [("Xem trước", self._preview_profile), ("Áp dụng", self._apply_profile),
                        ("Lưu profile", self._save_custom_profile), ("Xóa profile", self._delete_custom_profile),
                        ("Backup", self._backup_states), ("Restore", self._restore_states),
                        ("Undo", self._undo_last), ("Restore Point", self._restore_point), ("Làm mới", self.refresh_all)]:
            b = QPushButton(txt); b.setObjectName("ghost"); b.clicked.connect(fn); top.addWidget(b)
        root.addLayout(top)

        self.tabs = QTabWidget(); self.tabs.setDocumentMode(True)
        root.addWidget(self.tabs, 1)

        # --- Tab Tweaks ---
        tweaks_tab = QWidget(); tlay = QVBoxLayout(tweaks_tab); tlay.setContentsMargins(0,0,0,0); tlay.setSpacing(6)
        act1 = QHBoxLayout()
        for text, fn in [("Restart Explorer", self._restart_explorer), ("Flush DNS", lambda: self._run_action(tw.flush_dns, "Flush DNS")),
                         ("Reset Winsock", lambda: self._run_action(tw.reset_winsock, "Reset Winsock")), ("Dọn Temp", lambda: self._run_action(tw.clean_temp, "Dọn rác")),
                         ("Dọn cache WU", self._clean_wu_cache), ("Preview dọn dẹp", self._cleanup_preview), ("God Mode", lambda: self._run_action(tw.create_god_mode, "God Mode"))]:
            b = QPushButton(text); b.setObjectName("ghost"); b.clicked.connect(fn); act1.addWidget(b)
        act1.addStretch(1); tlay.addLayout(act1)
        act2 = QHBoxLayout()
        act2.addWidget(QLabel("DNS:"))
        self.dns_combo = QComboBox(); self.dns_combo.addItems(["Auto (DHCP)", "Cloudflare", "Google"]); act2.addWidget(self.dns_combo)
        b = QPushButton("Áp dụng DNS"); b.setObjectName("ghost"); b.clicked.connect(self._apply_dns); act2.addWidget(b)
        b = QPushButton("Reset mạng"); b.setObjectName("ghost"); b.clicked.connect(self._reset_network); act2.addWidget(b)
        act2.addWidget(QLabel("Pause Update:"))
        self.pause_days = QSpinBox(); self.pause_days.setRange(1,35); self.pause_days.setValue(7); self.pause_days.setSuffix("d"); act2.addWidget(self.pause_days)
        b = QPushButton("Tạm dừng"); b.setObjectName("ghost"); b.clicked.connect(self._pause_update); act2.addWidget(b)
        b = QPushButton("Tiếp tục"); b.setObjectName("ghost"); b.clicked.connect(lambda: self._run_action(tw.resume_windows_update, "Resume Update")); act2.addWidget(b)
        b = QPushButton("SFC"); b.setObjectName("ghost"); b.clicked.connect(self._run_sfc); act2.addWidget(b)
        b = QPushButton("DISM"); b.setObjectName("ghost"); b.clicked.connect(self._run_dism); act2.addWidget(b)
        b = QPushButton("CHKDSK"); b.setObjectName("ghost"); b.clicked.connect(self._schedule_chkdsk); act2.addWidget(b)
        b = QPushButton("Trạng thái kích hoạt Win"); b.setObjectName("ghost"); b.clicked.connect(lambda: self._run_action(tw.activation_status, "Activation")); act2.addWidget(b)
        b = QPushButton("M? Activation"); b.setObjectName("ghost"); b.clicked.connect(lambda: self._run_action(tw.open_activation_settings, "Activation Settings")); act2.addWidget(b)
        b = QPushButton("Export chẩn đoán"); b.setObjectName("ghost"); b.clicked.connect(self._export_diagnostics); act2.addWidget(b)
        act2.addStretch(1); tlay.addLayout(act2)

        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame)
        self.container = QWidget(); self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0,0,0,0); self.list_layout.setSpacing(6)
        self.scroll.setWidget(self.container); tlay.addWidget(self.scroll, 1)
        self.tabs.addTab(tweaks_tab, "Tweaks")

        # --- Tab Startup ---
        startup_tab = QWidget(); sl = QVBoxLayout(startup_tab); sl.setContentsMargins(0,0,0,0); sl.setSpacing(6)
        sbar = QHBoxLayout()
        sbar.addWidget(QLabel("App khởi động cùng Windows (Registry Run + Startup folder)")); sbar.addStretch(1)
        for txt, fn in [("Làm mới", self._load_startup), ("Bật/Tắt", self._toggle_startup), ("Xóa mục", self._delete_startup)]:
            b = QPushButton(txt); b.setObjectName("ghost"); b.clicked.connect(fn); sbar.addWidget(b)
        sl.addLayout(sbar)
        self.startup_table = QTableWidget(0, 4)
        self.startup_table.setHorizontalHeaderLabels(["Tên", "Lệnh/Đường dẫn", "Nguồn", "Trạng thái"])
        self.startup_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.startup_table.verticalHeader().setVisible(False)
        self.startup_table.setSelectionBehavior(QTableWidget.SelectRows)
        sl.addWidget(self.startup_table, 1)
        self.tabs.addTab(startup_tab, "Startup")

        # --- Tab Services ---
        svc_tab = QWidget(); svl = QVBoxLayout(svc_tab); svl.setContentsMargins(0,0,0,0); svl.setSpacing(6)
        svbar = QHBoxLayout()
        svbar.addWidget(QLabel("Services an toàn (whitelist) - chỉ service phổ biến")); svbar.addStretch(1)
        for txt, fn in [("Làm mới", self._load_services), ("Start", lambda: self._service_action("start")),
                        ("Stop", lambda: self._service_action("stop")), ("Disable", lambda: self._service_action("disable")),
                        ("Auto", lambda: self._service_action("auto"))]:
            b = QPushButton(txt); b.setObjectName("ghost"); b.clicked.connect(fn); svbar.addWidget(b)
        svl.addLayout(svbar)
        self.svc_table = QTableWidget(0, 4)
        self.svc_table.setHorizontalHeaderLabels(["Service", "Tên", "Trạng thái", "Gợi ý"])
        self.svc_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.svc_table.verticalHeader().setVisible(False)
        self.svc_table.setSelectionBehavior(QTableWidget.SelectRows)
        svl.addWidget(self.svc_table, 1)
        self.tabs.addTab(svc_tab, "Services")

        # --- Tab History ---
        hist_tab = QWidget(); hl = QVBoxLayout(hist_tab); hl.setContentsMargins(0,0,0,0); hl.setSpacing(6)
        hbar = QHBoxLayout(); hbar.addWidget(QLabel("Lịch sử thay đổi tweak")); hbar.addStretch(1)
        for txt, fn in [("Làm mới", self._load_history), ("Undo gần nhất", self._undo_last), ("Xóa lịch sử", self._clear_history)]:
            b = QPushButton(txt); b.setObjectName("ghost"); b.clicked.connect(fn); hbar.addWidget(b)
        hl.addLayout(hbar)
        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(["Thời gian", "Tweak", "Hành động", "KQ", "Chi tiết"])
        self.history_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.history_table.verticalHeader().setVisible(False)
        hl.addWidget(self.history_table, 1)
        self.tabs.addTab(hist_tab, "Lịch sử")

        self.log = QLabel("Sẵn sàng.")
        self.log.setObjectName("muted"); self.log.setWordWrap(True)
        root.addWidget(self.log)

        self._update_admin()
        self._rebuild()

    def _update_admin(self):
        admin = tw.is_admin()
        self.admin_label.setText("Quyền: Administrator" if admin else "Quyền: User (một số mục cần Admin)")
        self.admin_label.setStyleSheet(f"color:{'#7CE7A7' if admin else '#F8D477'}; font-size:11px;")

    def _log_msg(self, msg):
        self.log.setText(str(msg))

    def _rebuild(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w: w.deleteLater()
        self.cards = []
        filt = self.filter.currentText()
        tweaks = tw.get_all_tweaks()
        if filt == "An toàn":
            tweaks = [t for t in tweaks if t.risk == "safe"]
        elif filt == "Nâng cao":
            tweaks = [t for t in tweaks if t.risk != "risky"]
        cats = {}
        for t in tweaks: cats.setdefault(t.category, []).append(t)
        for cat, items in cats.items():
            header = QLabel(cat.upper()); header.setObjectName("section")
            self.list_layout.addWidget(header)
            for t in items:
                card = TweakCard(t, self._log_msg, self.refresh_all)
                # compatibility note
                notes = tw.tweak_compat(t)
                if notes:
                    card.status.setText(card.status.text() + "  ?  " + ", ".join(notes))
                self.cards.append(card)
                self.list_layout.addWidget(card)
        self.list_layout.addStretch(1)

    def refresh_all(self):
        self._refresh_profiles()
        for c in self.cards:
            c.refresh_status()
            notes = tw.tweak_compat(c.tweak)
            if notes and "•" not in c.status.text():
                c.status.setText(c.status.text() + "  •  " + ", ".join(notes))
        self._update_admin()
        if self.tabs.currentIndex() == 1: self._load_startup()
        elif self.tabs.currentIndex() == 2: self._load_services()
        elif self.tabs.currentIndex() == 3: self._load_history()

    def _run_action(self, fn, name):
        w = ActionWorker(fn)
        w.done.connect(lambda ok, msg: self._log_msg(("✅ " if ok else "❌ ") + f"{name}: {msg}"))
        w.finished.connect(lambda ww=w: self.workers.remove(ww) if ww in self.workers else None)
        self.workers.append(w); w.start(); self._log_msg(f"Đang chạy {name}...")

    # --- profile / backup / history ---
    def _refresh_profiles(self):
        cur = self.profile_combo.currentData() if self.profile_combo.count() else "safe"
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for pid, prof in tw.all_profiles().items():
            label = prof.get("label", pid)
            if prof.get("custom"):
                label = f"{label} (tùy chỉnh)"
            self.profile_combo.addItem(label, pid)
        idx = self.profile_combo.findData(cur)
        self.profile_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.profile_combo.blockSignals(False)

    def _profile_id(self):
        return self.profile_combo.currentData() or "safe"

    def _save_custom_profile(self):
        name, ok = QInputDialog.getText(self, "Lưu profile", "Tên profile:")
        if not ok or not str(name).strip():
            return
        ids = []
        for t in tw.get_all_tweaks():
            try:
                if t.check() is True:
                    ids.append(t.id)
            except Exception:
                pass
        pid = "custom_" + str(name).strip().lower().replace(" ", "_")[:30]
        tw.save_custom_profile(pid, str(name).strip(), ids)
        self._refresh_profiles()
        i = self.profile_combo.findData(pid)
        if i >= 0: self.profile_combo.setCurrentIndex(i)
        self._log_msg(f"Đã lưu profile '{name}' ({len(ids)} tweak bật).")

    def _delete_custom_profile(self):
        pid = self._profile_id()
        prof = tw.all_profiles().get(pid, {})
        if not prof.get("custom"):
            QMessageBox.information(self, "Profile", "Chỉ có thể xóa profile tùy chỉnh.")
            return
        if QMessageBox.question(self, "Xóa profile", f"Xóa profile '{prof.get('label', pid)}'?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        tw.delete_custom_profile(pid)
        self._refresh_profiles()
        self._log_msg("Đã xóa profile.")

    def _preview_profile(self):
        pid = self._profile_id()
        changes = tw.profile_preview(pid)
        if not changes:
            QMessageBox.information(self, "Preview", "Không có thay đổi cần áp dụng cho profile này.")
            return
        lines = [f"- {c['name']}: {'BẬT' if c['current'] else 'TẮT'} -> {'BẬT' if c['target'] else 'TẮT'}{' (Admin)' if c['admin'] else ''}" for c in changes[:30]]
        QMessageBox.information(self, f"Preview profile", "\n".join(lines))

    def _apply_profile(self):
        pid = self._profile_id()
        changes = tw.profile_preview(pid)
        if changes:
            msg = "Sẽ thay đổi:\n" + "\n".join([f"- {c['name']}: {'BẬT' if c['current'] else 'TẮT'}->{ 'BẬT' if c['target'] else 'TẮT'}" for c in changes[:20]])
            if any(c.get("admin") or c.get("risk") == "advanced" for c in changes):
                msg += "\n\nKhuyến nghị tạo Restore Point trước."
            if QMessageBox.question(self, "Áp dụng profile", msg + "\n\nTiếp tục?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
        self._run_action(lambda: tw.apply_profile(pid), f"Profile {pid}")

    def _backup_states(self):
        path, _ = QFileDialog.getSaveFileName(self, "Backup tweak states", "tweak_backup.json", "JSON (*.json)")
        if not path: return
        ok, msg = tw.backup_tweak_states(path)
        self._log_msg(("? " if ok else "? ") + f"Backup: {msg}")

    def _restore_states(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore tweak states", "", "JSON (*.json)")
        if not path: return
        if QMessageBox.question(self, "Restore", "Áp dụng trạng thái từ backup? (chỉ tweak có trạng thái rõ ràng)", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self._run_action(lambda: tw.restore_tweak_states(path, apply_changes=True), "Restore backup")

    def _undo_last(self):
        self._run_action(tw.undo_last, "Undo")

    def _clear_history(self):
        tw.save_history([])
        self._load_history()
        self._log_msg("Đã xóa lịch sử tweak.")

    def _load_history(self):
        items = tw.load_history()
        self.history_table.setRowCount(0)
        for it in reversed(items[-100:]):
            r = self.history_table.rowCount(); self.history_table.insertRow(r)
            vals = [it.get("ts",""), it.get("name",""), it.get("action",""), "OK" if it.get("ok") else "ERR", str(it.get("msg",""))[:120]]
            for c,v in enumerate(vals):
                self.history_table.setItem(r,c,QTableWidgetItem(str(v)))

    # --- maintenance ---
    def _restore_point(self):
        if not tw.is_admin():
            QMessageBox.warning(self, "Cần Admin", "Tạo Restore Point cần quyền Administrator."); return
        self._run_action(lambda: tw.create_restore_point("PC NetShare Tweak"), "Tạo Restore Point")

    def _restart_explorer(self):
        if QMessageBox.question(self, "Restart Explorer", "Restart Explorer sẽ đóng tạm taskbar/desktop. Tiếp tục?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        self._run_action(tw.restart_explorer, "Restart Explorer")

    def _need_admin(self, name):
        if not tw.is_admin():
            QMessageBox.warning(self, "Cần Admin", f"{name} cần chạy ứng dụng với quyền Administrator.")
            return False
        return True

    def _clean_wu_cache(self):
        if self._need_admin("Dọn cache Windows Update"): self._run_action(tw.clean_windows_update_cache, "Dọn cache WU")

    def _cleanup_preview(self):
        items = tw.cleanup_preview()
        def fmt(b):
            if b is None: return "(không xác định)"
            for u in ["B","KB","MB","GB","TB"]:
                if b < 1024 or u=="TB": return f"{b:.1f} {u}"
                b/=1024
        lines = [f"- {i['label']}: {fmt(i['bytes'])} ({i['path']})" for i in items]
        QMessageBox.information(self, "Preview dọn dẹp", "\n".join(lines))

    def _apply_dns(self):
        if not self._need_admin("Đổi DNS"): return
        profile = {0:"auto",1:"cloudflare",2:"google"}.get(self.dns_combo.currentIndex(),"auto")
        self._run_action(lambda: tw.set_dns(profile), f"Đặt DNS {profile}")

    def _reset_network(self):
        if not self._need_admin("Reset mạng"): return
        if QMessageBox.question(self, "Reset mạng", "Reset Winsock/IP có thể cần khởi động lại máy. Tiếp tục?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        self._run_action(tw.reset_network, "Reset mạng")

    def _pause_update(self):
        if not self._need_admin("Tạm dừng Windows Update"): return
        days = int(self.pause_days.value())
        self._run_action(lambda: tw.pause_windows_update(days), f"Pause Update {days} ngày")

    def _run_sfc(self):
        if not self._need_admin("SFC"): return
        if QMessageBox.question(self, "SFC", "SFC có thể mất khá lâu. Tiếp tục?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        self._run_action(tw.run_sfc, "SFC /scannow")

    def _run_dism(self):
        if not self._need_admin("DISM"): return
        if QMessageBox.question(self, "DISM", "DISM RestoreHealth có thể mất rất lâu. Tiếp tục?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        self._run_action(tw.run_dism, "DISM RestoreHealth")

    def _schedule_chkdsk(self):
        if not self._need_admin("CHKDSK"): return
        if QMessageBox.question(self, "CHKDSK", "Lên lịch chkdsk /F cho C: ở lần khởi động tiếp theo?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        self._run_action(tw.schedule_chkdsk, "CHKDSK C: /F")

    def _export_diagnostics(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export diagnostics", "pcnetshare_diagnostics.json", "JSON (*.json)")
        if not path: return
        ok, msg = tw.export_diagnostics(path)
        self._log_msg(("? " if ok else "? ") + f"Diagnostics: {msg}")

    # --- Startup Manager ---
    def _load_startup(self):
        self.startup_table.setRowCount(0)
        rows = []
        try:
            import winreg
            for root, rname, flag in [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU Run"),
                                       (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM Run")]:
                try:
                    with winreg.OpenKey(root, rname, 0, winreg.KEY_READ) as k:
                        i = 0
                        while True:
                            try:
                                name, val, _ = winreg.EnumValue(k, i)
                                rows.append((name, str(val), flag, "Enabled"))
                            except OSError: break
                            i += 1
                except Exception: pass
        except Exception: pass
        # startup folder
        for label, p in [("Startup User", os.path.join(os.environ.get("APPDATA",""), r"Microsoft\Windows\Start Menu\Programs\Startup")),
                         ("Startup All", os.path.join(os.environ.get("PROGRAMDATA",""), r"Microsoft\Windows\Start Menu\Programs\Startup"))]:
            try:
                if os.path.isdir(p):
                    for n in os.listdir(p):
                        rows.append((n, os.path.join(p,n), label, "Enabled"))
            except Exception: pass
        for name, cmd, src, st in rows:
            r = self.startup_table.rowCount(); self.startup_table.insertRow(r)
            for c,v in enumerate([name,cmd,src,st]):
                self.startup_table.setItem(r,c,QTableWidgetItem(str(v)))

    def _selected_startup(self):
        r = self.startup_table.currentRow()
        if r < 0: return None
        return [self.startup_table.item(r,c).text() if self.startup_table.item(r,c) else "" for c in range(4)]

    def _toggle_startup(self):
        row = self._selected_startup()
        if not row: return
        name, cmd, src, st = row
        if src not in ("HKCU Run", "HKLM Run"):
            QMessageBox.information(self, "Startup", "Chỉ bật/tắt được mục Registry Run. Với Startup folder, hãy xóa/di chuyển file."); return
        import winreg
        root = winreg.HKEY_CURRENT_USER if src == "HKCU Run" else winreg.HKEY_LOCAL_MACHINE
        rname = r"Software\Microsoft\Windows\CurrentVersion\Run"
        dis = rname + "_Disabled"
        try:
            if st == "Enabled":
                with winreg.OpenKey(root, rname, 0, winreg.KEY_READ|winreg.KEY_WRITE) as k:
                    val, typ = winreg.QueryValueEx(k, name)
                with winreg.CreateKeyEx(root, dis, 0, winreg.KEY_SET_VALUE) as k2:
                    winreg.SetValueEx(k2, name, 0, typ, val)
                with winreg.OpenKey(root, rname, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            else:
                with winreg.OpenKey(root, dis, 0, winreg.KEY_READ|winreg.KEY_WRITE) as k:
                    val, typ = winreg.QueryValueEx(k, name)
                with winreg.CreateKeyEx(root, rname, 0, winreg.KEY_SET_VALUE) as k2:
                    winreg.SetValueEx(k2, name, 0, typ, val)
                with winreg.OpenKey(root, dis, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            self._load_startup()
        except Exception as e:
            QMessageBox.warning(self, "Startup", str(e))

    def _delete_startup(self):
        row = self._selected_startup()
        if not row: return
        name, cmd, src, st = row
        if QMessageBox.question(self, "Xóa startup", f"Xóa mục '{name}'?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        try:
            if src in ("HKCU Run","HKLM Run"):
                import winreg
                root = winreg.HKEY_CURRENT_USER if src == "HKCU Run" else winreg.HKEY_LOCAL_MACHINE
                rname = r"Software\Microsoft\Windows\CurrentVersion\Run" + ("_Disabled" if st != "Enabled" else "")
                with winreg.OpenKey(root, rname, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            else:
                if os.path.exists(cmd): os.remove(cmd)
            self._load_startup()
        except Exception as e:
            QMessageBox.warning(self, "Startup", str(e))

    # --- Services viewer (safe whitelist) ---
    SAFE_SERVICES = {
        "SysMain": "Superfetch/SysMain - có thể tắt trên HDD/máy yếu.",
        "WSearch": "Windows Search Indexing - tắt nếu ít tìm kiếm file.",
        "DiagTrack": "Connected User Experiences/Telemetry.",
        "Spooler": "Print Spooler - tắt nếu không in.",
        "Fax": "Fax service - thường không cần.",
        "RemoteRegistry": "Remote Registry - nên tắt để an toàn.",
        "MapsBroker": "Downloaded Maps Manager.",
        "XblAuthManager": "Xbox Live Auth - cần nếu chơi Xbox.",
        "XblGameSave": "Xbox Live Game Save.",
    }

    def _load_services(self):
        self.svc_table.setRowCount(0)
        for svc, hint in self.SAFE_SERVICES.items():
            code, out, _ = tw.run(["sc", "query", svc], timeout=10)
            state = "Unknown"
            if code == 0:
                u = out.upper()
                if "RUNNING" in u: state = "Running"
                elif "STOPPED" in u: state = "Stopped"
            code2, out2, _ = tw.run(["sc", "qc", svc], timeout=10)
            stype = ""
            if code2 == 0:
                for line in out2.splitlines():
                    if "START_TYPE" in line.upper():
                        stype = line.split(":")[-1].strip()
            r = self.svc_table.rowCount(); self.svc_table.insertRow(r)
            for c,v in enumerate([svc, stype, state, hint]):
                self.svc_table.setItem(r,c,QTableWidgetItem(str(v)))

    def _service_action(self, action):
        r = self.svc_table.currentRow()
        if r < 0: return
        svc = self.svc_table.item(r,0).text()
        if svc not in self.SAFE_SERVICES: return
        if not self._need_admin("Service action"): return
        if QMessageBox.question(self, "Service", f"{action} service {svc}?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        if action == "start": tw.run(["sc","start",svc], timeout=20)
        elif action == "stop": tw.run(["sc","stop",svc], timeout=20)
        elif action == "disable": tw.run(["sc","config",svc,"start=","disabled"], timeout=20)
        elif action == "auto": tw.run(["sc","config",svc,"start=","auto"], timeout=20)
        self._load_services()

    def on_show(self):
        self.refresh_all()
