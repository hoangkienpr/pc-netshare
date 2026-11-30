"""Trình sửa phụ đề SRT đơn giản, dùng chung cho Media Studio."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..services import ams
from .studio_tools import show_toast


def _fmt(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:06.3f}".replace(".", ",")


def _parse(text):
    seconds = text.strip().replace(",", ".")
    parts = [float(part) for part in seconds.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return float(parts[0]) if parts else 0.0


class SubtitleEditor(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.path = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        title = QLabel("TRÌNH SỬA PHỤ ĐỀ SRT")
        title.setStyleSheet("color:#60A5FA; font-size:15px; font-weight:700;")
        layout.addWidget(title)

        row = QHBoxLayout()
        for text, callback in (
            ("📂 Mở SRT", self.open_file),
            ("💾 Lưu SRT", self.save_file),
            ("＋ Thêm dòng", self.add_row),
            ("✕ Xóa dòng", self.delete_row),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["STT", "Bắt đầu", "Kết thúc", "Nội dung"])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)
        note = QLabel("Sửa trực tiếp trên bảng, sau đó bấm Lưu SRT. Dùng SRT này trong Photo → Video.")
        note.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(note)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Mở SRT", "", "Phụ đề (*.srt)")
        if not path:
            return
        self.path = path
        self.table.setRowCount(0)
        for start, end, text in ams.parse_srt(path):
            self._append(start, end, text)
        show_toast(f"Đã mở {Path(path).name}")

    def _append(self, start, end, text):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
        self.table.setItem(row, 1, QTableWidgetItem(_fmt(start)))
        self.table.setItem(row, 2, QTableWidgetItem(_fmt(end)))
        self.table.setItem(row, 3, QTableWidgetItem(text))

    def add_row(self):
        self._append(0.0, 3.0, "Phụ đề mới")
        for row in range(self.table.rowCount()):
            self.table.setItem(row, 0, QTableWidgetItem(str(row + 1)))

    def delete_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            for index in range(self.table.rowCount()):
                self.table.setItem(index, 0, QTableWidgetItem(str(index + 1)))

    def save_file(self):
        path = self.path
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Lưu SRT", "subtitle.srt", "SRT (*.srt)")
        if not path:
            return
        lines = []
        for row in range(self.table.rowCount()):
            start = _parse(self.table.item(row, 1).text())
            end = _parse(self.table.item(row, 2).text())
            text = self.table.item(row, 3).text()
            lines.append(
                f"{row + 1}\n{_fmt(start)} --> {_fmt(end)}\n{text}\n"
            )
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        self.path = path
        show_toast("Đã lưu SRT")
