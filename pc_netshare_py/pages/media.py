import json
import os
import re
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMenu, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from ..services.system import CONFIG_DIR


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


class CmdWorker(QThread):
    line = Signal(str)
    done = Signal(int)

    def __init__(self, command):
        super().__init__()
        self.command = command

    def run(self):
        try:
            process = subprocess.Popen(
                self.command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in process.stdout:
                self.line.emit(line.rstrip())
            process.wait()
            self.done.emit(process.returncode)
        except Exception as exc:
            self.line.emit(str(exc))
            self.done.emit(-1)


class YtDlpWorker(QThread):
    """Chạy yt-dlp trong process hiện tại; báo tiến độ qua progress/status."""

    progress = Signal(float)  # -1 = chưa biết tổng dung lượng
    status = Signal(str)
    fileReady = Signal(str)
    done = Signal(int)

    def __init__(self, url, out_dir, quality="best", want_subs=False):
        super().__init__()
        self.url = url
        self.out_dir = out_dir
        self.quality = quality
        self.want_subs = want_subs
        self.started_at = time.time()

    @staticmethod
    def _fmt_rate(value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return ""
        if value <= 0:
            return ""
        for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
            if value < 1024 or unit == "GB/s":
                return f"{int(value)} {unit}" if unit == "B/s" else f"{value:.1f} {unit}"
            value /= 1024
        return ""

    class _Logger:
        def __init__(self, status):
            self.status = status

        def debug(self, _msg):
            # Ẩn toàn bộ dòng [download] ... vì đã có progress bar.
            pass

        def info(self, msg):
            if msg and not msg.startswith("[download]"):
                self.status(msg)

        def warning(self, msg):
            self.status(msg)

        def error(self, msg):
            self.status(msg)

    def run(self):
        # 1) Udio: API công khai trả về mp3 trực tiếp.
        try:
            from ..services import web_media
        except Exception:
            web_media = None

        if web_media is not None and web_media.is_udio(self.url):
            try:
                def _p(v):
                    self.progress.emit(max(0.0, min(100.0, v * 100)))
                result = web_media.download_udio(self.url, self.out_dir, _p)
                self.fileReady.emit(result)
                self.progress.emit(100)
                self.status.emit("Xong · xem lịch sử bên dưới")
                self.done.emit(0)
            except Exception as exc:
                self.status.emit(f"Udio lỗi: {exc}")
                self.done.emit(-1)
            return

        # 2) Link trực tiếp (.mp4/.mp3/...) hoặc HLS (.m3u8).
        if web_media is not None and web_media.is_direct(self.url):
            try:
                def _p2(v):
                    self.progress.emit(max(0.0, min(100.0, v * 100)))
                result = web_media.download_direct(self.url, self.out_dir, _p2)
                self.fileReady.emit(result)
                self.progress.emit(100)
                self.status.emit("Xong · xem lịch sử bên dưới")
                self.done.emit(0)
            except Exception as exc:
                self.status.emit(f"Lỗi tải trực tiếp: {exc}")
                self.done.emit(-1)
            return

        # 3) Suno: tải audio mã hoá + giải mã AES-CTR, không dùng yt-dlp.
        try:
            from ..services.suno_crypto import is_suno
        except Exception:
            is_suno = None
        if is_suno is not None and is_suno(self.url):
            try:
                from ..services import suno_crypto

                def _progress(value):
                    self.progress.emit(max(0.0, min(100.0, value * 100)))

                result = suno_crypto.suno_download(
                    self.url, self.out_dir,
                    progress_cb=_progress,
                    cancel_cb=None,
                )
                self.fileReady.emit(result)
                self.progress.emit(100)
                self.status.emit("Xong · xem lịch sử bên dưới")
                self.done.emit(0)
            except Exception as exc:
                self.status.emit(f"Suno lỗi: {exc}")
                self.done.emit(-1)
            return

        try:
            import yt_dlp
        except Exception as exc:
            self.status.emit(f"Không import được yt-dlp: {exc}")
            self.done.emit(-1)
            return

        def hook(info):
            state = info.get("status")
            if state == "downloading":
                total = info.get("total_bytes") or info.get("total_bytes_estimate") or 0
                downloaded = info.get("downloaded_bytes") or 0
                percent = downloaded * 100 / total if total > 0 else -1
                self.progress.emit(percent)
                parts = []
                if total > 0:
                    parts.append(f"{percent:.1f}%")
                speed = self._fmt_rate(info.get("speed"))
                if speed:
                    parts.append(speed)
                eta = info.get("eta")
                if eta:
                    parts.append(f"ETA {int(eta)}s")
                self.status.emit(" · ".join(parts) or "Đang tải...")
            elif state == "finished":
                self.progress.emit(100)
                self.status.emit("Đang hoàn tất file...")

        imageio_ffmpeg = None
        try:
            import imageio_ffmpeg
        except Exception:
            imageio_ffmpeg = None
        try:
            quality = getattr(self, "quality", "best")
            want_subs = getattr(self, "want_subs", False)
            format_map = {
                "best": "bestvideo*+bestaudio/best",
                "1080": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
                "720": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
                "480": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
                "audio": "bestaudio/best",
            }
            options = {
            "outtmpl": str(
                Path(self.out_dir) / "%(title).70s [%(id)s].%(ext)s"
            ),
            "restrictfilenames": True,
            "noplaylist": True,
            "format": format_map.get(quality, format_map["best"]),
            "logger": self._Logger(self.status.emit),
            "progress_hooks": [hook],
            }
            if quality == "audio":
                options["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }]
            if want_subs:
                options["writesubtitles"] = True
                options["writeautomaticsub"] = True
                options["subtitleslangs"] = ["vi", "en"]
                options["subtitlesformat"] = "srt"
            if imageio_ffmpeg is not None:
                ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
                ffmpeg_dir = os.path.dirname(ffmpeg_exe)
                if os.path.basename(ffmpeg_exe).lower() != "ffmpeg.exe":
                    ffmpeg_copy = str(CONFIG_DIR / "ffmpeg.exe")
                    if not os.path.exists(ffmpeg_copy):
                        try:
                            import shutil
                            shutil.copy2(ffmpeg_exe, ffmpeg_copy)
                        except OSError:
                            pass
                    if os.path.exists(ffmpeg_copy):
                        ffmpeg_dir = str(CONFIG_DIR)
                try:
                    options["ffmpeg_location"] = ffmpeg_dir
                except Exception:
                    pass
            # yt-dlp 2026+ cần JS runtime; Node.js có sẵn trên máy này.
            node = r"C:\Program Files\nodejs"
            if os.path.exists(os.path.join(node, "node.exe")):
                options["js_runtimes"] = {"node": {"command": [os.path.join(node, "node.exe")]}}
            with yt_dlp.YoutubeDL(options) as ydl:
                code = ydl.download([self.url])
                newest, newest_mtime = "", 0
                try:
                    for item in Path(self.out_dir).iterdir():
                        if not item.is_file() or item.suffix.lower() in (".part", ".tmp", ".ytdl"):
                            continue
                        mtime = item.stat().st_mtime
                        if mtime >= self.started_at - 5 and mtime > newest_mtime:
                            newest, newest_mtime = str(item), mtime
                except OSError:
                    pass
                if newest:
                    self.fileReady.emit(newest)
                self.progress.emit(100)
                self.status.emit("Xong · xem lịch sử bên dưới")
                self.done.emit(code)
        except Exception as exc:
            self.status.emit(str(exc))
            self.done.emit(-1)


def ffmpeg_path() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


class MediaPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        self.workers = []
        self.history_file = CONFIG_DIR / "download_history.json"
        self.history = self._load_history()
        title = QLabel("Media Download & Tool")
        title.setObjectName("title")
        layout.addWidget(title)
        tabs = QTabWidget()
        tabs.addTab(self._download_tab(), "Download")
        tabs.addTab(self._convert_tab(), "Convert")
        layout.addWidget(tabs)

    def _log_widget(self):
        log = QTextEdit()
        log.setReadOnly(True)
        return log

    def _download_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText(
            "YouTube / Facebook / TikTok / Suno / Udio / MP4 / M3U8 (nhiều link cách nhau bởi dấu cách)"
        )
        row.addWidget(self.url)
        button = QPushButton("Tải về")
        button.clicked.connect(self._download)
        self.download_button = button
        row.addWidget(button)
        layout.addLayout(row)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Chất lượng:"))
        self.quality = QComboBox()
        self.quality.addItem("Tốt nhất", "best")
        self.quality.addItem("1080p", "1080")
        self.quality.addItem("720p", "720")
        self.quality.addItem("480p", "480")
        self.quality.addItem("Chỉ audio (MP3)", "audio")
        opts.addWidget(self.quality)
        self.want_subs = QCheckBox("Tải phụ đề (.srt)")
        opts.addWidget(self.want_subs)
        opts.addStretch(1)
        layout.addLayout(opts)

        self.download_progress = QProgressBar()
        self.download_progress.setRange(0, 1000)
        self.download_progress.setValue(0)
        self.download_progress.setFormat("%p%")
        layout.addWidget(self.download_progress)

        self.download_status = QLabel("Sẵn sàng.")
        self.download_status.setObjectName("muted")
        layout.addWidget(self.download_status)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        card_head = QHBoxLayout()
        card_title = QLabel("📥  LỊCH SỬ TẢI")
        card_title.setObjectName("section")
        card_head.addWidget(card_title)
        self.history_count = QLabel("0 mục")
        self.history_count.setObjectName("muted")
        card_head.addWidget(self.history_count)
        card_head.addStretch(1)
        clear = QPushButton("Xóa lịch sử")
        clear.setObjectName("ghost")
        clear.clicked.connect(self._clear_history)
        card_head.addWidget(clear)
        card_layout.addLayout(card_head)

        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(
            ["Tên file", "Kích thước", "Thời gian", "Trạng thái"]
        )
        header = self.history_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        self.history_table.setColumnWidth(0, 220)
        self.history_table.setColumnWidth(1, 90)
        self.history_table.setColumnWidth(2, 130)
        self.history_table.horizontalHeader().setStretchLastSection(True)
        self.history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.doubleClicked.connect(self._open_history_file)
        self.history_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.history_table.customContextMenuRequested.connect(self._history_menu)
        card_layout.addWidget(self.history_table)
        layout.addWidget(card)
        self._render_history()
        return widget

    def _download(self):
        raw = self.url.text().strip()
        if not raw:
            return
        # Hỗ trợ nhiều link: tách theo khoảng trắng / xuống dòng.
        links = [item for item in re.split(r"\s+", raw) if item.startswith(("http://", "https://"))]
        if not links:
            links = [raw]
        out = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Downloads"
        out.mkdir(exist_ok=True)

        quality = self.quality.currentData() if hasattr(self, "quality") else "best"
        want_subs = self.want_subs.isChecked() if hasattr(self, "want_subs") else False

        self.download_button.setEnabled(False)
        self._queue = list(links)
        self._queue_out = str(out)
        self._queue_quality = quality
        self._queue_subs = want_subs
        self._start_next()

    def _start_next(self):
        if not getattr(self, "_queue", None):
            self.download_button.setEnabled(True)
            return
        url = self._queue.pop(0)
        out = self._queue_out
        self.download_status.setText(f"Đang chuẩn bị... (còn {len(self._queue) + 1} link)")
        self.download_progress.setRange(0, 1000)
        self.download_progress.setValue(0)

        worker = YtDlpWorker(url, out, self._queue_quality, self._queue_subs)
        worker.progress.connect(self._download_progress)
        worker.status.connect(self.download_status.setText)
        worker.fileReady.connect(lambda file_path, link=url: self._add_history(file_path, link))
        worker.done.connect(
            lambda code, link=url: self._download_done(code, link)
        )
        worker.finished.connect(lambda w=worker: self._start_next())
        worker.finished.connect(
            lambda w=worker: self.workers.remove(w) if w in self.workers else None
        )
        self.workers.append(worker)
        worker.start()

    def _download_progress(self, value):
        if value < 0:
            self.download_progress.setRange(0, 0)  # chưa rõ tổng → chạy vô hạn
        else:
            self.download_progress.setRange(0, 1000)
            self.download_progress.setValue(max(0, min(1000, int(value * 10))))

    def _download_done(self, code, url=""):
        if code == 0:
            self.download_status.setText("Xong · xem lịch sử bên dưới")
            self.download_progress.setValue(1000)
        else:
            self._add_history("", url, status="Lỗi")

    # ---------------- download history ----------------
    def _load_history(self):
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
            return data[-30:] if isinstance(data, list) else []
        except Exception:
            return []

    def _save_history(self):
        try:
            self.history_file.parent.mkdir(parents=True, exist_ok=True)
            self.history_file.write_text(
                json.dumps(self.history[-30:], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _add_history(self, file_path, url, status="Xong"):
        try:
            size = os.path.getsize(file_path) if file_path else 0
        except OSError:
            size = 0
        entry = {
            "name": os.path.basename(file_path) if file_path else (url or "(không rõ)"),
            "path": file_path,
            "url": url,
            "size": size,
            "time": time.strftime("%Y-%m-%d %H:%M"),
            "status": status,
        }
        self.history.append(entry)
        self.history = self.history[-30:]
        self._save_history()
        self._render_history()

    def _render_history(self):
        self.history_count.setText(f"{len(self.history)} mục")
        self.history_table.setRowCount(0)
        for entry in reversed(self.history):
            row = self.history_table.rowCount()
            self.history_table.insertRow(row)
            values = [
                entry.get("name", ""),
                human_size(entry.get("size", 0)),
                entry.get("time", ""),
                entry.get("status", "Xong"),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.UserRole, entry)
                self.history_table.setItem(row, col, item)

    def _history_entry(self, index):
        if not index.isValid():
            return None
        item = self.history_table.item(index.row(), 0)
        return item.data(Qt.UserRole) if item else None

    def _open_history_file(self, index):
        entry = self._history_entry(index)
        if not entry or not entry.get("path") or not os.path.isfile(entry["path"]):
            return
        try:
            os.startfile(entry["path"])
        except Exception:
            pass

    def _history_menu(self, pos):
        index = self.history_table.indexAt(pos)
        entry = self._history_entry(index)
        menu = QMenu(self)
        if entry:
            path = entry.get("path", "")
            if path and os.path.exists(path):
                menu.addAction("Mở file", lambda: self._open_history_file(index))
                menu.addAction(
                    "Mở thư mục chứa",
                    lambda: os.startfile(os.path.dirname(path)),
                )
                menu.addAction(
                    "Copy đường dẫn",
                    lambda: QApplication.clipboard().setText(path),
                )
            if entry.get("url"):
                menu.addAction(
                    "Copy link nguồn",
                    lambda: QApplication.clipboard().setText(entry["url"]),
                )
            menu.addSeparator()
            menu.addAction(
                "Xóa khỏi lịch sử", lambda: self._remove_history(index)
            )
        else:
            menu.addAction("Xóa lịch sử", self._clear_history)
        menu.exec(self.history_table.viewport().mapToGlobal(pos))

    def _remove_history(self, index):
        entry = self._history_entry(index)
        if entry in self.history:
            self.history.remove(entry)
        self._save_history()
        self._render_history()

    def _clear_history(self):
        self.history.clear()
        self._save_history()
        self._render_history()

    def _convert_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("File đầu vào")
        row.addWidget(self.input)
        browse = QPushButton("📁")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        layout.addLayout(row)

        self.preset = QComboBox()
        self.preset.addItems(["MP4 (copy)", "MP3", "Thumbnail JPG", "GIF 10s", "Rotate 90"])
        layout.addWidget(self.preset)

        button = QPushButton("Chuyển đổi")
        button.clicked.connect(self._convert)
        layout.addWidget(button)
        self.convert_log = self._log_widget()
        layout.addWidget(self.convert_log)
        return widget

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file")
        if path:
            self.input.setText(path)

    def _convert(self):
        src = self.input.text().strip()
        if not src or not os.path.isfile(src):
            self.convert_log.append("File đầu vào không tồn tại.")
            return
        out = str(Path(src).with_suffix("")) + "_out"
        preset = self.preset.currentIndex()
        extra = {
            0: ["-c", "copy"],
            1: ["-vn", "-acodec", "libmp3lame"],
            2: ["-ss", "00:00:05", "-frames:v", "1"],
            3: ["-t", "10", "-vf", "fps=12,scale=480:-1"],
            4: ["-vf", "transpose=1"],
        }.get(preset, [])
        ext = ["mp4", "mp3", "jpg", "gif", "mp4"][preset]
        cmd = [ffmpeg_path(), "-y", "-i", src] + extra + [f"{out}.{ext}"]
        self.convert_log.append("> " + " ".join(cmd))
        worker = CmdWorker(cmd)
        worker.line.connect(self.convert_log.append)
        worker.done.connect(lambda code: self.convert_log.append(f"Xong (code {code})"))
        self.workers.append(worker)
        worker.start()
