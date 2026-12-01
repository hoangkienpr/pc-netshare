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
    progress = Signal(float)  # 0-100

    def __init__(self, command, duration_s=0):
        super().__init__()
        self.command = command
        self.duration_s = float(duration_s or 0)

    @staticmethod
    def _parse_time_seconds(text):
        m = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if not m:
            return None
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

    def run(self):
        try:
            process = subprocess.Popen(
                self.command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in process.stdout or []:
                text = line.rstrip()
                self.line.emit(text)
                if self.duration_s > 0:
                    cur = self._parse_time_seconds(text)
                    if cur is not None:
                        self.progress.emit(max(0.0, min(100.0, cur / self.duration_s * 100.0)))
            process.wait()
            if process.returncode == 0:
                self.progress.emit(100.0)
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


def ffprobe_path() -> str:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        p = str(Path(exe).with_name("ffprobe.exe"))
        if os.path.exists(p):
            return p
        # fallback
        p2 = str(Path(exe).parent / "ffprobe.exe")
        return p2 if os.path.exists(p2) else "ffprobe"
    except Exception:
        return "ffprobe"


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
        self.convert_presets = [
            ("MP4 tương thích TV (H.264/AAC)", "mp4", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]),
            ("MP3 320k", "mp3", ["-vn", "-acodec", "libmp3lame", "-b:a", "320k"]),
            ("Nén video (MP4 nhỏ)", "mp4", ["-c:v", "libx264", "-preset", "medium", "-crf", "28", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart"]),
            ("Cắt nhanh (copy, nhập thời gian)", "mp4", ["-c", "copy"]),
            ("MP4 (copy)", "mp4", ["-c", "copy"]),
            ("Thumbnail JPG", "jpg", ["-ss", "00:00:05", "-frames:v", "1"]),
            ("GIF 10s", "gif", ["-t", "10", "-vf", "fps=12,scale=480:-1"]),
        ]
        for name, _, _ in self.convert_presets:
            self.preset.addItem(name)
        layout.addWidget(self.preset)

        trim_row = QHBoxLayout()
        trim_row.addWidget(QLabel("Cắt từ"))
        self.trim_start = QLineEdit("00:00:00")
        self.trim_start.setMaximumWidth(110)
        trim_row.addWidget(self.trim_start)
        trim_row.addWidget(QLabel("đến"))
        self.trim_end = QLineEdit("")
        self.trim_end.setPlaceholderText("00:00:30 hoặc để trống")
        self.trim_end.setMaximumWidth(140)
        trim_row.addWidget(self.trim_end)
        trim_row.addStretch(1)
        layout.addLayout(trim_row)

        btn_row = QHBoxLayout()
        preview_btn = QPushButton("Xem trước / Ước tính")
        preview_btn.setObjectName("ghost")
        preview_btn.clicked.connect(self._estimate_convert)
        btn_row.addWidget(preview_btn)
        self.convert_btn = QPushButton("Chuyển đổi")
        self.convert_btn.clicked.connect(self._convert)
        btn_row.addWidget(self.convert_btn)
        layout.addLayout(btn_row)

        self.convert_progress = QProgressBar()
        self.convert_progress.setRange(0, 1000)
        self.convert_progress.setValue(0)
        self.convert_progress.setFormat("%p%")
        layout.addWidget(self.convert_progress)

        self.convert_estimate = QLabel("")
        self.convert_estimate.setObjectName("muted")
        self.convert_estimate.setWordWrap(True)
        layout.addWidget(self.convert_estimate)

        self.convert_log = self._log_widget()
        layout.addWidget(self.convert_log)
        return widget

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file")
        if path:
            self.input.setText(path)

    def _probe_media(self, src):
        cmd = [ffprobe_path(), "-v", "error", "-show_entries", "format=duration,size,bit_rate:stream=codec_name,codec_type,width,height", "-of", "json", src]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            if r.returncode != 0:
                return None
            return json.loads(r.stdout or "{}")
        except Exception:
            return None

    def _estimate_convert(self):
        src = self.input.text().strip()
        if not src or not os.path.isfile(src):
            self.convert_estimate.setText("Chọn file đầu vào hợp lệ để ước tính.")
            return
        info = self._probe_media(src)
        size = os.path.getsize(src)
        dur = 0.0
        vcodec = acodec = res = ""
        if info:
            fmt = info.get("format", {})
            try:
                dur = float(fmt.get("duration") or 0)
            except Exception:
                dur = 0.0
            try:
                br = float(fmt.get("bit_rate") or 0)
            except Exception:
                br = 0.0
            for s in info.get("streams", []):
                if s.get("codec_type") == "video" and not vcodec:
                    vcodec = str(s.get("codec_name", ""))
                    w, h = s.get("width"), s.get("height")
                    if w and h:
                        res = f"{w}x{h}"
                if s.get("codec_type") == "audio" and not acodec:
                    acodec = str(s.get("codec_name", ""))
        else:
            br = 0.0
        preset_name, ext, _ = self.convert_presets[self.preset.currentIndex()]
        est_size = ""
        if dur > 0:
            if "MP3 320k" in preset_name:
                est_size = human_size(dur * 320000 / 8)
            elif "Nén video" in preset_name:
                est_size = human_size(size * 0.45)
            elif "tương thích TV" in preset_name:
                est_size = human_size(size * 0.7) if size else ""
            elif "copy" in preset_name.lower():
                est_size = human_size(size)
            elif ext == "jpg":
                est_size = "~0.2-2 MB"
            elif ext == "gif":
                est_size = human_size(size * 0.3) if size else ""
        parts = [f"Nguồn: {os.path.basename(src)} ({human_size(size)})"]
        if dur:
            parts.append(f"Thời lượng: {int(dur//60)}:{int(dur%60):02d}")
        if vcodec or acodec:
            parts.append(f"Codec: {vcodec}/{acodec}".strip("/"))
        if res:
            parts.append(f"Độ phân giải: {res}")
        parts.append(f"Preset: {preset_name}")
        if est_size:
            parts.append(f"Ước tính dung lượng: {est_size}")
        self.convert_estimate.setText(" | ".join(parts))
        self.convert_log.append("[Ước tính] " + " | ".join(parts))

    def _convert(self):
        src = self.input.text().strip()
        if not src or not os.path.isfile(src):
            self.convert_log.append("File đầu vào không tồn tại.")
            return
        preset_name, ext, extra = self.convert_presets[self.preset.currentIndex()]
        out = str(Path(src).with_suffix("")) + f"_{int(time.time()) % 100000}.{ext}"
        cmd = [ffmpeg_path(), "-y"]
        # trim
        ss = self.trim_start.text().strip()
        to = self.trim_end.text().strip()
        if ss and ss != "00:00:00":
            cmd += ["-ss", ss]
        if to:
            cmd += ["-to", to]
        cmd += ["-i", src] + list(extra) + [out]

        duration = 0.0
        info = self._probe_media(src)
        if info:
            try:
                duration = float(info.get("format", {}).get("duration") or 0)
            except Exception:
                duration = 0.0

        self.convert_log.append("> " + " ".join(cmd))
        self.convert_progress.setRange(0, 1000)
        self.convert_progress.setValue(0)
        self.convert_btn.setEnabled(False)
        worker = CmdWorker(cmd, duration_s=duration)
        worker.line.connect(self.convert_log.append)
        worker.progress.connect(lambda v: self.convert_progress.setValue(int(max(0, min(1000, v * 10)))))
        worker.done.connect(lambda code: (
            self.convert_log.append(f"Xong (code {code}) -> {out}" if code == 0 else f"Lỗi (code {code})"),
            self.convert_progress.setValue(1000 if code == 0 else self.convert_progress.value()),
            self.convert_btn.setEnabled(True),
        ))
        self.workers.append(worker)
        worker.start()
