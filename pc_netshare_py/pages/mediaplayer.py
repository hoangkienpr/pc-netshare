"""Trình phát media in-app (video + audio) — dùng cho File Manager.

Cung cấp:
- VideoSurface: surface vẽ frame từ QVideoSink.
- MediaPlayerDialog: hộp thoại phát đầy đủ (play/pause, seek, volume, fullscreen).
- PreviewPlayer: preview nhỏ, tự phát mute khi chọn file video.
- open_media(): mở file bằng trình phát in-app thay vì media player hệ thống.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)


class VideoSurface(QWidget):
    """Surface video tự vẽ frame từ QVideoSink."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.setStyleSheet("background:#000;")
        self.image = QImage()
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)

    def _on_frame(self, frame):
        if frame is None or not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            self.image = image
            self.update()

    def clear(self):
        self.image = QImage()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self.image.isNull():
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation)
            painter.drawImage((self.width() - scaled.width()) // 2,
                              (self.height() - scaled.height()) // 2, scaled)


def _fmt(ms) -> str:
    total = int(max(0, ms) / 1000)
    return f"{total // 60}:{total % 60:02d}"


class MediaPlayerDialog(QDialog):
    """Hộp thoại phát video/ audio đầy đủ."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path
        self.setWindowTitle(os.path.basename(path))
        self.resize(900, 560)
        self.setStyleSheet("background:#0b1120; color:#e2e8f0;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.surface = VideoSurface(self)
        layout.addWidget(self.surface, 1)

        bar = QHBoxLayout()
        self.play_btn = QPushButton("⏸")
        self.play_btn.setFixedWidth(44)
        bar.addWidget(self.play_btn)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        bar.addWidget(self.slider, 1)

        self.time_label = QLabel("0:00 / 0:00")
        self.time_label.setFixedWidth(110)
        bar.addWidget(self.time_label)

        mute = QPushButton("🔊")
        mute.setFixedWidth(44)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(70)
        self.volume.setFixedWidth(90)
        bar.addWidget(mute)
        bar.addWidget(self.volume)
        layout.addLayout(bar)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.surface.sink)
        self.audio.setVolume(self.volume.value() / 100.0)

        self.play_btn.clicked.connect(self._toggle)
        self.slider.sliderMoved.connect(self.player.setPosition)
        self.volume.valueChanged.connect(lambda v: self.audio.setVolume(v / 100.0))
        mute.clicked.connect(self._toggle_mute)
        self.player.positionChanged.connect(self._on_pos)
        self.player.durationChanged.connect(self._on_dur)
        self.player.playbackStateChanged.connect(
            lambda s: self.play_btn.setText("⏸" if s == QMediaPlayer.PlayingState else "▶")
        )

        self._muted = False
        self._fullscreen = False
        self.surface.mouseDoubleClickEvent = lambda _e: self._toggle_fullscreen()

        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
        self.player.play()

    def _toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _toggle_mute(self):
        self._muted = not self._muted
        self.audio.setMuted(self._muted)

    def _toggle_fullscreen(self):
        self._fullscreen = not self._fullscreen
        self.showFullScreen() if self._fullscreen else self.showNormal()

    def _on_pos(self, pos):
        if not self.slider.isSliderDown():
            self.slider.setValue(pos)
        self.time_label.setText(f"{_fmt(pos)} / {_fmt(self.player.duration())}")

    def _on_dur(self, dur):
        self.slider.setRange(0, dur)

    def closeEvent(self, event):
        self.player.stop()
        super().closeEvent(event)


class PreviewPlayer(QWidget):
    """Preview nhỏ phát mute tự động khi chọn file (dùng trong File Manager)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:#000; border:1px solid #22304a; border-radius:10px;")
        self._path = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)

        self.surface = VideoSurface(self)
        self.surface.setMinimumHeight(150)
        layout.addWidget(self.surface, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(4, 0, 4, 0)
        self.play_btn = QPushButton("⏸")
        self.play_btn.setFixedWidth(36)
        bar.addWidget(self.play_btn)
        self.mute_btn = QPushButton("🔇")
        self.mute_btn.setFixedWidth(36)
        bar.addWidget(self.mute_btn)
        self.time_label = QLabel("0:00")
        bar.addWidget(self.time_label)
        bar.addStretch(1)
        layout.addLayout(bar)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.surface.sink)
        self.audio.setMuted(True)  # preview mặc định mute
        self.audio.setVolume(0.8)

        self.play_btn.clicked.connect(self._toggle)
        self.mute_btn.clicked.connect(self._toggle_mute)
        self.player.positionChanged.connect(lambda p: self.time_label.setText(_fmt(p)))

    def set_media(self, path):
        path = os.path.abspath(path)
        if self._path == path:
            return
        self._path = path
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def stop(self):
        self._path = None
        self.player.stop()
        self.surface.clear()

    def _toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.play_btn.setText("▶")
        else:
            self.player.play()
            self.play_btn.setText("⏸")

    def _toggle_mute(self):
        muted = not self.audio.isMuted()
        self.audio.setMuted(muted)
        self.mute_btn.setText("🔇" if muted else "🔊")

    def showEvent(self, event):
        super().showEvent(event)
        if self._path and self.player.playbackState() != QMediaPlayer.PlayingState:
            self.player.play()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.player.pause()


# Giữ tham chiếu dialog để không bị GC khi đóng widget cha.
_OPEN_DIALOGS = []


def open_media(path, parent=None):
    """Mở file bằng trình phát in-app. Trả về dialog (đã show)."""
    dialog = MediaPlayerDialog(path, parent)
    _OPEN_DIALOGS.append(dialog)
    dialog.finished.connect(
        lambda *_: _OPEN_DIALOGS.remove(dialog) if dialog in _OPEN_DIALOGS else None
    )
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
