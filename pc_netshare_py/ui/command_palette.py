"""Bảng lệnh nhanh Ctrl+K cho PC NetShare."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout,
)


class CommandPalette(QDialog):
    def __init__(self, commands, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bảng lệnh")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.resize(560, 420)
        self.commands = list(commands)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("⌕  Gõ tên tool hoặc lệnh…  (Esc để đóng)")
        self.search.setStyleSheet(
            "QLineEdit{background:#0C1220;border:1px solid #39FF14;border-radius:10px;"
            "padding:10px 12px;color:#E9ECF5;font-size:13px;}"
        )
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget{background:#0C1220;border:1px solid #26304A;border-radius:10px;"
            "color:#C4CDDF;font-size:12px;padding:4px;}"
            "QListWidget::item:selected{background:#173225;color:#7BFF6A;}"
        )
        layout.addWidget(self.list, 1)
        hint = QLabel("↑↓ chọn · Enter chạy · Esc đóng")
        hint.setStyleSheet("color:#64748B; font-size:10px;")
        layout.addWidget(hint)

        self.search.textChanged.connect(self._filter)
        self.list.itemActivated.connect(self._run)
        self.search.returnPressed.connect(self._run_current)
        self._filter("")

    def _filter(self, text):
        self.list.clear()
        needle = text.strip().lower()
        for label, callback in self.commands:
            if needle and needle not in label.lower():
                continue
            item = QListWidgetItem(label)
            item.setData(1, callback)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run_current(self):
        item = self.list.currentItem()
        if item:
            self._run(item)

    def _run(self, item):
        callback = item.data(1)
        self.close()
        if callable(callback):
            callback()
