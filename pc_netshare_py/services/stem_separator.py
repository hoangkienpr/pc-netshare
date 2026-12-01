"""Dịch vụ AI Stem Separator — Tách Lời (Vocals) và Nhạc Nền (Instrumental / Accompaniment)

Hỗ trợ 2 chế độ:
1. Demucs (AI High Quality) nếu có sẵn CLI `demucs`.
2. FFmpeg Audio Filters (Dự phòng siêu nhẹ, hoạt động 100% không cần Torch/GPU).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..services.ams import duration_of, ffmpeg_bin, run_ffmpeg


def has_demucs() -> bool:
    """Kiểm tra máy có cài đặt sẵn công cụ demucs hay không."""
    return shutil.which("demucs") is not None


def separate_stems(
    audio_path: str,
    output_dir: str,
    stems_mode: str = "2stem",
    progress_cb=None,
    cancel_cb=None,
) -> dict[str, str]:
    """Tách file audio thành các track riêng biệt.

    Returns:
        dict chứa nhãn track (vd: "vocals", "accompaniment") và đường dẫn file kết quả.
    """
    audio_path = os.path.abspath(audio_path)
    os.makedirs(output_dir, exist_ok=True)
    base_name = Path(audio_path).stem
    results = {}

    if has_demucs():
        # Dùng Demucs AI chuyên sâu
        try:
            cmd = ["demucs", "--two-stems=vocals" if stems_mode == "2stem" else "", "-o", output_dir, audio_path]
            cmd = [c for c in cmd if c]
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            proc.wait(timeout=300)
            target_dir = Path(output_dir) / "htdemucs" / base_name
            if target_dir.exists():
                for f in target_dir.glob("*.wav"):
                    results[f.stem] = str(f)
                if results:
                    return results
        except Exception:
            pass

    # Fallback: FFmpeg Filter DSP Separation (Luôn hoạt động)
    dur = duration_of(audio_path)

    # 1. Tách nhạc nền (Instrumental - Karaoke: Triệt tiêu ca sĩ bằng đảo pha stereo + EQ)
    inst_out = str(Path(output_dir) / f"{base_name}_accompaniment.mp3")
    ffmpeg_inst_args = [
        "-i", audio_path,
        "-af", "pan=stereo|c0=c0-c1|c1=c1-c0,equalizer=f=1000:width_type=h:width=2000:g=-6",
        "-c:a", "libmp3lame", "-q:a", "2",
        inst_out
    ]
    run_ffmpeg(ffmpeg_inst_args, duration=dur, progress_cb=progress_cb, cancel_cb=cancel_cb)
    results["accompaniment"] = inst_out

    # 2. Tách giọng hát (Vocals: Lấy Center channel + Bandpass filter giọng người)
    vocal_out = str(Path(output_dir) / f"{base_name}_vocals.mp3")
    ffmpeg_vocal_args = [
        "-i", audio_path,
        "-af", "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1,highpass=f=200,lowpass=f=3500",
        "-c:a", "libmp3lame", "-q:a", "2",
        vocal_out
    ]
    run_ffmpeg(ffmpeg_vocal_args, duration=dur, progress_cb=progress_cb, cancel_cb=cancel_cb)
    results["vocals"] = vocal_out

    return results
