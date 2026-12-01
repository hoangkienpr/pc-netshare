import datetime
import json
import os
import shutil
import subprocess
from urllib.parse import quote

from PySide6.QtCore import (
    QFileInfo, QObject, QSize, Qt, QRunnable, QThreadPool, QTimer, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QIcon, QImage, QImageReader, QKeySequence, QPainter,
    QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QFileIconProvider, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter, QStackedWidget,
    QTabBar, QTableWidget, QTableWidgetItem, QTextEdit, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..services.media_thumbs import cover_thumb, video_thumb
from ..services.system import CONFIG_DIR, STATE, local_ip
from .mediaplayer import PreviewPlayer, open_media


VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts"}
MUSIC_EXT = {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".ico", ".svg"}


def human_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
    return ""


def kind_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in MUSIC_EXT:
        return "music"
    if ext in IMAGE_EXT:
        return "image"
    return "file"


def _send_to_recycle_bin(path: str) -> tuple[bool, str]:
    """Đưa file/thư mục vào Recycle Bin trên Windows. Trả về (ok, msg)."""
    if os.name != "nt":
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            return True, ""
        except Exception as exc:
            return False, str(exc)
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_uint16),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_SILENT = 0x0004
        op = SHFILEOPSTRUCTW()
        op.hwnd = 0
        op.wFunc = FO_DELETE
        op.pFrom = path + "\0\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
        op.fAnyOperationsAborted = False
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if res != 0 or op.fAnyOperationsAborted:
            return False, f"SHFileOperation lỗi {res}"
        return True, ""
    except Exception as exc:
        return False, str(exc)


class _ProbeSignals(QObject):
    ready = Signal(str, dict)  # path, info


class _SearchSignals(QObject):
    batch = Signal(list, int)  # entries, gen
    done = Signal(int, int, bool)  # gen, total, cancelled


class _SearchTask(QRunnable):
    def __init__(self, signals, root, query, gen, limit=1000):
        super().__init__()
        self.signals = signals
        self.root = root
        self.query = (query or "").lower().strip()
        self.gen = gen
        self.limit = max(1, int(limit or 1000))
        self.cancelled = False

    def run(self):
        total = 0
        batch = []
        try:
            for dirpath, dirnames, filenames in os.walk(self.root):
                if self.cancelled:
                    break
                # skip hidden/system heavy dirs lightly? keep simple
                dirnames[:] = [d for d in dirnames if not d.startswith("$") and d.lower() not in ("node_modules", ".git", "__pycache__")]
                for name in filenames:
                    if self.cancelled or total >= self.limit:
                        break
                    if self.query and self.query not in name.lower():
                        continue
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.stat(full)
                        entry = {
                            "name": name, "path": full, "is_dir": False,
                            "size": st.st_size,
                            "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                            "ext": os.path.splitext(name)[1].lower(),
                        }
                    except OSError:
                        continue
                    batch.append(entry)
                    total += 1
                    if len(batch) >= 50:
                        self.signals.batch.emit(list(batch), self.gen)
                        batch = []
                if total >= self.limit:
                    break
            if batch and not self.cancelled:
                self.signals.batch.emit(batch, self.gen)
        except Exception:
            pass
        self.signals.done.emit(self.gen, total, bool(self.cancelled))


class SortItem(QTableWidgetItem):
    def __init__(self, text="", sort_key=None):
        super().__init__(text)
        self._sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, SortItem) and self._sort_key is not None and other._sort_key is not None:
            try:
                return self._sort_key < other._sort_key
            except Exception:
                pass
        return super().__lt__(other)


class _CompatProbeTask(QRunnable):
    def __init__(self, signals, path, gen):
        super().__init__()
        self.signals = signals
        self.path = path
        self.gen = gen

    @staticmethod
    def _parse_ffmpeg(err: str) -> dict:
        import re
        info = {}
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
        if m:
            h, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
            info["duration"] = h * 3600 + mm * 60 + ss
        m = re.search(r"bitrate:\s*(\d+)\s*kb/s", err)
        if m:
            info["bitrate_kbps"] = int(m.group(1))
        vm = re.search(r"Video:\s*([^\s,]+).*?,\s*.*?,\s*(\d+)x(\d+)", err)
        if vm:
            info["vcodec"] = vm.group(1)
            info["width"] = int(vm.group(2))
            info["height"] = int(vm.group(3))
        am = re.search(r"Audio:\s*([^\s,]+)", err)
        if am:
            info["acodec"] = am.group(1)
        return info

    def run(self):
        info = {
            "ok": False, "reason": "Không probe được", "cast": "unknown", "dlna": "unknown",
            "duration": 0, "bitrate_kbps": 0, "vcodec": "", "acodec": "", "width": 0, "height": 0,
        }
        try:
            from ..services import ams
            ffmpeg = ams.ffmpeg_bin()
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", self.path],
                capture_output=True, text=True, errors="replace", timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            err = proc.stderr or ""
            meta = self._parse_ffmpeg(err)
            info.update(meta)
            has_h264 = "Video: h264" in err
            has_aac = "Audio: aac" in err
            has_video = "Video:" in err
            has_hevc = "Video: hevc" in err or "Video: h265" in err
            ext = os.path.splitext(self.path)[1].lower()
            if not has_video:
                if "Audio:" in err:
                    info.update({"ok": True, "cast": "ok", "dlna": "ok", "reason": "Audio"})
                else:
                    info.update({"ok": True, "reason": "Không phải video"})
            else:
                mp4_like = ext in (".mp4", ".m4v", ".mov")
                cast_ok = has_h264 and (has_aac or "Audio:" not in err)
                dlna_ok = cast_ok and mp4_like
                reason = []
                if not has_h264:
                    reason.append("video không phải H264")
                if has_hevc:
                    reason.append("HEVC")
                if "Audio:" in err and not has_aac:
                    reason.append("audio không phải AAC")
                if not mp4_like:
                    reason.append(f"container {ext or '?'}")
                info.update({
                    "ok": True,
                    "cast": "ok" if cast_ok else "warn",
                    "dlna": "ok" if dlna_ok else "warn",
                    "reason": "Tương thích tốt" if cast_ok and dlna_ok else ("; ".join(reason) or "Cần kiểm tra"),
                    "h264": has_h264, "aac": has_aac, "mp4": mp4_like,
                })
        except Exception as exc:
            info["reason"] = str(exc)
        info["gen"] = self.gen
        self.signals.ready.emit(self.path, info)


class DropListWidget(QListWidget):
    filesDropped = Signal(list, object)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            self.filesDropped.emit(paths, event.dropAction())
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class DropTableWidget(QTableWidget):
    filesDropped = Signal(list, object)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            self.filesDropped.emit(paths, event.dropAction())
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


