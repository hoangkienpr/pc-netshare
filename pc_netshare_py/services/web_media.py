"""Hỗ trợ tải Udio, link trực tiếp (.mp4/.mp3/...) và HLS (.m3u8).

Các link này không đi qua yt-dlp:
- Udio: gọi API https://www.udio.com/api/songs?songIds=<id> -> song_path (mp3).
- Link trực tiếp: tải bằng urllib, hiển thị tiến độ theo Content-Length.
- HLS .m3u8: dùng ffmpeg gộp segment.
"""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
UDIO_API = "https://www.udio.com/api/songs?songIds="

DIRECT_EXTS = (".mp4", ".m4v", ".mkv", ".webm", ".mp3", ".m4a", ".aac",
               ".ogg", ".oga", ".wav", ".flac", ".mov", ".avi", ".ts")


def _request(url, headers=None, method="GET", timeout=60):
    merged = {"User-Agent": USER_AGENT}
    if headers:
        merged.update(headers)
    request = urllib.request.Request(url, headers=merged, method=method)
    return urllib.request.urlopen(request, timeout=timeout)


def is_udio(url):
    return "udio.com" in str(url or "").lower()


def is_direct(url):
    text = str(url or "").lower()
    if ".m3u8" in text:
        return True
    path = text.split("?", 1)[0]
    return path.endswith(DIRECT_EXTS)


def is_hls(url):
    return ".m3u8" in str(url or "").lower()


# ----------------------------- Udio -----------------------------
def resolve_udio(url):
    """Trả về (media_url, title, cover_url)."""
    match = re.search(r"/songs/([^/?#]+)", url)
    if not match:
        raise RuntimeError("Không tìm thấy ID bài hát Udio trong link")
    song_id = match.group(1)
    with _request(UDIO_API + song_id, timeout=20) as response:
        data = json.loads(response.read().decode("utf-8"))
    songs = data.get("songs") or []
    if not songs:
        raise RuntimeError("Udio: không tìm thấy bài hát (có thể cần đăng nhập)")
    song = songs[0]
    media = song.get("song_path") or song.get("audio_path")
    if not media:
        raise RuntimeError("Udio: API không trả về đường dẫn audio")
    title = song.get("title") or "udio"
    artist = song.get("artist") or ""
    if artist:
        title = f"{title} by {artist}"
    cover = song.get("image_url") or ""
    return media, title, cover


def download_udio(url, out_dir, progress_cb=None, cancel_cb=None):
    media_url, title, _cover = resolve_udio(url)
    return download_direct(media_url, out_dir, progress_cb, cancel_cb,
                           fallback_name=title)


# ------------------------- Link trực tiếp / HLS -------------------------
def _safe(name):
    return re.sub(r'[<>:"/\\|?*]', "_", name or "download")


def download_direct(url, out_dir, progress_cb=None, cancel_cb=None,
                    fallback_name=""):
    """Tải link trực tiếp hoặc HLS. Trả về đường dẫn file cuối."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)

    if is_hls(url):
        return _download_hls(url, target, progress_cb, cancel_cb, fallback_name)

    name = fallback_name or url.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0]
    if not name or "." not in name:
        name = (name or "download") + ".mp4"
    dest = target / _safe(name)

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        total = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(dest, "wb") as handle:
            while True:
                if cancel_cb and cancel_cb():
                    raise RuntimeError("Đã hủy")
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
                downloaded += len(chunk)
                if progress_cb and total > 0:
                    progress_cb(downloaded / total)
    if progress_cb:
        progress_cb(1.0)
    return str(dest)


def _download_hls(url, target, progress_cb, cancel_cb, fallback_name):
    from .ams import run_ffmpeg

    name = fallback_name or "hls_video"
    dest = target / (_safe(name) + ".mp4")
    # -c copy giữ nguyên codec; nếu là audio-only vẫn ra .mp4 chứa audio.
    run_ffmpeg(["-i", url, "-c", "copy", str(dest)],
               duration=0.0, progress_cb=progress_cb, cancel_cb=cancel_cb)
    if progress_cb:
        progress_cb(1.0)
    return str(dest)