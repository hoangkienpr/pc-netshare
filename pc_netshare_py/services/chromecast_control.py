"""Minimal Google Cast (Chromecast) V2 sender.

Mục tiêu thực dụng: phát URL media (http/https) lên thiết bị Chromecast /
Google Cast bằng Default Media Receiver (CC1AD845).
"""
from __future__ import annotations

import json
import socket
import ssl
import struct
import threading
import time
import uuid

DEFAULT_RECEIVER_APP = "CC1AD845"  # Default Media Receiver
NS_CONNECTION = "urn:x-cast:com.google.cast.tp.connection"
NS_RECEIVER = "urn:x-cast:com.google.cast.receiver"
NS_MEDIA = "urn:x-cast:com.google.cast.media"
NS_HEARTBEAT = "urn:x-cast:com.google.cast.tp.heartbeat"


def _varint(value: int) -> bytes:
    value = int(value) & 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        to_write = value & 0x7F
        value >>= 7
        if value:
            out.append(to_write | 0x80)
        else:
            out.append(to_write)
            return bytes(out)


def _read_varint(data: bytes, offset: int):
    result = shift = 0
    for _ in range(10):
        if offset >= len(data):
            return 0, offset
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, offset
        shift += 7
    return result, offset


def _pb_string(field: int, value) -> bytes:
    raw = str(value).encode("utf-8")
    return _varint(field << 3 | 2) + _varint(len(raw)) + raw


def _pb_int(field: int, value: int) -> bytes:
    return _varint(field << 3) + _varint(int(value))


def encode_cast_message(namespace: str, payload: dict, source="sender-0", destination="receiver-0") -> bytes:
    text = json.dumps(payload, ensure_ascii=False)
    # CastMessage proto: protocol_version(1)=CASTV2_1_0, source(2), destination(3),
    # namespace(4), payload_type(5)=STRING(0), payload_utf8(6)
    return (
        _pb_int(1, 0)
        + _pb_string(2, source)
        + _pb_string(3, destination)
        + _pb_string(4, namespace)
        + _pb_int(5, 0)
        + _pb_string(6, text)
    )


def decode_cast_message(data: bytes) -> dict:
    fields = {}
    offset = 0
    while offset < len(data):
        tag, offset = _read_varint(data, offset)
        if not tag:
            break
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            value, offset = _read_varint(data, offset)
            fields[field] = value
        elif wire == 2:
            length, offset = _read_varint(data, offset)
            fields[field] = data[offset:offset + length]
            offset += length
        elif wire == 1:
            offset += 8
        elif wire == 5:
            offset += 4
        else:
            break
    out = {}
    for key in (2, 3, 4):
        val = fields.get(key)
        if isinstance(val, (bytes, bytearray)):
            out[key] = val.decode("utf-8", "replace")
    payload_raw = fields.get(6, b"{}")
    if isinstance(payload_raw, (bytes, bytearray)):
        try:
            out[6] = json.loads(payload_raw.decode("utf-8", "replace"))
        except Exception:
            out[6] = {}
    else:
        out[6] = {}
    return {
        "source": out.get(2, ""),
        "destination": out.get(3, ""),
        "namespace": out.get(4, ""),
        "payload": out.get(6, {}),
    }