def drive_list():
    """Trả về [(đường dẫn, nhãn)] cho mọi ổ đĩa."""
    out = []
    try:
        letters = os.listdir("/") if os.name != "nt" else [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ"]
    except OSError:
        letters = []
    if hasattr(os, "listdrives"):
        try:
            letters = list(os.listdrives())
        except OSError:
            pass
    for path in letters:
        if not os.path.isdir(path):
            continue
        try:
            usage = shutil.disk_usage(path)
            label = f"{path}  ·  {human_size(usage.free)} trống / {human_size(usage.total)}"
        except OSError:
            label = path
        out.append((path, label))
    return out


class _ThumbSignals(QObject):
    ready = Signal(object, object, str)  # item, QImage, cache-key


class _MediaThumbTask(QRunnable):
    """Chạy ffmpeg lấy thumbnail trong thread pool, không chặn UI."""

    def __init__(self, signals, item, path, kind, gen):
        super().__init__()
        self.signals = signals
        self.item = item
        self.path = path
        self.kind = kind
        self.gen = gen
        self.setAutoDelete(True)

    def run(self):
        try:
            if self.kind == "video":
                data = video_thumb(self.path)
            else:
                data = cover_thumb(self.path)
            if not data:
                return
            image = QImage.fromData(data)
            if image.isNull():
                return
            self.signals.ready.emit(self.item, image, f"{self.gen}|{self.path}")
        except Exception:
            pass


class FileManagerPage(QWidget):
    """Quản lý thư mục chia sẻ HTTP như một file explorer."""

    def __init__(self):
        super().__init__()
        self.root = os.path.abspath(STATE.http_root)
        self.current = self.root
        self._entries = []
        self._server_online = None
        self._icon_cache = {}
        self._thumb_queue = []
        self._provider = QFileIconProvider()
        self._thumb_gen = 0
        self._thumb_pool = QThreadPool(self)
        self._thumb_pool.setMaxThreadCount(2)
        self._thumb_signals = _ThumbSignals(self)
        self._thumb_signals.ready.connect(self._on_thumb_ready)
        self._preview_delay = QTimer(self)
        self._preview_delay.setSingleShot(True)
        self._preview_delay.setInterval(350)
        self._preview_delay.timeout.connect(self._update_preview)
        self._compat_cache = {}
        self._compat_cache_file = os.path.join(str(CONFIG_DIR), "file_explorer_probe_cache.json")
        self._compat_cache_dirty = False
        self._load_probe_cache()
        self._probe_gen = 0
        self._probe_signals = _ProbeSignals(self)
        self._probe_signals.ready.connect(self._on_probe_ready)
        self._probe_save_timer = QTimer(self)
        self._probe_save_timer.setInterval(5000)
        self._probe_save_timer.timeout.connect(self._save_probe_cache)
        self._probe_save_timer.start()
        self._favorites = self._load_json_list("file_explorer_favorites.json")
        self._recent = self._load_json_list("file_explorer_recent.json")
        self._clipboard_paths = []
        self._clipboard_cut = False
        self._undo_stack = []
        self._search_gen = 0
        self._search_running = False
        self._name_query = ""
        self._search_signals = _SearchSignals(self)
        self._search_signals.batch.connect(self._on_search_batch)
        self._search_signals.done.connect(self._on_search_done)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        head = QHBoxLayout()
        col = QVBoxLayout()
        title = QLabel("File Manager · HTTP Share")
        title.setObjectName("title")
        col.addWidget(title)
        sub = QLabel("Duyệt ổ đĩa, phát media và quản lý file đang chia sẻ qua HTTP.")
        sub.setObjectName("subtitle")
        col.addWidget(sub)
        head.addLayout(col, 1)

        self.http_state = QLabel("")
        self.http_state.setObjectName("muted")
        head.addWidget(self.http_state)

        self.http_btn = QPushButton("Bật HTTP")
        self.http_btn.clicked.connect(self._toggle_http)
        head.addWidget(self.http_btn)

        self.copy_url_btn = QPushButton("Copy URL")
        self.copy_url_btn.setObjectName("ghost")
        self.copy_url_btn.clicked.connect(self._copy_current_url)
        head.addWidget(self.copy_url_btn)

        self.cast_tv_label = QLabel("TV: 0 đã chọn")
        self.cast_tv_label.setObjectName("muted")
        self.cast_tv_label.setStyleSheet("color:#A9B4C9; font-size:11px; padding:0 6px;")
        head.addWidget(self.cast_tv_label)
        choose_tv_btn = QPushButton("Chọn TV...")
        choose_tv_btn.setObjectName("ghost")
        choose_tv_btn.clicked.connect(self._goto_cast_page)
        head.addWidget(choose_tv_btn)
        layout.addLayout(head)

        toolbar = QHBoxLayout()
        up = QPushButton("↑ Lên")
        up.setObjectName("ghost")
        up.clicked.connect(self.go_up)
        toolbar.addWidget(up)
        home = QPushButton("⌂ Gốc share")
        home.setObjectName("ghost")
        home.clicked.connect(self.go_root)
        toolbar.addWidget(home)
        refresh = QPushButton("Làm mới")
        refresh.setObjectName("ghost")
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(refresh)
        newdir = QPushButton("Thư mục mới")
        newdir.setObjectName("ghost")
        newdir.clicked.connect(self.make_dir)
        toolbar.addWidget(newdir)
        upload = QPushButton("Tải lên")
        upload.clicked.connect(self.upload)
        toolbar.addWidget(upload)
        explorer = QPushButton("Mở Explorer")
        explorer.setObjectName("ghost")
        explorer.clicked.connect(self.open_in_explorer)
        toolbar.addWidget(explorer)
        fav_add = QPushButton("⭐ Thêm")
        fav_add.setObjectName("ghost")
        fav_add.setToolTip("Thêm thư mục hiện tại vào Yêu thích")
        fav_add.clicked.connect(self._add_favorite_current)
        toolbar.addWidget(fav_add)
        fav_btn = QPushButton("⭐ Yêu thích")
        fav_btn.setObjectName("ghost")
        fav_btn.clicked.connect(self._show_favorites_menu)
        toolbar.addWidget(fav_btn)
        recent_btn = QPushButton("🕐 Gần đây")
        recent_btn.setObjectName("ghost")
        recent_btn.clicked.connect(self._show_recent_menu)
        toolbar.addWidget(recent_btn)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Tìm tên...")
        self.search_edit.setFixedWidth(180)
        self.search_edit.returnPressed.connect(self._search_local)
        toolbar.addWidget(self.search_edit)
        deep_btn = QPushButton("Tìm con")
        deep_btn.setObjectName("ghost")
        deep_btn.setToolTip("Tìm đệ quy trong thư mục con (async)")
        deep_btn.clicked.connect(self._search_recursive)
        toolbar.addWidget(deep_btn)
        self.search_cancel_btn = QPushButton("Hủy tìm")
        self.search_cancel_btn.setObjectName("ghost")
        self.search_cancel_btn.clicked.connect(self._cancel_search)
        self.search_cancel_btn.setVisible(False)
        toolbar.addWidget(self.search_cancel_btn)
        toolbar.addStretch(1)

        self.grid_btn = QPushButton("▦ Lưới")
        self.grid_btn.setObjectName("ghost")
        self.grid_btn.setCheckable(True)
        self.grid_btn.setChecked(True)
        toolbar.addWidget(self.grid_btn)
        self.list_btn = QPushButton("☰ Chi tiết")
        self.list_btn.setObjectName("ghost")
        self.list_btn.setCheckable(True)
        toolbar.addWidget(self.list_btn)
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        self._view_group.addButton(self.grid_btn, 0)
        self._view_group.addButton(self.list_btn, 1)
        self._view_group.idClicked.connect(self._set_view)
        layout.addLayout(toolbar)

        self.path_edit = QLineEdit(self.current)
        self.path_edit.setReadOnly(True)
        layout.addWidget(self.path_edit)

        self.tabbar = QTabBar()
        for text in ("Tất cả", "🎬 Video", "🎵 Nhạc", "🖼 Ảnh"):
            self.tabbar.addTab(text)
        self.tabbar.currentChanged.connect(lambda _i: self.refresh())
        layout.addWidget(self.tabbar)

        main_split = QSplitter(Qt.Horizontal)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setMinimumWidth(190)
        self.tree.setMaximumWidth(320)
        self.tree.itemClicked.connect(self._on_tree_click)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        main_split.addWidget(self.tree)

        right = QWidget()
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        self.view_stack = QStackedWidget()

        self.grid = DropListWidget()
        self.grid.setObjectName("grid")
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(64, 64))
        self.grid.setGridSize(QSize(146, 132))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(True)
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QListWidget.ExtendedSelection)
        self.grid.setLayoutMode(QListView.Batched)
        self.grid.setBatchSize(80)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(lambda pos: self._context_menu(pos, self.grid))
        self.grid.itemDoubleClicked.connect(self._on_grid_double_click)
        self.grid.currentItemChanged.connect(lambda *_: self._schedule_preview())
        self.grid.filesDropped.connect(self._handle_drop)
        self.view_stack.addWidget(self.grid)

        self.table = DropTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["Tên", "Kích thước", "Loại", "Sửa đổi", "Thời lượng", "Độ phân giải", "Codec", "Bitrate", "TV"])
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSortIndicatorShown(True)
        header.setSectionsClickable(True)
        self.table.setSortingEnabled(True)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(2, 80)
        self.table.setColumnWidth(3, 130)
        self.table.setColumnWidth(4, 80)
        self.table.setColumnWidth(5, 100)
        self.table.setColumnWidth(6, 120)
        self.table.setColumnWidth(7, 80)
        self.table.setColumnWidth(8, 110)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(lambda pos: self._context_menu(pos, self.table))
        self.table.doubleClicked.connect(self._on_table_double_click)
        self.table.itemSelectionChanged.connect(self._schedule_preview)
        self.table.filesDropped.connect(self._handle_drop)
        self.view_stack.addWidget(self.table)

        self.view_stack.setCurrentIndex(0)
        right_layout.addWidget(self.view_stack, 1)

        preview = QWidget()
        preview.setFixedWidth(320)
        pv = QVBoxLayout(preview)
        pv.setContentsMargins(8, 4, 8, 4)
        self.preview_img = QLabel("Chọn một file để xem trước")
        self.preview_img.setAlignment(Qt.AlignCenter)
        self.preview_img.setFixedSize(284, 210)
        self.preview_img.setStyleSheet(
            "border: 1px solid #22304a; border-radius: 10px; background: #0b1120; color: #64748b;"
        )
        pv.addWidget(self.preview_img, 1)
        # Preview video mute tự động khi chọn file video.
        self.preview_player = PreviewPlayer(self)
        self.preview_player.setFixedWidth(284)
        self.preview_player.setFixedHeight(210)
        self.preview_player.hide()
        pv.addWidget(self.preview_player, 1)
        self.preview_info = QLabel("")
        self.preview_info.setObjectName("muted")
        self.preview_info.setWordWrap(True)
        pv.addWidget(self.preview_info)
        row = QHBoxLayout()
        self.open_btn = QPushButton("Mở / Phát")
        self.open_btn.clicked.connect(self._open_selected)
        row.addWidget(self.open_btn)
        dl = QPushButton("Tải về")
        dl.setObjectName("ghost")
        dl.clicked.connect(lambda: self._download_selected())
        row.addWidget(dl)
        pv.addLayout(row)
        right_layout.addWidget(preview)

        main_split.addWidget(right)
        main_split.setStretchFactor(0, 0)
        main_split.setStretchFactor(1, 1)
        main_split.setSizes([230, 1080])
        layout.addWidget(main_split, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        qwrap = QVBoxLayout()
        qhead = QHBoxLayout()
        qlbl = QLabel("Hàng đợi Cast")
        qlbl.setObjectName("muted")
        qhead.addWidget(qlbl)
        qhead.addStretch(1)
        self.cast_cancel_btn = QPushButton("Hủy")
        self.cast_cancel_btn.setObjectName("ghost")
        self.cast_cancel_btn.clicked.connect(self._cancel_cast_queue)
        qhead.addWidget(self.cast_cancel_btn)
        self.cast_retry_btn = QPushButton("Retry lỗi")
        self.cast_retry_btn.setObjectName("ghost")
        self.cast_retry_btn.clicked.connect(self._retry_cast_errors)
        qhead.addWidget(self.cast_retry_btn)
        qwrap.addLayout(qhead)
        self.cast_queue_table = QTableWidget(0, 4)
        self.cast_queue_table.setHorizontalHeaderLabels(["File", "Thiết bị", "Trạng thái", ""])
        cqhdr = self.cast_queue_table.horizontalHeader()
        cqhdr.setSectionResizeMode(0, QHeaderView.Stretch)
        self.cast_queue_table.setColumnWidth(1, 180)
        self.cast_queue_table.setColumnWidth(2, 120)
        self.cast_queue_table.setColumnWidth(3, 70)
        self.cast_queue_table.verticalHeader().setVisible(False)
        self.cast_queue_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cast_queue_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cast_queue_table.setMaximumHeight(110)
        qwrap.addWidget(self.cast_queue_table)
        bottom.addLayout(qwrap, 2)

        log_wrap = QVBoxLayout()
        log_lbl = QLabel("Log")
        log_lbl.setObjectName("muted")
        log_wrap.addWidget(log_lbl)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        log_wrap.addWidget(self.log)
        bottom.addLayout(log_wrap, 1)
        layout.addLayout(bottom)

        self.setAcceptDrops(True)
        self._populate_tree()

        self._thumb_timer = QTimer(self)
        self._thumb_timer.setInterval(35)
        self._thumb_timer.timeout.connect(self._process_thumbs)

        self._update_http_state()
        self.refresh()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_http_state)
        self._timer.start(1500)

        for sequence, slot in (
            ("Delete", self._delete_selected),
            ("F2", self._rename_selected),
            ("F5", self.refresh),
            ("Ctrl+Shift+N", self.make_dir),
            ("Ctrl+C", lambda: self._copy_entries(self._selected_entries(), cut=False)),
            ("Ctrl+X", lambda: self._copy_entries(self._selected_entries(), cut=True)),
            ("Ctrl+V", self._paste_entries),
            ("Ctrl+Z", self._undo_file_op),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    # ---------------- server ----------------
    def _url_base(self):
        return f"http://{local_ip()}:{STATE.http.port}"

    def _update_http_state(self):
        self._update_cast_tv_status()
        running = STATE.http.running
        if running == self._server_online:
            return
        self._server_online = running
        if running:
            self.http_state.setText(f"● HTTP đang chạy · {self._url_base()}/")
            self.http_state.setStyleSheet("color: #34d399;")
            self.http_btn.setText("Tắt HTTP")
        else:
            self.http_state.setText("● HTTP đang tắt")
            self.http_state.setStyleSheet("color: #f87171;")
            self.http_btn.setText("Bật HTTP")

    def _toggle_http(self):
        try:
            if STATE.http.running:
                STATE.http.stop()
                self.log.append("Đã tắt HTTP server.")
            else:
                STATE.http.root = STATE.http_root
                STATE.http.start()
                self.log.append(f"Đã bật HTTP server tại {self._url_base()}/")
        except Exception as exc:
            self.log.append(f"Lỗi HTTP: {exc}")
        self._server_online = None
        self._update_http_state()

    def _rel_path(self, path=None):
        path = os.path.abspath(path or self.current)
        try:
            if os.path.commonpath([self.root, path]) != self.root:
                return None
        except ValueError:
            return None
        rel = os.path.relpath(path, self.root)
        return "" if rel == "." else rel.replace("\\", "/")

    def _url_for(self, path=None):
        rel = self._rel_path(path)
        if rel is None:
            return ""
        return self._url_base() + "/" + quote(rel)

    def _copy_current_url(self):
        self._copy(self._url_for())

    # ---------------- tree ----------------
    def _populate_tree(self):
        self.tree.clear()

        pc = QTreeWidgetItem(["💻  PC này"])
        pc.setFlags(pc.flags() & ~Qt.ItemIsSelectable)
        for path, label in drive_list():
            item = QTreeWidgetItem([f"💾  {label}"])
            item.setData(0, Qt.UserRole, path)
            item.setToolTip(0, path)
            pc.addChild(item)
        self.tree.addTopLevelItem(pc)
        pc.setExpanded(True)

        quick = QTreeWidgetItem(["⭐  Truy cập nhanh"])
        quick.setFlags(quick.flags() & ~Qt.ItemIsSelectable)
        home = os.path.expanduser("~")
        for name, folder in (
            ("Desktop", "Desktop"), ("Downloads", "Downloads"), ("Documents", "Documents"),
            ("Pictures", "Pictures"), ("Music", "Music"), ("Videos", "Videos"),
        ):
            path = os.path.join(home, folder)
            if os.path.isdir(path):
                item = QTreeWidgetItem([f"📂  {name}"])
                item.setData(0, Qt.UserRole, path)
                item.setToolTip(0, path)
                quick.addChild(item)
        self.tree.addTopLevelItem(quick)
        quick.setExpanded(True)

    def _on_tree_click(self, item, _column):
        path = item.data(0, Qt.UserRole)
        if path and os.path.isdir(path):
            self.current = os.path.abspath(path)
            self.refresh()

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path = item.data(0, Qt.UserRole)
        if not path:
            return
        menu = QMenu(self)
        a = menu.addAction("Mở trong Explorer")
        a.triggered.connect(lambda: self._open_path(path))
        a = menu.addAction("Đặt làm thư mục chia sẻ HTTP")
        a.triggered.connect(lambda: self._set_share_root(path))
        a = menu.addAction("Duyệt thư mục này")
        a.triggered.connect(lambda: (setattr(self, "current", path), self.refresh()))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _set_share_root(self, path):
        path = os.path.abspath(path)
        if not os.path.isdir(path):
            return
        was_running = STATE.http.running
        try:
            if was_running:
                STATE.http.stop()
        except Exception:
            pass
        STATE.http_root = path
        STATE.http.root = path
        STATE.save()
        if was_running:
            try:
                STATE.http.start()
            except Exception as exc:
                self.log.append(f"Lỗi khởi động lại HTTP: {exc}")
        self.root = path
        self.current = path
        self._server_online = None
        self._update_http_state()
        self.log.append(f"Đã đặt thư mục chia sẻ: {path}")
        self.refresh()

    # ---------------- listing ----------------
    def on_show(self):
        new_root = os.path.abspath(STATE.http_root)
        if new_root != self.root:
            self.root = new_root
        self._server_online = None
        self._update_http_state()
        self.refresh()

    def _append_log(self, text):
        if getattr(self, "_last_log", None) == text:
            return
        self._last_log = text
        self.log.append(text)

    def _view(self):
        return self.grid if self.view_stack.currentIndex() == 0 else self.table

    def _set_view(self, index):
        self.view_stack.setCurrentIndex(index)
        self.grid_btn.setChecked(index == 0)
        self.list_btn.setChecked(index == 1)
        self._update_preview()

    def _filter(self):
        idx = self.tabbar.currentIndex()
        return {1: VIDEO_EXT, 2: MUSIC_EXT, 3: IMAGE_EXT}.get(idx)

    def refresh(self):
        self._cancel_search(quiet=True)
        new_root = os.path.abspath(STATE.http_root)
        if new_root != self.root:
            self.root = new_root
        if not os.path.isdir(self.current):
            self.current = self.root
        self.path_edit.setText(self.current)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.grid.clear()
        self._entries = []
        self._thumb_queue = []
        self._thumb_timer.stop()
        self._thumb_gen += 1
        self._preview_delay.stop()
        self.preview_player.stop()
        self.preview_player.hide()
        self.preview_img.show()

        allowed = self._filter()
        counts = {"video": 0, "music": 0, "image": 0, "all": 0}
        try:
            names = sorted(
                os.listdir(self.current),
                key=lambda n: (not os.path.isdir(os.path.join(self.current, n)), n.lower()),
            )
        except OSError as exc:
            self.log.append(f"Lỗi đọc thư mục: {exc}")
            self.table.setSortingEnabled(True)
            return

        for name in names:
            full = os.path.join(self.current, name)
            is_dir = os.path.isdir(full)
            ext = os.path.splitext(name)[1].lower()
            if not is_dir:
                kind = kind_of(name)
                if kind in counts:
                    counts[kind] += 1
            counts["all"] += 1
            if self._name_query and self._name_query not in name.lower():
                continue
            if allowed is not None and not is_dir and ext not in allowed:
                continue
            try:
                st = os.stat(full)
                size = st.st_size
                mtime = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            except OSError:
                size, mtime = 0, ""
            entry = {
                "name": name, "path": full, "is_dir": is_dir,
                "size": size, "mtime": mtime, "ext": ext,
            }
            self._entries.append(entry)
            self._add_entry(entry)

        self.table.setSortingEnabled(True)
        self.tabbar.setTabText(0, f"Tất cả ({counts['all']})")
        self.tabbar.setTabText(1, f"🎬 Video ({counts['video']})")
        self.tabbar.setTabText(2, f"🎵 Nhạc ({counts['music']})")
        self.tabbar.setTabText(3, f"🖼 Ảnh ({counts['image']})")
        self._append_log(f"{len(self._entries)} mục trong {self.current}")
        if self._thumb_queue:
            self._thumb_timer.start()
        self._queue_probes()

    def _add_entry(self, entry):
        self._add_row(entry)
        item = QListWidgetItem(entry["name"])
        item.setData(Qt.UserRole, entry)
        item.setIcon(self._base_icon(entry))
        url = self._url_for(entry["path"])
        item.setToolTip(
            f"{entry['name']}\n{'Thư mục' if entry['is_dir'] else human_size(entry['size'])}\n"
            + (url or "Ngoài thư mục chia sẻ HTTP")
        )
        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        item.setSizeHint(QSize(146, 132))
        self.grid.addItem(item)
        if not entry["is_dir"] and kind_of(entry["name"]) == "image" and entry["size"] <= 25 * 1024 * 1024:
            if len(self._thumb_queue) < 400:
                self._thumb_queue.append((item, entry))
        elif not entry["is_dir"] and kind_of(entry["name"]) in ("video", "music"):
            if entry["size"] <= 500 * 1024 * 1024:
                task = _MediaThumbTask(
                    self._thumb_signals, item, entry["path"],
                    kind_of(entry["name"]), self._thumb_gen,
                )
                self._thumb_pool.start(task)

    @staticmethod
    def _fmt_duration(seconds):
        try:
            s = int(float(seconds))
        except Exception:
            return ""
        if s <= 0:
            return ""
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"

    @staticmethod
    def _fmt_bitrate(kbps):
        try:
            k = int(float(kbps))
        except Exception:
            return ""
        return f"{k} kb/s" if k > 0 else ""

    def _compat_text(self, info):
        if not isinstance(info, dict):
            return ""
        c, d = info.get("cast"), info.get("dlna")
        if c == "ok" and d == "ok":
            return "OK"
        if c == "ok":
            return "Cast OK"
        if c == "warn" or d == "warn":
            return "Cần transcode"
        if info.get("ok"):
            return info.get("reason", "")
        return ""

    def _add_row(self, entry):
        r = self.table.rowCount()
        self.table.insertRow(r)
        name_item = SortItem(("📁 " if entry["is_dir"] else self._icon(entry)) + entry["name"], sort_key=entry["name"].lower())
        name_item.setData(Qt.UserRole, entry)
        self.table.setItem(r, 0, name_item)
        size_k = -1 if entry["is_dir"] else int(entry.get("size") or 0)
        self.table.setItem(r, 1, SortItem("" if entry["is_dir"] else human_size(entry["size"]), sort_key=size_k))
        self.table.setItem(r, 2, SortItem("Thư mục" if entry["is_dir"] else (entry["ext"].lstrip(".").upper() or "File"), sort_key=(0 if entry["is_dir"] else 1, entry.get("ext",""))))
        self.table.setItem(r, 3, SortItem(entry.get("mtime",""), sort_key=entry.get("mtime","")))
        self.table.setItem(r, 4, SortItem("", sort_key=-1))
        self.table.setItem(r, 5, SortItem("", sort_key=-1))
        self.table.setItem(r, 6, SortItem("", sort_key=""))
        self.table.setItem(r, 7, SortItem("", sort_key=-1))
        self.table.setItem(r, 8, SortItem("", sort_key=""))
        if entry["is_dir"]:
            name_item.setForeground(QColor("#60a5fa"))
        # fill from probe cache if available
        if not entry["is_dir"]:
            self._apply_cached_probe_to_row(r, entry)

    @staticmethod
    def _icon(entry):
        kind = kind_of(entry["name"])
        return {"video": "🎬 ", "music": "🎵 ", "image": "🖼 ", "file": "📄 "}[kind]

    # ---------------- icons & thumbs ----------------
    def _shell_icon(self, path):
        try:
            icon = self._provider.icon(QFileInfo(path))
            pixmap = icon.pixmap(96, 96)
            if not pixmap.isNull() and pixmap.width() > 4:
                return QIcon(pixmap)
        except Exception:
            pass
        return None

    def _glyph_icon(self, glyph, color):
        pixmap = QPixmap(96, 96)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(color + "33"))
        painter.setPen(QColor(color))
        painter.drawRoundedRect(8, 8, 80, 80, 18, 18)
        painter.setPen(QColor(color))
        font = QFont("Segoe UI", 26)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, glyph)
        painter.end()
        return QIcon(pixmap)

    def _base_icon(self, entry):
        kind = "dir" if entry["is_dir"] else kind_of(entry["name"])
        ext = entry["ext"]
        key = ("dir",) if kind == "dir" else (kind, ext)
        if key in self._icon_cache:
            return self._icon_cache[key]
        icon = self._shell_icon(entry["path"])
        if icon is None:
            glyph, color = {
                "dir": ("▣", "#60a5fa"),
                "video": ("▶", "#22d3ee"),
                "music": ("♪", "#a78bfa"),
                "image": ("▧", "#34d399"),
                "file": ("▤", "#94a3b8"),
            }[kind]
            icon = self._glyph_icon(glyph, color)
        if len(self._icon_cache) < 400:
            self._icon_cache[key] = icon
        return icon

    def _thumb_icon(self, entry):
        key = ("thumb", entry["path"], entry["mtime"])
        if key in self._icon_cache:
            return self._icon_cache[key]
        reader = QImageReader(entry["path"])
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(92, 92, Qt.KeepAspectRatio))
        image = reader.read()
        if image.isNull():
            return None
        scaled = QPixmap.fromImage(image)
        canvas = QPixmap(96, 96)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        painter.drawPixmap((96 - scaled.width()) // 2, (96 - scaled.height()) // 2, scaled)
        painter.end()
        icon = QIcon(canvas)
        if len(self._icon_cache) < 600:
            self._icon_cache[key] = icon
        return icon

    def _process_thumbs(self):
        if not self._thumb_queue:
            self._thumb_timer.stop()
            return
        for _ in range(6):
            if not self._thumb_queue:
                self._thumb_timer.stop()
                return
            item, entry = self._thumb_queue.pop(0)
            icon = self._thumb_icon(entry)
            if icon is not None:
                item.setIcon(icon)

    def _on_thumb_ready(self, item, image, key):
        """Nhận thumbnail video/nhạc từ thread pool."""
        gen = int(key.split("|", 1)[0])
        if gen != self._thumb_gen:
            return  # đã refresh → bỏ kết quả cũ
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            return
        canvas = QPixmap(96, 96)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        scaled = pixmap.scaled(92, 92, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        painter.drawPixmap((96 - scaled.width()) // 2, (96 - scaled.height()) // 2, scaled)
        painter.end()
        icon = QIcon(canvas)
        try:
            item.setIcon(icon)
        except RuntimeError:
            return  # item đã bị xóa
        # Lưu cho preview nhạc (ảnh bìa).
        path = key.split("|", 1)[1]
        if len(self._icon_cache) < 800:
            self._icon_cache[("media", path)] = icon

    # ---------------- favorites / recent / cast / probe ----------------
    def _json_path(self, name):
        return os.path.join(str(CONFIG_DIR), name)

    def _load_json_list(self, name):
        try:
            with open(self._json_path(name), "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_json_list(self, name, data):
        try:
            path = self._json_path(name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _probe_cache_key_str(self, path, st):
        return f"{os.path.abspath(path)}|{int(st.st_mtime_ns)}|{int(st.st_size)}"

    def _load_probe_cache(self):
        try:
            with open(self._compat_cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                # keep limited
                items = list(data.items())[-4000:]
                for k, v in items:
                    if isinstance(v, dict):
                        try:
                            p, m, s = k.rsplit("|", 2)
                            self._compat_cache[(p, int(m), int(s))] = v
                        except Exception:
                            pass
        except Exception:
            pass

    def _save_probe_cache(self):
        if not self._compat_cache_dirty:
            return
        try:
            data = {}
            items = list(self._compat_cache.items())[-4000:]
            for (p, m, s), v in items:
                if isinstance(v, dict):
                    vv = dict(v)
                    vv.pop("gen", None)
                    data[f"{p}|{m}|{s}"] = vv
            os.makedirs(os.path.dirname(self._compat_cache_file), exist_ok=True)
            with open(self._compat_cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            self._compat_cache_dirty = False
        except Exception:
            pass

    def _add_favorite_current(self):
        self._add_favorite_path(self.current)

    def _add_favorite_path(self, path):
        path = os.path.abspath(path)
        item = {"path": path, "label": os.path.basename(path) or path}
        items = [x for x in self._favorites if str(x.get("path", "")).lower() != path.lower()]
        items.insert(0, item)
        self._favorites = items[:50]
        self._save_json_list("file_explorer_favorites.json", self._favorites)
        self.log.append(f"Đã thêm yêu thích: {path}")

    def _copy_urls(self, entries):
        urls = []
        for e in entries:
            u = self._url_for(e.get("path", ""))
            if u:
                urls.append(u)
        if not urls:
            self.log.append("Không có URL HTTP (file ngoài thư mục chia sẻ hoặc HTTP tắt).")
            return
        # ensure HTTP on for convenience? copy only; user can toggle
        self._copy("\n".join(urls))

    def _show_favorites_menu(self):
        menu = QMenu(self)
        if not self._favorites:
            a = menu.addAction("(Chưa có yêu thích)")
            a.setEnabled(False)
        for fav in self._favorites[:30]:
            path = str(fav.get("path", ""))
            label = str(fav.get("label") or os.path.basename(path) or path)
            act = menu.addAction(f"⭐ {label}")
            act.setToolTip(path)
            act.triggered.connect(lambda _=False, p=path: self._goto_path(p))
        menu.addSeparator()
        rm = menu.addAction("Xóa thư mục hiện tại khỏi Yêu thích")
        rm.triggered.connect(self._remove_favorite_current)
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _remove_favorite_current(self):
        path = os.path.abspath(self.current).lower()
        self._favorites = [x for x in self._favorites if str(x.get("path", "")).lower() != path]
        self._save_json_list("file_explorer_favorites.json", self._favorites)
        self.log.append("Đã cập nhật danh sách yêu thích.")

    def _show_recent_menu(self):
        menu = QMenu(self)
        if not self._recent:
            a = menu.addAction("(Chưa có file gần đây)")
            a.setEnabled(False)
        for item in self._recent[:30]:
            path = str(item.get("path", ""))
            label = os.path.basename(path) or path
            act = menu.addAction(f"🕐 {label}")
            act.setToolTip(path)
            act.triggered.connect(lambda _=False, p=path: self._open_recent(p))
        menu.addSeparator()
        clr = menu.addAction("Xóa danh sách gần đây")
        clr.triggered.connect(self._clear_recent)
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _clear_recent(self):
        self._recent = []
        self._save_json_list("file_explorer_recent.json", self._recent)
        self.log.append("Đã xóa danh sách gần đây.")

    def _open_recent(self, path):
        if os.path.isdir(path):
            self._goto_path(path)
            return
        if os.path.isfile(path):
            self.current = os.path.dirname(path)
            self.refresh()
            self._open_path(path)
        else:
            self.log.append(f"Không còn tồn tại: {path}")

    def _goto_path(self, path):
        if not path:
            return
        path = os.path.abspath(path)
        if os.path.isdir(path):
            self.current = path
            self.refresh()
        elif os.path.isfile(path):
            self.current = os.path.dirname(path)
            self.refresh()
        else:
            self.log.append(f"Không mở được đường dẫn: {path}")

    def _record_recent(self, path):
        if not path or not os.path.isfile(path):
            return
        path = os.path.abspath(path)
        items = [x for x in self._recent if str(x.get("path", "")).lower() != path.lower()]
        items.insert(0, {"path": path, "ts": datetime.datetime.now().isoformat(timespec="seconds")})
        self._recent = items[:30]
        self._save_json_list("file_explorer_recent.json", self._recent)

    def _get_cast_page(self):
        win = self.window()
        stack = getattr(win, "stack", None)
        if stack is None:
            return None
        for i in range(stack.count()):
            w = stack.widget(i)
            if w.__class__.__name__ == "CastPage":
                return w
        return None

    def _goto_cast_page(self):
        win = self.window()
        stack = getattr(win, "stack", None)
        if stack is None:
            return
        for i in range(stack.count()):
            w = stack.widget(i)
            if w.__class__.__name__ == "CastPage":
                if hasattr(win, "select"):
                    win.select(i)
                return

    def _update_cast_tv_status(self):
        if not hasattr(self, "cast_tv_label"):
            return
        count = 0
        try:
            cast_page = self._get_cast_page()
            if cast_page and hasattr(cast_page, "_selected_tvs"):
                count = len(cast_page._selected_tvs() or [])
        except Exception:
            count = 0
        text = f"TV: {count} đã chọn"
        if self.cast_tv_label.text() != text:
            self.cast_tv_label.setText(text)
            color = "#39FF14" if count > 0 else "#FBBF24"
            self.cast_tv_label.setStyleSheet(f"color:{color}; font-size:11px; padding:0 6px;")

    def _cast_entries(self, entries):
        files = [e for e in entries if e and not e.get("is_dir") and os.path.isfile(e.get("path", ""))]
        if not files:
            self.log.append("Chọn file media để cast.")
            return
        cast_page = self._get_cast_page()
        if cast_page is None:
            self.log.append("Không tìm thấy trang Screen Cast.")
            return
        devices = []
        try:
            devices = cast_page._selected_tvs()
        except Exception:
            devices = []
        if not devices:
            self.log.append("Chưa chọn TV trong trang Screen Cast. Mở Screen Cast và chọn thiết bị.")
            # still switch to cast page for user convenience
            win = self.window()
            stack = getattr(win, "stack", None)
            if stack is not None:
                for i in range(stack.count()):
                    if stack.widget(i) is cast_page:
                        if hasattr(win, "select"):
                            win.select(i)
                        break
            return
        # Cast sequentially in background via simple queue worker
        paths = [os.path.abspath(e["path"]) for e in files]
        self._start_cast_queue(paths, devices, cast_page)

    def _start_cast_queue(self, paths, devices, cast_page):
        if not paths:
            return
        if not hasattr(self, "_cast_queue_items"):
            self._cast_queue_items = []
        self._cast_devices = list(devices)
        self._cast_queue_running = True
        dev_name = ", ".join([str(d.get("name") or d.get("host") or "TV") for d in devices[:2]])
        if len(devices) > 2:
            dev_name += f" +{len(devices)-2}"
        for p in paths:
            item = {"path": os.path.abspath(p), "title": os.path.basename(p), "status": "Chờ", "error": "", "devices": dev_name}
            self._cast_queue_items.append(item)
            self._cast_queue_add_row(item)
        self.log.append(f"Đã thêm {len(paths)} file vào hàng đợi cast.")
        self._cast_next(cast_page)

    def _cast_queue_add_row(self, item):
        r = self.cast_queue_table.rowCount()
        self.cast_queue_table.insertRow(r)
        self.cast_queue_table.setItem(r, 0, QTableWidgetItem(item["title"]))
        self.cast_queue_table.setItem(r, 1, QTableWidgetItem(item.get("devices", "")))
        st = QTableWidgetItem(item.get("status", "Chờ"))
        self.cast_queue_table.setItem(r, 2, st)
        btn = QPushButton("Bỏ qua")
        btn.setObjectName("ghost")
        idx = len(self._cast_queue_items) - 1
        btn.clicked.connect(lambda _=False, i=idx: self._skip_cast_item(i))
        self.cast_queue_table.setCellWidget(r, 3, btn)
        item["_row"] = r

    def _cast_queue_set(self, item, status, error=""):
        item["status"] = status
        item["error"] = error
        row = item.get("_row")
        if row is None or row < 0 or row >= self.cast_queue_table.rowCount():
            return
        it = self.cast_queue_table.item(row, 2)
        if not it:
            it = QTableWidgetItem()
            self.cast_queue_table.setItem(row, 2, it)
        it.setText(status)
        if status == "Lỗi":
            it.setForeground(QColor("#FF8B98"))
            it.setToolTip(error)
        elif status == "Đang cast":
            it.setForeground(QColor("#FBBF24"))
        elif status == "Xong":
            it.setForeground(QColor("#39FF14"))
        else:
            it.setForeground(QColor("#C4CDDF"))

    def _next_pending_cast_item(self):
        for it in getattr(self, "_cast_queue_items", []):
            if it.get("status") in ("Chờ", "Retry"):
                return it
        return None

    def _skip_cast_item(self, idx):
        items = getattr(self, "_cast_queue_items", [])
        if 0 <= idx < len(items):
            it = items[idx]
            if it.get("status") in ("Chờ", "Retry"):
                self._cast_queue_set(it, "Bỏ qua")

    def _cancel_cast_queue(self):
        self._cast_queue_running = False
        job = getattr(self, "_cast_queue_job", None)
        if job and job.isRunning():
            try:
                job.cancel()
            except Exception:
                pass
        for it in getattr(self, "_cast_queue_items", []):
            if it.get("status") in ("Chờ", "Retry", "Đang cast"):
                self._cast_queue_set(it, "Đã hủy")
        self.log.append("Đã hủy hàng đợi cast.")

    def _retry_cast_errors(self):
        any_err = False
        for it in getattr(self, "_cast_queue_items", []):
            if it.get("status") == "Lỗi":
                self._cast_queue_set(it, "Retry")
                any_err = True
        if not any_err:
            self.log.append("Không có mục lỗi để retry.")
            return
        if not getattr(self, "_cast_queue_running", False):
            self._cast_queue_running = True
            cast_page = self._get_cast_page()
            if cast_page:
                self._cast_next(cast_page)

    def _cast_next(self, cast_page):
        if not getattr(self, "_cast_queue_running", False):
            return
        item = self._next_pending_cast_item()
        if not item:
            self.log.append("Đã xử lý xong hàng đợi cast.")
            self._cast_queue_running = False
            return
        path = item["path"]
        title = item.get("title") or os.path.basename(path)
        self._cast_queue_set(item, "Đang cast")
        try:
            from ..services.chromecast_control import guess_content_type
            content_type = guess_content_type(path)
        except Exception:
            content_type = ""
        try:
            from .media_job import MediaJob
            job = MediaJob(cast_page._push_worker, self._cast_devices, path, title, content_type,
                           local_path=path, force_transcode=bool(getattr(cast_page, "compat_check", None) and cast_page.compat_check.isChecked()))
            self._cast_queue_job = job

            def done(res, it=item, t=title):
                errs = (res or {}).get("cast_errors") or []
                if errs or ((res or {}).get("cast_done", 0) == 0 and (res or {}).get("done", 0) == 0):
                    self._cast_queue_set(it, "Lỗi", str(errs or res))
                    self.log.append(f"Cast lỗi {t}: {errs or res}")
                else:
                    self._cast_queue_set(it, "Xong")
                    self.log.append(f"Đã cast: {t}")
                QTimer.singleShot(300, lambda: self._cast_next(cast_page))

            def err(msg, it=item, t=title):
                self._cast_queue_set(it, "Lỗi", str(msg))
                self.log.append(f"Cast lỗi {t}: {msg}")
                QTimer.singleShot(300, lambda: self._cast_next(cast_page))

            job.done.connect(done)
            job.error.connect(err)
            job.start()
        except Exception as exc:
            self._cast_queue_set(item, "Lỗi", str(exc))
            self.log.append(f"Lỗi cast {title}: {exc}")
            QTimer.singleShot(300, lambda: self._cast_next(cast_page))

    def _open_in_audio_editor(self, path):
        win = self.window()
        stack = getattr(win, "stack", None)
        if stack is None:
            return
        for i in range(stack.count()):
            w = stack.widget(i)
            if w.__class__.__name__ == "AudioEditorPage":
                if hasattr(win, "select"):
                    win.select(i)
                for m in ("open_file", "load_file", "load_path", "set_file", "open_path"):
                    fn = getattr(w, m, None)
                    if callable(fn):
                        try:
                            fn(path)
                            self.log.append(f"Đã mở Audio Editor: {os.path.basename(path)}")
                            return
                        except Exception:
                            pass
                self.log.append("Đã chuyển sang Audio Editor, nhưng không tự load được file.")
                return
        self.log.append("Không tìm thấy Audio Editor.")

    def _open_in_media_studio(self, path):
        win = self.window()
        stack = getattr(win, "stack", None)
        if stack is None:
            return
        for i in range(stack.count()):
            w = stack.widget(i)
            if w.__class__.__name__ == "MediaStudioPage":
                if hasattr(win, "select"):
                    win.select(i)
                for m in ("open_file", "load_file", "load_path", "set_file", "open_path", "set_input"):
                    fn = getattr(w, m, None)
                    if callable(fn):
                        try:
                            fn(path)
                            self.log.append(f"Đã mở Media Studio: {os.path.basename(path)}")
                            return
                        except Exception:
                            pass
                self.log.append("Đã chuyển sang Media Studio, nhưng không tự load được file.")
                return
        self.log.append("Không tìm thấy Media Studio.")

    def _find_row_by_path(self, path):
        ap = os.path.abspath(path)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if not it:
                continue
            e = it.data(Qt.UserRole) or {}
            if os.path.abspath(str(e.get("path", ""))) == ap:
                return r
        return -1

    def _apply_cached_probe_to_row(self, row, entry):
        try:
            st = os.stat(entry["path"])
            key = (os.path.abspath(entry["path"]), int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return
        info = self._compat_cache.get(key)
        if info:
            self._fill_probe_row(row, info)

    def _update_row_compat(self, path, info):
        row = self._find_row_by_path(path)
        if row >= 0:
            self._fill_probe_row(row, info)

    def _fill_probe_row(self, row, info):
        if not isinstance(info, dict):
            return
        dur = info.get("duration") or 0
        w, h = info.get("width") or 0, info.get("height") or 0
        vcodec = info.get("vcodec") or ""
        acodec = info.get("acodec") or ""
        br = info.get("bitrate_kbps") or 0
        codec = "/".join([x for x in [vcodec, acodec] if x])
        res = f"{w}x{h}" if w and h else ""
        compat = self._compat_text(info)
        vals = [
            (4, self._fmt_duration(dur), float(dur) if dur else -1),
            (5, res, (int(w) * int(h)) if w and h else -1),
            (6, codec, codec.lower()),
            (7, self._fmt_bitrate(br), int(br) if br else -1),
            (8, compat, compat),
        ]
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        try:
            for col, text, key in vals:
                it = SortItem(text, sort_key=key)
                if col == 8:
                    if compat == "OK":
                        it.setForeground(QColor("#39FF14"))
                    elif "transcode" in compat.lower() or "Cần" in compat:
                        it.setForeground(QColor("#FBBF24"))
                self.table.setItem(row, col, it)
        finally:
            self.table.setSortingEnabled(sorting)

    def _queue_probes(self):
        count = 0
        for entry in self._entries:
            if entry.get("is_dir"):
                continue
            if kind_of(entry["name"]) not in ("video", "music"):
                continue
            path = entry["path"]
            try:
                st = os.stat(path)
                key = (os.path.abspath(path), int(st.st_mtime_ns), int(st.st_size))
            except OSError:
                continue
            if key in self._compat_cache:
                continue
            task = _CompatProbeTask(self._probe_signals, path, self._probe_gen)
            self._thumb_pool.start(task)
            count += 1
            if count >= 80:
                break

    def _probe_compat(self, path):
        if not path or not os.path.isfile(path):
            return
        try:
            st = os.stat(path)
            key = (path, st.st_mtime_ns, st.st_size)
        except OSError:
            return
        cached = self._compat_cache.get(key)
        if cached:
            self._show_compat(cached)
            return
        self._probe_gen += 1
        gen = self._probe_gen
        self.preview_info.setText(self.preview_info.text() + "<br><span style='color:#94A3B8'>Đang kiểm tra tương thích TV...</span>")
        task = _CompatProbeTask(self._probe_signals, path, gen)
        self._thumb_pool.start(task)

    def _on_probe_ready(self, path, info):
        try:
            st = os.stat(path)
            key = (os.path.abspath(path), int(st.st_mtime_ns), int(st.st_size))
            self._compat_cache[key] = info
            self._compat_cache_dirty = True
        except OSError:
            pass
        self._update_row_compat(path, info)
        # only show if current selection matches
        entry = self._selected_entry()
        if not entry or os.path.abspath(entry.get("path", "")) != os.path.abspath(path):
            return
        if info.get("gen") != self._probe_gen:
            return
        self._show_compat(info)

    def _show_compat(self, info):
        cast = info.get("cast", "unknown")
        dlna = info.get("dlna", "unknown")
        reason = info.get("reason", "")
        def badge(ok):
            if ok == "ok": return "<span style='color:#39FF14'>OK</span>"
            if ok == "warn": return "<span style='color:#FBBF24'>Cần transcode</span>"
            return "<span style='color:#94A3B8'>?</span>"
        extra = f"<br>Cast: {badge(cast)} · DLNA: {badge(dlna)}<br><span style='color:#94A3B8'>{reason}</span>"
        # append to preview info
        cur = self.preview_info.text()
        if "Đang kiểm tra tương thích TV..." in cur:
            cur = cur.replace("<br><span style='color:#94A3B8'>Đang kiểm tra tương thích TV...</span>", "")
        if "Cast:" not in cur:
            self.preview_info.setText(cur + extra)

    # ---------------- navigation ----------------
    def go_up(self):
        parent = os.path.dirname(self.current.rstrip("\\/"))
        if parent and parent != self.current:
            self.current = parent
            self.refresh()

    def go_root(self):
        self.current = self.root
        self.refresh()

    def _entry_at(self, row):
        if row < 0 or row >= self.table.rowCount():
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def _selected_entries(self):
        if self.view_stack.currentIndex() == 0:
            return [i.data(Qt.UserRole) for i in self.grid.selectedItems()]
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        return [e for e in (self._entry_at(r) for r in rows) if e]

    def _selected_entry(self):
        entries = self._selected_entries()
        return entries[0] if entries else None

    def _on_table_double_click(self, index):
        self._open_entry(self._entry_at(index.row()))

    def _on_grid_double_click(self, item):
        self._open_entry(item.data(Qt.UserRole))

    def _open_entry(self, entry):
        if not entry:
            return
        if entry["is_dir"]:
            self.current = entry["path"]
            self.refresh()
        else:
            self._open_path(entry["path"])

    def _open_path(self, path, system=False):
        kind = kind_of(path)
        self._record_recent(path)
        if not system and kind in ("video", "music"):
            try:
                open_media(path, self)
                self.log.append(f"Phát in-app: {os.path.basename(path)}")
                return
            except Exception as exc:
                self.log.append(f"Lỗi phát in-app: {exc}")
        try:
            os.startfile(path)
            self.log.append(f"Đã mở: {path}")
        except Exception as exc:
            self.log.append(f"Không mở được: {exc}")

    def _open_selected(self):
        self._open_entry(self._selected_entry())

    def open_in_explorer(self):
        try:
            os.startfile(self.current)
        except Exception as exc:
            self.log.append(f"Lỗi: {exc}")

    # ---------------- preview ----------------
    def _schedule_preview(self):
        """Trì hoãn preview 350ms để không load media khi đang lướt chọn."""
        self._preview_delay.start()

    def _update_preview(self):
        entry = self._selected_entry()
        if not entry:
            self.preview_player.stop()
            self.preview_player.hide()
            self.preview_img.show()
            self.preview_img.setPixmap(QPixmap())
            self.preview_img.setText("Chọn một file để xem trước")
            self.preview_info.setText("")
            return
        kind = "dir" if entry["is_dir"] else kind_of(entry["name"])

        if kind == "video":
            # Phát mute tự động trong preview.
            self.preview_img.hide()
            self.preview_player.show()
            self.preview_player.set_media(entry["path"])
        else:
            self.preview_player.stop()
            self.preview_player.hide()
            self.preview_img.show()
            if kind == "dir":
                self.preview_img.setPixmap(QPixmap())
                self.preview_img.setText("▣  Thư mục")
            elif kind == "image":
                if entry.get("size", 0) > 40 * 1024 * 1024:
                    self.preview_img.setPixmap(QPixmap())
                    self.preview_img.setText("🖼  Ảnh lớn (không xem trước)")
                else:
                    pixmap = QPixmap(entry["path"])
                    if pixmap.isNull():
                        self.preview_img.setPixmap(QPixmap())
                        self.preview_img.setText("Không đọc được ảnh")
                    else:
                        self.preview_img.setText("")
                        self.preview_img.setPixmap(
                            pixmap.scaled(280, 190, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                        )
            elif kind == "music":
                # Ảnh bìa nếu đã có thumbnail, không thì dùng glyph.
                icon = self._icon_cache.get(("media", entry["path"]))
                pixmap = icon.pixmap(280, 190) if icon else QPixmap()
                if pixmap.isNull():
                    self.preview_img.setPixmap(QPixmap())
                    self.preview_img.setText("🎵  Âm thanh")
                else:
                    self.preview_img.setText("")
                    self.preview_img.setPixmap(
                        pixmap.scaled(280, 190, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    )
            else:
                self.preview_img.setPixmap(QPixmap())
                self.preview_img.setText("📄  Tập tin")

        url = self._url_for(entry["path"])
        tail = (
            f"<span style='color:#60a5fa'>{url}</span>" if url
            else "<span style='color:#f59e0b'>⚠ Ngoài thư mục chia sẻ HTTP</span>"
        )
        self.preview_info.setText(
            f"<b>{entry['name']}</b><br>"
            f"{'Thư mục' if entry['is_dir'] else human_size(entry['size'])}<br>"
            f"{entry['mtime']}<br>{tail}"
        )
        if not entry["is_dir"] and kind in ("video", "music"):
            self._probe_compat(entry["path"])

    # ---------------- actions ----------------
    def make_dir(self):
        name, ok = QInputDialog.getText(self, "Thư mục mới", "Tên thư mục:")
        if not ok or not name.strip():
            return
        try:
            os.makedirs(os.path.join(self.current, name.strip()), exist_ok=True)
            self.log.append(f"Đã tạo thư mục: {name.strip()}")
            self.refresh()
        except Exception as exc:
            self.log.append(f"Lỗi tạo thư mục: {exc}")

    def upload(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn file tải lên")
        for path in paths:
            try:
                shutil.copy2(path, os.path.join(self.current, os.path.basename(path)))
                self.log.append(f"Đã tải lên: {os.path.basename(path)}")
            except Exception as exc:
                self.log.append(f"Lỗi tải lên {path}: {exc}")
        if paths:
            self.refresh()

    def _copy_entries(self, entries, cut=False):
        paths = [os.path.abspath(e["path"]) for e in entries if e and e.get("path")]
        if not paths:
            return
        self._clipboard_paths = paths
        self._clipboard_cut = bool(cut)
        self.log.append(("Đã cắt " if cut else "Đã copy ") + f"{len(paths)} mục.")

    def _unique_dest(self, dest):
        if not os.path.exists(dest):
            return dest
        base, ext = os.path.splitext(dest)
        i = 1
        while True:
            cand = f"{base} ({i}){ext}" if ext else f"{dest} ({i})"
            if not os.path.exists(cand):
                return cand
            i += 1

    def _resolve_conflict(self, src, dest, policy):
        if not os.path.exists(dest):
            return "copy", dest, policy
        if policy in ("overwrite_all", "skip_all", "keep_all"):
            act = policy.replace("_all", "")
            return ("skip", dest, policy) if act == "skip" else (act, dest, policy)
        box = QMessageBox(self)
        box.setWindowTitle("Trùng tên")
        box.setText(f"'{os.path.basename(dest)}' đã tồn tại.\nChọn hành động:")
        b_over = box.addButton("Ghi đè", QMessageBox.AcceptRole)
        b_keep = box.addButton("Giữ cả hai", QMessageBox.ActionRole)
        b_skip = box.addButton("Bỏ qua", QMessageBox.RejectRole)
        b_oa = box.addButton("Ghi đè tất cả", QMessageBox.YesRole)
        b_ka = box.addButton("Giữ cả hai tất cả", QMessageBox.YesRole)
        b_sa = box.addButton("Bỏ qua tất cả", QMessageBox.NoRole)
        box.setDefaultButton(b_keep)
        box.exec()
        clicked = box.clickedButton()
        if clicked == b_over:
            return "overwrite", dest, policy
        if clicked == b_keep:
            return "keep", self._unique_dest(dest), policy
        if clicked == b_skip:
            return "skip", dest, policy
        if clicked == b_oa:
            return "overwrite", dest, "overwrite_all"
        if clicked == b_ka:
            return "keep", self._unique_dest(dest), "keep_all"
        if clicked == b_sa:
            return "skip", dest, "skip_all"
        return "skip", dest, policy

    def _file_op(self, srcs, dst_dir, move=False):
        dst_dir = os.path.abspath(dst_dir)
        os.makedirs(dst_dir, exist_ok=True)
        policy = None
        undo = []
        for src in srcs:
            src = os.path.abspath(src)
            if not os.path.exists(src):
                continue
            base = os.path.basename(src.rstrip("\\/"))
            dest = os.path.join(dst_dir, base)
            if os.path.abspath(src) == os.path.abspath(dest):
                continue
            action, dest, policy = self._resolve_conflict(src, dest, policy)
            if action == "skip":
                continue
            try:
                if os.path.isdir(src):
                    if action == "overwrite" and os.path.exists(dest):
                        if os.path.isdir(dest):
                            shutil.rmtree(dest)
                        else:
                            os.remove(dest)
                    if move:
                        shutil.move(src, dest)
                        undo.append(("move", dest, src))
                    else:
                        shutil.copytree(src, dest)
                        undo.append(("copy", dest, None))
                else:
                    if action == "overwrite" and os.path.exists(dest):
                        if os.path.isdir(dest):
                            shutil.rmtree(dest)
                        else:
                            os.remove(dest)
                    if move:
                        shutil.move(src, dest)
                        undo.append(("move", dest, src))
                    else:
                        shutil.copy2(src, dest)
                        undo.append(("copy", dest, None))
                self.log.append(f"{'Đã di chuyển' if move else 'Đã copy'}: {base}")
            except Exception as exc:
                self.log.append(f"Lỗi {'di chuyển' if move else 'copy'} {base}: {exc}")
        if undo:
            self._undo_stack.append(undo)
            self._undo_stack = self._undo_stack[-20:]
        self.refresh()

    def _paste_entries(self):
        srcs = list(getattr(self, "_clipboard_paths", []) or [])
        if not srcs:
            self.log.append("Clipboard trống.")
            return
        move = bool(getattr(self, "_clipboard_cut", False))
        self._file_op(srcs, self.current, move=move)
        if move:
            self._clipboard_paths = []
            self._clipboard_cut = False

    def _undo_file_op(self):
        stack = getattr(self, "_undo_stack", [])
        if not stack:
            self.log.append("Không có thao tác để hoàn tác.")
            return
        ops = stack.pop()
        for op, dest, src in reversed(ops):
            try:
                if op == "copy":
                    if os.path.isdir(dest):
                        shutil.rmtree(dest)
                    elif os.path.exists(dest):
                        os.remove(dest)
                elif op == "move":
                    if os.path.exists(dest):
                        os.makedirs(os.path.dirname(src), exist_ok=True)
                        if os.path.exists(src):
                            src = self._unique_dest(src)
                        shutil.move(dest, src)
            except Exception as exc:
                self.log.append(f"Lỗi hoàn tác: {exc}")
        self.log.append("Đã hoàn tác thao tác file.")
        self.refresh()

    def _handle_drop(self, paths, action=None):
        # External drops: default copy; if action indicates move, move.
        move = False
        try:
            move = int(action) == int(Qt.MoveAction)
        except Exception:
            move = False
        srcs = [p for p in (paths or []) if p and os.path.exists(p)]
        if not srcs:
            return
        self._file_op(srcs, self.current, move=move)

    def _download_selected(self, entry=None):
        entry = entry or self._selected_entry()
        if not entry or entry["is_dir"]:
            self.log.append("Chọn một file để tải về.")
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Lưu file", entry["name"])
        if not dest:
            return
        try:
            shutil.copy2(entry["path"], dest)
            self.log.append(f"Đã lưu: {dest}")
        except Exception as exc:
            self.log.append(f"Lỗi lưu: {exc}")

    def _rename(self, entry):
        new_name, ok = QInputDialog.getText(self, "Đổi tên", "Tên mới:", text=entry["name"])
        if not ok or not new_name.strip() or new_name.strip() == entry["name"]:
            return
        try:
            os.rename(entry["path"], os.path.join(self.current, new_name.strip()))
            self.log.append(f"Đã đổi tên: {entry['name']} → {new_name.strip()}")
            self.refresh()
        except Exception as exc:
            self.log.append(f"Lỗi đổi tên: {exc}")

    def _delete(self, entry):
        if QMessageBox.question(self, "Xóa", f"Chuyển '{entry['name']}' vào Thùng rác?") != QMessageBox.Yes:
            return
        ok, err = _send_to_recycle_bin(entry["path"])
        if ok:
            self.log.append(f"Đã chuyển vào Thùng rác: {entry['name']}")
            self.refresh()
        else:
            self.log.append(f"Lỗi xóa: {err}")

    def _delete_many(self, entries):
        if not entries:
            return
        if len(entries) == 1:
            return self._delete(entries[0])
        if QMessageBox.question(self, "Xóa", f"Chuyển {len(entries)} mục vào Thùng rác?") != QMessageBox.Yes:
            return
        for entry in entries:
            ok, err = _send_to_recycle_bin(entry["path"])
            if ok:
                self.log.append(f"Đã chuyển vào Thùng rác: {entry['name']}")
            else:
                self.log.append(f"Lỗi xóa {entry['name']}: {err}")
        self.refresh()

    def _copy(self, text):
        QApplication.clipboard().setText(text)
        self.log.append(f"Đã copy: {text or '(trống)'}")

    def _delete_selected(self):
        self._delete_many(self._selected_entries())

    def _rename_selected(self):
        entry = self._selected_entry()
        if entry:
            self._rename(entry)

    def _properties(self, entry):
        QMessageBox.information(
            self,
            "Thuộc tính",
            f"Tên: {entry['name']}\n"
            f"Đường dẫn: {entry['path']}\n"
            f"Loại: {'Thư mục' if entry['is_dir'] else (entry['ext'] or 'File')}\n"
            f"Kích thước: {human_size(entry['size']) if not entry['is_dir'] else '-'}\n"
            f"Sửa đổi: {entry['mtime']}\n"
            f"URL: {self._url_for(entry['path']) or '(ngoài thư mục chia sẻ)'}",
        )

    # ---------------- search ----------------
    def _search_local(self):
        q = (self.search_edit.text() or "").strip().lower()
        self._name_query = q
        self.refresh()

    def _cancel_search(self, quiet=False):
        task = getattr(self, "_search_task", None)
        if task:
            task.cancelled = True
        was_running = self._search_running
        self._search_running = False
        if hasattr(self, "search_cancel_btn"):
            self.search_cancel_btn.setVisible(False)
        if was_running and not quiet:
            self.log.append("Đã hủy tìm kiếm.")

    def _search_recursive(self):
        q = (self.search_edit.text() or "").strip()
        if not q:
            self.log.append("Nhập từ khóa để tìm.")
            return
        self._cancel_search()
        self._search_gen += 1
        gen = self._search_gen
        self._search_running = True
        self.search_cancel_btn.setVisible(True)
        self._name_query = ""
        # show empty then fill with results
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.grid.clear()
        self._entries = []
        self._thumb_queue = []
        self._append_log(f"Đang tìm '{q}' trong {self.current} ...")
        task = _SearchTask(self._search_signals, self.current, q, gen, limit=1000)
        task.cancelled = False
        self._search_task = task
        self._thumb_pool.start(task)

    def _on_search_batch(self, entries, gen):
        if gen != self._search_gen or not self._search_running:
            return
        for e in entries:
            self._entries.append(e)
            self._add_entry(e)
        self.log.append(f"Tìm thấy {len(self._entries)} kết quả...")

    def _on_search_done(self, gen, total, cancelled):
        if gen != self._search_gen:
            return
        self._search_running = False
        self.search_cancel_btn.setVisible(False)
        self.table.setSortingEnabled(True)
        state = "đã hủy" if cancelled else "xong"
        self.log.append(f"Tìm kiếm {state}: {total} kết quả.")
        self._queue_probes()

    # ---------------- context menu ----------------
    def _context_menu(self, pos, view):
        if view is self.grid:
            item = self.grid.itemAt(pos)
            if item is not None and not item.isSelected():
                self.grid.clearSelection()
                item.setSelected(True)
                self.grid.setCurrentItem(item)
        else:
            index = self.table.indexAt(pos)
            if index.isValid():
                row = index.row()
                if row not in {i.row() for i in self.table.selectedIndexes()}:
                    self.table.selectRow(row)

        entries = self._selected_entries()
        entry = entries[0] if entries else None

        menu = QMenu(self)
        if entry:
            files = [e for e in entries if e and not e.get("is_dir")]
            dirs = [e for e in entries if e and e.get("is_dir")]
            if len(entries) == 1:
                label = "Mở" if entry["is_dir"] else "Phát / Mở"
                act = menu.addAction(label)
                act.triggered.connect(lambda: self._open_selected())

            if entry["is_dir"] and len(entries) == 1:
                a = menu.addAction("Chia sẻ thư mục này qua HTTP")
                a.triggered.connect(lambda: self._set_share_root(entry["path"]))
                a = menu.addAction("⭐ Thêm vào Yêu thích")
                a.triggered.connect(lambda: self._add_favorite_path(entry["path"]))

            if files:
                menu.addSeparator()
                a = menu.addAction(f"📺 Cast tới TV đã chọn ({len(files)})" if len(files) > 1 else "📺 Cast tới TV đã chọn")
                a.triggered.connect(lambda: self._cast_entries(files))
                if len(files) == 1:
                    k = kind_of(files[0]["name"])
                    if k in ("video", "music"):
                        a = menu.addAction("▶ Mở bằng ứng dụng hệ thống")
                        a.triggered.connect(lambda: self._open_path(files[0]["path"], system=True))
                    if k == "music" or k == "video":
                        a = menu.addAction("🎧 Mở trong Audio Editor")
                        a.triggered.connect(lambda: self._open_in_audio_editor(files[0]["path"]))
                    if k in ("video", "music", "image"):
                        a = menu.addAction("🎬 Mở trong Media Studio")
                        a.triggered.connect(lambda: self._open_in_media_studio(files[0]["path"]))
                    a = menu.addAction("Mở thư mục chứa")
                    a.triggered.connect(lambda: self._reveal(files[0]))
                    a = menu.addAction("Tải về...")
                    a.triggered.connect(lambda: self._download_selected(files[0]))
                a = menu.addAction("Copy URL HTTP" if len(files) == 1 else f"Copy URL HTTP ({len(files)})")
                a.triggered.connect(lambda: self._copy_urls(files))

            menu.addSeparator()
            a = menu.addAction("Copy")
            a.triggered.connect(lambda: self._copy_entries(entries, cut=False))
            a = menu.addAction("Cắt")
            a.triggered.connect(lambda: self._copy_entries(entries, cut=True))
            paste_act = menu.addAction("Dán")
            paste_act.setEnabled(bool(getattr(self, "_clipboard_paths", [])))
            paste_act.triggered.connect(self._paste_entries)
            if len(entries) == 1:
                a = menu.addAction("Đổi tên")
                a.triggered.connect(lambda: self._rename(entry))
            a = menu.addAction(f"Xóa vào Thùng rác ({len(entries)})" if len(entries) > 1 else "Xóa vào Thùng rác")
            a.triggered.connect(lambda: self._delete_many(entries))
            menu.addSeparator()
            undo_act = menu.addAction("Hoàn tác")
            undo_act.setEnabled(bool(getattr(self, "_undo_stack", [])))
            undo_act.triggered.connect(self._undo_file_op)
            a = menu.addAction("Copy đường dẫn" if len(entries) == 1 else f"Copy đường dẫn ({len(entries)})")
            a.triggered.connect(lambda: self._copy("\n".join(e["path"] for e in entries)))
            if len(entries) == 1:
                a = menu.addAction("Thuộc tính")
                a.triggered.connect(lambda: self._properties(entry))
        else:
            a = menu.addAction("Tải lên...")
            a.triggered.connect(self.upload)
            a = menu.addAction("Thư mục mới")
            a.triggered.connect(self.make_dir)
            paste_act = menu.addAction("Dán")
            paste_act.setEnabled(bool(getattr(self, "_clipboard_paths", [])))
            paste_act.triggered.connect(self._paste_entries)
            undo_act = menu.addAction("Hoàn tác")
            undo_act.setEnabled(bool(getattr(self, "_undo_stack", [])))
            undo_act.triggered.connect(self._undo_file_op)
            a = menu.addAction("Làm mới")
            a.triggered.connect(self.refresh)
            menu.addSeparator()
            a = menu.addAction("⭐ Thêm thư mục này vào Yêu thích")
            a.triggered.connect(self._add_favorite_current)
            a = menu.addAction("Mở thư mục trong Explorer")
            a.triggered.connect(self.open_in_explorer)
            a = menu.addAction("Copy URL thư mục này")
            a.triggered.connect(self._copy_current_url)

        menu.exec(view.viewport().mapToGlobal(pos))

    def _reveal(self, entry):
        try:
            os.system(f'explorer /select,"{entry["path"]}"')
        except Exception as exc:
            self.log.append(f"Lỗi: {exc}")

    # ---------------- drag & drop ----------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        self._handle_drop(paths, event.dropAction())
