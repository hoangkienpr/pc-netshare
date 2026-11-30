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
        for chip in (self.chip_ssdp, self.chip_mdns, self.chip_tls, self.chip_http):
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
        mirror = QPushButton("🪞 Mirroring")
        mirror.setEnabled(False)
        mirror.setToolTip("Chưa hỗ trợ: receiver nhận link media, không nhận stream màn hình.")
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
        card, layout = self._card("TV DLNA / MULTI-ROOM")
        row = QHBoxLayout()
        row.setSpacing(5)
        scan_tv = QPushButton("🔍 Quét TV")
        scan_tv.clicked.connect(self._scan_tv)
        row.addWidget(scan_tv)
        push_tv = QPushButton("📤 Đẩy tới TV")
        push_tv.clicked.connect(self._push_tv)
        row.addWidget(push_tv)
        self.proxy_check = QCheckBox("Proxy PC")
        self.proxy_check.setToolTip("File local sẽ thành link http://IP-PC:8080/api/file?path=...")
        row.addWidget(self.proxy_check)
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
    def _resolve_media_url(url, progress_cb=None):
        import imageio_ffmpeg
        import shutil
        import tempfile

        from yt_dlp import YoutubeDL

        def hook(data):
            if data.get("status") == "downloading" and progress_cb:
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                if total:
                    progress_cb(min(1.0, data.get("downloaded_bytes", 0) / total))

        def try_direct():
            try:
                direct_options = {
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "noplaylist": True,
                    "format": (
                        "best[acodec!=none][vcodec!=none][ext=mp4]/"
                        "best[acodec!=none][vcodec!=none]"
                    ),
                }
                with YoutubeDL(direct_options) as ydl:
                    meta = ydl.extract_info(url, download=False) or {}
                if meta.get("_type") == "playlist" and meta.get("entries"):
                    meta = meta["entries"][0] or {}
                if (meta.get("url") and meta.get("vcodec") not in (None, "none")
                        and meta.get("acodec") not in (None, "none")):
                    return meta["url"], meta.get("title") or ""
            except Exception:
                pass
            return None

        direct = try_direct()
        if direct:
            if progress_cb:
                progress_cb(1.02)
            return direct[0], direct[1], True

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

        target = os.path.join(
            tempfile.gettempdir(), "pcns_cast_" + str(int(time.time() * 1000))
        )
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
        path = ydl.prepare_filename(info) if hasattr(ydl, "prepare_filename") else ""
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
        for name in ("pcns_cast_" + str(int(time.time() * 1000)),):
            for ext in (".mp4", ".webm", ".mkv", ".m4a"):
                candidate = os.path.join(tempfile.gettempdir(), name + ext)
                if os.path.exists(candidate):
                    return candidate, info.get("title") or "", False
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

    def _scan_tv(self):
        from ..services import dlna_control
        from .media_job import MediaJob

        self.dlna_list.clear()
        self._tv_job = MediaJob(dlna_control.discover_renderers, 4)
        self._tv_job.done.connect(self._show_tv)
        self._tv_job.start()

    def _show_tv(self, devices):
        for device in devices or []:
            if not self.tv_ip:
                from urllib.parse import urlparse
                self.tv_ip = urlparse(device.get("location", "")).hostname or ""
            item = QListWidgetItem(f"{device['name']}  ·  {device['location']}")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(1, device)
            self.dlna_list.addItem(item)
        show_toast(f"Tìm thấy {self.dlna_list.count()} TV/renderer")

    def _proxy_url(self, path):
        from urllib.parse import quote
        ip = pick_ip_for_subnet(self.tv_ip)
        return f"http://{ip}:{CAST.http_port}/api/file?path={quote(str(path))}"

    def _push_tv(self):
        from ..services import dlna_control
        from .media_job import MediaJob

        raw = self.url.text().strip()
        if not raw:
            show_toast("Nhập URL hoặc chọn file", "#FBBF24")
            return
        if self.proxy_check.isChecked() and Path(raw).is_file():
            url = self._proxy_url(raw)
        else:
            url = raw
        devices = []
        for index in range(self.dlna_list.count()):
            item = self.dlna_list.item(index)
            if item.checkState() == Qt.Checked:
                devices.append(item.data(1))
        if not devices:
            show_toast("Chọn ít nhất 1 TV", "#FBBF24")
            return
        self._push_job = MediaJob(self._push_worker, devices, url)
        self._push_job.done.connect(
            lambda result: show_toast(f"Đã đẩy tới {result} TV")
        )
        self._push_job.start()

    @staticmethod
    def _push_worker(devices, url):
        from ..services import dlna_control

        done = 0
        for device in devices:
            status, _ = dlna_control.set_media(device, url)
            if status:
                dlna_control.play(device)
                done += 1
        return done

    def _selected_tvs(self):
        return [
            self.dlna_list.item(i).data(1)
            for i in range(self.dlna_list.count())
            if self.dlna_list.item(i).checkState() == Qt.Checked
        ]

    def _tv_control(self, action):
        from ..services import dlna_control

        devices = self._selected_tvs()
        if not devices:
            show_toast("Chọn TV trước", "#FBBF24")
            return
        for device in devices:
            if action == "pause":
                dlna_control.pause(device)
            elif action == "play":
                dlna_control.play(device)
            elif action == "stop":
                dlna_control.stop(device)
        show_toast(f"Đã gửi {action} tới {len(devices)} TV")

    def _tv_seek(self):
        from ..services import dlna_control

        devices = self._selected_tvs()
        seconds = self.tv_seek.value()
        for device in devices:
            dlna_control.seek(device, seconds)
        if devices:
            show_toast(f"Đã tua tới {seconds}s trên {len(devices)} TV")

    def _tv_volume(self):
        from ..services import dlna_control

        devices = self._selected_tvs()
        level = self.tv_volume.value()
        for device in devices:
            dlna_control.set_volume(device, level)
        if devices:
            show_toast(f"Đã đặt âm lượng {level}% trên {len(devices)} TV")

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
            "Media (*.mp4 *.mkv *.mov *.avi *.webm *.mp3 *.wav *.m4a);;Tất cả (*.*)",
        )
        if path:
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

    def _set_chip(self, chip, text, ok, detail="", partial=False):
        chip.setText(text + (f" {detail}" if detail else ""))
        chip.setStyleSheet(self._chip_style(ok, partial))

    def launch(self):
        url = self.url.text().strip()
        if not url:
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

        uri = status.get("currentUri") or ""
        if uri:
            self.current.setText(f"Đang phát: {uri[:160]}")
        else:
            self.current.setText("Sự kiện cuối: " + str(status.get("lastEvent") or "Chưa có sự kiện")[:180])
