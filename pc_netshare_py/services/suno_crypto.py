"""Suno audio decrypt — AES-256-GCM (rights) + AES-CTR (media)."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import struct
import urllib.request
from pathlib import Path

from .system import CONFIG_DIR

SUNO_HOSTS = (
    "https://studio-api-prod.suno.com",
    "https://studio-api.prod.suno.com",
)
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)


# ---------------- AES thuần Python (ECB block) ----------------
_SBOX = (
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
)
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36)


def _gmul(a, b):
    result = 0
    for _ in range(8):
        if b & 1:
            result ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1b
        b >>= 1
    return result


def _shift_rows(s):
    # state is flat 16 bytes, column-major: s[col*4 + row]
    s[1], s[5], s[9], s[13] = s[5], s[9], s[13], s[1]
    s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
    s[3], s[7], s[11], s[15] = s[15], s[3], s[7], s[11]


def _inv_shift_rows(s):
    s[1], s[5], s[9], s[13] = s[13], s[1], s[5], s[9]
    s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
    s[3], s[7], s[11], s[15] = s[7], s[11], s[15], s[3]


def _mix_columns(s):
    for col in range(4):
        i = col * 4
        a0, a1, a2, a3 = s[i], s[i + 1], s[i + 2], s[i + 3]
        s[i] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
        s[i + 1] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
        s[i + 2] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
        s[i + 3] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)


def _inv_mix_columns(s):
    for col in range(4):
        i = col * 4
        a0, a1, a2, a3 = s[i], s[i + 1], s[i + 2], s[i + 3]
        s[i] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
        s[i + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
        s[i + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
        s[i + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)


def _expand_key(key):
    key_bytes = bytes(key)
    nk = len(key_bytes) // 4
    nr = {16: 10, 24: 12, 32: 14}[len(key_bytes)]
    w = [list(key_bytes[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(w[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            temp = [_SBOX[b] for b in temp]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    # round keys as flat 16-byte lists per round
    round_keys = []
    for rnd in range(nr + 1):
        rk = []
        for col in range(4):
            rk.extend(w[rnd * 4 + col])
        round_keys.append(rk)
    return round_keys, nr


def aes_ecb_encrypt_block(key, block):
    round_keys, nr = _expand_key(key)
    s = list(block)
    for i in range(16):
        s[i] ^= round_keys[0][i]
    for rnd in range(1, nr + 1):
        for i in range(16):
            s[i] = _SBOX[s[i]]
        _shift_rows(s)
        if rnd != nr:
            _mix_columns(s)
        for i in range(16):
            s[i] ^= round_keys[rnd][i]
    return bytes(s)


def aes_ecb_decrypt_block(key, block):
    round_keys, nr = _expand_key(key)
    s = list(block)
    for i in range(16):
        s[i] ^= round_keys[nr][i]
    for rnd in range(nr - 1, -1, -1):
        _inv_shift_rows(s)
        for i in range(16):
            s[i] = _INV_SBOX[s[i]]
        for i in range(16):
            s[i] ^= round_keys[rnd][i]
        if rnd != 0:
            _inv_mix_columns(s)
    return bytes(s)


def aes_gcm_decrypt(key, blob, aad=b""):
    if len(blob) < 28:
        raise ValueError("blob quá ngắn")
    nonce = blob[:12]
    body = blob[12:]  # ciphertext + tag
    ciphertext = body[:-16]
    tag = body[-16:]
    if len(nonce) != 12:
        raise ValueError("nonce phải 12 byte")
    h = aes_ecb_encrypt_block(key, b"\x00" * 16)

    def gf_mul(x, y):
        result = 0
        for bit in range(127, -1, -1):
            result ^= (y >> bit & 1) * x
            if x & 1:
                x = (x >> 1) ^ (0xE1 << 120)
            else:
                x >>= 1
        return result

    def ghash(aad_bytes, ct_bytes):
        length_block = struct.pack(">QQ", len(aad_bytes) * 8, len(ct_bytes) * 8)
        data = aad_bytes + (b"\x00" * ((16 - len(aad_bytes) % 16) % 16))
        data += ct_bytes + (b"\x00" * ((16 - len(ct_bytes) % 16) % 16))
        data += length_block
        result = 0
        for index in range(0, len(data), 16):
            block = int.from_bytes(data[index:index + 16], "big")
            result = gf_mul(result ^ block, int.from_bytes(h, "big"))
        return result.to_bytes(16, "big")

    computed = ghash(aad, ciphertext)
    mask = aes_ecb_encrypt_block(key, nonce + b"\x00\x00\x00\x01")
    expected_tag = bytes(a ^ b for a, b in zip(computed, mask))
    if expected_tag != tag:
        raise ValueError("GCM tag không khớp")
    # decrypt ciphertext with AES-CTR (counter starts at nonce||2)
    plaintext = bytearray()
    counter_base = int.from_bytes(nonce + b"\x00\x00\x00\x02", "big")
    for index in range(0, len(ciphertext), 16):
        counter = (counter_base + index // 16) % (1 << 128)
        ks = aes_ecb_encrypt_block(key, counter.to_bytes(16, "big"))
        chunk = ciphertext[index:index + 16]
        plaintext.extend(a ^ b for a, b in zip(chunk, ks))
    return bytes(plaintext)


def aes_ctr_crypt(data, key, iv):
    out = bytearray()
    for index in range(0, len(data), 16):
        counter = (int.from_bytes(iv, "big") + index // 16) % (1 << 128)
        keystream = aes_ecb_encrypt_block(key, counter.to_bytes(16, "big"))
        chunk = data[index:index + 16]
        out.extend(a ^ b for a, b in zip(chunk, keystream))
    return bytes(out)


def fetch_rights(clip_id):
    payload = json.dumps({
        "content_params": {"content_id": clip_id, "content_type": "clip"}
    }).encode("utf-8")
    last_error = None
    for host in SUNO_HOSTS:
        request = urllib.request.Request(
            host + "/api/mango/rights", data=payload,
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
                "Origin": "https://suno.com",
                "Referer": "https://suno.com/",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
            if not all(data.get(field) for field in ("key", "iv", "glt")):
                raise ValueError("Thiếu key/iv/glt")
            return data
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Không lấy được rights Suno: {last_error}")


def decrypt_media(encrypted, clip_id):
    rights = fetch_rights(clip_id)
    user_key = hashlib.sha256(rights["glt"].encode("utf-8")).digest()
    aad = clip_id.encode("utf-8")
    content_key = aes_gcm_decrypt(user_key, base64.b64decode(rights["key"]), aad)
    ctr_iv = aes_gcm_decrypt(user_key, base64.b64decode(rights["iv"]), aad)
    if len(content_key) != 16 or len(ctr_iv) != 16:
        raise ValueError("Key/IV Suno không đúng độ dài")
    return aes_ctr_crypt(encrypted, content_key, ctr_iv)


def strip_roll_groups(data):
    """Đổi box sgpd/sbgp (roll) thành free để ffmpeg không cắt ~50s đầu."""
    data = bytearray(data)
    size = len(data)

    def walk(offset, end):
        pos = offset
        while pos + 8 <= end:
            box_size = int.from_bytes(data[pos:pos + 4], "big")
            box_type = bytes(data[pos + 4:pos + 8])
            header = 8
            if box_size == 1:
                if pos + 16 > end:
                    break
                box_size = int.from_bytes(data[pos + 8:pos + 16], "big")
                header = 16
            if box_size < header or pos + box_size > end:
                break
            if box_type in (b"moov", b"trak", b"mdia", b"minf", b"stbl"):
                walk(pos + header, pos + box_size)
            elif box_type in (b"sgpd", b"sbgp"):
                data[pos + 4:pos + 8] = b"free"
            pos += box_size

    walk(0, size)
    return bytes(data)


def _request_bytes(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def resolve_suno(url):
    """Trả về (audio_url, clip_id, title, cover_url)."""
    clip_id = ""
    match = re.search(r"suno\.(?:com|ai)/(?:song|s)/([A-Za-z0-9_-]{4,})", url)
    if match:
        clip_id = match.group(1)
    match = re.search(r"/clip/([A-Za-z0-9_-]+)\.(?:m4a|mp3|wav|ogg)", url)
    if match:
        clip_id = match.group(1)

    # audio URL trực tiếp
    if re.search(r"\.(m4a|mp3|wav|ogg)(?:\?|$)", url, re.I):
        try:
            _request_bytes(url)
            return url, clip_id or _suno_id(url), "", ""
        except Exception:
            pass

    # fetch HTML
    audio_url = ""
    title = ""
    cover = ""
    try:
        html = _request_bytes(url).decode("utf-8", "replace")
        entity = html.replace("&amp;", "&").replace("&quot;", '"').replace('\\"', '"')
        media_match = re.search(r'"media_urls"\s*:\s*\[\s*\{\s*"url"\s*:\s*"([^"]+)"', entity)
        if media_match:
            audio_url = media_match.group(1)
        if not audio_url:
            audio_match = re.search(r'"audio_url"\s*:\s*"([^"]+)"', entity)
            if audio_match and "forbidden" not in audio_match.group(1):
                audio_url = audio_match.group(1)
        if not audio_url:
            cdn_match = re.search(r"(https://cdn\d?\.suno\.ai/[^\s\"']+)", entity)
            if cdn_match:
                audio_url = cdn_match.group(1)
        clip_match = re.search(r"/clip/([A-Za-z0-9_-]+)\.(?:m4a|mp3|wav|ogg)", audio_url)
        if clip_match:
            clip_id = clip_match.group(1)
        if not clip_id:
            id_match = re.search(r'"id"\s*:\s*"([A-Za-z0-9_-]{8,})"', entity)
            if id_match:
                clip_id = id_match.group(1)
        # title: last "title" before the clip id occurrence
        if clip_id:
            idx = entity.find(clip_id)
            candidates = [m.group(1) for m in re.finditer(r'"title"\s*:\s*"([^"]+)"', entity[:idx + 1])]
            if candidates:
                title = candidates[-1]
        if not title:
            title_match = re.search(r'<title>([^<]+)</title>', html)
            if title_match:
                title = title_match.group(1).replace(" | Suno", "").strip()
        cover_match = re.search(r'"image_(?:large_)?url"\s*:\s*"([^"]+)"', entity)
        if cover_match:
            cover = cover_match.group(1)
        if audio_url:
            try:
                _request_bytes(audio_url)
                return audio_url, clip_id or _suno_id(url), title, cover
            except Exception:
                pass
    except Exception:
        pass

    if not clip_id:
        clip_id = _suno_id(url)
    for ext in ("mp3", "wav"):
        candidate = f"https://cdn1.suno.ai/{clip_id}.{ext}"
        try:
            _request_bytes(candidate)
            return candidate, clip_id, title, cover
        except Exception:
            continue
    raise RuntimeError("Không resolve được audio URL Suno")


def _suno_id(url):
    match = re.search(r"suno\.(?:com|ai)/(?:song|s)/([A-Za-z0-9_-]{4,})", url)
    if match:
        return match.group(1)
    match = re.search(r"/clip/([A-Za-z0-9_-]+)\.", url)
    if match:
        return match.group(1)
    return url.rstrip("/").rsplit("/", 1)[-1]


def is_suno(url):
    text = str(url or "").lower()
    return any(host in text for host in ("suno.ai", "suno.com", "cdn1.suno.ai", "cdn2.suno.ai"))


def suno_download(url, out_dir, progress_cb=None, cancel_cb=None):
    """Tải + giải mã Suno audio, convert sang MP3."""
    from ..services.system import CONFIG_DIR
    from .ams import ffmpeg_bin, run_ffmpeg, duration_of

    audio_url, clip_id, title, _cover = resolve_suno(url)
    if not clip_id:
        clip_id = _suno_id(url)

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r'[<>:"/\\|?*]', "_", title or clip_id or "suno")
    encrypted_path = target / f"{safe_name}.enc"
    plain_path = target / f"{safe_name}.m4a"
    mp3_path = target / f"{safe_name}.mp3"

    # download encrypted
    request = urllib.request.Request(audio_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        total = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(encrypted_path, "wb") as handle:
            while True:
                if cancel_cb and cancel_cb():
                    raise RuntimeError("Đã hủy")
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                downloaded += len(chunk)
                if progress_cb and total > 0:
                    progress_cb(downloaded / (total * 2))  # tải = nửa tiến độ
    encrypted = encrypted_path.read_bytes()
    if progress_cb:
        progress_cb(0.55)
    plain = decrypt_media(encrypted, clip_id)
    plain = strip_roll_groups(plain)
    plain_path.write_bytes(plain)
    try:
        encrypted_path.unlink()
    except OSError:
        pass
    if progress_cb:
        progress_cb(0.85)

    # convert to mp3
    try:
        run_ffmpeg(["-i", str(plain_path), "-vn", "-c:a", "libmp3lame",
                    "-qscale:a", "2", str(mp3_path)],
                   duration_of(str(plain_path)), progress_cb, cancel_cb)
        # safety: nếu mp3 bị cắt đầu thì giữ m4a
        mp3_duration = duration_of(str(mp3_path))
        m4a_duration = duration_of(str(plain_path))
        if mp3_duration > 0 and m4a_duration > 0 and mp3_duration < m4a_duration - 2:
            try:
                mp3_path.unlink()
            except OSError:
                pass
            final = plain_path
        else:
            try:
                plain_path.unlink()
            except OSError:
                pass
            final = mp3_path
    except Exception:
        final = plain_path
    if progress_cb:
        progress_cb(1.0)
    return str(final)
