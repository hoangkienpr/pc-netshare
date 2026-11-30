"""Sinh thumbnail cho video/nhạc bằng ffmpeg (không cần thư viện ngoài).

- Video: lấy 1 frame ở giây ~1s.
- Nhạc: lấy ảnh bìa (embedded cover) nếu có; nếu không trả về None.
"""
from __future__ import annotations

import os
import subprocess
import tempfile


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _probe_has_video(path) -> bool:
    try:
        result = subprocess.run(
            [_ffmpeg(), "-hide_banner", "-i", path],
            capture_output=True, text=True, errors="replace",
            timeout=20, creationflags=_flags(),
        )
        return "Video:" in result.stderr
    except Exception:
        return False


def video_thumb(path, at_sec: float = 1.0, size: int = 160):
    """Trả về bytes PNG (PNG) của frame video, hoặc None nếu lỗi."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        out = tmp.name
    try:
        cmd = [
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(at_sec), "-i", path, "-frames:v", "1",
            "-vf", f"scale={size}:-2", out,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=30, creationflags=_flags())
        if result.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
            return None
        with open(out, "rb") as handle:
            return handle.read()
    except Exception:
        return None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def cover_thumb(path, size: int = 160):
    """Trả về bytes PNG ảnh bìa nhúng của file nhạc, hoặc None."""
    # Chỉ thử nếu file có video stream (embedded art) — tránh mất thời gian.
    if not _probe_has_video(path):
        return None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        out = tmp.name
    try:
        cmd = [
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-i", path, "-frames:v", "1", "-an",
            "-vf", f"scale={size}:-2", out,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=30, creationflags=_flags())
        if result.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
            return None
        with open(out, "rb") as handle:
            return handle.read()
    except Exception:
        return None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass