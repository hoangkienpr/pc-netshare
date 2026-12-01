"""Backend Media Studio: ffmpeg / Pillow / AI tiện ích, port từ AImesiaStudio."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

import imageio_ffmpeg

from ..services.system import CONFIG_DIR

SETTINGS_FILE = CONFIG_DIR / "media_studio.json"


class JobCancelled(Exception):
    pass


def ffmpeg_bin() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def duration_of(path: str) -> float:
    try:
        result = subprocess.run(
            [ffmpeg_bin(), "-i", path], capture_output=True, text=True,
            errors="replace", timeout=20, creationflags=_flags(),
        )
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
        if match:
            h, m, s = match.groups()
            return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        pass
    return 0.0


def run_ffmpeg(args, duration=0.0, progress_cb=None, cancel_cb=None) -> str:
    command = [
        ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y",
        "-progress", "pipe:1", "-nostats", *args,
    ]
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", creationflags=_flags(),
    )
    assert process.stdout is not None and process.stderr is not None
    for line in process.stdout:
        if cancel_cb and cancel_cb():
            process.kill()
            raise JobCancelled()
        if line.startswith("out_time_us=") and duration > 0:
            try:
                seconds = int(line.split("=", 1)[1]) / 1_000_000
                if progress_cb:
                    progress_cb(min(1.0, seconds / duration))
            except ValueError:
                pass
    error = process.stderr.read()
    code = process.wait()
    if code != 0:
        raise RuntimeError(error[-500:] or f"ffmpeg thoát với mã {code}")
    if progress_cb:
        progress_cb(1.0)
    return error


def _concat_list(files, path):
    with open(path, "w", encoding="utf-8") as handle:
        for item in files:
            handle.write(f"file '{str(item).replace(chr(92), '/')}'\n")
    return path


# ---------------- video ----------------

def video_trim(src, start, end, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(
        ["-ss", str(start), "-i", src, "-t", str(max(0.1, float(end) - float(start))),
         "-c:v", "libx264", "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def video_merge(files, out, progress_cb=None, cancel_cb=None):
    listing = _concat_list(files, str(Path(out).with_suffix(".concat.txt")))
    return run_ffmpeg(
        ["-f", "concat", "-safe", "0", "-i", listing,
         "-c:v", "libx264", "-c:a", "aac", out],
        sum(duration_of(f) for f in files), progress_cb, cancel_cb,
    )


def video_convert(src, out, quality="medium", progress_cb=None, cancel_cb=None):
    crf = {"cao": "18", "medium": "23", "nhe": "28"}.get(quality, "23")
    return run_ffmpeg(
        ["-i", src, "-c:v", "libx264", "-crf", crf, "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def video_compress(src, out, crf="28", scale="", progress_cb=None, cancel_cb=None):
    args = ["-i", src, "-c:v", "libx264", "-crf", str(crf), "-c:a", "aac"]
    if scale:
        args += ["-vf", f"scale={scale}:flags=lanczos"]
    args.append(out)
    return run_ffmpeg(args, duration_of(src), progress_cb, cancel_cb)


def video_speed(src, out, factor="1.5", progress_cb=None, cancel_cb=None):
    speed = max(0.25, min(4.0, float(factor)))
    return run_ffmpeg(
        ["-i", src, "-vf", f"setpts={1 / speed}*PTS",
         "-af", f"atempo={speed}", "-c:v", "libx264", "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def video_resize(src, out, width="1280", height="720", progress_cb=None, cancel_cb=None):
    return run_ffmpeg(
        ["-i", src, "-vf", f"scale={width}:{height}:flags=lanczos",
         "-c:v", "libx264", "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def video_extract_audio(src, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-vn", "-c:a", "libmp3lame", out],
                      duration_of(src), progress_cb, cancel_cb)


def video_add_music(video, music, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(
        ["-i", video, "-i", music, "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-shortest", out],
        duration_of(video), progress_cb, cancel_cb,
    )


def video_gif(src, out, start="0", length="3", fps="12", progress_cb=None, cancel_cb=None):
    return run_ffmpeg(
        ["-ss", str(start), "-i", src, "-t", str(length),
         "-vf", f"fps={fps},scale=480:-1:flags=lanczos,split[a][b];"
                "[a]palettegen[p];[b][p]paletteuse", "-loop", "0", out],
        float(length), progress_cb, cancel_cb,
    )


def video_thumbnail(src, out, at="1", progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-ss", str(at), "-i", src, "-frames:v", "1", out],
                      0, progress_cb, cancel_cb)


def video_rotate(src, out, degrees="90", progress_cb=None, cancel_cb=None):
    transpose = {"90": "1", "180": "2", "270": "0"}.get(str(degrees), "1")
    return run_ffmpeg(
        ["-i", src, "-vf", f"transpose={transpose}", "-c:v", "libx264", "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def video_watermark(src, text, out, progress_cb=None, cancel_cb=None):
    safe = str(text).replace("\\", "").replace("'", "").replace(":", "\\:")
    return run_ffmpeg(
        ["-i", src, "-vf",
         f"drawtext=text='{safe}':fontsize=36:fontcolor=white@0.75:x=w-tw-30:y=h-th-30",
         "-c:v", "libx264", "-c:a", "aac", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def detect_silence(src, noise="-35dB", minimum="0.4"):
    result = subprocess.run(
        [ffmpeg_bin(), "-i", src, "-af",
         f"silencedetect=noise={noise}:d={minimum}", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace", timeout=300,
        creationflags=_flags(),
    )
    starts = re.findall(r"silence_start:\s*([\d.]+)", result.stderr)
    ends = re.findall(r"silence_end:\s*([\d.]+)", result.stderr)
    return list(zip(starts, ends))


def detect_scenes(src, threshold="0.3"):
    result = subprocess.run(
        [ffmpeg_bin(), "-i", src, "-vf",
         f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace", timeout=300,
        creationflags=_flags(),
    )
    return re.findall(r"pts_time:([\d.]+)", result.stderr)


def slideshow(images, out, seconds="3", fps="24", progress_cb=None, cancel_cb=None):
    listing = _concat_list(images, str(Path(out).with_suffix(".slides.txt")))
    # concat demuxer dùng duration trên từng dòng → tạo file list riêng
    with open(listing, "w", encoding="utf-8") as handle:
        for image in images:
            handle.write(f"file '{str(image).replace(chr(92), '/')}'\n")
            handle.write(f"duration {seconds}\n")
        handle.write(f"file '{str(images[-1]).replace(chr(92), '/')}'\n")
    return run_ffmpeg(
        ["-f", "concat", "-safe", "0", "-i", listing, "-vsync", "vfr",
         "-vf", f"fps={fps},scale=1280:720:force_original_aspect_ratio=decrease,"
                f"pad=1280:720:(ow-iw)/2:(oh-ih)/2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", out],
        len(images) * float(seconds), progress_cb, cancel_cb,
    )


# ---------------- audio ----------------

def audio_trim(src, start, end, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-ss", str(start), "-i", src, "-t",
                       str(max(0.1, float(end) - float(start))), "-c:a", "libmp3lame", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_volume(src, out, percent="150", progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-af", f"volume={float(percent) / 100}", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_speed(src, out, factor="1.2", progress_cb=None, cancel_cb=None):
    speed = max(0.5, min(2.0, float(factor)))
    return run_ffmpeg(["-i", src, "-filter:a", f"atempo={speed}", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_normalize(src, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-af", "loudnorm", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_fade(src, out, fade_in="2", fade_out="2", progress_cb=None, cancel_cb=None):
    total = duration_of(src)
    start = max(0, total - float(fade_out))
    return run_ffmpeg(
        ["-i", src, "-af", f"afade=t=in:st=0:d={fade_in},afade=t=out:st={start}:d={fade_out}", out],
        total, progress_cb, cancel_cb,
    )


def audio_reverse(src, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-af", "areverse", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_eq(src, out, bass="3", treble="2", progress_cb=None, cancel_cb=None):
    return run_ffmpeg(
        ["-i", src, "-af", f"equalizer=f=120:t=q:w=1:g={bass},equalizer=f=3000:t=q:w=1:g={treble}", out],
        duration_of(src), progress_cb, cancel_cb,
    )


def audio_denoise(src, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-af", "afftdn", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_mono(src, out, progress_cb=None, cancel_cb=None):
    return run_ffmpeg(["-i", src, "-ac", "1", out],
                      duration_of(src), progress_cb, cancel_cb)


def audio_merge(files, out, crossfade="1", progress_cb=None, cancel_cb=None):
    if len(files) < 2:
        raise RuntimeError("Cần ít nhất 2 file audio.")
    command = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-i", files[0]]
    for item in files[1:]:
        command += ["-i", item]
    filters = []
    stream = "[0:a]"
    for index in range(1, len(files)):
        label = f"[mix{index}]"
        filters.append(
            f"{stream}[{index}:a]acrossfade=d={crossfade}{label}"
        )
        stream = label
    command += ["-filter_complex", ";".join(filters), "-map", stream, out]
    process = subprocess.run(command, capture_output=True, text=True,
                             errors="replace", timeout=900, creationflags=_flags())
    if process.returncode:
        raise RuntimeError(process.stderr[-500:])
    if progress_cb:
        progress_cb(1.0)
    return process.stderr


def audio_tone(frequency="440", seconds="5", out="tone.wav", progress_cb=None, cancel_cb=None):
    run_ffmpeg(["-f", "lavfi", "-i", f"sine=frequency={frequency}:duration={seconds}", out],
               float(seconds), progress_cb, cancel_cb)
    return ""


# ---------------- image (Pillow) ----------------

def _open_image(path):
    from PIL import Image

    return Image.open(path)


def image_resize(src, out, width="1280", height="720", keep="1"):
    from PIL import Image

    with _open_image(src) as image:
        if keep == "1":
            image.thumbnail((int(width), int(height)), Image.LANCZOS)
        else:
            image = image.resize((int(width), int(height)), Image.LANCZOS)
        image.convert("RGB").save(out)
    return out


def image_crop(src, out, left="0", top="0", right="800", bottom="600"):
    with _open_image(src) as image:
        box = (int(left), int(top), int(right), int(bottom))
        image.crop(box).convert("RGB").save(out)
    return out


def image_rotate(src, out, degrees="90"):
    with _open_image(src) as image:
        image.rotate(float(degrees), expand=True).convert("RGB").save(out)
    return out


def image_flip(src, out, mode="ngang"):
    from PIL import ImageOps

    with _open_image(src) as image:
        result = ImageOps.mirror(image) if mode == "ngang" else ImageOps.flip(image)
        result.convert("RGB").save(out)
    return out


def image_adjust(src, out, brightness="1.0", contrast="1.0", saturation="1.0", sharpness="1.0"):
    from PIL import ImageEnhance

    with _open_image(src) as image:
        image = ImageEnhance.Brightness(image).enhance(float(brightness))
        image = ImageEnhance.Contrast(image).enhance(float(contrast))
        image = ImageEnhance.Color(image).enhance(float(saturation))
        image = ImageEnhance.Sharpness(image).enhance(float(sharpness))
        image.convert("RGB").save(out)
    return out


def image_filter(src, out, preset="grayscale"):
    from PIL import Image, ImageOps, ImageFilter

    with _open_image(src) as image:
        image = image.convert("RGB")
        if preset == "grayscale":
            image = ImageOps.grayscale(image)
        elif preset == "sepia":
            gray = ImageOps.grayscale(image).convert("RGB")
            sepia = Image.new("RGB", gray.size, (112, 66, 20))
            image = Image.blend(gray, sepia, 0.35)
        elif preset == "sketch":
            image = ImageOps.grayscale(image).filter(ImageFilter.FIND_EDGES)
        elif preset == "emboss":
            image = image.filter(ImageFilter.EMBOSS)
        elif preset == "blur":
            image = image.filter(ImageFilter.GaussianBlur(3))
        elif preset == "posterize":
            image = image.filter(ImageFilter.POSTERIZE)
        image.save(out)
    return out


def image_auto_level(src, out):
    from PIL import ImageOps

    with _open_image(src) as image:
        ImageOps.autocontrast(image.convert("RGB")).save(out)
    return out


def image_watermark(src, text, out, size="36"):
    from PIL import Image, ImageDraw, ImageFont

    with _open_image(src) as image:
        image = image.convert("RGBA")
        layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        try:
            font = ImageFont.truetype("arial.ttf", int(size))
        except Exception:
            font = ImageFont.load_default()
        draw.text((image.width - 260, image.height - 60), str(text),
                  font=font, fill=(255, 255, 255, 190))
        Image.alpha_composite(image, layer).convert("RGB").save(out)
    return out


def image_collage(files, out, columns="3", cell="320"):
    from PIL import Image, ImageOps

    files = list(files)
    columns = max(1, int(columns))
    cell = max(64, int(cell))
    rows = (len(files) + columns - 1) // columns
    canvas = Image.new("RGB", (columns * cell, rows * cell), (16, 22, 34))
    for index, path in enumerate(files):
        with _open_image(path) as image:
            tile = ImageOps.fit(image.convert("RGB"), (cell, cell))
            canvas.paste(tile, ((index % columns) * cell, (index // columns) * cell))
    canvas.save(out)
    return out


def image_convert(src, out, fmt="PNG"):
    with _open_image(src) as image:
        image.convert("RGB").save(out, format=fmt.upper())
    return out


def image_batch(folder, out_folder, operation="resize", value="800", fmt="JPG"):
    out_folder = Path(out_folder)
    out_folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for path in Path(folder).iterdir():
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            continue
        target = out_folder / (path.stem + "." + fmt.lower())
        if operation == "resize":
            image_resize(str(path), str(target), value, value, "1")
        elif operation == "grayscale":
            image_filter(str(path), str(target), "grayscale")
        elif operation == "auto":
            image_auto_level(str(path), str(target))
        else:
            image_convert(str(path), str(target), fmt)
        count += 1
    return count


def image_ocr(src, lang="vie"):
    import pytesseract

    with _open_image(src) as image:
        return pytesseract.image_to_string(image, lang=lang)


# ---------------- AI / network ----------------

def pollinations_image(prompt, out, width="768", height="768"):
    url = (
        "https://image.pollinations.ai/prompt/"
        + urllib.parse.quote(str(prompt))
        + f"?width={width}&height={height}&nologo=true"
    )
    urllib.request.urlretrieve(url, out)
    return out


def pollinations_chat(prompt, model="openai"):
    url = "https://text.pollinations.ai/" + urllib.parse.quote(str(prompt))
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", "replace")


def _gtx_translate(text, source="auto", target="vi"):
    url = (
        "https://translate.googleapis.com/translate_a/single?client=gtx"
        f"&sl={source}&tl={target}&dt=t&q=" + urllib.parse.quote(text)
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    return "".join(item[0] for item in data[0] if item and item[0])


def translate_srt(src, out, target="vi"):
    lines = Path(src).read_text(encoding="utf-8", errors="replace").splitlines()
    result = []
    buffer = []
    for line in lines:
        if line.strip().isdigit() or "-->" in line:
            if buffer:
                result.append(_gtx_translate("\n".join(buffer), target=target))
                buffer = []
            result.append(line)
        elif line.strip():
            buffer.append(line)
        else:
            if buffer:
                result.append(_gtx_translate("\n".join(buffer), target=target))
                buffer = []
            result.append("")
    if buffer:
        result.append(_gtx_translate("\n".join(buffer), target=target))
    Path(out).write_text("\n".join(result), encoding="utf-8")
    return out


def tts_voices(force=False):
    """Danh sách giọng edge-tts: [{"short","locale","gender"}]. Có cache để offline."""
    cache = CONFIG_DIR / "edge_voices.json"
    if not force and cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data:
                return data
        except Exception:
            pass
    import asyncio

    import edge_tts

    async def fetch():
        return await edge_tts.list_voices()

    raw = asyncio.run(fetch())
    voices = [
        {
            "short": v.get("ShortName", ""),
            "locale": v.get("Locale", ""),
            "gender": v.get("Gender", ""),
        }
        for v in raw
        if v.get("ShortName")
    ]
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(voices, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return voices


def tts_speech(text, out, voice="vi-VN-HoaiMyNeural", rate="+0%",
               volume="+0%", pitch="+0Hz", progress_cb=None, cancel_cb=None):
    """TTS bằng edge-tts với kiểm soát tốc độ / âm lượng / cao độ (cường độ).

    Edge hay trả NoAudioReceived ngẫu nhiên (DRM/mạng) nên thử lại vài lần.
    """
    import asyncio

    import edge_tts

    if progress_cb:
        progress_cb(0.15)

    async def synthesize_with_retry():
        # Retry trong cùng một event loop để khỏi tạo lặp lại loop/socket.
        last = None
        for attempt in range(5):
            if cancel_cb and cancel_cb():
                raise JobCancelled()
            if os.path.exists(out):
                try:
                    os.remove(out)
                except OSError:
                    pass
            try:
                communicate = edge_tts.Communicate(
                    str(text), voice,
                    rate=rate or "+0%",
                    volume=volume or "+0%",
                    pitch=pitch or "+0Hz",
                )
                await communicate.save(str(out))
                if os.path.exists(out) and os.path.getsize(out) > 0:
                    return
                last = RuntimeError("file rỗng")
            except JobCancelled:
                raise
            except Exception as exc:  # noqa: BLE001 — Edge hay lỗi ngẫu nhiên
                last = exc
            await asyncio.sleep(1.0 + attempt)
        raise RuntimeError(
            "Tạo giọng nói thất bại sau 5 lần thử: %s" % last
        )

    asyncio.run(synthesize_with_retry())
    if cancel_cb and cancel_cb():
        raise JobCancelled()
    if not os.path.exists(out) or os.path.getsize(out) == 0:
        raise RuntimeError("Không tạo được file TTS (kiểm tra mạng / text)")
    if progress_cb:
        progress_cb(1.0)
    return out


def tts_offline(text, out, voice="vi-VN-HoaiMyNeural"):
    """Giữ tương thích cũ: TTS bằng edge-tts (giọng Việt tự nhiên)."""
    return tts_speech(text, out, voice=voice)


def prompt_enhance(prompt, style="cinematic"):
    styles = {
        "cinematic": "cinematic lighting, shallow depth of field, 35mm film, dramatic composition",
        "anime": "anime style, vibrant colors, detailed background, studio quality",
        "product": "clean product photography, soft studio lighting, white background, 8k",
        "nature": "national geographic photography, golden hour, ultra detailed landscape",
    }
    return f"{prompt.strip()}, {styles.get(style, styles['cinematic'])}"


# ---------------- dựng video (preview + xuất) ----------------

def probe(path) -> dict:
    """Đọc nhanh thông tin video: thời lượng, kích thước, có audio hay không."""
    info = {
        "duration": 0.0, "width": 0, "height": 0, "has_audio": False,
        "audio_codec": "", "sample_rate": 0, "channels": "",
    }
    try:
        result = subprocess.run(
            [ffmpeg_bin(), "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, errors="replace",
            timeout=30, creationflags=_flags(),
        )
        text = result.stderr
    except Exception:
        return info
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if match:
        hours, minutes, seconds = match.groups()
        info["duration"] = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    match = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text)
    if match:
        info["width"] = int(match.group(1))
        info["height"] = int(match.group(2))
    info["has_audio"] = bool(re.search(r"Stream #\d+:\d+.*?Audio:", text))
    match = re.search(r"Audio:\s*([^,\n]+),[^\n]*?(\d+) Hz,\s*([^,\n]+)", text)
    if match:
        info["audio_codec"] = match.group(1).strip().split()[0]
        info["sample_rate"] = int(match.group(2))
        info["channels"] = match.group(3).strip()
    return info


def parse_srt(path):
    """Trả về [(start, end, text)] từ file SRT (bỏ qua tag HTML)."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n{2,}", text):
        lines = [line.strip() for line in block.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            continue
        index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if index < 0:
            continue
        match = re.match(
            r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)",
            lines[index],
        )
        if not match:
            continue
        parts = [int(value) for value in match.groups()]
        start = parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000
        end = parts[4] * 3600 + parts[5] * 60 + parts[6] + parts[7] / 1000
        body = " ".join(lines[index + 1:]).strip()
        body = re.sub(r"<[^>]+>", "", body)
        if body:
            cues.append((start, end, body))
    return cues


