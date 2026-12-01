import base64
import inspect
import json
import mimetypes
import os
import re
import subprocess
import time
import urllib.request
from ftplib import FTP, all_errors
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider,
    QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from ..services import system
from ..services.system import STATE


class DownloadCancelled(Exception):
    pass


def wait_if_paused(controller):
    while controller and controller.get("paused") and not controller.get("cancel"):
        time.sleep(0.1)
    if controller and controller.get("cancel"):
        raise DownloadCancelled()


def report_progress(controller, progress_cb, received, total):
    if controller and controller.get("cancel"):
        raise DownloadCancelled()
    if progress_cb:
        progress_cb({"received": received, "total": total})


class DownloadWorker(QThread):
    progress = Signal(dict)
    done = Signal(object)

    def __init__(self, fn, name):
        super().__init__()
        self.fn = fn
        self.name = name
        self.controller = {"paused": False, "cancel": False}

    def run(self):
        def progress_cb(info):
            report_progress(
                self.controller,
                self.progress.emit,
                info.get("received", 0),
                info.get("total", 0),
            )

        try:
            result = self.fn(progress_cb, self.controller)
            self.done.emit({"ok": True, "result": result})
        except DownloadCancelled:
            self.done.emit({"cancelled": True})
        except Exception as exc:
            self.done.emit({"ok": False, "error": str(exc)})

    def pause(self, paused):
        self.controller["paused"] = paused

    def cancel(self):
        self.controller["cancel"] = True


class DownloadRow(QWidget):
    def __init__(self, task, show_progress=True, parent=None):
        super().__init__(parent)
        self.task = task
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)
        self.name_label = QLabel(task["name"])
        self.name_label.setMinimumWidth(140)
        self.name_label.setStyleSheet("color:#E2E8F0; font-size:12px;")
        layout.addWidget(self.name_label, 1)
        self.status_label = QLabel("Đang chờ...")
        self.status_label.setMinimumWidth(130)
        self.status_label.setStyleSheet("color:#8E9AB5; font-size:11px;")
        layout.addWidget(self.status_label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setMaximumWidth(220)
        self.bar.setFormat("%p%")
        self.bar.setVisible(show_progress)
        layout.addWidget(self.bar)
        self.pause_btn = QPushButton("⏸")
        self.pause_btn.setObjectName("ghost")
        self.pause_btn.setMaximumWidth(34)
        self.pause_btn.clicked.connect(self._toggle_pause)
        layout.addWidget(self.pause_btn)
        self.cancel_btn = QPushButton("✕")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setMaximumWidth(34)
        self.cancel_btn.clicked.connect(self._cancel)
        layout.addWidget(self.cancel_btn)

    def set_status(self, text, color="#8E9AB5"):
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color:{color}; font-size:11px;")

    def set_progress(self, received, total):
        if self.bar.isHidden():
            return
        if total and total > 0:
            percent = min(100.0, received * 100 / total)
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(percent * 10))
            self.bar.setFormat(
                f"{percent:.1f}% · {human_size(received)}/{human_size(total)}"
            )
        else:
            self.bar.setRange(0, 0)
            self.bar.setFormat(human_size(received))

    def _toggle_pause(self):
        task = self.task
        worker = task.get("worker")
        if worker is None:
            return
        paused = not worker.controller["paused"]
        worker.pause(paused)
        self.pause_btn.setText("▶" if paused else "⏸")
        self.set_status("Tạm dừng" if paused else "Đang tải", "#FFC857" if paused else "#39FF14")

    def _cancel(self):
        task = self.task
        worker = task.get("worker")
        self.set_status("Đã hủy", "#FF6B7A")
        self.pause_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        if worker:
            worker.cancel()


class CmdWorker(QThread):
    done = Signal(object)
    error = Signal(str)
    progress = Signal(object)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            kwargs = dict(self.kwargs)
            try:
                params = inspect.signature(self.fn).parameters
                if "progress_cb" in params:
                    kwargs["progress_cb"] = self.progress.emit
            except Exception:
                pass
            self.done.emit(self.fn(*self.args, **kwargs))
        except Exception as exc:
            self.error.emit(str(exc))


def ps(command: str) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    command = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + command
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30, creationflags=flags,
    )
    return result.stdout or ""


def human_size(value) -> str:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return ""
    if value < 1024:
        return f"{int(value)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
    return ""


def long_win_path(path: str) -> str:
    """Bật long-path (>260 ký tự) cho Windows, cả dạng UNC."""
    value = str(path).replace("/", "\\")
    if value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    if len(value) >= 3 and value[1] == ":" and value[2] == "\\":
        return "\\\\?\\" + value
    return value


def safe_local_name(name: str) -> str:
    """Tên file an toàn để ghi ra Windows (tránh OSError Errno 22)."""
    cleaned = "".join(
        ch for ch in str(name)
        if 32 <= ord(ch) and ch not in '<>:"/\\|?*'
    ).rstrip(". ")
    return cleaned[:180] or "download"


