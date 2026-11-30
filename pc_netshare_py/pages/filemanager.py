import datetime
import os
import shutil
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
from ..services.system import STATE, local_ip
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


class DropListWidget(QListWidget):
    filesDropped = Signal(list)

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
            self.filesDropped.emit(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class DropTableWidget(QTableWidget):
    filesDropped = Signal(list)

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
            self.filesDropped.emit(paths)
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

        self.table = DropTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Tên", "Kích thước", "Loại", "Sửa đổi"])
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(2, 110)
        self.table.setColumnWidth(3, 150)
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

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(72)
        layout.addWidget(self.log)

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
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    # ---------------- server ----------------
    def _url_base(self):
        return f"http://{local_ip()}:{STATE.http.port}"

    def _update_http_state(self):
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
        new_root = os.path.abspath(STATE.http_root)
        if new_root != self.root:
            self.root = new_root
        if not os.path.isdir(self.current):
            self.current = self.root
        self.path_edit.setText(self.current)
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

        self.tabbar.setTabText(0, f"Tất cả ({counts['all']})")
        self.tabbar.setTabText(1, f"🎬 Video ({counts['video']})")
        self.tabbar.setTabText(2, f"🎵 Nhạc ({counts['music']})")
        self.tabbar.setTabText(3, f"🖼 Ảnh ({counts['image']})")
        self._append_log(f"{len(self._entries)} mục trong {self.current}")
        if self._thumb_queue:
            self._thumb_timer.start()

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

    def _add_row(self, entry):
        r = self.table.rowCount()
        self.table.insertRow(r)
        name_item = QTableWidgetItem(("📁 " if entry["is_dir"] else self._icon(entry)) + entry["name"])
        name_item.setData(Qt.UserRole, entry)
        self.table.setItem(r, 0, name_item)
        self.table.setItem(r, 1, QTableWidgetItem("" if entry["is_dir"] else human_size(entry["size"])))
        self.table.setItem(r, 2, QTableWidgetItem("Thư mục" if entry["is_dir"] else (entry["ext"].lstrip(".").upper() or "File")))
        self.table.setItem(r, 3, QTableWidgetItem(entry["mtime"]))
        if entry["is_dir"]:
            name_item.setForeground(QColor("#60a5fa"))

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

    def _handle_drop(self, paths):
        for src in paths:
            if not src or not os.path.isfile(src):
                continue
            try:
                shutil.copy2(src, os.path.join(self.current, os.path.basename(src)))
                self.log.append(f"Đã thả: {os.path.basename(src)}")
            except Exception as exc:
                self.log.append(f"Lỗi copy {src}: {exc}")
        self.refresh()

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
        if QMessageBox.question(self, "Xóa", f"Xóa vĩnh viễn '{entry['name']}'?") != QMessageBox.Yes:
            return
        try:
            if entry["is_dir"]:
                shutil.rmtree(entry["path"])
            else:
                os.remove(entry["path"])
            self.log.append(f"Đã xóa: {entry['name']}")
            self.refresh()
        except Exception as exc:
            self.log.append(f"Lỗi xóa: {exc}")

    def _delete_many(self, entries):
        if not entries:
            return
        if len(entries) == 1:
            return self._delete(entries[0])
        if QMessageBox.question(self, "Xóa", f"Xóa vĩnh viễn {len(entries)} mục?") != QMessageBox.Yes:
            return
        for entry in entries:
            try:
                if entry["is_dir"]:
                    shutil.rmtree(entry["path"])
                else:
                    os.remove(entry["path"])
                self.log.append(f"Đã xóa: {entry['name']}")
            except Exception as exc:
                self.log.append(f"Lỗi xóa {entry['name']}: {exc}")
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
            label = "Mở" if entry["is_dir"] else "Phát / Mở"
            act = menu.addAction(label)
            act.triggered.connect(lambda: self._open_selected())
            if entry["is_dir"]:
                a = menu.addAction("Chia sẻ thư mục này qua HTTP")
                a.triggered.connect(lambda: self._set_share_root(entry["path"]))
            else:
                if kind_of(entry["name"]) in ("video", "music"):
                    a = menu.addAction("▶ Mở bằng ứng dụng hệ thống")
                    a.triggered.connect(
                        lambda: self._open_path(entry["path"], system=True)
                    )
                a = menu.addAction("Mở thư mục chứa")
                a.triggered.connect(lambda: self._reveal(entry))
                a = menu.addAction("Tải về...")
                a.triggered.connect(lambda: self._download_selected(entry))
                a = menu.addAction("Copy URL HTTP")
                a.triggered.connect(lambda: self._copy(self._url_for(entry["path"])))
            menu.addSeparator()
            a = menu.addAction("Đổi tên")
            a.triggered.connect(lambda: self._rename(entry))
            a = menu.addAction(f"Xóa {len(entries)} mục" if len(entries) > 1 else "Xóa")
            a.triggered.connect(lambda: self._delete_many(entries))
            menu.addSeparator()
            a = menu.addAction("Copy đường dẫn")
            a.triggered.connect(lambda: self._copy(entry["path"]))
            a = menu.addAction("Thuộc tính")
            a.triggered.connect(lambda: self._properties(entry))
        else:
            a = menu.addAction("Tải lên...")
            a.triggered.connect(self.upload)
            a = menu.addAction("Thư mục mới")
            a.triggered.connect(self.make_dir)
            a = menu.addAction("Làm mới")
            a.triggered.connect(self.refresh)
            menu.addSeparator()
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
        self._handle_drop(paths)
