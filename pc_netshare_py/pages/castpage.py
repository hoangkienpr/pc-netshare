"""Screen Cast Receiver — UI port từ dashboard cast của bản Dart."""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
    QSlider, QTextEdit, QVBoxLayout, QWidget,
)

from ..services.cast_service import CAST, DIAL_APPS
from ..services.chromecast_control import cast_url, guess_content_type
from ..services.system import CONFIG_DIR, all_local_ips, pick_ip_for_subnet
from .media_job import MediaJob
from .studio_tools import show_toast


class VideoSurface(QWidget):
    """Surface video tự vẽ frame từ QVideoSink (ổn định hơn QVideoWidget)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.setStyleSheet("background:#000;")
        self.image = QImage()
        self.received_frame = False
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)

    def _on_frame(self, frame):
        if frame is None or not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            self.image = image
            self.received_frame = True
            self.update()

    def clear(self):
        self.image = QImage()
        self.received_frame = False
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self.image.isNull():
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation)
            painter.drawImage((self.width() - scaled.width()) // 2,
                              (self.height() - scaled.height()) // 2, scaled)


class CastBridge(QObject):
    media = Signal(str, str)
    transport = Signal(str)


class CastPage(QWidget):
    def __init__(self):
        super().__init__()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(2000)
        if not CAST.started:
            CAST.start()
        self.bridge = CastBridge(self)
        self.bridge.media.connect(self._on_cast_media)
        self.bridge.transport.connect(self._transport)
        CAST.media_callback = lambda url, title: self.bridge.media.emit(str(url), str(title))
        CAST.transport_callback = lambda action: self.bridge.transport.emit(str(action))
        self.current_media_url = ""
        self._want_play = False
        self.tv_ip = ""
        self.full_window = None
        self._fs_video = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(10)

        root.addWidget(self._build_header())
        media_row = QHBoxLayout()
        media_row.setSpacing(10)
        media_row.addWidget(self._build_media_card(), 3)
        media_row.addWidget(self._build_dlna_card(), 2)
        root.addLayout(media_row)
        root.addWidget(self._build_player_card(), 1)
        self.refresh()

    def _build_header(self):
        card = QFrame()
        card.setObjectName("castHeader")
        card.setStyleSheet("""
            QFrame#castHeader { background:#101725; border:1px solid #24304A; border-radius:12px; }
            QLabel { color:#A9B4C9; font-size:11px; }
            QPushButton { background:#182134; border:1px solid #2F3B57; border-radius:8px;
                padding:7px 12px; font-size:11px; color:#C4CDDF; }
            QPushButton:hover { border-color:#A78BFA; color:#A78BFA; }
            QPushButton#primary { background:#39FF14; color:#04140A; border:none; font-weight:700; }
            QPushButton#danger { background:#3A1F2A; color:#FF8B98; border:1px solid #7A3340; }
            QLabel#castChip { background:#16203A; border:1px solid #2A3550;
                border-radius:12px; padding:0 9px; color:#94A3B8; font-size:10px; }
        """)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(7)
        title = QLabel("SCREEN CAST RECEIVER")
        title.setStyleSheet("color:#A78BFA; font-size:13px; font-weight:700;")
        layout.addWidget(title)

        self.chip_ssdp = QLabel("SSDP")
        self.chip_mdns = QLabel("mDNS")
        self.chip_tls = QLabel("TLS")
        self.chip_http = QLabel("DIAL")
        self.chip_file_http = QLabel("HTTP:8080")
        self.chip_file_http.setToolTip("HTTP server chia sẻ file (cần bật để TV/Chromecast lấy file local)")
        self.chip_file_http.setCursor(Qt.PointingHandCursor)
        self.chip_file_http.mousePressEvent = lambda _e: self._toggle_http_server()
        for chip in (self.chip_ssdp, self.chip_mdns, self.chip_tls, self.chip_http, self.chip_file_http):
            chip.setObjectName("castChip")
            chip.setFixedHeight(24)
            layout.addWidget(chip)

        debug = QPushButton("📄 Debug")
        debug.clicked.connect(self._show_debug)
        layout.addWidget(debug)
        layout.addStretch(1)
        self.toggle_btn = QPushButton("⏹ Tắt receiver")
        self.toggle_btn.setObjectName("primary")
        self.toggle_btn.clicked.connect(self.toggle_receiver)
        layout.addWidget(self.toggle_btn)
        return card

    def _card(self, title):
        card = QFrame()
        card.setObjectName("castCard")
        card.setStyleSheet("""
            QFrame#castCard { background:#111827; border:1px solid #24304A; border-radius:12px; }
            QLabel { color:#A9B4C9; font-size:11px; }
            QLineEdit { background:#0C1220; border:1px solid #26304A; border-radius:8px;
                padding:6px 9px; color:#E9ECF5; font-size:12px; }
            QComboBox { background:#0C1220; border:1px solid #26304A; border-radius:8px;
                padding:4px 8px; font-size:11px; }
            QPushButton { background:#1B2437; border:1px solid #2F3B57; border-radius:8px;
                padding:6px 9px; font-size:11px; color:#C4CDDF; }
            QPushButton:hover { border-color:#A78BFA; color:#A78BFA; }
            QListWidget { background:#0C1220; border:1px solid #26304A; border-radius:8px;
                color:#C4CDDF; font-size:11px; padding:2px; }
            QListWidget::item:selected { background:#173225; color:#7BFF6A; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        label = QLabel(title)
        label.setStyleSheet("color:#A78BFA; font-size:12px; font-weight:700;")
        layout.addWidget(label)
        return card, layout

    def _build_media_card(self):
        card, layout = self._card("URL MEDIA & PLAYLIST")
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("URL"))
        self.url = QLineEdit("")
        self.url.setPlaceholderText("https://... hoặc link video trên LAN")
        row.addWidget(self.url, 1)
        launch = QPushButton("📺 Cast ngay")
        launch.clicked.connect(self.launch)
        row.addWidget(launch)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("App"))
        self.apps = QComboBox()
        for app in DIAL_APPS:
            self.apps.addItem(app, app)
        row2.addWidget(self.apps)
        stop = QPushButton("⏹ Dừng phát")
        stop.clicked.connect(self.stop_playback)
        row2.addWidget(stop)
        player = QPushButton("🪟 Mở player")
        player.clicked.connect(self.open_player)
        row2.addWidget(player)
        row2.addStretch(1)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.setSpacing(5)
        add = QPushButton("＋ Playlist")
        add.clicked.connect(self._add_playlist)
        row3.addWidget(add)
        next_btn = QPushButton("⏭ Phát tiếp")
        next_btn.clicked.connect(self._play_next)
        row3.addWidget(next_btn)
        mirror = QPushButton("🪞 Mirror màn hình PC")
        mirror.setToolTip("Chiếu màn hình PC thời gian thực lên TV DLNA đã chọn")
        mirror.clicked.connect(self._mirror_screen_to_tv)
        row3.addWidget(mirror)
        push = QPushButton("📤 Cast file PC")
        push.clicked.connect(self._cast_local_file)
        row3.addWidget(push)
        row3.addStretch(1)
        layout.addLayout(row3)

        self.playlist = QListWidget()
        self.playlist.setMaximumHeight(72)
        self.playlist.setToolTip("Playlist media, tự phát tiếp khi bài hiện tại kết thúc")
        layout.addWidget(self.playlist)
        return card

    def _build_dlna_card(self):
        card, layout = self._card("TV / CHROMECAST / DLNA")
        row = QHBoxLayout()
        row.setSpacing(5)
        self.scan_tv_btn = QPushButton("🔍 Quét TV")
        self.scan_tv_btn.clicked.connect(self._scan_tv)
        row.addWidget(self.scan_tv_btn)
        add_tv = QPushButton("➕ Thêm TV")
        add_tv.clicked.connect(self._add_tv_manual)
        row.addWidget(add_tv)
        push_tv = QPushButton("📤 Đẩy tới TV")
        push_tv.clicked.connect(self._push_tv)
        row.addWidget(push_tv)
        self.proxy_check = QCheckBox("Proxy PC")
        self.proxy_check.setToolTip("File local sẽ thành link http://IP-PC:8080/api/file?path=...")
        row.addWidget(self.proxy_check)
        self.compat_check = QCheckBox("Tương thích tối đa")
        self.compat_check.setToolTip("Luôn transcode sang H264/AAC MP4 trước khi đẩy (chậm hơn nhưng chắc hơn)")
        row.addWidget(self.compat_check)
        cache_btn = QPushButton("🗂 Cache")
        cache_btn.setToolTip("Mở/xóa cache YouTube/cast")
        cache_btn.clicked.connect(self._manage_cast_cache)
        row.addWidget(cache_btn)
        layout.addLayout(row)

        self.dlna_list = QListWidget()
        self.dlna_list.setMaximumHeight(72)
        self.dlna_list.setToolTip("Chọn nhiều TV để cast cùng lúc (multi-room)")
        layout.addWidget(self.dlna_list)

        control = QHBoxLayout()
        control.setSpacing(4)
        pause = QPushButton("⏸ Pause")
        pause.clicked.connect(lambda: self._tv_control("pause"))
        control.addWidget(pause)
        resume = QPushButton("▶ Play")
        resume.clicked.connect(lambda: self._tv_control("play"))
        control.addWidget(resume)
        stop_tv = QPushButton("⏹ Stop")
        stop_tv.clicked.connect(lambda: self._tv_control("stop"))
        control.addWidget(stop_tv)
        layout.addLayout(control)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Seek"))
        self.tv_seek = QSlider(Qt.Horizontal)
        self.tv_seek.setRange(0, 3600)
        self.tv_seek.setValue(0)
        self.tv_seek.setMaximumWidth(120)
        row2.addWidget(self.tv_seek)
        apply_seek = QPushButton("⏭ Đến")
        apply_seek.clicked.connect(self._tv_seek)
        row2.addWidget(apply_seek)
        row2.addWidget(QLabel("Vol"))
        self.tv_volume = QSlider(Qt.Horizontal)
        self.tv_volume.setRange(0, 100)
        self.tv_volume.setValue(50)
        self.tv_volume.setMaximumWidth(90)
        row2.addWidget(self.tv_volume)
        apply_vol = QPushButton("🔊")
        apply_vol.clicked.connect(self._tv_volume)
        row2.addWidget(apply_vol)
        row2.addStretch(1)
        layout.addLayout(row2)

        self.current = QLabel("Chưa có media nào")
        self.current.setWordWrap(True)
        self.current.setStyleSheet("color:#7C89A3; font-size:11px;")
        layout.addWidget(self.current)
        return card

    def _build_player_card(self):
        card = QFrame()
        card.setObjectName("castPlayerCard")
        card.setStyleSheet("""
            QFrame#castPlayerCard { background:#080B12; border:1px solid #1D2637;
                border-radius:14px; }
            QLabel { color:#8E9AB5; font-size:11px; }
            QPushButton { background:#172033; border:1px solid #2C3855;
                border-radius:8px; padding:5px 12px; color:#E9ECF5; }
            QPushButton:hover { border-color:#A78BFA; color:#A78BFA; }
            QSlider::groove:horizontal { height:4px; background:#1D2638; border-radius:2px; }
            QSlider::sub-page:horizontal { background:#39FF14; border-radius:2px; }
            QSlider::handle:horizontal { background:#E9ECF5; width:12px; height:12px;
                margin:-4px 0; border-radius:6px; }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        head = QHBoxLayout()
        label = QLabel("IN-APP PLAYER")
        label.setStyleSheet("color:#A78BFA; font-size:12px; font-weight:700;")
        head.addWidget(label)
        self.media_title = QLabel("Chưa có media")
        self.media_title.setStyleSheet("color:#E9ECF5; font-size:12px; font-weight:600;")
        head.addWidget(self.media_title, 1)
        self.media_status = QLabel("Sẵn sàng")
        self.media_status.setStyleSheet("color:#8E9AB5; font-size:11px;")
        head.addWidget(self.media_status)
        layout.addLayout(head)

        self.video = VideoSurface()
        self.video.installEventFilter(self)
        layout.addWidget(self.video, 1)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.play_btn = QPushButton("⏸")
        self.play_btn.setFixedWidth(38)
        self.play_btn.clicked.connect(self._toggle_play)
        controls.addWidget(self.play_btn)
        stop = QPushButton("⏹")
        stop.setFixedWidth(38)
        stop.clicked.connect(lambda: self.player.stop())
        controls.addWidget(stop)
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setMinimumWidth(92)
        controls.addWidget(self.time_label)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.sliderMoved.connect(lambda pos: self.player.setPosition(pos))
        controls.addWidget(self.seek, 1)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(85)
        self.volume.setMaximumWidth(90)
        self.volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100))
        controls.addWidget(self.volume)
        self.full_btn = QPushButton("⛶")
        self.full_btn.setFixedWidth(38)
        self.full_btn.setToolTip("Toàn màn hình (hoặc double-click vào video)")
        self.full_btn.clicked.connect(self._toggle_fullscreen)
        controls.addWidget(self.full_btn)
        layout.addLayout(controls)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.85)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.video.sink)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_play_state)
        self.player.errorChanged.connect(self._on_player_error)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        return card

    def _toggle_fullscreen(self):
        if self.full_window is not None and self.full_window.isVisible():
            self._exit_fullscreen()
            return
        window = QWidget(None, Qt.Window | Qt.FramelessWindowHint)
        window.setStyleSheet("background:#000;")
        window.setWindowTitle("PC NetShare — Full screen")
        layout = QVBoxLayout(window)
        layout.setContentsMargins(0, 0, 0, 0)
        video = VideoSurface(window)
        layout.addWidget(video)
        self._fs_video = video
        self.full_window = window
        window.installEventFilter(self)
        self.player.setVideoSink(video.sink)
        window.showFullScreen()
        window.raise_()
        window.activateWindow()
        self.full_btn.setText("↙")

    def _exit_fullscreen(self):
        self.player.setVideoSink(self.video.sink)
        if self.full_window is not None:
            self.full_window.close()
            self.full_window.deleteLater()
            self.full_window = None
        self._fs_video = None
        self.full_btn.setText("⛶")

    def eventFilter(self, obj, event):
        if obj is self.full_window and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self._exit_fullscreen()
                return True
        if obj in (self.video, self._fs_video) and event.type() == QEvent.MouseButtonDblClick:
            self._toggle_fullscreen()
            return True
        return super().eventFilter(obj, event)

    def hideEvent(self, event):
        if self.full_window is not None and self.full_window.isVisible():
            self._exit_fullscreen()
        super().hideEvent(event)

    def _fmt_time(self, ms):
        seconds = max(0, int(ms / 1000))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _on_position(self, position):
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.time_label.setText(
            f"{self._fmt_time(position)} / {self._fmt_time(self.player.duration())}"
        )

    def _on_duration(self, duration):
        self.seek.setRange(0, max(0, duration))

    def _on_play_state(self, state):
        self.play_btn.setText("⏸" if state == QMediaPlayer.PlayingState else "▶")

    def _on_player_error(self, *_args):
        self.media_status.setText("LỖI: " + (self.player.errorString() or "không phát được")[:120])
        self.media_status.setStyleSheet("color:#FF8B98; font-size:11px;")

    def _toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _start_source(self, source, label="Đang phát trong app…"):
        self._want_play = True
        self.media_status.setText(label)
        self.media_status.setStyleSheet("color:#39FF14; font-size:11px;")
        self.player.setSource(source)
        QTimer.singleShot(200, lambda: self.player.play() if self._want_play else None)
        QTimer.singleShot(5000, self._check_playback)

    def _check_playback(self):
        if not self._want_play:
            return
        state = self.player.playbackState()
        error = self.player.errorString() or ""
        if state != QMediaPlayer.PlayingState:
            self.media_status.setText("Không phát được: " + (error or "trạng thái dừng")[:120])
            self.media_status.setStyleSheet("color:#FF8B98; font-size:11px;")
        elif not self.video.received_frame:
            self.media_status.setText("Có tiếng nhưng chưa có frame — thử ⛶ fullscreen")
            self.media_status.setStyleSheet("color:#FBBF24; font-size:11px;")

    def _on_cast_media(self, url, title=""):
        show_toast("Nhận cast: " + str(title or url)[:70], "#39FF14")
        self._play_media(url, title)

    def _play_media(self, url, title="", resolved=False):
        url = str(url or "").strip()
        if not url:
            return
        self.current_media_url = url
        self.video.clear()
        if self._fs_video is not None:
            self._fs_video.clear()
        self.media_title.setText(str(title or url)[:120])
        if os.path.isfile(url):
            self._start_source(QUrl.fromLocalFile(url))
            return
        if (not resolved and url.lower().startswith(("http://", "https://"))
                and not re.search(r"\.(mp4|mkv|mov|webm|m4v|mp3|wav|m4a|aac|flac|ogg)(\?|$)",
                                  url, re.I)):
            # Link trang (YouTube, Facebook,...) không phải media trực tiếp.
            self.media_status.setText("Đang tải media bằng yt-dlp…")
            self.media_status.setStyleSheet("color:#FBBF24; font-size:11px;")
            self._resolve_job = MediaJob(self._resolve_media_url, url)
            self._resolve_job.progress.connect(self._resolve_progress)
            self._resolve_job.done.connect(self._resolved_media)
            self._resolve_job.error.connect(self._resolve_error)
            self._resolve_job.start()
            return
        self._start_source(QUrl.fromUserInput(url))

    @staticmethod
    def _resolve_media_url(url, progress_cb=None, prefer_local=False):
        import hashlib
        import imageio_ffmpeg
        import shutil
        import tempfile

        from yt_dlp import YoutubeDL

        cache_dir = os.path.join(str(CONFIG_DIR), "cast_cache")
        os.makedirs(cache_dir, exist_ok=True)

        def hook(data):
            if data.get("status") == "downloading" and progress_cb:
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                if total:
                    progress_cb(min(1.0, data.get("downloaded_bytes", 0) / total))

        def _cache_key(info, fallback_url):
            vid = str(info.get("id") or "").strip()
            extractor = str(info.get("extractor_key") or info.get("extractor") or "").strip()
            if vid:
                raw = f"{extractor}:{vid}" if extractor else vid
            else:
                raw = str(fallback_url or "")
            return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:16]

        def _find_cached(key):
            # Ưu tiên bản đã chuẩn hóa h264.
            for name in (f"{key}_h264.mp4", f"{key}.mp4", f"{key}.mkv", f"{key}.webm", f"{key}.m4a", f"{key}.mp3"):
                p = os.path.join(cache_dir, name)
                if os.path.exists(p) and os.path.getsize(p) > 0:
                    return p
            return ""

        # Lấy info nhẹ để biết id/title và (nếu cần) URL trực tiếp.
        info = {}
        try:
            probe_opts = {
                "quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
            }
            if not prefer_local:
                probe_opts["format"] = (
                    "best[acodec!=none][vcodec!=none][ext=mp4]/"
                    "best[acodec!=none][vcodec!=none]"
                )
            with YoutubeDL(probe_opts) as ydl:
                info = ydl.extract_info(url, download=False) or {}
            if info.get("_type") == "playlist" and info.get("entries"):
                info = info["entries"][0] or {}
        except Exception:
            info = {}

        cache_key = _cache_key(info, url)
        cached = _find_cached(cache_key)
        if cached:
            if progress_cb:
                progress_cb(1.02)
            return cached, info.get("title") or "", False

        # Không ưu tiên local: nếu có URL trực tiếp kết hợp thì dùng luôn.
        if not prefer_local:
            if (info.get("url") and info.get("vcodec") not in (None, "none")
                    and info.get("acodec") not in (None, "none")):
                if progress_cb:
                    progress_cb(1.02)
                return info["url"], info.get("title") or "", True

        ffmpeg_dir = os.path.dirname(imageio_ffmpeg.get_ffmpeg_exe())
        if os.path.basename(imageio_ffmpeg.get_ffmpeg_exe()).lower() != "ffmpeg.exe":
            ffmpeg_copy = os.path.join(str(CONFIG_DIR), "ffmpeg.exe")
            if not os.path.exists(ffmpeg_copy):
                try:
                    shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), ffmpeg_copy)
                except OSError:
                    pass
            if os.path.exists(ffmpeg_copy):
                ffmpeg_dir = str(CONFIG_DIR)

        target = os.path.join(cache_dir, cache_key)
        options = {
            "quiet": True,
            "no_warnings": True,
            "no_progress": True,
            "skip_download": False,
            "noplaylist": True,
            "format": (
                "worstvideo[vcodec^=avc1][height>=240][height<=480]+"
                "worstaudio[ext=m4a]/"
                "worstvideo[vcodec^=avc1]+worstaudio/"
                "worst[ext=mp4][vcodec!=none][acodec!=none]/"
                "worst"
            ),
            "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_dir,
            "outtmpl": target + ".%(ext)s",
            "concurrent_fragment_downloads": 1,
            "socket_timeout": 15,
            "retries": 1,
            "progress_hooks": [hook],
        }
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True) or {}
        if info.get("_type") == "playlist" and info.get("entries"):
            info = info["entries"][0] or {}
        path = ydl.prepare_filename(info) if "ydl" in locals() else ""
        if not path or not os.path.exists(path):
            # fallback: pick any file with our cache key
            path = _find_cached(cache_key)
        if path and os.path.exists(path):
            from ..services import ams

            info_title = info.get("title") or ""
            probe_result = subprocess.run(
                [ams.ffmpeg_bin(), "-i", path], capture_output=True,
                text=True, errors="replace", timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if "Video: h264" in (probe_result.stderr or ""):
                if progress_cb:
                    progress_cb(1.02)
                return path, info_title, False

            safe = target + "_h264.mp4"
            if progress_cb:
                progress_cb(1.01)
            try:
                ams.video_compress(path, safe, "23")
                if os.path.exists(safe) and os.path.getsize(safe) > 0:
                    if progress_cb:
                        progress_cb(1.02)
                    return safe, info_title, False
            except Exception:
                pass
            return path, info_title, False
        cached = _find_cached(cache_key)
        if cached:
            return cached, info.get("title") or "", False
        return url, info.get("title") or "", False

    def _resolve_progress(self, value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return
        if number >= 1.02:
            self.media_status.setText("Đang mở video trong app…")
        elif number >= 1.01:
            self.media_status.setText("Đang chuẩn bị video H.264…")
        else:
            percent = int(max(0.0, min(1.0, number)) * 100)
            self.media_status.setText(f"Đang tải media… {percent}%")
        self.media_status.setStyleSheet("color:#FBBF24; font-size:11px;")

    def _resolved_media(self, payload):
        if isinstance(payload, (tuple, list)) and len(payload) >= 3:
            url, title, direct = payload[0], payload[1], payload[2]
        else:
            url, title, direct = (payload[0], payload[1], False) if isinstance(
                payload, (tuple, list)) else (payload, "", False)
        if direct:
            self._start_source(QUrl.fromUserInput(str(url)), "Đang phát trực tiếp…")
            return
        self._play_media(url, title or self.media_title.text(), resolved=True)

    def _resolve_error(self, message):
        self.media_status.setText("Lỗi link: " + str(message)[:140])
        self.media_status.setStyleSheet("color:#FF8B98; font-size:11px;")

    def _manage_cast_cache(self):
        from ..services.system import CONFIG_DIR
        cache_dir = os.path.join(str(CONFIG_DIR), "cast_cache")
        os.makedirs(cache_dir, exist_ok=True)
        size = 0
        for root, _, files in os.walk(cache_dir):
            for f in files:
                try:
                    size += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
        mb = size / 1024 / 1024
        choice, ok = QInputDialog.getItem(
            self, "Cache cast",
            f"Thư mục: {cache_dir}\nDung lượng: {mb:.1f} MB\n\nChọn hành động:",
            ["Mở thư mục", "Xóa cache", "Đóng"], 0, False,
        )
        if not ok:
            return
        if choice == "Mở thư mục":
            try:
                os.startfile(cache_dir)
            except Exception as exc:
                show_toast(f"Không mở được: {exc}", "#FF8B98")
        elif choice == "Xóa cache":
            try:
                import shutil
                shutil.rmtree(cache_dir, ignore_errors=True)
                os.makedirs(cache_dir, exist_ok=True)
                show_toast("Đã xóa cache cast", "#39FF14")
            except Exception as exc:
                show_toast(f"Lỗi xóa cache: {exc}", "#FF8B98")

    def _cast_devices_file(self):
        from ..services.system import CONFIG_DIR
        return os.path.join(str(CONFIG_DIR), "cast_devices.json")

    def _load_saved_tvs(self):
        path = self._cast_devices_file()
        try:
            import json
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_tvs(self):
        path = self._cast_devices_file()
        try:
            import json
            items = []
            for i in range(self.dlna_list.count()):
                it = self.dlna_list.item(i)
                dev = it.data(1) or {}
                if isinstance(dev, dict) and dev:
                    items.append(dev)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _tv_device_key(self, device):
        from urllib.parse import urlparse
        host = str(device.get("host") or urlparse(str(device.get("location", ""))).hostname or "").strip().lower()
        kind = str(device.get("type") or "dlna").strip().lower()
        name = str(device.get("name") or "").strip().lower()
        return (host, kind, name)

    def _save_single_tv(self, device):
        if not isinstance(device, dict) or not device:
            return
        path = self._cast_devices_file()
        try:
            import json
            items = self._load_saved_tvs()
            key = self._tv_device_key(device)
            replaced = False
            for i, it in enumerate(items):
                if isinstance(it, dict) and self._tv_device_key(it) == key:
                    items[i] = device
                    replaced = True
                    break
            if not replaced:
                items.append(device)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            show_toast(f"Đã lưu TV: {device.get('name','TV')}", "#39FF14")
        except Exception as exc:
            show_toast(f"Lỗi lưu TV: {exc}", "#FF8B98")

    def _add_tv_manual(self):
        ip, ok = QInputDialog.getText(self, "Thêm TV thủ công", "Nhập IP TV (ví dụ 192.168.1.4):")
        if not ok or not str(ip).strip():
            return
        ip = str(ip).strip()
        kind, ok2 = QInputDialog.getItem(self, "Loại thiết bị", "Chọn loại:", ["chromecast", "dlna"], 0, False)
        if not ok2:
            return
        if kind == "chromecast":
            dev = {"name": f"Chromecast {ip}", "host": ip, "port": 8009, "type": "chromecast", "location": f"http://{ip}:8009"}
        else:
            dev = {"name": f"DLNA {ip}", "host": ip, "type": "dlna", "location": f"http://{ip}:49152/description.xml", "base": f"http://{ip}:49152/description.xml", "controlURL": "/upnp/control/AVTransport1"}
        self._append_tv_item(dev, checked=True)
        self._save_tvs()
        show_toast(f"Đã thêm {kind.upper()} {ip}")

    def _append_tv_item(self, device, checked=False):
        from PySide6.QtCore import QSize
        kind = str(device.get("type") or "dlna").upper()
        host = device.get("host") or ""
        label = f"[{kind}] {device.get('name','TV')}  ·  {host}"

        row = QWidget()
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(6, 0, 4, 0)
        row_lay.setSpacing(6)
        cb = QCheckBox(label)
        cb.setChecked(bool(checked))
        cb.setProperty("device", device)
        cb.setStyleSheet("QCheckBox{color:#DCE5F5; font-size:11px;} QCheckBox::indicator{width:14px;height:14px;}")
        row_lay.addWidget(cb, 1)
        save_btn = QPushButton("💾")
        save_btn.setFixedSize(28, 24)
        save_btn.setToolTip("Lưu thiết bị này")
        save_btn.setStyleSheet("QPushButton{background:#182134;border:1px solid #2F3B57;border-radius:6px;color:#C4CDDF;} QPushButton:hover{border-color:#A78BFA;color:#A78BFA;}")
        save_btn.clicked.connect(lambda _=False, d=device: self._save_single_tv(d))
        row_lay.addWidget(save_btn)

        item = QListWidgetItem()
        item.setSizeHint(QSize(0, 30))
        item.setData(1, device)
        self.dlna_list.addItem(item)
        self.dlna_list.setItemWidget(item, row)

    def _scan_tv(self):
        from ..services import dlna_control
        from .media_job import MediaJob

        if hasattr(self, "_tv_job") and self._tv_job and self._tv_job.isRunning():
            return
        self.dlna_list.clear()
        # Nạp thiết bị đã lưu trước, rồi quét bổ sung.
        for dev in self._load_saved_tvs():
            self._append_tv_item(dev, checked=False)
        self.scan_tv_btn.setEnabled(False)
        self.scan_tv_btn.setText("⏳ Đang quét…")
        show_toast("Đang quét thiết bị TV/Chromecast...")

        self._tv_job = MediaJob(dlna_control.discover_all, 5)
        self._tv_job.done.connect(self._show_tv)
        self._tv_job.error.connect(self._scan_tv_error)
        self._tv_job.finished.connect(self._scan_tv_done)
        self._tv_job.start()

    def _scan_tv_error(self, msg):
        show_toast(f"Lỗi quét TV: {msg}", "#FF6B7A")

    def _scan_tv_done(self):
        self.scan_tv_btn.setEnabled(True)
        self.scan_tv_btn.setText("🔍 Quét TV")

    def _show_tv(self, devices):
        from urllib.parse import urlparse
        existing = set()
        for i in range(self.dlna_list.count()):
            d = self.dlna_list.item(i).data(1) or {}
            host = d.get("host") or urlparse(str(d.get("location", ""))).hostname or ""
            existing.add((host, d.get("type"), str(d.get("name") or "")))

        added = 0
        for device in devices or []:
            host = device.get("host") or urlparse(str(device.get("location", ""))).hostname or ""
            if not self.tv_ip:
                self.tv_ip = host
            key = (host, device.get("type"), str(device.get("name") or ""))
            if key in existing:
                continue
            existing.add(key)
            self._append_tv_item(device, checked=False)
            added += 1

        self._save_tvs()
        dlna_n = sum(1 for d in devices or [] if d.get("type") == "dlna")
        cast_n = sum(1 for d in devices or [] if d.get("type") == "chromecast")
        show_toast(f"Tìm thấy {len(devices or [])} thiết bị (mới {added}, DLNA {dlna_n}, Cast {cast_n})")

    def _proxy_url(self, path):
        from urllib.parse import quote
        ip = pick_ip_for_subnet(self.tv_ip)
        return f"http://{ip}:{CAST.http_port}/api/file?path={quote(str(path))}"

    def _push_tv(self):
        from .media_job import MediaJob
        from urllib.parse import quote, unquote, urlparse

        raw = self.url.text().strip().strip('"').strip("'")
        if raw.lower().startswith("file:///"):
            raw = unquote(raw[8:])
            if re.match(r"^/[A-Za-z]:", raw):
                raw = raw[1:]
        if not raw:
            show_toast("Nhập URL hoặc chọn file", "#FBBF24")
            return

        devices = self._selected_tvs()
        if not devices:
            show_toast("Chọn ít nhất 1 TV/Chromecast", "#FBBF24")
            return

        title = self.media_title.text().strip() or Path(raw).name or "PC NetShare"
        content_type = ""
        is_local = os.path.isfile(raw)

        # Link trang (YouTube, Facebook,...) cần resolve ra URL media trực tiếp.
        is_remote = raw.lower().startswith(("http://", "https://"))
        needs_resolve = (
            is_remote
            and not is_local
            and not re.search(
                r"\.(mp4|mkv|mov|webm|m4v|mp3|wav|m4a|aac|flac|ogg|m3u8|mpd|jpg|jpeg|png|gif)(\?|$)",
                raw, re.I,
            )
        )
        if needs_resolve:
            self._pending_push = {"devices": devices, "title": title, "content_type": content_type}
            show_toast("Đang resolve link media bằng yt-dlp…")
            self._push_job = MediaJob(self._resolve_media_url, raw, prefer_local=True)
            self._push_job.progress.connect(self._resolve_progress)
            self._push_job.done.connect(self._resolved_push)
            self._push_job.error.connect(lambda e: show_toast(f"Lỗi resolve link: {e}", "#FF8B98"))
            self._push_job.start()
            return

        self._start_push(devices, raw, title, content_type, is_local=is_local)

    def _resolved_push(self, payload):
        pending = getattr(self, "_pending_push", None) or {}
        devices = pending.get("devices") or self._selected_tvs()
        title = pending.get("title") or self.media_title.text().strip() or "PC NetShare"
        content_type = pending.get("content_type") or ""
        self._pending_push = None

        if isinstance(payload, (tuple, list)) and len(payload) >= 3:
            url, resolved_title, _direct = payload[0], payload[1], payload[2]
        elif isinstance(payload, (tuple, list)) and len(payload) >= 2:
            url, resolved_title = payload[0], payload[1]
        else:
            url, resolved_title = str(payload), ""
        url = str(url or "").strip()
        if resolved_title and (not title or title == "PC NetShare"):
            title = str(resolved_title)
        if not url:
            show_toast("Không resolve được link media", "#FF8B98")
            return
        is_local = os.path.isfile(url)
        self._start_push(devices, url, title, content_type, is_local=is_local)

    def _start_push(self, devices, raw, title, content_type, is_local=False):
        from .media_job import MediaJob

        if not devices:
            show_toast("Chọn ít nhất 1 TV/Chromecast", "#FBBF24")
            return

        local_path = os.path.abspath(raw) if is_local else ""
        if local_path:
            try:
                from ..services.system import STATE
                if not STATE.http.running:
                    STATE.http.start()
                    show_toast("Đã tự bật HTTP server để TV truy cập file local.", "#7CE7A7")
            except Exception:
                pass
            content_type = content_type or guess_content_type(local_path)
            if not self.media_title.text().strip():
                title = Path(local_path).name

        url = raw if not local_path else raw
        if not content_type:
            content_type = guess_content_type(url)

        force_transcode = bool(getattr(self, "compat_check", None) and self.compat_check.isChecked())
        self._push_job = MediaJob(
            self._push_worker, devices, url, title, content_type,
            local_path=local_path, force_transcode=force_transcode,
        )
        self._push_job.progress.connect(self._resolve_progress)
        self._push_job.done.connect(self._show_push_result)
        self._push_job.error.connect(lambda e: show_toast(f"Lỗi đẩy TV: {e}", "#FF8B98"))
        self._push_job.start()
        show_toast(f"Đang đẩy tới {len(devices)} thiết bị…")

    def _mirror_screen_to_tv(self):
        devices = []
        for index in range(self.dlna_list.count()):
            item = self.dlna_list.item(index)
            if item.checkState() == Qt.Checked:
                devices.append(item.data(1))
        if not devices:
            show_toast("Chọn ít nhất 1 TV để chiếu màn hình", "#FBBF24")
            return
        ip = pick_ip_for_subnet(self.tv_ip) or (all_local_ips()[0] if all_local_ips() else "127.0.0.1")
        stream_url = f"http://{ip}:{CAST.port}/live/screen.ts"

        self._push_job = MediaJob(self._push_worker, devices, stream_url, "PC Screen", "video/mp2t")
        self._push_job.done.connect(self._show_push_result)
        self._push_job.error.connect(lambda e: show_toast(f"Lỗi chiếu màn hình: {e}", "#FF8B98"))
        self._push_job.start()
        show_toast(f"Đang chiếu màn hình tới {len(devices)} thiết bị…")

    @staticmethod
    def _prepare_cast_local(local_path, progress_cb=None, force_transcode=False):
        """Trả về (path, content_type) sẵn sàng cho TV/Chromecast."""
        import subprocess
        import tempfile

        from ..services import ams
        from ..services.chromecast_control import guess_content_type

        local_path = os.path.abspath(local_path)
        ext = os.path.splitext(local_path)[1].lower()
        content_type = guess_content_type(local_path)

        # Ảnh/audio thường OK; video thì ưu tiên H264/AAC MP4.
        if content_type.startswith("image/") or content_type.startswith("audio/"):
            return local_path, content_type

        if not force_transcode and ext in (".mp4", ".m4v", ".mov"):
            try:
                probe = subprocess.run(
                    [ams.ffmpeg_bin(), "-hide_banner", "-i", local_path],
                    capture_output=True, text=True, errors="replace", timeout=20,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                err = probe.stderr or ""
                has_h264 = "Video: h264" in err or "Video: h264 " in err
                has_aac = "Audio: aac" in err
                has_video = "Video:" in err
                if has_video and has_h264 and (has_aac or "Audio:" not in err):
                    return local_path, "video/mp4"
            except Exception:
                pass
        else:
            # mkv/avi/webm/... hoặc force_transcode: transcode để tương thích tối đa.
            pass

        if progress_cb:
            try:
                progress_cb(0.01)
            except Exception:
                pass

        safe = os.path.join(
            tempfile.gettempdir(),
            "pcns_cast_safe_" + str(int(time.time() * 1000)) + ".mp4",
        )
        cmd = [
            ams.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", local_path,
            "-map", "0:v:0?", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p",
        ]
        if force_transcode:
            cmd += ["-profile:v", "baseline", "-level", "3.1"]
        cmd += [
            "-c:a", "aac", "-b:a", "128k", "-ac", "2",
            "-movflags", "+faststart",
            safe,
        ]
        proc = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace", timeout=1800,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and os.path.exists(safe) and os.path.getsize(safe) > 0:
            if progress_cb:
                try:
                    progress_cb(1.0)
                except Exception:
                    pass
            return safe, "video/mp4"

        # Nếu transcode thất bại, vẫn thử file gốc.
        return local_path, content_type or "video/mp4"

    @staticmethod
    def _push_worker(devices, url, title="PC NetShare", content_type="", local_path="", force_transcode=False, progress_cb=None):
        from urllib.parse import quote, urlparse

        from ..services import dlna_control
        from ..services.cast_service import CAST
        from ..services.system import all_local_ips, pick_ip_for_subnet

        push_url = url
        push_type = content_type

        if local_path and os.path.isfile(local_path):
            try:
                from ..services.system import STATE
                if not STATE.http.running:
                    STATE.http.start()
            except Exception:
                pass
            prepared_path, prepared_type = CastPage._prepare_cast_local(local_path, progress_cb=progress_cb, force_transcode=force_transcode)
            push_type = push_type or prepared_type
            # Build proxy URL reachable by target devices.
            target_host = ""
            for d in devices:
                target_host = d.get("host") or urlparse(str(d.get("location", ""))).hostname or ""
                if target_host:
                    break
            ip = pick_ip_for_subnet(target_host) or (all_local_ips()[0] if all_local_ips() else "127.0.0.1")
            push_url = f"http://{ip}:{CAST.http_port}/api/file?path={quote(os.path.abspath(prepared_path))}"
            if not push_type:
                from ..services.chromecast_control import guess_content_type
                push_type = guess_content_type(prepared_path)

        done = 0
        cast_done = 0
        cast_errors = []
        for device in devices:
            dtype = device.get("type") or "dlna"
            if dtype == "chromecast":
                host = device.get("host") or ""
                port = int(device.get("port") or 8009)
                if not host:
                    cast_errors.append(f"{device.get('name','Chromecast')}: thiếu host")
                    continue
                try:
                    from ..services.chromecast_control import cast_url
                    result = cast_url(host, push_url, port=port, title=title, content_type=push_type)
                    if result.get("success"):
                        cast_done += 1
                    else:
                        cast_errors.append(f"{device.get('name','Chromecast')}: {result}")
                except Exception as exc:
                    cast_errors.append(f"{device.get('name','Chromecast')}: {exc}")
                continue
            status, body = dlna_control.set_media(device, push_url, title=title, content_type=push_type)
            if status:
                dlna_control.play(device)
                done += 1
            else:
                cast_errors.append(f"{device.get('name','DLNA')}: {body[:80]}")
        return {"done": done, "cast_done": cast_done, "cast_errors": cast_errors}

    def _show_push_result(self, result):
        if isinstance(result, dict):
            done = int(result.get("done", 0))
            cast_done = int(result.get("cast_done", 0))
            cast_errors = result.get("cast_errors") or []
            skipped = int(result.get("cast_skipped", 0))
        else:
            done, cast_done, cast_errors, skipped = int(result or 0), 0, [], 0

        parts = []
        if done:
            parts.append(f"{done} DLNA")
        if cast_done:
            parts.append(f"{cast_done} Chromecast")
        if parts:
            msg = "Đã phát tới " + ", ".join(parts)
            if cast_errors:
                msg += f" | Lỗi: {'; '.join(cast_errors[:2])}"
            show_toast(msg, "#FBBF24" if cast_errors else "#39FF14")
            return
        if cast_errors:
            show_toast("Lỗi Chromecast: " + "; ".join(cast_errors[:2]), "#FF8B98")
            return
        if skipped:
            show_toast("Thiết bị Chromecast chưa hỗ trợ đẩy trực tiếp từ tab này.", "#FBBF24")
            return
        show_toast("Không đẩy được tới thiết bị nào", "#FF8B98")

    def _selected_tvs(self):
        selected = []
        for i in range(self.dlna_list.count()):
            it = self.dlna_list.item(i)
            w = self.dlna_list.itemWidget(it)
            checked = False
            dev = it.data(1)
            if w is not None:
                cb = w.findChild(QCheckBox)
                if cb is not None:
                    checked = cb.isChecked()
                    dev = cb.property("device") or dev
            else:
                checked = it.checkState() == Qt.Checked
            if checked and isinstance(dev, dict):
                selected.append(dev)
        return selected

    def _tv_control(self, action):
        from ..services import dlna_control

        devices = self._selected_tvs()
        if not devices:
            show_toast("Chọn TV trước", "#FBBF24")
            return
        done = 0
        for device in devices:
            if device.get("type") == "chromecast":
                continue
            if action == "pause":
                dlna_control.pause(device)
            elif action == "play":
                dlna_control.play(device)
            elif action == "stop":
                dlna_control.stop(device)
            done += 1
        if done:
            show_toast(f"Đã gửi {action} tới {done} TV DLNA")
        else:
            show_toast("Thiết bị Chromecast chưa hỗ trợ điều khiển trực tiếp từ tab này.", "#FBBF24")

    def _tv_seek(self):
        from ..services import dlna_control

        devices = [d for d in self._selected_tvs() if d.get("type") != "chromecast"]
        seconds = self.tv_seek.value()
        for device in devices:
            dlna_control.seek(device, seconds)
        if devices:
            show_toast(f"Đã tua tới {seconds}s trên {len(devices)} TV DLNA")

    def _tv_volume(self):
        from ..services import dlna_control

        devices = [d for d in self._selected_tvs() if d.get("type") != "chromecast"]
        level = self.tv_volume.value()
        for device in devices:
            dlna_control.set_volume(device, level)
        if devices:
            show_toast(f"Đã đặt âm lượng {level}% trên {len(devices)} TV DLNA")

    def _add_playlist(self):
        url, ok = QInputDialog.getText(self, "Thêm vào playlist", "URL hoặc đường dẫn media:")
        if ok and url.strip():
            item = QListWidgetItem(url.strip())
            self.playlist.addItem(item)
            if self.playlist.count() == 1:
                self._play_media(url.strip(), "Playlist")

    def _play_next(self):
        if self.playlist.count() == 0:
            return
        row = self.playlist.currentRow()
        next_row = (row + 1) % self.playlist.count()
        self.playlist.setCurrentRow(next_row)
        url = self.playlist.item(next_row).text()
        self._play_media(url, f"Playlist {next_row + 1}/{self.playlist.count()}")

    def _cast_local_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn media trên PC", "",
            "Media (*.mp4 *.mkv *.mov *.avi *.webm *.mp3 *.wav *.m4a *.jpg *.png *.gif);;Tất cả (*.*)",
        )
        if not path:
            return
        self.url.setText(path)
        self.media_title.setText(Path(path).name)
        if self._selected_tvs():
            self._push_tv()
        else:
            self._play_media(path, Path(path).name)

    def _on_media_status(self, status):
        if (self._want_play
                and status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia)
                and self.player.playbackState() != QMediaPlayer.PlayingState):
            self.player.play()
        if status == QMediaPlayer.EndOfMedia and self.playlist.count() > 1:
            QTimer.singleShot(300, self._play_next)

    def _transport(self, action):
        if action == "play":
            self.player.play()
        elif action == "pause":
            self.player.pause()
        elif action == "stop":
            self._want_play = False
            self.player.stop()

    def toggle_receiver(self):
        if CAST.started:
            CAST.stop()
            self.refresh()
            return
        conflicts = CAST.port_conflicts()
        if conflicts:
            detail = "\n".join(
                f"Cổng {port}: {row.get('process') or '?'} (PID {row.get('pid')})"
                for port, row in conflicts.items()
            )
            answer = QMessageBox.question(
                self, "Cổng đang bị chiếm",
                f"Các cổng Cast đang bị tiến trình khác sử dụng:\n{detail}\n\n"
                "Bạn có muốn kết thúc tiến trình đó để bật receiver Python không?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                show_toast("Hủy bật receiver vì cổng đang bị chiếm", "#FBBF24")
                return
            CAST.free_ports()
            time.sleep(0.8)
        CAST.start()
        QTimer.singleShot(900, self.refresh)
        self.refresh()

    def _show_debug(self):
        path = CONFIG_DIR / "cast_debug.log"
        text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else "Chưa có log."
        from PySide6.QtWidgets import QDialog, QTextEdit, QVBoxLayout

        dialog = QDialog(self)
        dialog.setWindowTitle("Debug Cast")
        dialog.resize(760, 520)
        layout = QVBoxLayout(dialog)
        edit = QTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        layout.addWidget(edit)
        dialog.exec()

    @staticmethod
    def _chip_style(ok, partial=False):
        if ok:
            return ("background:#173225;border:1px solid #2F6B45;border-radius:12px;"
                    "padding:0 9px;color:#7BFF6A;font-size:10px;font-weight:600;")
        if partial:
            return ("background:#302812;border:1px solid #7A6322;border-radius:12px;"
                    "padding:0 9px;color:#FBBF24;font-size:10px;font-weight:600;")
        return ("background:#241722;border:1px solid #6A3040;border-radius:12px;"
                "padding:0 9px;color:#FF8B98;font-size:10px;font-weight:600;")

    def _toggle_http_server(self):
        try:
            from ..services.system import STATE
            if STATE.http.running:
                STATE.http.stop()
                show_toast("Đã tắt HTTP server", "#FBBF24")
            else:
                STATE.http.start()
                show_toast("Đã bật HTTP server (8080)", "#39FF14")
        except Exception as exc:
            show_toast(f"Lỗi HTTP server: {exc}", "#FF8B98")
        self.refresh()

    def _set_chip(self, chip, text, ok, detail="", partial=False):
        chip.setText(text + (f" {detail}" if detail else ""))
        chip.setStyleSheet(self._chip_style(ok, partial))

    def launch(self):
        url = self.url.text().strip()
        if not url:
            return
        if self._selected_tvs():
            self._push_tv()
            self.refresh()
            return
        CAST.launch(url, self.apps.currentData() or "Browser")
        self.refresh()

    def stop_playback(self):
        self._want_play = False
        CAST.stop_app()
        self.player.stop()
        self.refresh()

    def open_player(self):
        CAST._open_player(CAST.current_uri or self.url.text().strip(),
                          CAST.current_app or "Media")

    def refresh(self):
        status = CAST.status()
        cast_status = CAST.cast_status()
        ssdp = cast_status.get("ssdp") or {}
        mdns = cast_status.get("mdns") or {}
        ips = all_local_ips()

        if CAST.started:
            self.toggle_btn.setText("⏹ Tắt receiver")
            self.toggle_btn.setStyleSheet(
                "QPushButton{background:#3A1F2A;color:#FF8B98;border:1px solid #7A3340;"
                "border-radius:8px;padding:7px 12px;font-size:11px;font-weight:700;}"
            )
        else:
            self.toggle_btn.setText("▶ Bật receiver")
            self.toggle_btn.setStyleSheet(
                "QPushButton{background:#39FF14;color:#04140A;border:none;"
                "border-radius:8px;padding:7px 12px;font-size:11px;font-weight:700;}"
            )

        self._set_chip(
            self.chip_ssdp, "SSDP", bool(ssdp.get("started")),
            f"·{ssdp.get('notifyCount', 0)}",
        )
        self._set_chip(
            self.chip_mdns, "mDNS",
            bool(mdns.get("started")) and not mdns.get("lastError"),
            f"·{ips[0] if ips else '—'}",
            partial=bool(mdns.get("lastError")),
        )
        self._set_chip(
            self.chip_tls, "TLS", bool(status.get("tlsReady")),
            f":{CAST.tls_port}·{status.get('clients', 0)}",
        )
        self._set_chip(
            self.chip_http, "DIAL", bool(status.get("httpReady")),
            f":{CAST.http_port}",
        )
        try:
            from ..services.system import STATE
            http_running = bool(STATE.http.running)
        except Exception:
            http_running = False
        self._set_chip(self.chip_file_http, "HTTP", http_running, ":8080")

        uri = status.get("currentUri") or ""
        if uri:
            self.current.setText(f"Đang phát: {uri[:160]}")
        else:
            self.current.setText("Sự kiện cuối: " + str(status.get("lastEvent") or "Chưa có sự kiện")[:180])