class CastSender:
    def __init__(self, host: str, port: int = 8009, timeout: float = 10.0):
        self.host = str(host)
        self.port = int(port or 8009)
        self.timeout = float(timeout)
        self.sock = None
        self.conn = None
        self._lock = threading.Lock()
        self._request_id = 1

    def _next_id(self):
        with self._lock:
            rid = self._request_id
            self._request_id += 1
            return rid

    def connect(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        # Chromecast chấp nhận TLS cũ; thử cho phép nếu cần.
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1
        except Exception:
            pass
        raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
        raw.settimeout(self.timeout)
        self.sock = raw
        self.conn = ctx.wrap_socket(raw, server_hostname=self.host)
        self.conn.settimeout(self.timeout)
        self._send(NS_CONNECTION, {"type": "CONNECT"}, destination="receiver-0")
        return self

    def close(self):
        try:
            if self.conn:
                self._send(NS_CONNECTION, {"type": "CLOSE"}, destination="receiver-0")
        except Exception:
            pass
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.conn = None
        self.sock = None

    def _send(self, namespace, payload, destination="receiver-0", source="sender-0"):
        if not self.conn:
            raise RuntimeError("Chưa kết nối Chromecast")
        data = encode_cast_message(namespace, payload, source=source, destination=destination)
        self.conn.sendall(struct.pack(">I", len(data)) + data)

    def _read_one(self, timeout=None):
        if not self.conn:
            return None
        self.conn.settimeout(timeout or self.timeout)
        header = self._recv_exact(4)
        if not header:
            return None
        (length,) = struct.unpack(">I", header)
        if length <= 0 or length > 4 * 1024 * 1024:
            return None
        payload = self._recv_exact(length)
        if not payload:
            return None
        return decode_cast_message(payload)

    def _recv_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.conn.recv(n - len(buf))
            if not chunk:
                return b""
            buf.extend(chunk)
        return bytes(buf)

    def _wait_for(self, predicate, timeout=10.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            remaining = max(0.2, deadline - time.time())
            try:
                msg = self._read_one(timeout=min(2.0, remaining))
            except socket.timeout:
                continue
            except Exception:
                break
            if not msg:
                continue
            last = msg
            payload = msg.get("payload") or {}
            if payload.get("type") == "PING":
                try:
                    self._send(NS_HEARTBEAT, {"type": "PONG"}, destination=msg.get("source") or "receiver-0")
                except Exception:
                    pass
                continue
            if predicate(msg):
                return msg
        return last

    def get_status(self):
        rid = self._next_id()
        self._send(NS_RECEIVER, {"type": "GET_STATUS", "requestId": rid})
        msg = self._wait_for(
            lambda m: m.get("namespace") == NS_RECEIVER
            and (m.get("payload") or {}).get("type") == "RECEIVER_STATUS",
            timeout=6.0,
        )
        return (msg or {}).get("payload") or {}

    def launch_default_media_receiver(self):
        rid = self._next_id()
        self._send(NS_RECEIVER, {"type": "LAUNCH", "appId": DEFAULT_RECEIVER_APP, "requestId": rid})
        msg = self._wait_for(
            lambda m: m.get("namespace") == NS_RECEIVER
            and (m.get("payload") or {}).get("type") == "RECEIVER_STATUS"
            and any(
                a.get("appId") == DEFAULT_RECEIVER_APP
                for a in ((m.get("payload") or {}).get("status") or {}).get("applications") or []
            ),
            timeout=12.0,
        )
        payload = (msg or {}).get("payload") or {}
        apps = ((payload.get("status") or {}).get("applications") or [])
        for app in apps:
            if app.get("appId") == DEFAULT_RECEIVER_APP and app.get("transportId"):
                return str(app["transportId"]), payload
        # Thử đọc status thêm lần nữa
        status = self.get_status()
        for app in ((status.get("status") or {}).get("applications") or []):
            if app.get("appId") == DEFAULT_RECEIVER_APP and app.get("transportId"):
                return str(app["transportId"]), status
        raise RuntimeError("Không launch được Default Media Receiver trên Chromecast")

    def load_media(self, url: str, content_type: str = "video/mp4", title: str = "PC NetShare", thumb: str = ""):
        if not url:
            raise RuntimeError("Thiếu URL media")
        transport_id, _ = self.launch_default_media_receiver()
        self._send(NS_CONNECTION, {"type": "CONNECT"}, destination=transport_id)
        rid = self._next_id()
        metadata = {"metadataType": 0, "title": title or "PC NetShare"}
        if thumb:
            metadata["images"] = [{"url": thumb}]
        payload = {
            "type": "LOAD",
            "requestId": rid,
            "sessionId": transport_id,  # một số receiver chấp nhận, không hại
            "media": {
                "contentId": url,
                "contentType": content_type or "video/mp4",
                "streamType": "BUFFERED",
                "metadata": metadata,
            },
            "autoplay": True,
            "currentTime": 0,
        }
        self._send(NS_MEDIA, payload, destination=transport_id)

        msg = self._wait_for(
            lambda m: m.get("namespace") == NS_MEDIA
            and (m.get("payload") or {}).get("type") in ("MEDIA_STATUS", "LOAD_FAILED", "LOAD_CANCELLED", "INVALID_REQUEST"),
            timeout=12.0,
        )
        resp = (msg or {}).get("payload") or {}
        rtype = resp.get("type")
        if rtype == "MEDIA_STATUS":
            return {"success": True, "transportId": transport_id, "status": resp}
        if rtype in ("LOAD_FAILED", "LOAD_CANCELLED", "INVALID_REQUEST"):
            raise RuntimeError(f"Chromecast từ chối media: {rtype}")
        # Không nhận được status rõ ràng nhưng lệnh đã gửi; coi như đã gửi.
        return {"success": True, "transportId": transport_id, "status": resp, "warning": "Không nhận MEDIA_STATUS rõ ràng"}


def guess_content_type(url: str) -> str:
    u = (url or "").lower().split("?")[0]
    if u.endswith(".mp3"):
        return "audio/mpeg"
    if u.endswith(".m4a"):
        return "audio/mp4"
    if u.endswith(".aac"):
        return "audio/aac"
    if u.endswith(".wav"):
        return "audio/wav"
    if u.endswith(".ogg"):
        return "audio/ogg"
    if u.endswith(".flac"):
        return "audio/flac"
    if u.endswith(".webm"):
        return "video/webm"
    if u.endswith(".mkv"):
        return "video/x-matroska"
    if u.endswith(".mov"):
        return "video/quicktime"
    if u.endswith(".avi"):
        return "video/x-msvideo"
    if u.endswith(".m3u8"):
        return "application/x-mpegURL"
    if u.endswith(".mpd"):
        return "application/dash+xml"
    if u.endswith(".jpg") or u.endswith(".jpeg"):
        return "image/jpeg"
    if u.endswith(".png"):
        return "image/png"
    if u.endswith(".gif"):
        return "image/gif"
    return "video/mp4"


def cast_url(host: str, url: str, port: int = 8009, title: str = "PC NetShare", thumb: str = "", content_type: str = "") -> dict:
    sender = CastSender(host, port=port, timeout=12.0)
    try:
        sender.connect()
        ct = content_type or guess_content_type(url)
        result = sender.load_media(url, content_type=ct, title=title, thumb=thumb)
        result["success"] = True
        result["contentType"] = ct
        return result
    finally:
        sender.close()
