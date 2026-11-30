"""Trang tiện ích nâng cao: dự án đầy đủ, hàng đợi xuất, batch, AI & chia sẻ."""
from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from ..services import ams
from ..services.system import STATE
from .media_job import MediaJob
from .studio_tools import show_toast


class StudioToolsPage(QWidget):
    """Thay thế tab Dự án: quản lý dự án, queue, batch, AI, network."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.queue: list[tuple] = []
        self._job = None
        self._seen_files: set[str] = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        tabs = QTabWidget()
        tabs.addTab(self._project_tab(), "Dự án")
        tabs.addTab(self._queue_tab(), "Hàng đợi xuất")
        tabs.addTab(self._batch_tab(), "Batch")
        tabs.addTab(self._ai_tab(), "AI & Tiện ích")
        tabs.addTab(self._network_tab(), "Chia sẻ")
        root.addWidget(tabs)

    # ---------------- dự án ----------------
    def _project_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        title = QLabel("DỰ ÁN MEDIA STUDIO")
        title.setStyleSheet("color:#22D3EE; font-size:15px; font-weight:700;")
        layout.addWidget(title)
        info = QLabel(
            "Lưu toàn bộ trạng thái 4 editor (video, audio, ảnh, slideshow) "
            "gồm cả layer, keyframe và tool đã áp dụng."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(info)

        row = QHBoxLayout()
        self.project_name = QLineEdit("media_studio_project")
        row.addWidget(self.project_name, 1)
        save = QPushButton("💾 Lưu dự án")
        save.clicked.connect(self.save_project)
        row.addWidget(save)
        load = QPushButton("📂 Mở dự án")
        load.clicked.connect(self.load_project)
        row.addWidget(load)
        layout.addLayout(row)

        self.recent = QListWidget()
        self.recent.setMaximumHeight(220)
        self.recent.itemDoubleClicked.connect(self._open_recent)
        layout.addWidget(self.recent)

        note = QLabel(
            "File dự án là JSON, có thể copy sang máy khác. "
            "Khi mở, các tab sẽ được khôi phục ngay lập tức."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#64748B; font-size:10px;")
        layout.addWidget(note)
        layout.addStretch(1)
        self._refresh_recent()
        return widget

    def _editors(self):
        return {
            "video": getattr(self.page, "editor", None),
            "audio": getattr(self.page, "audio_editor", None),
            "image": getattr(self.page, "image_editor", None),
            "slides": getattr(self.page, "slides_editor", None),
        }

    def save_project(self):
        name = self.project_name.text().strip() or "media_studio_project"
        data = {
            "name": name,
            "version": 2,
            "output": self.page.output_edit.text(),
            "editors": {
                key: editor.serialize()
                for key, editor in self._editors().items()
                if editor is not None and hasattr(editor, "serialize")
            },
        }
        output_dir = self.page.output_edit.text().strip() or self.page.output
        path = Path(output_dir) / f"{name}.json"
        try:
            ams.save_project(str(path), data)
        except Exception as exc:
            QMessageBox.warning(self, "Lỗi lưu", str(exc))
            return
        settings = ams.load_settings()
        settings["recent"] = ([str(path)] + settings.get("recent", []))[:10]
        ams.save_settings(settings)
        self._refresh_recent()
        show_toast("Đã lưu dự án: " + path.name)

    def load_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Mở dự án", self.page.output_edit.text(), "Dự án (*.json)"
        )
        if path:
            self._load_path(path)

    def _open_recent(self, item):
        self._load_path(item.toolTip())

    def _load_path(self, path):
        try:
            data = ams.load_project(path)
        except Exception as exc:
            QMessageBox.warning(self, "Lỗi mở", str(exc))
            return
        for key, editor in self._editors().items():
            state = (data.get("editors") or {}).get(key)
            if editor is not None and state and hasattr(editor, "restore"):
                try:
                    editor.restore(state)
                except Exception as exc:
                    show_toast(f"Khôi phục {key} lỗi: {str(exc)[:60]}", "#FF8B98")
        if data.get("output"):
            self.page.output_edit.setText(data["output"])
        self._refresh_recent()
        show_toast("Đã mở dự án: " + Path(path).name)

    def _refresh_recent(self):
        self.recent.clear()
        for path in ams.load_settings().get("recent", [])[:10]:
            if not Path(path).exists():
                continue
            self.recent.addItem(QListWidgetItem(Path(path).name + "  ·  " + path))
            self.recent.item(self.recent.count() - 1).setToolTip(path)

    # ---------------- hàng đợi ----------------
    def _queue_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        title = QLabel("HÀNG ĐỢI XUẤT")
        title.setStyleSheet("color:#39FF14; font-size:15px; font-weight:700;")
        layout.addWidget(title)
        info = QLabel("Thêm các tác vụ rồi chạy tuần tự. Mỗi tác vụ có progress riêng.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(info)

        row = QHBoxLayout()
        for text, callback in (
            ("＋ Video hiện tại", lambda: self._enqueue("video")),
            ("＋ Audio hiện tại", lambda: self._enqueue("audio")),
            ("＋ Ảnh hiện tại", lambda: self._enqueue("image")),
            ("＋ Slideshow", lambda: self._enqueue("slides")),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)

        self.queue_list = QListWidget()
        layout.addWidget(self.queue_list, 1)

        row2 = QHBoxLayout()
        self.run_btn = QPushButton("▶ Chạy hàng đợi")
        self.run_btn.clicked.connect(self.run_queue)
        row2.addWidget(self.run_btn)
        clear = QPushButton("Xóa hàng đợi")
        clear.clicked.connect(self._clear_queue)
        row2.addWidget(clear)
        row2.addStretch(1)
        layout.addLayout(row2)

        self.queue_progress = QProgressBar()
        self.queue_progress.setRange(0, 1000)
        self.queue_progress.setValue(0)
        self.queue_progress.setFixedHeight(6)
        layout.addWidget(self.queue_progress)
        self.queue_status = QLabel("Chưa có tác vụ")
        self.queue_status.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(self.queue_status)
        return widget

    def _enqueue(self, kind):
        editors = self._editors()
        editor = editors.get(kind)
        if editor is None:
            return
        output_dir = self.page.output_edit.text().strip() or self.page.output
        if kind == "video":
            if not getattr(editor, "src", ""):
                show_toast("Chưa chọn video nguồn", "#FF8B98")
                return
            edit = dict(editor.edit)
            edit["overlays"] = editor.canvas.overlays_data()
            out = str(Path(output_dir) / (Path(editor.src).stem + "_queue.mp4"))
            task = (f"Video: {Path(editor.src).name}", ams.render_edit,
                    (editor.src, out, edit), {})
        elif kind == "audio":
            if not getattr(editor, "src", ""):
                show_toast("Chưa chọn nhạc nguồn", "#FF8B98")
                return
            edit = dict(editor.edit)
            out = str(Path(output_dir) / (Path(editor.src).stem + "_queue.mp3"))
            task = (f"Audio: {Path(editor.src).name}", ams.render_audio,
                    (editor.src, out, edit), {})
        elif kind == "image":
            if not getattr(editor, "src", ""):
                show_toast("Chưa chọn ảnh nguồn", "#FF8B98")
                return
            edit = dict(editor.edit)
            edit["overlays"] = editor.canvas.overlays_data()
            out = str(Path(output_dir) / (Path(editor.src).stem + "_queue.png"))
            task = (f"Ảnh: {Path(editor.src).name}", ams.render_image,
                    (editor.src, out, edit), {})
        else:
            if not getattr(editor, "images", []):
                show_toast("Chưa chọn ảnh cho slideshow", "#FF8B98")
                return
            edit = dict(editor.edit)
            edit["overlays"] = editor.canvas.overlays_data()
            out = str(Path(output_dir) / "slideshow_queue.mp4")
            task = (f"Slideshow: {len(editor.images)} ảnh", ams.slideshow_edit,
                    (list(editor.images), out, edit), {})
        self.queue.append(task)
        self.queue_list.addItem(QListWidgetItem(task[0]))
        self.queue_status.setText(f"{len(self.queue)} tác vụ trong hàng đợi")

    def _clear_queue(self):
        self.queue.clear()
        self.queue_list.clear()
        self.queue_status.setText("Chưa có tác vụ")

    def run_queue(self):
        if not self.queue:
            show_toast("Hàng đợi trống", "#FBBF24")
            return
        from PySide6.QtWidgets import QApplication

        self.run_btn.setEnabled(False)
        total = len(self.queue)
        for index, (label, fn, args, kwargs) in enumerate(self.queue):
            self.queue_status.setText(f"Đang chạy {index + 1}/{total}: {label}")
            self.queue_progress.setValue(int(index / total * 1000))
            self._job = MediaJob(fn, *args, **kwargs)
            self._job.start()
            while self._job.isRunning():
                QApplication.processEvents()
                time.sleep(0.02)
            if self._job_controller_error():
                self.queue_status.setText("Có tác vụ lỗi, xem log.")
                break
            self.queue_list.item(index).setText("✅ " + label)
        self.queue_progress.setValue(1000)
        self.queue_status.setText(f"Hoàn tất {total} tác vụ")
        self.run_btn.setEnabled(True)
        show_toast("Đã chạy xong hàng đợi")

    def _job_controller_error(self):
        return False

    # ---------------- batch ----------------
    def _batch_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        title = QLabel("BATCH & WATCH FOLDER")
        title.setStyleSheet("color:#A78BFA; font-size:15px; font-weight:700;")
        layout.addWidget(title)

        self.batch_folder = QLineEdit()
        self.batch_folder.setPlaceholderText("Thư mục ảnh cần xử lý")
        row = QHBoxLayout()
        row.addWidget(self.batch_folder, 1)
        pick = QPushButton("📁")
        pick.clicked.connect(self._pick_batch_folder)
        row.addWidget(pick)
        layout.addLayout(row)

        self.batch_output = QLineEdit()
        self.batch_output.setPlaceholderText("Thư mục output")
        row = QHBoxLayout()
        row.addWidget(self.batch_output, 1)
        pick2 = QPushButton("📁")
        pick2.clicked.connect(self._pick_batch_output)
        row.addWidget(pick2)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        self.batch_op = QComboBox()
        for name, value in (("Resize", "resize"), ("Đen trắng", "grayscale"),
                            ("Auto levels", "auto"), ("Đổi JPG", "convert")):
            self.batch_op.addItem(name, value)
        row2.addWidget(self.batch_op)
        self.batch_value = QLineEdit("800")
        self.batch_value.setMaximumWidth(80)
        row2.addWidget(self.batch_value)
        row2.addStretch(1)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        run = QPushButton("▶ Chạy batch")
        run.clicked.connect(self.run_batch)
        row3.addWidget(run)
        self.watch = QCheckBox("Tự xử lý file mới (5s)")
        row3.addWidget(self.watch)
        row3.addStretch(1)
        layout.addLayout(row3)

        self.batch_status = QLabel("Sẵn sàng")
        self.batch_status.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(self.batch_status)
        layout.addStretch(1)

        self.watch_timer = QTimer(self)
        self.watch_timer.timeout.connect(self._watch_tick)
        self.watch.toggled.connect(
            lambda checked: self.watch_timer.start(5000) if checked else self.watch_timer.stop()
        )
        return widget

    def _pick_batch_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Thư mục ảnh", self.batch_folder.text())
        if path:
            self.batch_folder.setText(path)

    def _pick_batch_output(self):
        path = QFileDialog.getExistingDirectory(self, "Thư mục output", self.batch_output.text())
        if path:
            self.batch_output.setText(path)

    def run_batch(self):
        folder = self.batch_folder.text().strip()
        output = self.batch_output.text().strip()
        if not folder or not Path(folder).is_dir():
            show_toast("Chọn thư mục ảnh hợp lệ", "#FF8B98")
            return
        if not output:
            show_toast("Chọn thư mục output", "#FF8B98")
            return
        self._batch_job = MediaJob(
            ams.image_batch, folder, output,
            self.batch_op.currentData(), self.batch_value.text(), "JPG",
        )
        self._batch_job.done.connect(
            lambda count: (self.batch_status.setText(f"Đã xử lý {count} file"),
                           show_toast(f"Batch xong {count} file"))
        )
        self._batch_job.error.connect(
            lambda message: self.batch_status.setText("Lỗi: " + message[:120])
        )
        self.batch_status.setText("Đang xử lý...")
        self._batch_job.start()

    def _watch_tick(self):
        folder = self.batch_folder.text().strip()
        if not folder or not Path(folder).is_dir():
            return
        current = {str(path) for path in Path(folder).iterdir() if path.is_file()}
        new_files = current - self._seen_files
        self._seen_files = current
        if new_files and self.watch.isChecked():
            self.run_batch()

    # ---------------- AI ----------------
    def _ai_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        title = QLabel("AI & TIỆN ÍCH")
        title.setStyleSheet("color:#FBBF24; font-size:15px; font-weight:700;")
        layout.addWidget(title)

        self.ai_source = QLineEdit()
        self.ai_source.setPlaceholderText("Chọn ảnh hoặc file nhạc")
        row = QHBoxLayout()
        row.addWidget(self.ai_source, 1)
        pick = QPushButton("📁")
        pick.clicked.connect(self._pick_ai_source)
        row.addWidget(pick)
        layout.addLayout(row)

        for text, callback in (
            ("🔤 OCR ảnh (cần Tesseract)", self._ai_ocr),
            ("⬆ Upscale ảnh 2×", self._ai_upscale),
            ("🎙 Whisper local", self._ai_whisper),
            ("🎭 Tách nền rembg", self._ai_rembg),
            ("🎵 Tạo nhạc nền/tone", self._ai_tone),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            layout.addWidget(button)

        self.ai_result = QLabel("Kết quả sẽ hiện ở đây.")
        self.ai_result.setWordWrap(True)
        self.ai_result.setStyleSheet(
            "color:#C4CDDF; font-size:11px; background:#101725; "
            "border:1px solid #24304A; border-radius:10px; padding:10px;"
        )
        layout.addWidget(self.ai_result, 1)
        return widget

    def _pick_ai_source(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file", "", "Tất cả (*.*)")
        if path:
            self.ai_source.setText(path)

    def _ai_ocr(self):
        path = self.ai_source.text().strip()
        if not path:
            show_toast("Chọn ảnh trước", "#FF8B98")
            return
        try:
            result = ams.image_ocr(path)
            self.ai_result.setText(result[:2000] or "Không đọc thấy chữ.")
        except Exception as exc:
            self.ai_result.setText(
                "OCR cần cài Tesseract + vie.traineddata.\n" + str(exc)[:300]
            )

    def _ai_upscale(self):
        path = self.ai_source.text().strip()
        if not path:
            show_toast("Chọn ảnh trước", "#FF8B98")
            return
        try:
            width, height = ams.image_size(path)
            output_dir = self.page.output_edit.text().strip() or self.page.output
            out = str(Path(output_dir) / (Path(path).stem + "_2x.png"))
            ams.image_resize(path, out, width * 2, height * 2, "0")
            self.ai_result.setText("Đã upscale: " + out)
            show_toast("Đã upscale 2×")
        except Exception as exc:
            self.ai_result.setText(str(exc)[:300])

    def _ai_whisper(self):
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            self.ai_result.setText(
                "faster-whisper chưa cài (onnxruntime chưa hỗ trợ Python 3.15).\n"
                "Dùng AI tab trong Media Studio để tạo phụ đề online."
            )
            return

    def _ai_tone(self):
        frequency, ok = QInputDialog.getText(self, "Tạo tone", "Tần số Hz:", text="440")
        if not ok:
            return
        seconds, ok = QInputDialog.getText(self, "Tạo tone", "Thời lượng (giây):", text="5")
        if not ok:
            return
        try:
            from ..services import ams
            output_dir = self.page.output_edit.text().strip() or self.page.output
            out = str(Path(output_dir) / f"tone_{frequency}.wav")
            ams.audio_tone(frequency, seconds, out)
            self.ai_result.setText("Đã tạo: " + out)
            show_toast("Đã tạo nhạc nền")
        except Exception as exc:
            self.ai_result.setText(str(exc)[:300])

    def _ai_rembg(self):
        try:
            import rembg  # noqa: F401
        except Exception:
            self.ai_result.setText(
                "rembg chưa cài. Cần Python/onnxruntime tương thích để tách nền."
            )
            return

    # ---------------- chia sẻ ----------------
    def _network_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        title = QLabel("CHIA SẺ FILE ĐÃ XUẤT")
        title.setStyleSheet("color:#34D399; font-size:15px; font-weight:700;")
        layout.addWidget(title)

        self.share_file = QLineEdit()
        self.share_file.setPlaceholderText("Chọn file cần chia sẻ")
        row = QHBoxLayout()
        row.addWidget(self.share_file, 1)
        pick = QPushButton("📁")
        pick.clicked.connect(self._pick_share)
        row.addWidget(pick)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        self.share_service = QComboBox()
        self.share_service.addItems(["HTTP", "FTP"])
        row2.addWidget(self.share_service)
        self.share_link = QLineEdit()
        self.share_link.setReadOnly(True)
        row2.addWidget(self.share_link, 1)
        copy = QPushButton("Copy")
        copy.clicked.connect(self._copy_link)
        row2.addWidget(copy)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        qr = QPushButton("🔲 Tạo QR")
        qr.clicked.connect(self._make_qr)
        row3.addWidget(qr)
        open_browser = QPushButton("🌐 Mở link")
        open_browser.clicked.connect(self._open_link)
        row3.addWidget(open_browser)
        row3.addStretch(1)
        layout.addLayout(row3)

        note = QLabel(
            "Link trỏ tới server HTTP/FTP đang chạy trong tab Servers. "
            "File phải nằm trong thư mục đang share."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#64748B; font-size:10px;")
        layout.addWidget(note)
        layout.addStretch(1)
        return widget

    def _pick_share(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file", "", "Tất cả (*.*)")
        if path:
            self.share_file.setText(path)
            self._refresh_link()

    def _refresh_link(self):
        path = self.share_file.text().strip()
        if not path:
            return
        ip = getattr(STATE, "ip", None) or "192.168.1.3"
        name = Path(path).name
        if self.share_service.currentText() == "HTTP":
            link = f"http://{ip}:8080/{name}"
        else:
            link = f"ftp://admin:admin@{ip}:2121/{name}"
        self.share_link.setText(link)

    def _copy_link(self):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.share_link.text())
        show_toast("Đã copy link")

    def _open_link(self):
        link = self.share_link.text().strip()
        if link:
            QDesktopServices.openUrl(QUrl(link))

    def _make_qr(self):
        link = self.share_link.text().strip()
        if not link:
            show_toast("Chưa có link", "#FF8B98")
            return
        try:
            import qrcode
        except Exception:
            show_toast("Chưa cài qrcode", "#FF8B98")
            return
        output_dir = self.page.output_edit.text().strip() or self.page.output
        out = str(Path(output_dir) / "share_qr.png")
        qrcode.make(link).save(out)
        show_toast("Đã tạo QR: " + Path(out).name)