def _filter_path(path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _ff_color(value, opacity=None) -> str:
    text = str(value or "#FFFFFF").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    text = (text[:6] if len(text) >= 6 else text.ljust(6, "0")).upper()
    base = "0x" + text
    if opacity is None:
        return base
    return f"{base}@{max(0.0, min(1.0, float(opacity))):.2f}"


def _font_file(bold=False):
    font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    names = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
    for name in names:
        candidate = font_dir / name
        if candidate.exists():
            return _filter_path(candidate)
    return _filter_path(font_dir / "arial.ttf")


def _atempo(speed: float) -> str:
    parts = []
    value = float(speed)
    while value > 2.0:
        parts.append("atempo=2.0")
        value /= 2.0
    while value < 0.5:
        parts.append("atempo=0.5")
        value /= 0.5
    parts.append(f"atempo={value:.4f}")
    return ",".join(parts)


def render_edit(src, out, edit, progress_cb=None, cancel_cb=None):
    """Dựng video theo đúng các thay đổi đã áp dụng trên preview.

    `edit` gồm: trim, speed, rotate, flip, eq, volume, mute, music,
    subtitles, overlays (text/image với toạ độ chuẩn hoá 0..1), width, height.
    Toạ độ overlay dùng fx/fy là phần dư (giống (W-w)*fx), nên khớp tuyệt đối
    với vị trí kéo trên preview ở mọi độ phân giải xuất.
    """
    import shutil
    import tempfile
    import textwrap

    info = probe(src)
    width = int(edit.get("width") or info.get("width") or 1280)
    height = int(edit.get("height") or info.get("height") or 720)
    width = max(2, width - width % 2)
    height = max(2, height - height % 2)

    trim = edit.get("trim")
    start = 0.0
    length = 0.0
    if trim:
        try:
            start = max(0.0, float(trim[0]))
            length = max(0.0, float(trim[1]) - start)
        except (TypeError, ValueError):
            length = 0.0
    if length <= 0.05:
        trim = None
        start = 0.0
        length = 0.0

    speed = max(0.25, min(4.0, float(edit.get("speed") or 1.0)))

    args = []
    if trim:
        args += ["-ss", f"{start:.3f}", "-t", f"{length:.3f}"]
    args += ["-i", str(src)]

    overlays = []
    for item in edit.get("overlays") or []:
        kind = item.get("kind")
        if kind == "image" and item.get("path") and os.path.exists(item["path"]):
            overlays.append(item)
        elif kind == "text" and str(item.get("text") or "").strip():
            overlays.append(item)

    image_items = [item for item in overlays if item["kind"] == "image"]
    for item in image_items:
        args += ["-i", item["path"]]

    music = edit.get("music") or None
    music_index = None
    duck_index = None
    if music and music.get("path") and os.path.exists(music["path"]):
        music_index = 1 + len(image_items)
        args += ["-stream_loop", "-1", "-i", music["path"]]
    else:
        music = None
    ducking = edit.get("ducking") or None
    if (ducking and ducking.get("path") and os.path.exists(ducking["path"])
            and info.get("has_audio")):
        duck_index = 1 + len(image_items) + (1 if music else 0)
        args += ["-stream_loop", "-1", "-i", ducking["path"]]
    else:
        ducking = None

    temp_dir = tempfile.mkdtemp(prefix="msedit_")
    counter = {"n": 0}

    def text_file(text):
        path = Path(temp_dir) / f"t{counter['n']}.txt"
        counter["n"] += 1
        path.write_text(str(text), encoding="utf-8")
        return _filter_path(path)

    def font_file(bold=False):
        font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        names = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
        for name in names:
            candidate = font_dir / name
            if candidate.exists():
                return _filter_path(candidate)
        return _filter_path(font_dir / "arial.ttf")

    try:
        base = []
        if abs(speed - 1.0) > 0.001:
            base.append(f"setpts={1.0 / speed:.6f}*PTS")
        rotate = int(edit.get("rotate") or 0)
        if rotate == 90:
            base.append("transpose=1")
        elif rotate == 180:
            base.append("transpose=2,transpose=2")
        elif rotate == 270:
            base.append("transpose=2")
        flip = edit.get("flip")
        if flip == "h":
            base.append("hflip")
        elif flip == "v":
            base.append("vflip")

        source_w = info.get("width") or width
        source_h = info.get("height") or height
        if rotate in (90, 270):
            source_w, source_h = source_h, source_w
        fit = min(width / max(1, source_w), height / max(1, source_h))
        content_w = max(2, int(round(source_w * fit)))
        content_h = max(2, int(round(source_h * fit)))
        content_x = (width - content_w) // 2
        content_y = (height - content_h) // 2

        base.append(f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos")
        base.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
        base.append("setsar=1")

        eq = edit.get("eq") or {}
        brightness = float(eq.get("brightness") or 0.0)
        contrast = float(eq.get("contrast") or 1.0)
        saturation = float(eq.get("saturation") or 1.0)
        if (abs(brightness) > 0.001 or abs(contrast - 1.0) > 0.001
                or abs(saturation - 1.0) > 0.001):
            base.append(
                f"eq=brightness={brightness:.3f}:contrast={contrast:.3f}:"
                f"saturation={saturation:.3f}"
            )
        chroma = edit.get("chroma")
        if chroma and chroma.get("enabled"):
            color = str(chroma.get("color") or "#00FF00").lstrip("#")
            similarity = max(0.01, min(1.0, float(chroma.get("similarity") or 0.2)))
            blend = max(0.0, min(1.0, float(chroma.get("blend") or 0.05)))
            base.append(f"colorkey=0x{color.upper()}:{similarity:.3f}:{blend:.3f}")
        lut = edit.get("lut")
        if lut and os.path.exists(lut):
            base.append(f"lut3d=file='{_filter_path(lut)}'")

        subs = edit.get("subtitles") or None
        if subs and subs.get("path") and os.path.exists(subs["path"]):
            size_px = max(10, int(round(float(subs.get("size") or 44) * content_h / 1080)))
            color = _ff_color(subs.get("color") or "#FFFFFF")
            margin = max(6, int(round(content_h * 0.05)))
            try:
                cues = parse_srt(subs["path"])
            except Exception:
                cues = []
            for begin, end, body in cues[:400]:
                wrapped = textwrap.fill(body, 42)
                base.append(
                    "drawtext=fontfile='%s':textfile='%s':fontsize=%d:fontcolor=%s:"
                    "borderw=2:bordercolor=0x000000@0.65:line_spacing=6:"
                    "x=%d+(%d-text_w)/2:y=%d+%d-text_h-%d:"
                    "enable='between(t,%.3f,%.3f)'"
                    % (font_file(True), text_file(wrapped), size_px, color,
                       content_x, content_w, content_y, content_h, margin, begin, end)
                )

        filters = ["[0:v]" + ",".join(base) + "[vbase]"]
        current = "[vbase]"
        label = 0
        image_cursor = 0
        for item in overlays:
            label += 1
            fx = max(0.0, min(1.0, float(item.get("fx") or 0.0)))
            fy = max(0.0, min(1.0, float(item.get("fy") or 0.0)))
            opacity = float(item.get("opacity") if item.get("opacity") is not None else 1.0)
            opacity = max(0.0, min(1.0, opacity))
            if item["kind"] == "text":
                size_rel = max(0.01, min(0.4, float(item.get("size") or 0.05)))
                fontsize = max(8, int(round(size_rel * content_h)))
                color = _ff_color(item.get("color") or "#FFFFFF", opacity)
                filters.append(
                    "%sdrawtext=fontfile='%s':textfile='%s':fontsize=%d:fontcolor=%s:"
                    "x=%d+(%d-text_w)*%.4f:y=%d+(%d-text_h)*%.4f[v%d]"
                    % (current, font_file(bool(item.get("bold"))), text_file(item.get("text") or ""),
                       fontsize, color, content_x, content_w, fx,
                       content_y, content_h, fy, label)
                )
            else:
                scale_rel = max(0.02, min(0.95, float(item.get("scale") or 0.18)))
                overlay_width = max(8, int(round(scale_rel * content_w)))
                src_index = 1 + image_cursor
                image_cursor += 1
                chain = f"[{src_index}:v]scale={overlay_width}:-1:flags=lanczos,format=rgba"
                if opacity < 0.999:
                    chain += f",colorchannelmixer=aa={opacity:.3f}"
                filters.append(chain + f"[ov{label}]")
                filters.append(
                    "%s[ov%d]overlay=x=%d+(%d-w)*%.4f:y=%d+(%d-h)*%.4f:format=auto[v%d]"
                    % (current, label, content_x, content_w, fx,
                       content_y, content_h, fy, label)
                )
            current = f"[v{label}]"

        filters.append(f"{current}format=yuv420p[vout]")

        audio_label = None
        volume = float(edit.get("volume") if edit.get("volume") is not None else 1.0)
        volume = max(0.0, min(3.0, volume))
        muted = bool(edit.get("mute"))
        if info.get("has_audio"):
            parts = []
            if muted:
                parts.append("volume=0")
            elif abs(volume - 1.0) > 0.001:
                parts.append(f"volume={volume:.3f}")
            if abs(speed - 1.0) > 0.001:
                parts.append(_atempo(speed))
            filters.append("[0:a]" + (",".join(parts) or "anull") + "[a0]")
            current_audio = "[a0]"
            if ducking:
                threshold = max(0.001, min(0.5, float(ducking.get("threshold") or 0.05)))
                ratio = max(1.0, min(20.0, float(ducking.get("ratio") or 4.0)))
                filters.append(f"[{duck_index}:a]anull[side]")
                filters.append(
                    f"{current_audio}[side]sidechaincompress=threshold={threshold:.3f}:"
                    f"ratio={ratio:.1f}:attack=200:release=1000[aduck]"
                )
                current_audio = "[aduck]"
            if music:
                music_volume = float(music.get("volume") if music.get("volume") is not None else 0.35)
                music_volume = max(0.0, min(2.0, music_volume))
                filters.append(f"[{music_index}:a]volume={music_volume:.3f}[am]")
                filters.append(
                    f"{current_audio}[am]amix=inputs=2:duration=first:"
                    "dropout_transition=0:normalize=0[aout]"
                )
                audio_label = "[aout]"
            else:
                audio_label = current_audio
        elif music:
            music_volume = float(music.get("volume") if music.get("volume") is not None else 0.35)
            music_volume = max(0.0, min(2.0, music_volume))
            filters.append(f"[{music_index}:a]volume={music_volume:.3f}[aout]")
            audio_label = "[aout]"

        args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
        if audio_label:
            args += ["-map", audio_label, "-c:a", "aac", "-b:a", "192k"]
        else:
            args += ["-an"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-pix_fmt", "yuv420p"]
        if music or ducking:
            args += ["-shortest"]
        args += ["-movflags", "+faststart", str(out)]

        duration = ((length if trim else info.get("duration") or 0.0) / speed)
        run_ffmpeg(args, duration, progress_cb, cancel_cb)
        return str(out)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ---------------- dựng ảnh ----------------

def image_size(path) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return image.width, image.height


def _image_font(size, bold=False):
    from PIL import ImageFont

    font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    name = "segoeuib.ttf" if bold else "segoeui.ttf"
    candidate = font_dir / name
    if not candidate.exists():
        candidate = font_dir / "arial.ttf"
    return ImageFont.truetype(str(candidate), max(8, int(size)))


def render_image(src, out, edit, progress_cb=None, cancel_cb=None):
    """Áp dụng toàn bộ tool ảnh rồi lưu theo định dạng đầu ra."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

    with Image.open(src) as original:
        image = original.convert("RGBA")

    crop = edit.get("crop")
    if crop:
        try:
            left, top, right, bottom = [int(float(value)) for value in crop]
        except (TypeError, ValueError):
            crop = None
        if crop and right > left and bottom > top:
            image = image.crop((left, top, right, bottom))

    rotate = int(edit.get("rotate") or 0)
    if rotate:
        image = image.rotate(-rotate, expand=True)
    flip = edit.get("flip")
    if flip == "h":
        image = ImageOps.mirror(image)
    elif flip == "v":
        image = ImageOps.flip(image)

    width = int(edit.get("width") or 0)
    height = int(edit.get("height") or 0)
    if width > 0 and height > 0:
        if edit.get("keep_aspect", True):
            image.thumbnail((width, height), Image.LANCZOS)
        else:
            image = image.resize((width, height), Image.LANCZOS)

    adjust = edit.get("adjust") or {}
    if adjust:
        brightness = float(adjust.get("brightness") or 1.0)
        contrast = float(adjust.get("contrast") or 1.0)
        saturation = float(adjust.get("saturation") or 1.0)
        sharpness = float(adjust.get("sharpness") or 1.0)
        if abs(brightness - 1.0) > 0.001:
            image = ImageEnhance.Brightness(image).enhance(brightness)
        if abs(contrast - 1.0) > 0.001:
            image = ImageEnhance.Contrast(image).enhance(contrast)
        if abs(saturation - 1.0) > 0.001:
            image = ImageEnhance.Color(image).enhance(saturation)
        if abs(sharpness - 1.0) > 0.001:
            image = ImageEnhance.Sharpness(image).enhance(sharpness)

    preset = edit.get("filter")
    if preset and preset != "none":
        if preset == "grayscale":
            image = ImageOps.grayscale(image).convert("RGBA")
        elif preset == "sepia":
            gray = ImageOps.grayscale(image).convert("RGB")
            sepia = Image.new("RGB", gray.size, (112, 66, 20))
            image = Image.blend(gray, sepia, 0.35).convert("RGBA")
        elif preset == "sketch":
            image = ImageOps.grayscale(image).filter(ImageFilter.FIND_EDGES).convert("RGBA")
        elif preset == "emboss":
            image = image.filter(ImageFilter.EMBOSS)
        elif preset == "blur":
            image = image.filter(ImageFilter.GaussianBlur(3))
        elif preset == "posterize":
            image = image.filter(ImageFilter.POSTERIZE)

    if edit.get("auto_level"):
        image = ImageOps.autocontrast(image.convert("RGB")).convert("RGBA")

    overlays = edit.get("overlays") or []
    if overlays:
        layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        for item in overlays:
            fx = max(0.0, min(1.0, float(item.get("fx") or 0.0)))
            fy = max(0.0, min(1.0, float(item.get("fy") or 0.0)))
            opacity = max(0.0, min(1.0, float(item.get("opacity") if item.get("opacity") is not None else 1.0)))
            if item.get("kind") == "text":
                text = str(item.get("text") or "")
                if not text.strip():
                    continue
                size_rel = max(0.01, min(0.4, float(item.get("size") or 0.05)))
                font = _image_font(max(8, round(size_rel * image.height)),
                                   bool(item.get("bold")))
                color = str(item.get("color") or "#FFFFFF").lstrip("#")
                if len(color) == 3:
                    color = "".join(char * 2 for char in color)
                color = (color + "000000")[:6]
                rgba = (int(color[0:2], 16), int(color[2:4], 16),
                        int(color[4:6], 16), int(round(opacity * 255)))
                box = draw.textbbox((0, 0), text, font=font)
                text_w = box[2] - box[0]
                text_h = box[3] - box[1]
                x = int((image.width - text_w) * fx - box[0])
                y = int((image.height - text_h) * fy - box[1])
                draw.text((x, y), text, font=font, fill=rgba)
            elif item.get("kind") == "image" and item.get("path") and os.path.exists(item["path"]):
                with Image.open(item["path"]) as logo_source:
                    logo = logo_source.convert("RGBA")
                scale_rel = max(0.02, min(0.95, float(item.get("scale") or 0.18)))
                out_w = max(8, int(round(scale_rel * image.width)))
                out_h = max(8, int(round(logo.height * out_w / max(1, logo.width))))
                logo = logo.resize((out_w, out_h), Image.LANCZOS)
                shape = item.get("shape") or "none"
                if shape != "none":
                    logo.putalpha(_shape_mask((out_w, out_h), shape))
                if opacity < 0.999:
                    alpha = logo.getchannel("A").point(lambda value: int(value * opacity))
                    logo.putalpha(alpha)
                x = int(round((image.width - out_w) * fx))
                y = int(round((image.height - out_h) * fy))
                layer.alpha_composite(logo, (x, y))
        image = Image.alpha_composite(image, layer)

    extension = Path(out).suffix.lower()
    quality = max(1, min(100, int(edit.get("quality") or 92)))
    if extension == ".jpg" or extension == ".jpeg":
        image.convert("RGB").save(out, format="JPEG", quality=quality)
    elif extension == ".webp":
        image.save(out, format="WEBP", quality=quality)
    elif extension == ".bmp":
        image.convert("RGB").save(out, format="BMP")
    else:
        image.save(out, format="PNG")
    return str(out)


EFFECT_KINDS = (
    "rain", "snow", "smoke", "petals", "dust", "leaves",
    "visualizer", "visualizer_wave", "visualizer_circle",
    "visualizer_rainbow", "visualizer_3d", "visualizer_3d_cylinder",
    "visualizer_3d_tunnel", "visualizer_particles", "visualizer_lines",
)


def generate_effect_frames(kind, folder, fps=12, duration=4, width=640, height=360,
                           intensity=1.0, speed=1.0, peaks=None):
    """Tạo chuỗi PNG RGBA cho lớp phủ động (mưa/tuyết/khói/hoa/visualizer...)."""
    import math
    import random
    from PIL import Image, ImageDraw, ImageFilter

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(fps * duration))
    dt = 1.0 / float(fps)
    rng = random.Random(7)
    opacity = max(0.05, min(1.0, float(intensity)))
    motion = max(0.2, min(3.0, float(speed)))

    def scaled_alpha(sprite, factor):
        copy = sprite.copy()
        copy.putalpha(copy.getchannel("A").point(lambda value: int(value * factor)))
        return copy

    petal = Image.new("RGBA", (20, 28), (0, 0, 0, 0))
    draw_petal = ImageDraw.Draw(petal)
    draw_petal.ellipse([3, 2, 17, 26], fill=(255, 150, 190, 230))
    draw_petal.line((10, 4, 10, 24), fill=(255, 215, 230, 170), width=1)
    petals = [scaled_alpha(petal.rotate(angle, expand=True), opacity)
              for angle in range(0, 360, 20)]

    leaf = Image.new("RGBA", (22, 16), (0, 0, 0, 0))
    draw_leaf = ImageDraw.Draw(leaf)
    draw_leaf.ellipse([2, 3, 20, 13], fill=(120, 200, 90, 225))
    draw_leaf.line((3, 8, 19, 8), fill=(60, 130, 50, 200), width=1)
    leaves = [scaled_alpha(leaf.rotate(angle, expand=True), opacity)
              for angle in range(0, 360, 20)]

    smoke = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    draw_smoke = ImageDraw.Draw(smoke)
    for radius in range(76, 0, -2):
        draw_smoke.ellipse(
            [80 - radius, 80 - radius, 80 + radius, 80 + radius],
            fill=(195, 205, 225, 4),
        )
    smoke = smoke.filter(ImageFilter.GaussianBlur(9))

    counts = {
        "rain": 150, "snow": 100, "petals": 55,
        "dust": 90, "leaves": 45, "smoke": 8, "visualizer": 48,
    }
    particles = []
    for index in range(counts.get(kind, 60)):
        particles.append({
            "x": rng.uniform(0, width),
            "y": rng.uniform(-height, height),
            "r": rng.uniform(1.2, 4.2),
            "length": rng.uniform(12, 34),
            "speed": rng.uniform(500, 1050) if kind == "rain" else rng.uniform(35, 120),
            "phase": rng.uniform(0, 6.28),
            "angle": rng.randrange(18),
            "spin": rng.uniform(20, 90),
            "scale": rng.uniform(0.7, 1.4),
        })

    for frame in range(frames):
        time = frame * dt
        layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)

        if kind == "rain":
            for particle in particles:
                particle["y"] += particle["speed"] * motion * dt
                particle["x"] -= 55 * motion * dt
                if particle["y"] > height + 40 or particle["x"] < -20:
                    particle["y"] = rng.uniform(-height * 0.5, -10)
                    particle["x"] = rng.uniform(0, width + 60)
                draw.line(
                    [int(particle["x"]), int(particle["y"]),
                     int(particle["x"] - 4), int(particle["y"] + particle["length"])],
                    fill=(205, 235, 255, int(165 * opacity)), width=1,
                )
        elif kind == "snow":
            for particle in particles:
                particle["y"] += particle["speed"] * motion * dt
                x = particle["x"] + math.sin(time * 1.4 + particle["phase"]) * 12
                if particle["y"] > height + 12:
                    particle["y"] = -12
                    particle["x"] = rng.uniform(0, width)
                r = particle["r"]
                draw.ellipse([int(x - r), int(particle["y"] - r),
                              int(x + r), int(particle["y"] + r)],
                             fill=(255, 255, 255, int(220 * opacity)))
        elif kind == "dust":
            for particle in particles:
                particle["y"] -= particle["speed"] * motion * dt
                x = particle["x"] + math.sin(time * 0.8 + particle["phase"]) * 8
                if particle["y"] < -10:
                    particle["y"] = height + 10
                r = particle["r"] * 0.6
                draw.ellipse([int(x - r), int(particle["y"] - r),
                              int(x + r), int(particle["y"] + r)],
                             fill=(255, 245, 210, int(150 * opacity)))
        elif kind in ("petals", "leaves"):
            sprites = petals if kind == "petals" else leaves
            for particle in particles:
                particle["y"] += particle["speed"] * motion * dt
                particle["angle"] = (particle["angle"] + int(particle["spin"] * dt)) % 18
                x = particle["x"] + math.sin(time * 1.2 + particle["phase"]) * 18
                if particle["y"] > height + 30:
                    particle["y"] = -30
                    particle["x"] = rng.uniform(0, width)
                sprite = sprites[particle["angle"]]
                if particle["scale"] != 1:
                    sprite = sprite.resize(
                        (max(4, int(sprite.width * particle["scale"])),
                         max(4, int(sprite.height * particle["scale"])))
                    )
                layer.alpha_composite(sprite, (int(x), int(particle["y"])))
        elif kind == "smoke":
            for particle in particles:
                particle["y"] -= particle["speed"] * 0.35 * motion * dt
                x = particle["x"] + math.sin(time * 0.6 + particle["phase"]) * 26
                if particle["y"] < -180:
                    particle["y"] = height + 80
                    particle["x"] = rng.uniform(0, width)
                size = int(150 * particle["scale"] * (1 + (frame % 48) / 100.0))
                sprite = smoke.resize((max(40, size), max(40, size)))
                layer.alpha_composite(sprite, (int(x - size / 2), int(particle["y"] - size / 2)))
        elif kind.startswith("visualizer"):
            import colorsys

            def bar_value(index, multiplier=3):
                if peaks:
                    peak_index = (
                        int((frame / frames) * len(peaks)) + index * multiplier
                    ) % len(peaks)
                    value = peaks[peak_index]
                else:
                    value = (0.35 + 0.3 * math.sin(time * 3 + index * 0.4)
                             + 0.2 * math.sin(time * 7 + index))
                return max(0.03, min(1.0, value))

            def rainbow_color(index, total, alpha=225):
                red, green, blue = colorsys.hsv_to_rgb(
                    (index / max(1, total)) % 1.0, 0.85, 1.0
                )
                return (int(red * 255), int(green * 255), int(blue * 255), alpha)

            bars = 48
            bar_width = width / bars

            if kind == "visualizer":
                for index in range(bars):
                    value = bar_value(index)
                    bar_height = max(4, int(value * height * 0.55 * opacity))
                    x0 = int(index * bar_width)
                    x1 = int((index + 1) * bar_width) - 2
                    color = (
                        int(34 + (244 - 34) * index / bars),
                        int(211 + (114 - 211) * index / bars),
                        int(238 + (182 - 238) * index / bars),
                        225,
                    )
                    draw.rounded_rectangle(
                        [x0, height - bar_height, x1, height], radius=3, fill=color
                    )
                    glow = min(26, max(3, bar_height // 4))
                    draw.rectangle([x0, height - glow, x1, height],
                                   fill=(*color[:3], 55))

            elif kind == "visualizer_wave":
                points = []
                mirrored = []
                for x in range(0, width, 2):
                    value = bar_value(int(x / max(1, bar_width)), 1)
                    offset = math.sin(x * 0.055 + time * 4) * value * height * 0.16 * opacity
                    y = height * 0.5 + offset
                    points.append((x, int(max(0, min(height, y)))))
                    mirrored.append((x, int(max(0, min(height, height - y)))))
                draw.line(points, fill=(34, 211, 238, 235), width=3)
                draw.line(mirrored, fill=(244, 114, 182, 175), width=2)
                draw.line([(x, int(height * 0.5)) for x in range(0, width, 6)],
                          fill=(60, 95, 125, 80), width=1)

            elif kind == "visualizer_circle":
                cx, cy = width / 2, height / 2
                base = min(width, height) * 0.20
                segments = 64
                for index in range(segments):
                    angle = (index / segments) * math.tau - math.pi / 2
                    value = bar_value(index, 2)
                    inner = base
                    outer = base + value * min(width, height) * 0.24 * opacity
                    x0 = int(cx + math.cos(angle) * inner)
                    y0 = int(cy + math.sin(angle) * inner)
                    x1 = int(cx + math.cos(angle) * outer)
                    y1 = int(cy + math.sin(angle) * outer)
                    draw.line([(x0, y0), (x1, y1)],
                              fill=rainbow_color(index, segments), width=3)
                draw.ellipse([cx - base - 2, cy - base - 2, cx + base + 2, cy + base + 2],
                             outline=(255, 255, 255, 70), width=2)

            elif kind == "visualizer_rainbow":
                for index in range(bars):
                    value = bar_value(index)
                    bar_height = max(4, int(value * height * 0.45 * opacity))
                    x0 = int(index * bar_width)
                    x1 = int((index + 1) * bar_width) - 2
                    color = rainbow_color(index, bars)
                    draw.rounded_rectangle(
                        [x0, height - bar_height, x1, height], radius=3, fill=color
                    )
                    top = max(4, int(bar_height * 0.45))
                    draw.rounded_rectangle([x0, 0, x1, top], radius=3,
                                           fill=(*color[:3], 120))
                    glow = min(26, max(3, bar_height // 4))
                    draw.rectangle([x0, height - glow, x1, height],
                                   fill=(*color[:3], 55))

            elif kind == "visualizer_3d":
                ground = int(height * 0.82)
                vanishing = (width // 2, int(height * 0.34))
                for step in range(9):
                    x = int(width * step / 8)
                    draw.line([(x, height), vanishing], fill=(40, 90, 120, 70), width=1)
                for step in range(1, 7):
                    y = int(ground + (height - ground) * (step / 7) ** 1.6)
                    draw.line([(0, y), (width, y)], fill=(40, 90, 120, 60), width=1)
                for index in range(bars):
                    value = bar_value(index)
                    bar_height = max(6, int(value * height * 0.42 * opacity))
                    x0 = int(index * bar_width + 1)
                    bw = max(3, int(bar_width * 0.72))
                    depth = max(2, int(bar_width * 0.35))
                    color = rainbow_color(index, bars, 230)
                    top = (*[min(255, channel + 40) for channel in color[:3]], 230)
                    side = (*[max(0, channel - 70) for channel in color[:3]], 230)
                    draw.polygon(
                        [(x0, ground - bar_height),
                         (x0 + depth, ground - bar_height - depth // 2),
                         (x0 + bw + depth, ground - bar_height - depth // 2),
                         (x0 + bw, ground - bar_height)], fill=top,
                    )
                    draw.polygon(
                        [(x0 + bw, ground - bar_height),
                         (x0 + bw + depth, ground - bar_height - depth // 2),
                         (x0 + bw + depth, ground - depth // 2),
                         (x0 + bw, ground)], fill=side,
                    )
                    draw.rectangle(
                        [x0, ground - bar_height, x0 + bw, ground], fill=color
                    )

            elif kind == "visualizer_3d_cylinder":
                cx, cy = width / 2, height * 0.58
                base = min(width, height) * 0.30
                segments = 48
                order = list(range(segments // 2, segments)) + list(range(segments // 2))
                for index in order:
                    angle = (index / segments) * math.tau - math.pi / 2
                    value = bar_value(index, 2)
                    length = max(4, int(value * min(width, height) * 0.24 * opacity))
                    x0 = int(cx + math.cos(angle) * base)
                    y0 = int(cy + math.sin(angle) * base * 0.45)
                    x1 = int(cx + math.cos(angle) * (base + length))
                    y1 = int(cy + math.sin(angle) * (base + length) * 0.45)
                    color = rainbow_color(index, segments, 235)
                    draw.line([(x0, y0), (x1, y1)], fill=color,
                              width=max(2, int(bar_width / 3)))
                    draw.ellipse([x1 - 3, y1 - 3, x1 + 3, y1 + 3],
                                 fill=(*color[:3], 240))
                draw.ellipse([cx - base, cy - base * 0.45, cx + base, cy + base * 0.45],
                             outline=(60, 110, 150, 120), width=2)

            elif kind == "visualizer_3d_tunnel":
                cx, cy = width / 2, height / 2
                max_radius = min(width, height) * 0.48
                rings = 9
                for ring in range(rings):
                    value = bar_value(ring * 5, 4)
                    radius = (max_radius * (1 - ring / (rings + 1))
                              * (1 + value * 0.12 * opacity))
                    ring_y = radius * 0.62
                    color = rainbow_color(ring, rings, 200)
                    draw.ellipse([cx - radius, cy - ring_y, cx + radius, cy + ring_y],
                                 outline=color, width=2)
                    if ring < rings - 1:
                        next_radius = max_radius * (1 - (ring + 1) / (rings + 1))
                        for spoke in range(0, 32, 2):
                            angle = spoke / 32 * math.tau + time * 0.3
                            x0 = int(cx + math.cos(angle) * radius)
                            y0 = int(cy + math.sin(angle) * ring_y)
                            x1 = int(cx + math.cos(angle) * next_radius)
                            y1 = int(cy + math.sin(angle) * next_radius * 0.62)
                            draw.line([(x0, y0), (x1, y1)],
                                      fill=(*color[:3], 90), width=1)

            elif kind == "visualizer_particles":
                cx, cy = width / 2, height * 0.68
                span = max(width, height) * 0.45
                for index in range(90):
                    value = bar_value(index % bars, 1)
                    angle = (index / 90) * math.tau + time * 0.4
                    distance = ((time * (60 + value * 160) * motion
                                 + index * 7) % span)
                    x = cx + math.cos(angle) * distance
                    y = cy - distance * 0.35 + math.sin(angle) * distance * 0.25
                    radius = max(1, int((1 - distance / span) * 6 * opacity))
                    color = rainbow_color(index, 90, 220)
                    draw.ellipse([int(x - radius), int(y - radius),
                                  int(x + radius), int(y + radius)], fill=color)

            else:  # visualizer_lines
                for index in range(bars):
                    value = bar_value(index)
                    bar_height = max(4, int(value * height * 0.70 * opacity))
                    x0 = int(index * bar_width + bar_width * 0.4)
                    color = rainbow_color(index, bars, 210)
                    draw.line([(x0, height), (x0, height - bar_height)],
                              fill=color, width=2)
                    draw.line([(x0, 0), (x0, min(height, bar_height // 2))],
                              fill=(*color[:3], 110), width=1)

        layer.save(folder / f"e_{frame:04d}.png")

    return frames


OVERLAY_SHAPES = ("none", "circle", "rounded", "square", "diamond", "triangle", "hexagon", "star")
OVERLAY_MOTIONS = ("none", "spin", "spin_reverse", "sway", "tilt", "wobble", "pulse")


def _shape_mask(size, shape):
    from PIL import Image, ImageDraw

    width, height = size
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    if shape in ("circle", "ellipse"):
        draw.ellipse([0, 0, width - 1, height - 1], fill=255)
    elif shape == "rounded":
        radius = max(4, min(width, height) // 5)
        draw.rounded_rectangle([0, 0, width - 1, height - 1], radius=radius, fill=255)
    elif shape == "diamond":
        draw.polygon([(width // 2, 0), (width - 1, height // 2),
                      (width // 2, height - 1), (0, height // 2)], fill=255)
    elif shape == "triangle":
        draw.polygon([(width // 2, 0), (width - 1, height - 1), (0, height - 1)], fill=255)
    elif shape == "hexagon":
        draw.polygon([
            (int(width / 2 + width / 2 * math.cos(math.radians(60 * index))),
             int(height / 2 + height / 2 * math.sin(math.radians(60 * index))))
            for index in range(6)
        ], fill=255)
    elif shape == "star":
        points = []
        for index in range(10):
            angle = math.radians(-90 + 36 * index)
            factor = 0.5 if index % 2 == 0 else 0.22
            points.append((
                int(width / 2 + width * factor * math.cos(angle)),
                int(height / 2 + height * factor * math.sin(angle)),
            ))
        draw.polygon(points, fill=255)
    else:
        draw.rectangle([0, 0, width - 1, height - 1], fill=255)
    return mask


def generate_overlay_frames(item, folder, width, height, fps=12, duration=4):
    """Tạo frame RGBA cho 1 lớp chữ/logo có hình dạng + hiệu ứng xoay."""
    from PIL import Image, ImageDraw

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(fps * duration))
    fx = max(0.0, min(1.0, float(item.get("fx") or 0.0)))
    fy = max(0.0, min(1.0, float(item.get("fy") or 0.0)))
    opacity = max(0.0, min(1.0, float(item.get("opacity") if item.get("opacity") is not None else 1.0)))
    motion = item.get("motion") or "none"
    speed = max(0.2, float(item.get("speed") or 1.0))

    if item.get("kind") == "image":
        with Image.open(item["path"]) as source:
            sprite = source.convert("RGBA")
        scale_rel = max(0.02, min(0.95, float(item.get("scale") or 0.18)))
        out_w = max(8, int(round(scale_rel * width)))
        out_h = max(8, int(round(sprite.height * out_w / max(1, sprite.width))))
        sprite = sprite.resize((out_w, out_h), Image.LANCZOS)
        shape = item.get("shape") or "circle"
        if shape != "none":
            sprite.putalpha(_shape_mask((out_w, out_h), shape))
    else:
        text = str(item.get("text") or "")
        size_rel = max(0.01, min(0.4, float(item.get("size") or 0.05)))
        font = _image_font(max(8, int(round(size_rel * height))), bool(item.get("bold")))
        color = str(item.get("color") or "#FFFFFF").lstrip("#")
        if len(color) == 3:
            color = "".join(char * 2 for char in color)
        color = (color + "000000")[:6]
        rgba = (int(color[0:2], 16), int(color[2:4], 16),
                int(color[4:6], 16), 255)
        probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        probe_draw = ImageDraw.Draw(probe)
        box = probe_draw.textbbox((0, 0), text, font=font)
        out_w = max(8, box[2] - box[0] + 4)
        out_h = max(8, box[3] - box[1] + 4)
        sprite = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        ImageDraw.Draw(sprite).text((2 - box[0], 2 - box[1]), text, font=font, fill=rgba)
        shape = "none"

    keyframes = sorted(
        item.get("keyframes") or [], key=lambda entry: float(entry.get("t", 0))
    )

    def interpolate(name, default):
        if not keyframes:
            return float(default)
        time = frame / float(fps)
        if time <= float(keyframes[0].get("t", 0)):
            return float(keyframes[0].get(name, default))
        if time >= float(keyframes[-1].get("t", 0)):
            return float(keyframes[-1].get(name, default))
        for first, second in zip(keyframes, keyframes[1:]):
            t0 = float(first.get("t", 0))
            t1 = float(second.get("t", 0))
            if t0 <= time <= t1:
                a = float(first.get(name, default))
                b = float(second.get(name, default))
                return a + (b - a) * (time - t0) / max(0.0001, t1 - t0)
        return float(default)

    for frame in range(frames):
        time = frame / float(fps)
        angle = float(interpolate("angle", 0.0))
        scale = float(interpolate("scale", 1.0))
        if not keyframes:
            if motion == "spin":
                angle = (time * 110 * speed) % 360
            elif motion == "spin_reverse":
                angle = -(time * 110 * speed) % 360
            elif motion == "sway":
                angle = 14 * math.sin(time * 2 * speed)
            elif motion == "tilt":
                angle = min(45.0, time * 12 * speed)
            elif motion == "wobble":
                angle = 9 * math.sin(time * 6 * speed)
            elif motion == "pulse":
                scale = 1 + 0.09 * math.sin(time * 4 * speed)
        frame_opacity = float(interpolate("opacity", opacity))
        frame_fx = float(interpolate("fx", fx))
        frame_fy = float(interpolate("fy", fy))

        frame_image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        current = sprite.copy()
        if abs(scale - 1.0) > 0.001:
            current = current.resize(
                (max(4, int(current.width * scale)), max(4, int(current.height * scale))),
                Image.LANCZOS,
            )
        if angle:
            current = current.rotate(angle, expand=True, resample=Image.BICUBIC)
        if frame_opacity < 0.999:
            current.putalpha(current.getchannel("A").point(
                lambda value: int(value * frame_opacity)
            ))
        base_x = (width - current.width) * frame_fx + current.width / 2
        base_y = (height - current.height) * frame_fy + current.height / 2
        frame_image.alpha_composite(current, (int(base_x - current.width / 2),
                                              int(base_y - current.height / 2)))
        frame_image.save(folder / f"o_{frame:04d}.png")

    return frames


def render_timeline(clips, out, edit, progress_cb=None, cancel_cb=None):
    """Dựng video từ nhiều clip có transition + overlay + nhạc."""
    import shutil
    import tempfile

    clips = [item for item in clips if item and os.path.exists(item.get("path", ""))]
    if not clips:
        raise RuntimeError("Timeline chưa có clip nào.")

    width = int(edit.get("width") or 1280)
    height = int(edit.get("height") or 720)
    width = max(2, width - width % 2)
    height = max(2, height - height % 2)
    fps = max(1, min(60, int(edit.get("fps") or 24)))
    transition = edit.get("transition") or "fade"
    transition_duration = max(0.1, min(3.0, float(edit.get("transition_duration") or 0.4)))

    durations = []
    for clip in clips:
        try:
            start = max(0.0, float(clip.get("start") or 0))
            duration = max(0.2, float(clip.get("duration") or 1.0))
        except (TypeError, ValueError):
            start, duration = 0.0, 1.0
        durations.append(duration)
        clip["start"] = start
        clip["duration"] = duration
    total_duration = sum(durations) - transition_duration * (len(clips) - 1)

    temp_dir = tempfile.mkdtemp(prefix="mstimeline_")
    counter = {"n": 0}

    def text_file(text):
        path = Path(temp_dir) / f"t{counter['n']}.txt"
        counter["n"] += 1
        path.write_text(str(text), encoding="utf-8")
        return _filter_path(path)

    try:
        args = []
        for clip in clips:
            args += ["-ss", f"{clip['start']:.3f}", "-t", f"{clip['duration']:.3f}",
                     "-i", clip["path"]]

        overlays = []
        for item in edit.get("overlays") or []:
            if item.get("hidden"):
                continue
            if item.get("kind") == "text" and str(item.get("text") or "").strip():
                overlays.append(item)
            elif item.get("kind") == "image" and item.get("path") and os.path.exists(item["path"]):
                overlays.append(item)

        animated = []
        for item in overlays:
            needs_shape = item["kind"] == "image" and (item.get("shape") or "circle") != "none"
            needs_motion = (item.get("motion") or "none") != "none"
            if not needs_shape and not needs_motion:
                continue
            folder = Path(temp_dir) / f"ov{len(animated)}"
            generate_overlay_frames(item, str(folder), width, height, fps=12, duration=4)
            video = Path(temp_dir) / f"ov{len(animated)}.mkv"
            subprocess.run(
                [ffmpeg_bin(), "-y", "-loglevel", "error", "-framerate", "12",
                 "-i", str(folder / "o_%04d.png"), "-c:v", "ffv1",
                 "-pix_fmt", "rgba", str(video)],
                capture_output=True, timeout=600, creationflags=_flags(),
            )
            if video.exists():
                animated.append((item, video))

        animated_ids = {id(item) for item, _video in animated}
        plain_images = [
            item for item in overlays
            if item["kind"] == "image" and id(item) not in animated_ids
        ]
        next_input = len(clips)
        for item in plain_images:
            args += ["-i", item["path"]]
            next_input += 1

        music = edit.get("music") or None
        music_index = None
        if music and music.get("path") and os.path.exists(music["path"]):
            music_index = next_input
            next_input += 1
            args += ["-stream_loop", "-1", "-i", music["path"]]
        else:
            music = None

        animated_indices = {}
        for item, video in animated:
            animated_indices[id(item)] = next_input
            next_input += 1
            args += ["-stream_loop", "-1", "-i", str(video)]

        filters = []
        for index in range(len(clips)):
            filters.append(
                f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},setsar=1,"
                f"format=yuv420p[c{index}]"
            )
        current = "[c0]"
        offset = 0.0
        for index in range(1, len(clips)):
            offset += durations[index - 1] - transition_duration
            filters.append(
                f"{current}[c{index}]xfade=transition={transition}:"
                f"duration={transition_duration:.3f}:offset={max(0.0, offset):.3f}[x{index}]"
            )
            current = f"[x{index}]"

        image_cursor = len(clips)
        label = 0
        for item in overlays:
            label += 1
            if id(item) in animated_indices:
                filters.append(f"[{animated_indices[id(item)]}:v]format=rgba[ov{label}]")
                filters.append(
                    f"{current}[ov{label}]overlay=0:0:format=auto[v{label}]"
                )
                current = f"[v{label}]"
                continue
            fx = max(0.0, min(1.0, float(item.get("fx") or 0.0)))
            fy = max(0.0, min(1.0, float(item.get("fy") or 0.0)))
            opacity = max(0.0, min(1.0,
                float(item.get("opacity") if item.get("opacity") is not None else 1.0)))
            if item["kind"] == "text":
                fontsize = max(8, int(round(max(0.01, float(item.get("size") or 0.05)) * height)))
                color = _ff_color(item.get("color") or "#FFFFFF", opacity)
                filters.append(
                    f"{current}drawtext=fontfile='{_font_file(bool(item.get('bold')))}':"
                    f"textfile='{text_file(item.get('text') or '')}':fontsize={fontsize}:"
                    f"fontcolor={color}:x=(w-text_w)*{fx:.4f}:y=(h-text_h)*{fy:.4f}[v{label}]"
                )
            else:
                out_w = max(8, int(round(float(item.get("scale") or 0.18) * width)))
                chain = f"[{image_cursor}:v]scale={out_w}:-1,format=rgba"
                image_cursor += 1
                if opacity < 0.999:
                    chain += f",colorchannelmixer=aa={opacity:.3f}"
                filters.append(chain + f"[ov{label}]")
                filters.append(
                    f"{current}[ov{label}]overlay=x=(W-w)*{fx:.4f}:"
                    f"y=(H-h)*{fy:.4f}:format=auto[v{label}]"
                )
            current = f"[v{label}]"
        filters.append(f"{current}format=yuv420p[vout]")

        if music:
            volume = float(music.get("volume") if music.get("volume") is not None else 0.35)
            filters.append(f"[{music_index}:a]volume={max(0.0, min(2.0, volume)):.3f}[aout]")
        args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
        if music:
            args += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
        else:
            args += ["-an"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                 "-t", f"{max(0.5, total_duration):.3f}", str(out)]

        run_ffmpeg(args, total_duration, progress_cb, cancel_cb)
        return str(out)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def slideshow_base(images, out, edit, progress_cb=None, cancel_cb=None):
    """Tạo video ảnh nền có xfade + Ken Burns, chưa gồm layer/nhạc."""
    import shutil
    import tempfile

    images = [str(item) for item in images if item and os.path.exists(item)]
    if not images:
        raise RuntimeError("Chưa có ảnh.")
    width = int(edit.get("width") or 1280)
    height = int(edit.get("height") or 720)
    width = max(2, width - width % 2)
    height = max(2, height - height % 2)
    fps = max(1, min(60, int(edit.get("fps") or 24)))
    tdur = max(0.1, min(2.0, float(edit.get("transition_duration") or 0.4)))
    default_seconds = float(edit.get("seconds") or 3)
    total_requested = float(edit.get("total_duration") or 0)
    if total_requested > 0:
        default_seconds = max(
            0.1, (total_requested + tdur * (len(images) - 1)) / len(images)
        )
    durations = [
        max(0.2, float(value)) for value in (
            edit.get("durations") or [default_seconds] * len(images)
        )
    ][:len(images)]
    while len(durations) < len(images):
        durations.append(default_seconds)
    transitions = list(edit.get("transitions") or ["fade"] * len(images))
    kenburns = bool(edit.get("kenburns"))

    args = []
    for image, duration in zip(images, durations):
        args += ["-loop", "1", "-t", f"{duration:.3f}", "-i", image]

    filters = []
    for index in range(len(images)):
        chain = [
            f"scale={int(width * 4 / 3)}:{int(height * 4 / 3)}:force_original_aspect_ratio=decrease",
            f"pad={int(width * 4 / 3)}:{int(height * 4 / 3)}:"
            "(ow-iw)/2:(oh-ih)/2",
        ]
        if kenburns:
            chain.append(
                f"zoompan=z='min(zoom+0.0012,1.15)':x='iw/2-(iw/zoom/2)':"
                f"y='ih/2-(ih/zoom/2)':d=1:s={width}x{height}:fps={fps}"
            )
        else:
            chain.append(f"scale={width}:{height}:flags=lanczos")
        chain += [f"fps={fps}", "setsar=1", "format=yuv420p"]
        filters.append(f"[{index}:v]" + ",".join(chain) + f"[b{index}]")

    current = "[b0]"
    offset = 0.0
    for index in range(1, len(images)):
        offset += durations[index - 1] - tdur
        transition = transitions[index] if index < len(transitions) else "fade"
        if transition == "none":
            filters.append(
                f"{current}[b{index}]concat=n=2:v=1:a=0[c{index}]"
            )
        else:
            filters.append(
                f"{current}[b{index}]xfade=transition={transition}:"
                f"duration={tdur:.3f}:offset={max(0.0, offset):.3f}[c{index}]"
            )
        current = f"[c{index}]"
    filters.append(f"{current}format=yuv420p[vout]")
    total = sum(durations) - tdur * (len(images) - 1)

    args += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-an",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-t", f"{max(0.5, total):.3f}", str(out)]
    run_ffmpeg(args, total, progress_cb, cancel_cb)
    return str(out)


def slideshow_edit(images, out, edit, progress_cb=None, cancel_cb=None):
    """Ảnh → video một pass: slideshow + nhạc + chữ/logo cố định."""
    import shutil
    import tempfile

    advanced = bool(
        edit.get("transitions") or edit.get("kenburns")
        or edit.get("durations") or edit.get("captions")
    )
    if advanced:
        temp_dir = tempfile.mkdtemp(prefix="msadv_")
        try:
            base = Path(temp_dir) / "base.mp4"
            slideshow_base(images, str(base), edit, progress_cb, cancel_cb)
            merged = dict(edit)
            captions = edit.get("captions") or []
            captions = [item for item in captions if item]
            if captions:
                srt = Path(temp_dir) / "captions.srt"
                durations = edit.get("durations") or [float(edit.get("seconds") or 3)] * len(captions)
                lines = []
                begin = 0.0
                for index, caption in enumerate(captions):
                    duration = float(durations[index]) if index < len(durations) else 3.0
                    lines.append(
                        f"{index + 1}\n00:{int(begin // 60):02d}:{begin % 60:06.3f}".replace(".", ",")
                        + f" --> 00:{int((begin + duration) // 60):02d}:"
                        + f"{(begin + duration) % 60:06.3f}".replace(".", ",")
                        + f"\n{caption}\n"
                    )
                    begin += duration
                srt.write_text("\n".join(lines), encoding="utf-8")
                merged["subtitles"] = {
                    "path": str(srt),
                    "size": edit.get("caption_size") or 44,
                    "color": edit.get("caption_color") or "#FFFFFF",
                }
            return render_edit(str(base), str(out), merged, progress_cb, cancel_cb)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    images = [str(item) for item in images if item and os.path.exists(item)]
    if not images:
        raise RuntimeError("Chưa có ảnh nào để dựng video.")

    seconds = max(0.2, min(30.0, float(edit.get("seconds") or 3.0)))
    total_requested = float(edit.get("total_duration") or 0.0)
    if total_requested > 0:
        seconds = max(0.1, min(30.0, total_requested / len(images)))
    total_duration = total_requested if total_requested > 0 else len(images) * seconds
    fps = max(1, min(60, int(edit.get("fps") or 24)))
    width = int(edit.get("width") or 1280)
    height = int(edit.get("height") or 720)
    width = max(2, width - width % 2)
    height = max(2, height - height % 2)

    temp_dir = tempfile.mkdtemp(prefix="msslides_")
    counter = {"n": 0}

    def text_file(text):
        path = Path(temp_dir) / f"t{counter['n']}.txt"
        counter["n"] += 1
        path.write_text(str(text), encoding="utf-8")
        return _filter_path(path)

    def font_file(bold=False):
        font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
        for name in candidates:
            candidate = font_dir / name
            if candidate.exists():
                return _filter_path(candidate)
        return _filter_path(font_dir / "arial.ttf")

    try:
        listing = Path(temp_dir) / "list.txt"
        with open(listing, "w", encoding="utf-8") as handle:
            for image in images:
                handle.write(f"file '{image.replace(chr(92), '/')}'\n")
                handle.write(f"duration {seconds}\n")
            handle.write(f"file '{images[-1].replace(chr(92), '/')}'\n")

        overlays = []
        for item in edit.get("overlays") or []:
            if item.get("hidden"):
                continue
            if item.get("kind") == "text" and str(item.get("text") or "").strip():
                overlays.append(item)
            elif item.get("kind") == "image" and item.get("path") and os.path.exists(item["path"]):
                overlays.append(item)
        animated = []
        for item in overlays:
            needs_shape = item["kind"] == "image" and (item.get("shape") or "circle") != "none"
            needs_motion = (item.get("motion") or "none") != "none"
            if not needs_shape and not needs_motion:
                continue
            folder = Path(temp_dir) / f"ov{len(animated)}"
            folder.mkdir(parents=True, exist_ok=True)
            generate_overlay_frames(
                item, str(folder), width=width, height=height, fps=12, duration=4
            )
            video = Path(temp_dir) / f"ov{len(animated)}.mkv"
            subprocess.run(
                [ffmpeg_bin(), "-y", "-loglevel", "error", "-framerate", "12",
                 "-i", str(folder / "o_%04d.png"), "-c:v", "ffv1",
                 "-pix_fmt", "rgba", str(video)],
                capture_output=True, timeout=600, creationflags=_flags(),
            )
            if video.exists():
                animated.append((item, video))

        animated_ids = {id(item) for item, _video in animated}
        image_items = [
            item for item in overlays
            if item["kind"] == "image" and id(item) not in animated_ids
        ]

        args = ["-f", "concat", "-safe", "0", "-i", str(listing)]
        next_index = 1
        for item in image_items:
            args += ["-i", item["path"]]
            next_index += 1
        music = edit.get("music") or None
        music_index = None
        if music and music.get("path") and os.path.exists(music["path"]):
            music_index = next_index
            next_index += 1
            args += ["-stream_loop", "-1", "-i", music["path"]]
        else:
            music = None

        effect = edit.get("effect") or None
        effect_index = None
        if effect and effect.get("kind") in EFFECT_KINDS:
            fx_dir = Path(temp_dir) / "fx"
            fx_dir.mkdir(parents=True, exist_ok=True)
            peaks = None
            if music:
                try:
                    peaks, _ = audio_waveform(music["path"], buckets=256)
                except Exception:
                    peaks = None
            generate_effect_frames(
                effect["kind"], str(fx_dir), fps=12, duration=4,
                width=max(320, width // 2), height=max(180, height // 2),
                intensity=float(effect.get("intensity") or 1.0),
                speed=float(effect.get("speed") or 1.0), peaks=peaks,
            )
            fx_video = Path(temp_dir) / "fx.mkv"
            subprocess.run(
                [ffmpeg_bin(), "-y", "-loglevel", "error", "-framerate", "12",
                 "-i", str(fx_dir / "e_%04d.png"), "-c:v", "ffv1",
                 "-pix_fmt", "rgba", str(fx_video)],
                capture_output=True, timeout=600, creationflags=_flags(),
            )
            if fx_video.exists():
                args += ["-stream_loop", "-1", "-i", str(fx_video)]
                effect_index = next_index
                next_index += 1

        animated_indices = {}
        for item, video in animated:
            animated_indices[id(item)] = next_index
            next_index += 1
            args += ["-stream_loop", "-1", "-i", str(video)]

        base = [
            f"fps={fps}",
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos",
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black",
            "setsar=1",
        ]
        chroma = edit.get("chroma")
        if chroma and chroma.get("enabled"):
            color = str(chroma.get("color") or "#00FF00").lstrip("#")
            similarity = max(0.01, min(1.0, float(chroma.get("similarity") or 0.2)))
            blend = max(0.0, min(1.0, float(chroma.get("blend") or 0.05)))
            base.append(f"colorkey=0x{color.upper()}:{similarity:.3f}:{blend:.3f}")
        lut = edit.get("lut")
        if lut and os.path.exists(lut):
            base.append(f"lut3d=file='{_filter_path(lut)}'")
        filters = ["[0:v]" + ",".join(base) + "[vbase]"]
        current = "[vbase]"
        if effect_index is not None:
            filters.append(f"[{effect_index}:v]format=rgba,scale={width}:{height}[fx]")
            filters.append(current + "[fx]overlay=x=0:y=0:format=auto[fxout]")
            current = "[fxout]"
        label = 0
        image_cursor = 0
        for item in overlays:
            label += 1
            if id(item) in animated_indices:
                filters.append(
                    f"[{animated_indices[id(item)]}:v]format=rgba[ov{label}]"
                )
                filters.append(
                    f"{current}[ov{label}]overlay=x=0:y=0:format=auto[v{label}]"
                )
                current = f"[v{label}]"
                continue
            fx = max(0.0, min(1.0, float(item.get("fx") or 0.0)))
            fy = max(0.0, min(1.0, float(item.get("fy") or 0.0)))
            opacity = max(0.0, min(1.0,
                                   float(item.get("opacity") if item.get("opacity") is not None else 1.0)))
            if item["kind"] == "text":
                size_rel = max(0.01, min(0.4, float(item.get("size") or 0.05)))
                fontsize = max(8, int(round(size_rel * height)))
                color = _ff_color(item.get("color") or "#FFFFFF", opacity)
                filters.append(
                    "%sdrawtext=fontfile='%s':textfile='%s':fontsize=%d:fontcolor=%s:"
                    "x=(w-text_w)*%.4f:y=(h-text_h)*%.4f[v%d]"
                    % (current, font_file(bool(item.get("bold"))), text_file(item.get("text") or ""),
                       fontsize, color, fx, fy, label)
                )
            else:
                scale_rel = max(0.02, min(0.95, float(item.get("scale") or 0.18)))
                out_w = max(8, int(round(scale_rel * width)))
                src_index = 1 + image_cursor
                image_cursor += 1
                chain = f"[{src_index}:v]scale={out_w}:-1:flags=lanczos,format=rgba"
                if opacity < 0.999:
                    chain += f",colorchannelmixer=aa={opacity:.3f}"
                filters.append(chain + f"[ov{label}]")
                filters.append(
                    "%s[ov%d]overlay=x=(W-w)*%.4f:y=(H-h)*%.4f:format=auto[v%d]"
                    % (current, label, fx, fy, label)
                )
            current = f"[v{label}]"
        filters.append(f"{current}format=yuv420p[vout]")

        music_volume = 0.35
        if music:
            music_volume = max(0.0, min(2.0, float(
                music.get("volume") if music.get("volume") is not None else 0.35
            )))
            filters.append(f"[{music_index}:a]volume={music_volume:.3f}[aout]")

        args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
        if music:
            args += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
        else:
            args += ["-an"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                 "-t", f"{total_duration:.3f}", str(out)]

        run_ffmpeg(args, total_duration, progress_cb, cancel_cb)
        return str(out)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ---------------- dựng audio (sóng phổ + xuất) ----------------

def audio_waveform(path, buckets=1600, rate=1200):
    """Giải mã audio thành peak 0..1 để vẽ sóng phổ, trả về (peaks, duration)."""
    import array

    try:
        result = subprocess.run(
            [ffmpeg_bin(), "-v", "error", "-i", str(path), "-vn",
             "-f", "s16le", "-ac", "1", "-ar", str(rate), "pipe:1"],
            capture_output=True, timeout=600, creationflags=_flags(),
        )
    except Exception:
        return [], 0.0
    data = result.stdout or b""
    count = len(data) // 2
    if count <= 0:
        return [], 0.0
    samples = array.array("h")
    samples.frombytes(data[:count * 2])
    duration = count / float(rate)
    step = max(1, count // max(1, int(buckets)))
    peaks = []
    for start in range(0, count, step):
        chunk = samples[start:start + step]
        if not chunk:
            continue
        peak = max(max(chunk), -min(chunk)) / 32768.0
        peaks.append(min(1.0, peak))
    highest = max(peaks) if peaks else 0.0
    if highest > 0.02:
        peaks = [min(1.0, value / highest) for value in peaks]
    return peaks, duration


def render_audio(src, out, edit, progress_cb=None, cancel_cb=None):
    """Xuất audio theo các thay đổi đã áp dụng (một pass ffmpeg)."""
    info = probe(src)
    trim = edit.get("trim")
    start = 0.0
    length = 0.0
    if trim:
        try:
            start = max(0.0, float(trim[0]))
            length = max(0.0, float(trim[1]) - start)
        except (TypeError, ValueError):
            length = 0.0
    if length <= 0.03:
        trim = None
        start = 0.0
        length = 0.0

    speed = max(0.5, min(2.0, float(edit.get("speed") or 1.0)))
    volume = max(0.0, min(3.0, float(edit.get("volume") if edit.get("volume") is not None else 1.0)))
    bass = max(-15.0, min(15.0, float(edit.get("bass") or 0.0)))
    treble = max(-15.0, min(15.0, float(edit.get("treble") or 0.0)))
    fade_in = max(0.0, min(30.0, float(edit.get("fade_in") or 0.0)))
    fade_out = max(0.0, min(30.0, float(edit.get("fade_out") or 0.0)))
    crossfade = max(0.05, min(10.0, float(edit.get("crossfade") or 1.0)))

    args = []
    if trim:
        args += ["-ss", f"{start:.3f}", "-t", f"{length:.3f}"]
    args += ["-i", str(src)]

    merge_files = [
        item for item in (edit.get("merge") or [])
        if item and os.path.exists(item)
    ]
    for item in merge_files:
        args += ["-i", str(item)]

    chain = []
    if edit.get("reverse"):
        chain.append("areverse")
    if abs(speed - 1.0) > 0.001:
        chain.append(_atempo(speed))
    if abs(bass) > 0.01:
        chain.append(f"equalizer=f=120:t=q:w=1:g={bass:.2f}")
    if abs(treble) > 0.01:
        chain.append(f"equalizer=f=3000:t=q:w=1:g={treble:.2f}")
    if edit.get("denoise"):
        chain.append("afftdn")
    if edit.get("normalize"):
        chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if abs(volume - 1.0) > 0.001:
        chain.append(f"volume={volume:.3f}")
    if edit.get("mono"):
        chain.append("aformat=channel_layouts=mono")
    main_duration = (length if trim else info.get("duration") or 0.0) / speed
    if fade_in > 0.01:
        chain.append(f"afade=t=in:st=0:d={fade_in:.2f}")
    if fade_out > 0.01 and main_duration > fade_out:
        chain.append(
            f"afade=t=out:st={main_duration - fade_out:.2f}:d={fade_out:.2f}"
        )
    if merge_files:
        chain.append("aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo")

    filters = ["[0:a]" + (",".join(chain) or "anull") + "[a0]"]
    current = "[a0]"
    for index in range(len(merge_files)):
        filters.append(
            f"[{index + 1}:a]aformat=sample_fmts=fltp:sample_rates=44100:"
            f"channel_layouts=stereo[x{index + 1}]"
        )
        filters.append(
            f"{current}[x{index + 1}]acrossfade=d={crossfade:.2f}[c{index + 1}]"
        )
        current = f"[c{index + 1}]"
    filters.append(f"{current}anull[aout]")

    args += ["-filter_complex", ";".join(filters), "-map", "[aout]", "-vn"]

    extension = Path(out).suffix.lower()
    bitrate = str(edit.get("bitrate") or "192k")
    if extension == ".wav":
        args += ["-c:a", "pcm_s16le"]
    elif extension == ".flac":
        args += ["-c:a", "flac"]
    elif extension in (".m4a", ".aac", ".mp4"):
        args += ["-c:a", "aac", "-b:a", bitrate]
    elif extension == ".ogg":
        args += ["-c:a", "libvorbis", "-q:a", "5"]
    else:
        args += ["-c:a", "libmp3lame", "-b:a", bitrate]
    args += [str(out)]

    extra_total = 0.0
    for item in merge_files:
        extra_total += probe(item).get("duration") or 0.0
    duration = main_duration + max(0.0, extra_total - crossfade * len(merge_files))
    run_ffmpeg(args, duration, progress_cb, cancel_cb)
    return str(out)


# ---------------- settings / projects ----------------

def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"output": str(Path.home() / "Videos" / "MediaStudio"), "recent": []}


def save_settings(data):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def save_project(path, data):
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def load_project(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