def icon_for(name: str, is_dir: bool) -> str:
    if is_dir:
        return "📁"
    ext = os.path.splitext(name)[1].lower()
    if ext in (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"):
        return "🎬"
    if ext in (".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"):
        return "🎵"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"):
        return "🖼"
    return "📄"


def make_field(label: str, text: str = "", password: bool = False):
    """ ô nhập có nhãn nhỏ kiểu floating label """
    box = QFrame()
    box.setObjectName("fieldBox")
    box.setStyleSheet(
        "QFrame#fieldBox { background: #111826; border: 1px solid #2A3349; "
        "border-radius: 9px; }"
        "QFrame#fieldBox:focus-within { border: 1px solid #4A5A85; }"
    )
    layout = QVBoxLayout(box)
    layout.setContentsMargins(10, 4, 10, 4)
    layout.setSpacing(0)
    caption = QLabel(label)
    caption.setStyleSheet("color:#8E9AB5; font-size:10px;")
    edit = QLineEdit(text)
    edit.setFrame(False)
    edit.setStyleSheet("QLineEdit { background: transparent; color:#E9ECF5; font-size:13px; padding:0; }")
    if password:
        edit.setEchoMode(QLineEdit.Password)
    layout.addWidget(caption)
    layout.addWidget(edit)
    return box, edit


def chip_button(text: str):
    button = QPushButton(text)
    button.setObjectName("ghost")
    button.setCursor(Qt.PointingHandCursor)
    button.setStyleSheet(
        "QPushButton { background:#121A2B; border:1px solid #33405F; "
        "color:#B9C4DA; border-radius:9px; padding:6px 10px; font-size:11px; }"
        "QPushButton:hover { background:#1D2942; border-color:#4A5A85; }"
    )
    return button


class ExplorerTab(QWidget):
    """Shell dùng chung cho HTTP / FTP / SMB client."""

    def __init__(self, title: str):
        super().__init__()
        self._workers = []
        self.entries = []
        self.checked = set()
        self.current_path = "/"

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("title")
        title_row.addWidget(heading)
        title_row.addStretch(1)
        self.title_row = title_row
        root.addLayout(title_row)

        self.conn_card = QFrame()
        self.conn_card.setObjectName("card")
        self.conn_layout = QVBoxLayout(self.conn_card)
        self.conn_layout.setContentsMargins(12, 10, 12, 10)
        self.conn_layout.setSpacing(8)
        self.conn_row1 = QHBoxLayout()
        self.conn_row1.setSpacing(6)
        self.conn_layout.addLayout(self.conn_row1)
        root.addWidget(self.conn_card)

        self.found_row = QHBoxLayout()
        self.found_row.setSpacing(6)
        root.addLayout(self.found_row)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)
        up = QPushButton("↑")
        up.setObjectName("ghost")
        up.setToolTip("Lên thư mục cha")
        up.clicked.connect(self.go_up)
        toolbar.addWidget(up)
        new_dir = QPushButton("📁")
        new_dir.setObjectName("ghost")
        new_dir.setToolTip("Thư mục mới")
        new_dir.clicked.connect(self.make_dir)
        toolbar.addWidget(new_dir)
        home = QPushButton("⌂")
        home.setObjectName("ghost")
        home.setToolTip("Thư mục gốc")
        home.clicked.connect(self.go_root)
        toolbar.addWidget(home)

        self.path_label = QLabel("/")
        self.path_label.setStyleSheet("color:#8E9AB5; font-size:12px; padding:0 8px;")
        toolbar.addWidget(self.path_label, 1)

        favorite = QPushButton("☆")
        favorite.setObjectName("ghost")
        favorite.setToolTip("Yêu thích")
        favorite.clicked.connect(lambda: self._log("Đã đánh dấu yêu thích."))
        toolbar.addWidget(favorite)

        self.selection_btn = QPushButton("Bỏ chọn (0)")
        self.selection_btn.setObjectName("ghost")
        self.selection_btn.clicked.connect(self._clear_selection)
        toolbar.addWidget(self.selection_btn)

        self.select_all_btn = QPushButton("⊞ Chọn tất cả")
        self.select_all_btn.setObjectName("ghost")
        self.select_all_btn.clicked.connect(self._select_all)
        toolbar.addWidget(self.select_all_btn)

        refresh = QPushButton("⟳")
        refresh.setObjectName("ghost")
        refresh.setToolTip("Làm mới")
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(refresh)

        actions = QPushButton("⋮")
        actions.setObjectName("ghost")
        actions.setToolTip("Thao tác")
        actions.clicked.connect(self._actions_menu)
        toolbar.addWidget(actions)
        root.addLayout(toolbar)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Lọc theo tên file...")
        self.search.textChanged.connect(lambda _: self._render())
        search_row.addWidget(self.search, 3)

        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("dropZone")
        self.drop_zone.setStyleSheet(
            "QFrame#dropZone { background:#101726; border:1px dashed #3A4666; "
            "border-radius:10px; padding:4px; }"
        )
        drop_layout = QHBoxLayout(self.drop_zone)
        drop_layout.setContentsMargins(10, 2, 10, 2)
        drop_icon = QLabel("⇪")
        drop_layout.addWidget(drop_icon)
        self.drop_label = QLabel("Kéo file/thư mục vào đây để tải lên")
        self.drop_label.setObjectName("muted")
        drop_layout.addWidget(self.drop_label, 1)
        self.drop_zone.setAcceptDrops(True)
        self.setAcceptDrops(True)
        search_row.addWidget(self.drop_zone, 2)
        root.addLayout(search_row)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setGridSize(QSize(140, 118))
        self.grid.setIconSize(QSize(1, 1))
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QListWidget.ExtendedSelection)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.grid.itemDoubleClicked.connect(self._on_double_click)
        root.addWidget(self.grid, 1)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(52)
        self.log.setStyleSheet("color:#8E9AB5; font-size:11px;")
        root.addWidget(self.log)

        queue_card = QFrame()
        queue_card.setObjectName("card")
        queue_box = QVBoxLayout(queue_card)
        queue_box.setContentsMargins(10, 6, 10, 6)
        queue_box.setSpacing(4)
        queue_head = QHBoxLayout()
        queue_title = QLabel("📥 HÀNG ĐỢI TẢI")
        queue_title.setObjectName("section")
        queue_head.addWidget(queue_title)
        self.queue_count = QLabel("0 file")
        self.queue_count.setObjectName("muted")
        queue_head.addWidget(self.queue_count)
        queue_head.addStretch(1)
        self.queue_mode = QLabel("Song song")
        self.queue_mode.setObjectName("muted")
        queue_head.addWidget(self.queue_mode)
        queue_box.addLayout(queue_head)

        queue_scroll = QScrollArea()
        queue_scroll.setWidgetResizable(True)
        queue_scroll.setFrameShape(QScrollArea.NoFrame)
        queue_scroll.setMaximumHeight(130)
        self.queue_host = QWidget()
        self.queue_layout = QVBoxLayout(self.queue_host)
        self.queue_layout.setContentsMargins(0, 0, 0, 0)
        self.queue_layout.setSpacing(3)
        queue_scroll.setWidget(self.queue_host)
        queue_box.addWidget(queue_scroll)
        root.addWidget(queue_card)

        self.downloads = []
        self.ftp_busy = False
        self.is_ftp = False
        self.viewers = []

    # ---------- hooks ----------
    def initial_path(self) -> str:
        return "/"

    def list_dir(self, path: str):
        return []

    def join(self, base: str, name: str) -> str:
        return base.rstrip("/\\") + "/" + name

    def parent_path(self, path: str) -> str:
        if path in ("", "/", "\\"):
            return path
        return path.rstrip("/\\").rsplit("/", 1)[0] or "/"

    def download(self, name, remote, local, progress_cb=None, controller=None):
        raise NotImplementedError

    def upload(self, local, remote_dir):
        raise NotImplementedError

    def delete(self, name, remote):
        raise NotImplementedError

    def rename(self, old, new):
        raise NotImplementedError

    def make_directory(self, name):
        raise NotImplementedError

    def scan_servers(self, callback):
        self._run(lambda: system.discover_servers(), callback)

    # ---------- common ----------
    def _log(self, message):
        self.log.setPlainText(message)

    def _run(self, fn, callback=None, *args):
        worker = CmdWorker(fn, *args)
        worker.done.connect(callback or (lambda result: None))
        worker.error.connect(lambda message: self._log(f"Lỗi: {message}"))
        self._workers.append(worker)
        worker.finished.connect(
            lambda w=worker: self._workers.remove(w) if w in self._workers else None
        )
        worker.start()
        return worker

    def refresh(self):
        self._log(f"Đang liệt kê {self.current_path}...")
        self._run(lambda: self.list_dir(self.current_path), self._on_list)

    def _on_list(self, result):
        if isinstance(result, Exception):
            self._log(f"Lỗi: {result}")
            return
        self.entries = result or []
        self.checked.clear()
        self._render()
        self.path_label.setText(self.current_path)
        self._log(f"{len(self.entries)} mục trong {self.current_path}")

    def _render(self):
        self.grid.clear()
        query = self.search.text().strip().lower()
        shown = []
        for entry in self.entries:
            if query and query not in entry["name"].lower():
                continue
            shown.append(entry)
            item = QListWidgetItem()
            item.setSizeHint(QSize(140, 118))
            item.setData(Qt.UserRole, entry)

            widget = QWidget()
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(4, 4, 4, 4)
            layout.setSpacing(2)
            check = QCheckBox()
            check.setStyleSheet("QCheckBox { color:#94A3B8; }")
            name = entry["name"]
            check.setChecked(name in self.checked)
            check.stateChanged.connect(
                lambda state, n=name: self._check_changed(n, state)
            )
            layout.addWidget(check, 0, Qt.AlignLeft)

            icon = QLabel(icon_for(name, entry.get("is_dir", False)))
            icon.setAlignment(Qt.AlignCenter)
            icon.setStyleSheet("font-size:34px;")
            layout.addWidget(icon)

            label = QLabel(name)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            label.setMaximumHeight(32)
            label.setStyleSheet("color:#E2E8F0; font-size:11px; font-weight:600;")
            layout.addWidget(label)

            sub = QLabel("Thư mục" if entry.get("is_dir") else human_size(entry.get("size", 0)))
            sub.setAlignment(Qt.AlignCenter)
            sub.setStyleSheet("color:#64748B; font-size:10px;")
            layout.addWidget(sub)

            self.grid.addItem(item)
            self.grid.setItemWidget(item, widget)
        self.selection_btn.setText(f"Bỏ chọn ({len(self.checked)})")

    def _check_changed(self, name, state):
        if state:
            self.checked.add(name)
        else:
            self.checked.discard(name)
        self.selection_btn.setText(f"Bỏ chọn ({len(self.checked)})")

    def _clear_selection(self):
        self.checked.clear()
        self._render()

    def _select_all(self):
        query = self.search.text().strip().lower()
        for entry in self.entries:
            if not query or query in entry["name"].lower():
                self.checked.add(entry["name"])
        self._render()

    def _entry_at(self, item):
        return item.data(Qt.UserRole) if item else None

    def _selected_entries(self):
        return [e for e in self.entries if e["name"] in self.checked]

    def _on_double_click(self, item):
        entry = self._entry_at(item)
        if not entry:
            return
        if entry.get("is_dir"):
            self.current_path = self.join(self.current_path, entry["name"])
            self.refresh()
        else:
            self._download_entry(entry)

    def go_up(self):
        parent = self.parent_path(self.current_path)
        if parent != self.current_path:
            self.current_path = parent
            self.refresh()

    def go_root(self):
        self.current_path = self.initial_path()
        self.refresh()

    def _download_entry(self, entry, after=None):
        if entry.get("is_dir"):
            self._log("Chọn một file để tải về.")
            return
        local_dir = getattr(self, "local_dir", None)
        dest_dir = os.path.abspath(
            local_dir.text().strip() if local_dir else str(Path.home() / "Downloads")
        )
        os.makedirs(dest_dir, exist_ok=True)
        destination = os.path.join(dest_dir, safe_local_name(entry["name"]))

        task = {
            "name": entry["name"],
            "entry": dict(entry),
            "dest": destination,
            "remote": self.current_path,
            "worker": None,
            "row": None,
            "after": after,
        }
        row = DownloadRow(task, show_progress=not getattr(self, "is_ftp", False))
        task["row"] = row
        self.queue_layout.addWidget(row)
        self.downloads.append(task)
        self.queue_count.setText(f"{len(self.downloads)} file")

        if getattr(self, "is_ftp", False):
            row.set_status("Đang chờ...", "#FFC857")
            self._start_next_ftp()
        else:
            self._start_download(task)

    def _start_download(self, task):
        name = task["name"]
        destination = task["dest"]

        def fn(progress_cb, controller):
            return self.download(
                name, task.get("remote", self.current_path), destination,
                progress_cb=progress_cb, controller=controller,
            )

        worker = DownloadWorker(fn, name)
        task["worker"] = worker
        row = task["row"]
        row.set_status("Đang tải", "#39FF14")
        row.pause_btn.setEnabled(True)
        row.cancel_btn.setEnabled(True)
        worker.progress.connect(
            lambda info, t=task: t["row"].set_progress(
                info.get("received", 0), info.get("total", 0)
            )
        )
        worker.done.connect(lambda result, t=task: self._download_finished(t, result))
        self._workers.append(worker)
        worker.finished.connect(
            lambda w=worker: self._workers.remove(w) if w in self._workers else None
        )
        worker.start()

    def _download_finished(self, task, result):
        row = task["row"]
        if result.get("cancelled"):
            row.set_status("Đã hủy", "#FF6B7A")
        elif not result.get("ok"):
            message = str(result.get("error") or "Lỗi không rõ")
            row.set_status("Lỗi: " + message[:38], "#FF6B7A")
            self._log(f"Lỗi tải {task['name']}: {message}")
        else:
            if not getattr(self, "is_ftp", False):
                row.set_progress(100, 100)
            row.set_status("Xong", "#39FF14")
            self._log(str(result.get("result")))
            callback = task.get("after")
            if callback:
                callback(task["dest"])
        task["worker"] = None
        row.pause_btn.setEnabled(False)
        row.cancel_btn.setEnabled(False)
        if getattr(self, "is_ftp", False):
            self.ftp_busy = False
            self._start_next_ftp()

    def _start_next_ftp(self):
        if getattr(self, "ftp_busy", False):
            return
        for task in self.downloads:
            if (task["worker"] is None and
                    task["row"].status_label.text() == "Đang chờ..."):
                self.ftp_busy = True
                self._start_download(task)
                break

    def _unique_destination(self, local, source_path):
        """Tránh ghi đè chính file nguồn khi server chạy ngay trên máy này."""
        try:
            if (source_path and os.path.exists(source_path) and
                    os.path.exists(local) and
                    os.path.samefile(source_path, local)):
                stem, extension = os.path.splitext(local)
                index = 1
                while os.path.exists(f"{stem} ({index}){extension}"):
                    index += 1
                return f"{stem} ({index}){extension}"
        except OSError:
            pass
        return local

    def _open_local_media(self, entry):
        local_dir = getattr(self, "local_dir", None)
        folder = os.path.abspath(
            local_dir.text().strip() if local_dir else str(Path.home() / "Downloads")
        )
        os.makedirs(folder, exist_ok=True)
        destination = os.path.join(folder, safe_local_name(entry["name"]))
        size = entry.get("size")
        ready = os.path.isfile(destination) and (
            not size or int(size or 0) <= 0 or os.path.getsize(destination) == int(size)
        )
        if ready:
            self._show_local_media(destination, entry["name"])
        else:
            self._download_entry(
                entry,
                after=lambda path: self._show_local_media(path, entry["name"]),
            )

    def _show_local_media(self, path, name):
        ext = os.path.splitext(name)[1].lower()
        if ext in MEDIA_VIDEO:
            kind = "video"
        elif ext in MEDIA_AUDIO:
            kind = "audio"
        elif ext in MEDIA_IMAGE:
            kind = "image"
        else:
            self._log(f"Không phải media: {name}")
            return
        viewer = MediaViewer(QUrl.fromLocalFile(path).toString(), name, kind, self)
        self.viewers.append(viewer)
        viewer.finished.connect(
            lambda v=viewer: self.viewers.remove(v) if v in self.viewers else None
        )

    def _on_media_double_click(self, item):
        entry = self._entry_at(item)
        if not entry:
            return
        if entry.get("is_dir"):
            self.current_path = self.join(self.current_path, entry["name"])
            self.refresh()
            return
        ext = os.path.splitext(entry["name"])[1].lower()
        if ext in MEDIA_VIDEO | MEDIA_AUDIO | MEDIA_IMAGE:
            self._open_local_media(entry)
        else:
            self._download_entry(entry)

    def _upload_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn file tải lên")
        for path in paths:
            self._run(
                lambda p=path: self.upload(p, self.current_path),
                lambda result: self._log(str(result)),
            )

    def _actions_menu(self):
        menu = QMenu(self)
        menu.addAction("Tải về các mục đã chọn", self._download_checked)
        menu.addAction("Tải lên…", self._upload_files)
        menu.addSeparator()
        menu.addAction("Đổi tên", self.rename_selected)
        menu.addAction("Xóa", self.delete_selected)
        menu.exec(self.cursor().pos())

    def _download_checked(self):
        for entry in self._selected_entries():
            self._download_entry(entry)

    def rename_selected(self):
        entries = self._selected_entries()
        if not entries:
            self._log("Chọn một mục để đổi tên.")
            return
        entry = entries[0]
        new_name, ok = QInputDialog.getText(
            self, "Đổi tên", "Tên mới:", text=entry["name"]
        )
        if not ok or not new_name:
            return
        self._run(
            lambda: self.rename(entry["name"], new_name),
            lambda result: (self._log(str(result)), self.refresh()),
        )

    def delete_selected(self):
        entries = self._selected_entries()
        if not entries:
            self._log("Chọn một mục để xóa.")
            return
        if QMessageBox.question(
            self, "Xóa", f"Xóa {len(entries)} mục đã chọn?"
        ) != QMessageBox.Yes:
            return
        for entry in entries:
            self._run(
                lambda e=entry: self.delete(e["name"], self.current_path),
                lambda result: (self._log(str(result)), self.refresh()),
            )

    def make_dir(self):
        name, ok = QInputDialog.getText(self, "Thư mục mới", "Tên thư mục:")
        if not ok or not name:
            return
        self._run(
            lambda: self.make_directory(name),
            lambda result: (self._log(str(result)), self.refresh()),
        )

    def _context_menu(self, pos):
        item = self.grid.itemAt(pos)
        menu = QMenu(self)
        if item:
            entry = self._entry_at(item)
            if entry and not entry.get("is_dir"):
                menu.addAction("Tải về", lambda: self._download_entry(entry))
            menu.addSeparator()
            menu.addAction("Đổi tên", self.rename_selected)
            menu.addAction("Xóa", self.delete_selected)
        menu.addAction("Tải lên…", self._upload_files)
        menu.addAction("Làm mới", self.refresh)
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        for path in paths:
            if os.path.isfile(path):
                self._run(
                    lambda p=path: self.upload(p, self.current_path),
                    lambda result: (self._log(str(result)), self.refresh()),
                )

    def _add_found(self, labels, on_pick):
        while self.found_row.count():
            item = self.found_row.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        for label in labels:
            button = chip_button(label)
            button.clicked.connect(lambda _checked=False, value=label: on_pick(value))
            self.found_row.addWidget(button)
        self.found_row.addStretch(1)


MEDIA_VIDEO = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".flv", ".wmv", ".3gp"}
MEDIA_AUDIO = {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"}
MEDIA_IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tiff"}


class MediaViewer(QDialog):
    """Xem ảnh / phát video nhạc trực tiếp trong app."""

    def __init__(self, url, name, kind, parent=None, fallback=None):
        super().__init__(parent)
        self.setWindowTitle(name)
        self.resize(900, 620)
        self.url = url
        self.kind = kind
        self.fallback = fallback
        self._worker = None
        self._fallback_tried = False
        self._fallback_started = False

        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        heading = QLabel("▶  " + name)
        heading.setObjectName("title")
        header.addWidget(heading, 1)
        external = QPushButton("↗ Mở ngoài")
        external.setObjectName("ghost")
        external.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        header.addWidget(external)
        layout.addLayout(header)

        if kind == "image":
            self.image_label = QLabel("Đang tải ảnh...")
            self.image_label.setAlignment(Qt.AlignCenter)
            self.image_label.setStyleSheet(
                "QLabel { background:#0B1120; color:#8E9AB5; border-radius:10px; }"
            )
            layout.addWidget(self.image_label, 1)
            worker = CmdWorker(self._fetch_image, url)
            worker.done.connect(self._show_image)
            worker.error.connect(
                lambda message: (
                    self.image_label.setText(f"Lỗi: {message}"),
                    self._try_fallback(),
                )
            )
            self._worker = worker
            worker.start()
        else:
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
            if kind == "video":
                self.video_widget = QVideoWidget()
                self.player.setVideoOutput(self.video_widget)
                layout.addWidget(self.video_widget, 1)
            else:
                music = QLabel(f"🎵  {name}")
                music.setAlignment(Qt.AlignCenter)
                music.setStyleSheet("font-size:22px; color:#E2E8F0;")
                layout.addWidget(music, 1)

            controls = QHBoxLayout()
            self.play_btn = QPushButton("⏸")
            self.play_btn.setObjectName("ghost")
            self.play_btn.clicked.connect(self._toggle_play)
            controls.addWidget(self.play_btn)
            self.seek = QSlider(Qt.Horizontal)
            self.seek.setRange(0, 1000)
            self.seek.sliderMoved.connect(
                lambda value: self.player.setPosition(
                    int(value * self.player.duration() / 1000)
                )
            )
            controls.addWidget(self.seek, 1)
            self.time_label = QLabel("0:00 / 0:00")
            self.time_label.setObjectName("muted")
            controls.addWidget(self.time_label)
            controls.addWidget(QLabel("🔊"))
            volume = QSlider(Qt.Horizontal)
            volume.setRange(0, 100)
            volume.setValue(80)
            volume.setMaximumWidth(100)
            volume.valueChanged.connect(self.audio.setVolume)
            controls.addWidget(volume)
            layout.addLayout(controls)

            self.player.positionChanged.connect(self._position_changed)
            self.player.durationChanged.connect(self._position_changed)
            self.player.mediaStatusChanged.connect(self._media_status)
            self.player.errorOccurred.connect(lambda *_: self._try_fallback())
            self.player.setSource(QUrl(url))
            self.player.play()
            self._check_timer = QTimer(self)
            self._check_timer.setSingleShot(True)
            self._check_timer.timeout.connect(self._check_media)
            self._check_timer.start(6000)

        self.show()

    def _try_fallback(self):
        if self.fallback and not self._fallback_tried:
            self._fallback_tried = True
            self.fallback()

    def _check_media(self):
        if hasattr(self, "player") and self.player.duration() <= 0:
            self._try_fallback()

    @staticmethod
    def _fetch_image(url):
        with urllib.request.urlopen(url, timeout=20) as response:
            return response.read()

    def _show_image(self, data):
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if pixmap.isNull():
            self.image_label.setText("Không đọc được ảnh từ server, đang tải về máy...")
            self._try_fallback()
            return
        self.image_label.setPixmap(
            pixmap.scaled(
                self.image_label.size() - QSize(20, 20),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def _toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.play_btn.setText("▶")
        else:
            self.player.play()
            self.play_btn.setText("⏸")

    @staticmethod
    def _clock(milliseconds):
        seconds = max(0, int(milliseconds / 1000))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _position_changed(self, *_args):
        duration = self.player.duration()
        position = self.player.position()
        if not self.seek.isSliderDown():
            self.seek.setValue(int(position * 1000 / duration) if duration > 0 else 0)
        self.time_label.setText(
            f"{self._clock(position)} / {self._clock(duration)}"
        )

    def _media_status(self, status):
        if status == QMediaPlayer.EndOfMedia:
            self.play_btn.setText("▶")

    def closeEvent(self, event):
        if hasattr(self, "player"):
            self.player.stop()
        super().closeEvent(event)


# ---------------- HTTP ----------------

class HttpExplorer(ExplorerTab):
    def __init__(self):
        super().__init__("HTTP Client")
        box, self.local_dir = make_field(
            "Thư mục lưu file tải về", str(Path.home() / "Downloads")
        )
        box.setMaximumWidth(360)
        self.title_row.addWidget(box)

        box, self.http_url = make_field("Địa chỉ server HTTP", "http://192.168.1.3:8080")
        self.conn_row1.addWidget(box, 2)
        box, self.http_user = make_field("User (nếu có)", "")
        box.setMaximumWidth(150)
        self.conn_row1.addWidget(box)
        box, self.http_password = make_field("Password", "", password=True)
        box.setMaximumWidth(150)
        self.conn_row1.addWidget(box)
        scan = QPushButton("◎  Quét HTTP")
        scan.setObjectName("ghost")
        scan.clicked.connect(self._scan)
        self.conn_row1.addWidget(scan)
        connect = QPushButton("→  Kết nối")
        connect.setObjectName("primary")
        connect.clicked.connect(self.refresh)
        self.conn_row1.addWidget(connect)

        self.current_path = "/"
        self.viewers = []
        self._add_found([f"{system.local_ip()}:8080"], self._pick_found)
        self.refresh()

    def initial_path(self):
        return "/"

    def _media_url(self, entry):
        path = entry.get("path") or (self.current_path.rstrip("/") + "/" + entry["name"])
        return self._server() + quote(path)

    def _open_media(self, entry):
        ext = os.path.splitext(entry["name"])[1].lower()
        if ext in MEDIA_VIDEO:
            kind = "video"
        elif ext in MEDIA_AUDIO:
            kind = "audio"
        else:
            kind = "image"
        viewer = MediaViewer(self._media_url(entry), entry["name"], kind, self)
        viewer.fallback = lambda: self._media_fallback(viewer, entry)
        self.viewers.append(viewer)
        viewer.finished.connect(
            lambda v=viewer: self.viewers.remove(v) if v in self.viewers else None
        )
    def _media_fallback(self, viewer, entry):
        if viewer is None or getattr(viewer, "_fallback_started", False):
            return
        viewer._fallback_started = True
        local_dir = self.local_dir.text().strip() or str(Path.home() / "Downloads")
        os.makedirs(local_dir, exist_ok=True)
        destination = os.path.join(local_dir, safe_local_name(entry["name"]))

        def work():
            return self.download(entry["name"], self.current_path, destination)

        def done(_result):
            if viewer.kind == "image":
                pixmap = QPixmap(destination)
                if not pixmap.isNull():
                    viewer.image_label.setPixmap(
                        pixmap.scaled(
                            viewer.image_label.size() - QSize(20, 20),
                            Qt.KeepAspectRatio,
                            Qt.SmoothTransformation,
                        )
                    )
            else:
                viewer.player.setSource(QUrl.fromLocalFile(destination))
                viewer.player.play()
            viewer.setWindowTitle(entry["name"] + " (đã tải về máy)")
            self._log(f"Đã tải về máy để phát: {destination}")

        self._run(work, done)


    def _on_double_click(self, item):
        entry = self._entry_at(item)
        if not entry:
            return
        if entry.get("is_dir"):
            self.current_path = self.join(self.current_path, entry["name"])
            self.refresh()
            return
        ext = os.path.splitext(entry["name"])[1].lower()
        if ext in MEDIA_VIDEO | MEDIA_AUDIO | MEDIA_IMAGE:
            self._open_media(entry)
        else:
            self._download_entry(entry)

    def _server(self):
        return self.http_url.text().strip().rstrip("/")

    def _auth_headers(self):
        user = self.http_user.text().strip()
        if not user:
            return {}
        token = base64.b64encode(
            f"{user}:{self.http_password.text()}".encode("utf-8")
        ).decode("ascii")
        return {"Authorization": "Basic " + token}

    def _scan(self):
        self._log("Đang quét HTTP...")
        self._run(
            lambda: system.discover_servers()["http"],
            lambda rows: self._add_found(
                [f"{row['host']}:{row['port']}" for row in rows],
                self._pick_found,
            ),
        )

    def _pick_found(self, value):
        self.http_url.setText("http://" + value)

    def list_dir(self, path):
        base = self._server()
        if not base.startswith("http"):
            base = "http://" + base
        try:
            url = base + "/api/list?path=" + quote(path or "/")
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=self._auth_headers()),
                timeout=12,
            ) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
            return [
                {
                    "name": item["name"],
                    "path": item.get("path", ""),
                    "is_dir": item.get("type") == "dir" or bool(item.get("is_dir")),
                    "size": item.get("size", 0),
                }
                for item in data.get("items", [])
            ]
        except Exception:
            with urllib.request.urlopen(
                urllib.request.Request(base + path, headers=self._auth_headers()),
                timeout=12,
            ) as response:
                html = response.read().decode("utf-8", "replace")
            links = re.findall(r'<a\s+href="([^"]+)"[^>]*>([^<]*)</a>', html, re.I)
            result = []
            for href, text in links:
                if href in ("../", "./", "/"):
                    continue
                name = text.strip() or href.strip("/").split("/")[-1]
                result.append({
                    "name": name,
                    "path": (path.rstrip("/") + "/" + name),
                    "is_dir": href.endswith("/"),
                    "size": "",
                })
            return result

    def join(self, base, name):
        return base.rstrip("/") + "/" + name

    def parent_path(self, path):
        if path.rstrip("/").count("/") <= 0:
            return "/"
        return path.rstrip("/").rsplit("/", 1)[0] or "/"

    def download(self, name, remote, local, progress_cb=None, controller=None):
        path = (remote or "/").rstrip("/") + "/" + quote(name)
        url = self._server() + path

        received = 0
        expected = None
        last_error = None
        last_report = 0.0
        try:
            root = system.STATE.http.root
            local_source = os.path.join(
                root, (remote or "/").lstrip("/").replace("/", "\\"), name
            )
            local = self._unique_destination(local, local_source)
        except Exception:
            pass
        with open(local, "wb") as handle:
            for attempt in range(4):
                headers = dict(self._auth_headers())
                if received and expected:
                    headers["Range"] = f"bytes={received}-"
                request = urllib.request.Request(url, headers=headers)
                start = received
                try:
                    with urllib.request.urlopen(request, timeout=60) as response:
                        length = response.headers.get("Content-Length")
                        status = getattr(response, "status", 200)
                        if length and length.isdigit() and int(length) > 0:
                            expected = int(length) + (start if status == 206 else 0)
                        while True:
                            wait_if_paused(controller)
                            chunk = response.read(262144)
                            if not chunk:
                                break
                            handle.write(chunk)
                            received += len(chunk)
                            now = time.time()
                            if progress_cb and now - last_report >= 0.1:
                                last_report = now
                                progress_cb({
                                    "received": received,
                                    "total": expected or 0,
                                })
                except Exception as exc:
                    last_error = exc
                    if attempt == 3:
                        raise
                    continue
                if expected is None:
                    if received > 0:
                        break
                    continue
                if received >= expected:
                    break
            handle.flush()
        if received == 0:
            raise IOError(f"Không nhận được dữ liệu: {last_error or 'server trả rỗng'}")
        if expected is not None and received < expected:
            raise IOError(f"Tải thiếu: {received} / {expected} byte")
        if progress_cb:
            progress_cb({"received": received, "total": expected or received})
        return f"Đã tải: {local}"

    def upload(self, local, remote_dir):
        boundary = "----pcnsclient"
        name = os.path.basename(local)
        with open(local, "rb") as handle:
            payload = handle.read()
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
        headers = dict(self._auth_headers())
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        request = urllib.request.Request(
            self._server() + "/api/upload?dir=" + quote(remote_dir),
            data=body, method="POST", headers=headers,
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
        return f"Đã tải lên: {name}"

    def delete(self, name, remote):
        self._post_json("/api/delete", {"path": remote.rstrip("/") + "/" + name})
        return f"Đã xóa: {name}"

    def rename(self, old, new):
        self._post_json("/api/rename", {"oldPath": self.current_path.rstrip("/") + "/" + old, "newName": new})
        return f"Đã đổi tên: {old} → {new}"

    def make_directory(self, name):
        self._post_json("/api/mkdir", {"name": name, "dir": self.current_path})
        return f"Đã tạo thư mục: {name}"

    def _post_json(self, route, data):
        headers = dict(self._auth_headers())
        headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self._server() + route,
            data=json.dumps(data).encode(), method="POST",
            headers=headers,
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read()


# ---------------- FTP ----------------

class FtpExplorer(ExplorerTab):
    def __init__(self):
        super().__init__("FTP Client")
        self.is_ftp = True
        self.queue_mode.setText("Tuần tự")
        self.ftp = None

        box, self.local_dir = make_field(
            "Thư mục lưu file tải về", str(Path.home() / "Downloads")
        )
        box.setMaximumWidth(360)
        self.title_row.addWidget(box)

        box, self.ftp_host = make_field("Host FTP", "192.168.1.3")
        self.conn_row1.addWidget(box, 1)
        box, self.ftp_port = make_field("Port", "2121")
        self.ftp_port.setMaximumWidth(90)
        self.conn_row1.addWidget(box)
        box, self.ftp_user = make_field("User", "admin")
        self.ftp_user.setMaximumWidth(120)
        self.conn_row1.addWidget(box)
        box, self.ftp_password = make_field("Password", "admin", password=True)
        self.ftp_password.setMaximumWidth(140)
        self.conn_row1.addWidget(box)

        scan = QPushButton("◎  Quét FTP")
        scan.setObjectName("ghost")
        scan.clicked.connect(self._scan)
        self.conn_row1.addWidget(scan)
        connect = QPushButton("→  Kết nối")
        connect.setObjectName("primary")
        connect.clicked.connect(self._connect)
        self.conn_row1.addWidget(connect)
        self._add_found([f"{system.local_ip()}:2121"], self._pick_found)
        self.refresh()

    def initial_path(self):
        return "/"

    def _on_double_click(self, item):
        self._on_media_double_click(item)

    def _scan(self):
        self._log("Đang quét FTP...")
        self._run(
            lambda: system.discover_servers()["ftp"],
            lambda rows: self._add_found(
                [f"{row['host']}:{row['port']}" for row in rows],
                self._pick_found,
            ),
        )

    def _pick_found(self, value):
        host, _, port = value.partition(":")
        self.ftp_host.setText(host)
        self.ftp_port.setText(port)

    def _connect(self):
        def connect():
            ftp = FTP()
            ftp.connect(
                self.ftp_host.text().strip(),
                int(self.ftp_port.text().strip() or 21),
                timeout=15,
            )
            ftp.login(
                self.ftp_user.text().strip() or "anonymous",
                self.ftp_password.text(),
            )
            return ftp

        def done(ftp):
            self.ftp = ftp
            self.current_path = "/"
            self._log("Đã kết nối FTP.")
            self.refresh()

        self._run(connect, done)

    def list_dir(self, path):
        if self.ftp is None:
            raise RuntimeError("Chưa kết nối FTP.")
        self.ftp.cwd(path)
        items = []
        try:
            for name, facts in self.ftp.mlsd(path):
                items.append({
                    "name": name,
                    "is_dir": facts.get("type") == "dir",
                    "size": facts.get("size", 0),
                })
            return items
        except Exception:
            items = []
            lines = []
            try:
                self.ftp.retrlines("LIST", lines.append)
            except Exception:
                pass
            for line in lines:
                parts = line.split()
                if len(parts) < 4:
                    continue
                upper = line.upper()
                is_dir = parts[0].startswith("d") or "<DIR>" in upper
                size = ""
                if "<DIR>" in upper:
                    name = (
                        parts[parts.index("<DIR>") + 1]
                        if "<DIR>" in parts else parts[-1]
                    )
                else:
                    # LIST chuẩn: perm links owner group size month day time NAME
                    # NAME có thể chứa dấu cách → phải nối từ phần tử thứ 8.
                    name = " ".join(parts[8:]) if len(parts) >= 9 else parts[-1]
                    if len(parts) > 4 and parts[4].isdigit():
                        size = parts[4]
                if name and name not in (".", ".."):
                    items.append({"name": name, "is_dir": is_dir, "size": size})
            if items:
                return items
            for name in self.ftp.nlst(path):
                is_dir = False
                try:
                    self.ftp.cwd(path.rstrip("/") + "/" + name)
                    is_dir = True
                    self.ftp.cwd(path)
                except Exception:
                    pass
                items.append({"name": name, "is_dir": is_dir, "size": ""})
            return items

    def join(self, base, name):
        return base.rstrip("/") + "/" + name

    def parent_path(self, path):
        if path in ("", "/"):
            return "/"
        return path.rstrip("/").rsplit("/", 1)[0] or "/"

    def download(self, name, remote, local, progress_cb=None, controller=None):
        try:
            root = system.STATE.ftp.root
            local_source = os.path.join(
                root, (remote or "/").lstrip("/").replace("/", "\\"), name
            )
            local = self._unique_destination(local, local_source)
        except Exception:
            pass
        try:
            self.ftp.cwd(remote)
            total = int(self.ftp.size(name) or 0)
        except Exception:
            total = 0

        received = 0
        last_report = 0.0
        errors = []

        for attempt in range(2):
            received = 0
            if progress_cb:
                progress_cb({"received": 0, "total": total})
            try:
                if attempt == 0:
                    self.ftp.cwd(remote)
                    target = name
                else:
                    # Một số server FTP điện thoại chỉ nhận RETR với đường dẫn đầy đủ.
                    self.ftp.cwd("/")
                    target = (remote or "/").rstrip("/") + "/" + name
                with open(local, "wb") as handle:
                    def write(chunk):
                        nonlocal received, last_report
                        wait_if_paused(controller)
                        handle.write(chunk)
                        received += len(chunk)
                        now = time.time()
                        if progress_cb and now - last_report >= 0.1:
                            last_report = now
                            progress_cb({"received": received, "total": total})

                    self.ftp.retrbinary(f"RETR {target}", write)
                break
            except all_errors as exc:
                errors.append(exc)
                if attempt == 1:
                    raise errors[0] if errors else exc

        if progress_cb:
            progress_cb({"received": received, "total": total or received})
        return f"Đã tải: {local}"

    def upload(self, local, remote_dir):
        self.ftp.cwd(remote_dir)
        with open(local, "rb") as handle:
            self.ftp.storbinary(f"STOR {os.path.basename(local)}", handle)
        return f"Đã tải lên: {os.path.basename(local)}"

    def delete(self, name, remote):
        self.ftp.cwd(remote)
        try:
            self.ftp.delete(name)
        except Exception:
            self.ftp.rmd(name)
        return f"Đã xóa: {name}"

    def rename(self, old, new):
        self.ftp.rename(old, new)
        return f"Đã đổi tên: {old} → {new}"

    def make_directory(self, name):
        self.ftp.mkd(self.join(self.current_path, name))
        return f"Đã tạo thư mục: {name}"


# ---------------- SMB ----------------

class SmbExplorer(ExplorerTab):
    def __init__(self):
        super().__init__("SMB Client")

        box, self.local_dir = make_field(
            "Thư mục lưu file tải về", str(Path.home() / "Downloads")
        )
        box.setMaximumWidth(360)
        self.title_row.addWidget(box)

        box, self.smb_host = make_field("Host / IP", "192.168.1.3")
        self.smb_host.setMaximumWidth(200)
        self.conn_row1.addWidget(box)
        box, self.smb_share = make_field("Thư mục / Share", "PCNetShare")
        self.smb_share.setMaximumWidth(180)
        self.conn_row1.addWidget(box)
        box, self.smb_user = make_field("Username", "")
        self.smb_user.setMaximumWidth(140)
        self.conn_row1.addWidget(box)
        box, self.smb_password = make_field("Password", "", password=True)
        self.smb_password.setMaximumWidth(150)
        self.conn_row1.addWidget(box)

        scan = QPushButton("◎  Quét SMB")
        scan.setObjectName("ghost")
        scan.clicked.connect(self._scan)
        self.conn_row1.addWidget(scan)
        shares = QPushButton("⊞  Lấy share")
        shares.setObjectName("ghost")
        shares.clicked.connect(self._list_shares)
        self.conn_row1.addWidget(shares)
        connect = QPushButton("→  Kết nối")
        connect.setObjectName("primary")
        connect.clicked.connect(self._connect)
        self.conn_row1.addWidget(connect)
        self._add_found([system.local_ip()], self._pick_found)
        self.refresh()

    def initial_path(self):
        return "\\\\" + (self.smb_host.text().strip() or "127.0.0.1") + "\\" + (
            self.smb_share.text().strip() or "PCNetShare"
        )

    def _unc(self):
        return "\\\\" + self.smb_host.text().strip() + "\\" + self.smb_share.text().strip()

    def _on_double_click(self, item):
        self._on_media_double_click(item)

    def _scan(self):
        self._log("Đang quét SMB...")
        self._run(
            lambda: system.discover_servers()["smb"],
            lambda rows: self._add_found(
                [row["host"] for row in rows], self._pick_found
            ),
        )

    def _pick_found(self, value):
        self.smb_host.setText(value)

    def _list_shares(self):
        host = self.smb_host.text().strip()
        output = ps(f'net view "\\\\{host}"')
        shares = [
            line.split()[0]
            for line in output.splitlines()
            if line.strip() and not line.startswith(("Shared", "-----", "The", "Thư"))
        ]
        self._add_found(shares[:12], lambda value: self.smb_share.setText(value))
        self._log(f"Tìm thấy {len(shares)} share trên {host}.")

    def _auth_cmd(self):
        user = self.smb_user.text().strip()
        password = self.smb_password.text()
        unc = self._unc()
        if not user:
            return ""
        return f'net use "{unc}" /user:{user} {password} 2>&1 | Out-Null'

    def _connect(self):
        auth = self._auth_cmd()
        if auth:
            ps(auth)
        self.current_path = self._unc()
        self._log("Đã kết nối SMB.")
        self.refresh()

    def list_dir(self, path):
        safe_path = long_win_path(path)
        command = (
            f'Get-ChildItem -LiteralPath "{safe_path}" -Force -ErrorAction Stop | '
            "Select-Object Name, Length, Mode | ConvertTo-Json -Compress"
        )
        output = ps(command)
        data = []
        try:
            # Một số tên file trên share chứa control char (0x1A...) → JSON lỗi.
            clean = "".join(
                ch for ch in output if ch >= " " or ch in ("\r", "\n", "\t")
            )
            parsed = json.loads(clean) if clean.strip() else []
            data = parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            pass
        if not data:
            # Một số share chỉ trả output dir /b hoặc kèm warning → fallback.
            raw = ps(f'cmd /c dir /b "{safe_path}" 2^>nul')
            data = [
                {"Name": line.strip(), "Length": 0, "Mode": "-a----"}
                for line in raw.splitlines()
                if line.strip()
            ]
            if not data and output.strip():
                self._log(f"PowerShell trả: {output[:160]}")
        return [
            {
                "name": str(item.get("Name", "")),
                "is_dir": "d" in str(item.get("Mode", "")).lower(),
                "size": item.get("Length", 0),
            }
            for item in data
        ]

    def join(self, base, name):
        return base.rstrip("\\") + "\\" + name

    def parent_path(self, path):
        if path.count("\\") <= 3:
            return path
        return path.rstrip("\\").rsplit("\\", 1)[0]

    def download(self, name, remote, local, progress_cb=None, controller=None):
        raw_source = remote.rstrip("\\") + "\\" + name
        source = long_win_path(raw_source)
        if not os.path.exists(source) and os.path.exists(raw_source):
            source = raw_source
        destination = long_win_path(local)

        # Nếu thư mục đích CHÍNH LÀ thư mục đang chia sẻ, ghi đè sẽ làm
        # source bị truncate thành 0 byte → đổi tên file đích.
        try:
            if os.path.exists(raw_source) and os.path.exists(local):
                if os.path.samefile(raw_source, local):
                    stem, extension = os.path.splitext(local)
                    index = 1
                    while os.path.exists(f"{stem} ({index}){extension}"):
                        index += 1
                    local = f"{stem} ({index}){extension}"
                    destination = long_win_path(local)
        except OSError:
            pass
        try:
            total = os.path.getsize(source)
        except OSError:
            total = 0
        copied = 0
        last_report = 0.0
        with open(source, "rb") as src, open(destination, "wb") as handle:
            while True:
                wait_if_paused(controller)
                chunk = src.read(262144)
                if not chunk:
                    break
                handle.write(chunk)
                copied += len(chunk)
                now = time.time()
                if progress_cb and now - last_report >= 0.1:
                    last_report = now
                    progress_cb({"received": copied, "total": total})
        extension = os.path.splitext(name)[1].lower()
        if total <= 0 and copied <= 0 and extension in (
            MEDIA_VIDEO | MEDIA_AUDIO | MEDIA_IMAGE
        ):
            raise IOError(
                "File nguồn trên share đang 0 byte (có thể đã bị ghi đè trong lần tải trước)."
            )
        if total > 0 and copied != total:
            raise IOError(f"Tải thiếu: {copied} / {total} byte")
        if progress_cb:
            progress_cb({"received": copied, "total": total or copied})
        return f"Đã tải: {local}"

    def upload(self, local, remote_dir):
        name = os.path.basename(local)
        ps(f'Copy-Item -Path "{local}" -Destination "{remote_dir}\\{name}" -Force')
        return f"Đã tải lên: {name}"

    def delete(self, name, remote):
        ps(f'Remove-Item -Path "{remote}\\{name}" -Recurse -Force')
        return f"Đã xóa: {name}"

    def rename(self, old, new):
        ps(f'Rename-Item -Path "{self.current_path}\\{old}" -NewName "{new}"')
        return f"Đã đổi tên: {old} → {new}"

    def make_directory(self, name):
        ps(f'New-Item -Path "{self.current_path}\\{name}" -ItemType Directory -Force | Out-Null')
        return f"Đã tạo thư mục: {name}"


class ClientsPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        tabs = QTabWidget()
        self.http = HttpExplorer()
        self.ftp = FtpExplorer()
        self.smb = SmbExplorer()
        tabs.addTab(self.http, "HTTP")
        tabs.addTab(self.ftp, "FTP")
        tabs.addTab(self.smb, "SMB")
        layout.addWidget(tabs)
        self.tabs = tabs
