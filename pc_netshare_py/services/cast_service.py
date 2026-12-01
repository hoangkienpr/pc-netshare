"""Screen Cast Receiver — port từ cast/ssdp/mdns Dart sang Python."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import queue
import random
import re
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..services.system import CONFIG_DIR, HTTP_PORT, all_local_ips

UUID = "12345678-1234-1234-1234-123456789abc"
INSTANCE = "PC NetShare"
INSTANCE_FQDN = f"{INSTANCE}._googlecast._tcp.local"
HOST_NAME = "pcnetshare-" + UUID.replace("-", "").lower() + ".local"
CAST_PORT = int(os.environ.get("PC_NETSHARE_CAST_PORT") or 8008)
TLS_PORT = CAST_PORT + 1
SSDP_GROUP = "239.255.255.250"
MDNS_GROUP = "224.0.0.251"
SERVER_HEADER = "PC-NetShare/1.0 UPnP/1.0 DLNADOC/1.50"
TARGETS = [
    "upnp:rootdevice",
    f"uuid:{UUID}",
    "urn:schemas-upnp-org:device:MediaRenderer:1",
    "urn:schemas-upnp-org:service:AVTransport:1",
    "urn:schemas-upnp-org:service:RenderingControl:1",
    "urn:dial-multiscreen-org:service:dial:1",
]
DIAL_APPS = ["YouTube", "Netflix", "Browser", "DashPlayer",
             "CC1AD845", "233637DE", "BDF3C8DF"]

NS_CONNECTION = "urn:x-cast:com.google.cast.tp.connection"
NS_HEARTBEAT = "urn:x-cast:com.google.cast.tp.heartbeat"
NS_RECEIVER = "urn:x-cast:com.google.cast.receiver"
NS_MEDIA = "urn:x-cast:com.google.cast.media"

CERT_PEM = """-----BEGIN CERTIFICATE-----
MIIDFzCCAf+gAwIBAgIUbARF073XfJb5SgaW0OfJVn1i694wDQYJKoZIhvcNAQEL
BQAwGzEZMBcGA1UEAwwQUEMgTmV0U2hhcmUgQ2FzdDAeFw0yNjExMjMwNzMxNDFa
Fw0zNjExMjAwNzMxNDFaMBsxGTAXBgNVBAMMEFBDIE5ldFNoYXJlIENhc3QwggEi
MA0GCSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQCgNihlAF8uEye9S4Lwt/zFB6QB
Js8JHmjlv6+9Al7thDroA4avrRtkU/lBZSlzBPUKHaYSU02KmQXWFKU2rRoa6W6w
Mv/4SjWLcW5FhF5zRc5b0u/KI8SbC/j7imz3h6UKrZrTRHXXXxybGTLC2HGgm9El
UB2IPd7iJ3GvZycrgPmLZ9f45Vty3RB1AfTw87QTzB7jRDE1HRNIxxDOroF4L+b+
xdJiQ8PJ5jjiQkmty7wCKIv+iyIAg1Xs1UxMVZ76sBa6E0PlFtocPIM+oyjWS/2N
Ch4sku106muNEewNa1iy3rkwSskX71S0AtUjdY5iJKJ6d1uFnvyYvH6I0x9fAgMB
AAGjUzBRMB0GA1UdDgQWBBRFuRUd9i82pOLvHZYdI10KinCm4DAfBgNVHSMEGDAW
gBRFuRUd9i82pOLvHZYdI10KinCm4DAPBgNVHRMBAf8EBTADAQH/MA0GCSqGSIb3
DQEBCwUAA4IBAQAGRiLy4pEbh9qdi/WLpOSGc6gFYLH2S7l1Ez+D2cTYbCif91r3
Y6j4E21eXhFSRHYKz99aHv0LpwwwAbCGQTScm1Mj8Zp0q6ZWp+SY1HbKP4iurXUL
HqlLr/oliPmT2J2s2OJ9HMRJa4dwDVCaDuUOADiSztkt8plkcwiXq82wtWKlLu/0
YMahuVhPtWqLGQTcdAA+8qSef1eiqybxaf/2f30Ehvq5jGknHyxNmkzJAYSI9AJB
J4sNF/hd0rtNbj3Nb5KpT2vcEC12PZFt/t3uMNoKjKqtBi3bA1qfogQpTz9z97Hi
A1uGvQKTSJ+fh1XDmPZ91eb8QnMxciLEukv6
-----END CERTIFICATE-----
"""

KEY_PEM = """-----BEGIN PRIVATE KEY-----
MIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSkAgEAAoIBAQCgNihlAF8uEye9
S4Lwt/zFB6QBJs8JHmjlv6+9Al7thDroA4avrRtkU/lBZSlzBPUKHaYSU02KmQXW
FKU2rRoa6W6wMv/4SjWLcW5FhF5zRc5b0u/KI8SbC/j7imz3h6UKrZrTRHXXXxyb
GTLC2HGgm9ElUB2IPd7iJ3GvZycrgPmLZ9f45Vty3RB1AfTw87QTzB7jRDE1HRNI
xxDOroF4L+b+xdJiQ8PJ5jjiQkmty7wCKIv+iyIAg1Xs1UxMVZ76sBa6E0PlFtoc
PIM+oyjWS/2NCh4sku106muNEewNa1iy3rkwSskX71S0AtUjdY5iJKJ6d1uFnvyY
vH6I0x9fAgMBAAECggEACJjS705R22iU8/AKUqgk0F59iU4Pps454jcb9sPFaijX
QXpL2aMdbFb4HJoRW2KFGhSVUinc9mTQtdvEwD9Kd2A6G7Vf/30ymnetB95FrTW8
V1Tzn9zuRETAlxH8O3hbL3cdC1zYJUxJ4bsuJRRf6zar8QQF0o5BmHs9CU9z47AI
7uQA7HTimJfQ64RLE/hpIsZ/RU8WGpjmCfHm/39vu4N0+2iSB7VA4CPjsf7FtvZ6
rhb9ZcrQq6ExyKCRndr7pEpboWLRI97K5B3vAcCZpz84hz6fpSF31z1gDD19sUhB
KjgEFMqU37MaEoAQ2+igCfO6rYUiJ1FO6/GetnT3rQKBgQDP44OCx6PiIw7MFI4e
7PcVlH1F+2eCV8x75bUl7d2fTmi3KxYKOe6+bRHZMcM4d2wFPBsM2zQi15zkxfQE
B2fOIEphOkWx7myuglmbFitkjzRp7IeYcwfg9kzfx7QP7gRRi3YIwW90PB0qPxNC
9rnRJqt3C+5G2sLYTi3mK0drGwKBgQDFSfuZq9L+1ezFdWfuX+hVfIpKB/3CMs3p
B6r+VG95mMO909cuO3sYQrvF37CshhUd73XzS1yTi1x8SUxtTZ3e8oZb+dTiWRar
IvXHs8P5TMA/Pm18CmsW/YF4e+fPtyntrXfVPrYRkD3B4yhfntQhHRgeztY8Ik2f
vMLnOJv9DQKBgDN/rfV41U1Q1/qQYQCiPTdYWIw8klDExUAwEGb7/PnY57Hwd35D
CbScul4uqKjVVKobUKwnpUu4VAKMUz2oQ/vZHfPmBpvkb4HvgpkbrdY0b4yJ7rFC
VcJR4YtSInYLxYAZ5zyWBrEpryPnCjN9gVyhkrpj9zwQN1J0U4SAVinfAoGBAJZl
l8/GFMr/+cdtgRVPN6YzkphtDx2D7US/+7J2W6SuuEl1vIwZ+/S6qrpllCFw9Zgk
fB5ETQaNLqvwlLqeeMMEzzg+c/M5RvafaA4dFEBwKf4McRomNw0HpDNdAZJvZx8x
JjEB5XnuI6YyrQx33+5+Z2zU8KxW2iXzmAD8Pq3hAoGBAJqbz0PSwvlLS+ml+E5t
jQikMJaik3a4BqG7l5uABk8EVzIX5PmCvZN2ZzXk+X1bTDknSCmTawauZCB2zgKW
IGxCf2KGZSNEkaSxMfIe+n2fohKy9AMPnmMjfEeGV8kId59waub2fNk7D6CxJ0Xx
TkzAR1RwEcnVX3mUh788p3jd
-----END PRIVATE KEY-----
"""


def _subnet_ip(sender):
    local = all_local_ips()
    parts = str(sender).split(".")
    if len(parts) == 4:
        prefix = ".".join(parts[:3])
        for ip in local:
            if ip.startswith(prefix + "."):
                return ip
    return local[0] if local else "127.0.0.1"


# ---------------- protobuf CastMessage (field 1..7) ----------------
def _varint(value):
    value = int(value)
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _read_varint(data, offset):
    result = 0
    shift = 0
    while offset < len(data) and shift <= 35:
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, offset
        shift += 7
    return result, offset


def _pb_string(field, text):
    raw = str(text).encode("utf-8")
    return _varint((field << 3) | 2) + _varint(len(raw)) + raw


def _pb_int(field, value):
    return _varint(field << 3) + _varint(value)


def encode_cast_message(namespace, payload, source="receiver-0", destination="sender-0"):
    text = json.dumps(payload, ensure_ascii=False)
    return (
        _pb_int(1, 1)
        + _pb_string(2, source)
        + _pb_string(3, destination)
        + _pb_string(4, namespace)
        + _pb_int(5, 0)
        + _pb_string(6, text)
    )


def decode_cast_message(data):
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
    try:
        fields[6] = json.loads(fields.get(6, b"{}").decode("utf-8", "replace"))
    except Exception:
        fields[6] = {}
    for key in (2, 3, 4):
        if key in fields:
            fields[key] = fields[key].decode("utf-8", "replace")
    return fields


# ---------------- DNS helpers ----------------
def _xml(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _dns_name(name):
    out = bytearray()
    for label in str(name).strip(".").split("."):
        raw = label.encode("ascii", "replace")
        out.append(len(raw))
        out.extend(raw)
    out.append(0)
    return bytes(out)


def _dns_read_name(data, offset):
    labels = []
    jumped = False
    end = offset
    while offset < len(data):
        length = data[offset]
        if length & 0xC0 == 0xC0:
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if not jumped:
                end = offset + 2
            offset = pointer
            jumped = True
            continue
        offset += 1
        if length == 0:
            if not jumped:
                end = offset
            break
        labels.append(data[offset:offset + length].decode("ascii", "replace"))
        offset += length
    return ".".join(labels) + ".", end


def _dns_rr(name, rtype, ttl, rdata, question_name=""):
    encoded = b"\xc0\x0c" if name == question_name else _dns_name(name)
    return encoded + struct.pack("!HHIH", rtype, 1, ttl, len(rdata)) + rdata


class CastManager:
    def __init__(self):
        self.started = False
        self.port = CAST_PORT
        self.tls_port = TLS_PORT
        self.http_port = HTTP_PORT
        self.clients = 0
        self.transport_state = "STOPPED"
        self.current_uri = ""
        self.current_app = ""
        self.session_id = ""
        self.volume = 1.0
        self.muted = False
        self.apps = list(DIAL_APPS)
        self.events = deque(maxlen=40)
        self.http_log = deque(maxlen=25)
        self.ssdp = {"started": False, "searchCount": 0, "notifyCount": 0,
                     "interfaces": all_local_ips(), "location": "", "responseLog": deque(maxlen=12)}
        self.mdns = {"started": False, "queries": 0, "replies": 0,
                     "interfaces": all_local_ips(), "service": "_googlecast._tcp.local",
                     "instance": INSTANCE_FQDN}
        self.last_event = "Chưa có sự kiện"
        self._player_heartbeat = 0.0
        self._threads = []
        self._stop = threading.Event()
        self._tls_ready = False
        self._http_ready = False
        self._ssdp_sock = None
        self._mdns_sock = None
        self._tls_server = None
        self._loop = None
        self._http_server = None
        self._zeroconf = None
        self._service_info = None
        self.media_callback = None
        self.transport_callback = None

    # ---------------- state ----------------
    def _record(self, kind, **extra):
        item = {"type": kind, "time": time.strftime("%H:%M:%S")}
        item.update(extra)
        self.events.append(item)
        self.last_event = f"{kind}: " + " ".join(
            f"{key}={str(value)[:80]}" for key, value in extra.items()
        )
        if not self.last_event.strip():
            self.last_event = kind

    def port_conflicts(self):
        """Các tiến trình đang LISTEN 8008/8009 (thường là app Flutter cũ)."""
        from .system import netstat

        conflicts = {}
        for row in netstat():
            if (row.get("state") == "LISTENING"
                    and row.get("port") in (self.port, self.tls_port)):
                conflicts[row["port"]] = row
        return conflicts

    def free_ports(self):
        """Kết thúc tiến trình chiếm 8008/8009, trả về danh sách đã kill."""
        killed = []
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        for port, row in self.port_conflicts().items():
            pid = str(row.get("pid") or "")
            if not pid or pid == str(os.getpid()):
                continue
            try:
                subprocess.run(
                    ["taskkill", "/PID", pid, "/F"], capture_output=True,
                    timeout=8, creationflags=flags,
                )
                killed.append((port, pid, row.get("process", "")))
            except Exception:
                pass
        if killed:
            self._record("port_freed", killed=str(killed))
        return killed

    def status(self):
        return {
            "started": self.started,
            "port": self.port,
            "tlsPorts": [self.tls_port],
            "httpPort": self.http_port,
            "clients": self.clients,
            "tlsReady": self._tls_ready,
            "httpReady": self._http_ready,
            "transportState": self.transport_state,
            "currentUri": self.current_uri,
            "currentApp": self.current_app,
            "sessionId": self.session_id,
            "lastEvent": self.last_event,
            "volume": self.volume,
            "muted": self.muted,
            "apps": self.apps,
            "events": list(reversed(self.events)),
            "httpLog": list(reversed(self.http_log)),
        }

    def cast_status(self):
        return {"ssdp": self._public_ssdp(), "cast": self.status(), "mdns": dict(self.mdns)}

    def _public_ssdp(self):
        data = dict(self.ssdp)
        data["responseLog"] = list(reversed(data.get("responseLog", [])))
        return data

    @property
    def player_alive(self):
        return time.time() - self._player_heartbeat < 12

    def heartbeat_player(self):
        self._player_heartbeat = time.time()
        return {"success": True}

    def player_current(self):
        return {
            "uri": self.current_uri,
            "title": self.current_app,
            "sessionId": self.session_id,
            "transportState": self.transport_state,
        }

    @staticmethod
    def resolve_url(parameters, app=""):
        parameters = parameters or {}
        for key in ("url", "uri", "contentId", "mediaUrl", "videoId", "v"):
            value = parameters.get(key)
            if value and str(value).startswith(("http://", "https://")):
                return str(value)
        if "youtube" in str(app).lower() or str(app) in ("233637DE", "YouTube"):
            video = parameters.get("v") or parameters.get("videoId")
            if not video and parameters.get("contentId"):
                content = str(parameters["contentId"])
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", content):
                    video = content
            if video:
                url = f"https://www.youtube.com/watch?v={video}"
                for key, prefix in (("list", "&list="), ("t", "&t=")):
                    if parameters.get(key):
                        url += prefix + str(parameters[key])
                return url
            content = parameters.get("contentId")
            if content and str(content).startswith(("http://", "https://")):
                return str(content)
        if re.fullmatch(r"[0-9a-fA-F]{8}", str(app)):
            return ""
        return f"https://www.{str(app).lower()}.com" if app else ""

    def launch(self, url="", app="Browser", sender="Dashboard"):
        url = str(url or "").strip()
        if not url:
            url = self.resolve_url({}, str(app))
        if not url:
            self._record("launch_without_url", sender=sender, app=app,
                         error="Google Cast mirroring chưa được hỗ trợ. Hãy cast một link media cụ thể.")
            return {"success": False, "error": "Sender không gửi URL media (có thể đang Cast màn hình)."}
        self.current_uri = url
        self.current_app = str(app or "Browser")
        self.session_id = "pcns-" + str(int(time.time() * 1_000_000))
        self.transport_state = "PLAYING"
        self._record("launch", sender=sender, app=self.current_app, url=url[:200])
        if self.media_callback or not self.player_alive:
            self._open_player(url, self.current_app)
        return self.status()

    def stop_app(self, app=""):
        self.transport_state = "STOPPED"
        self.current_uri = ""
        self.current_app = ""
        self.session_id = ""
        self._record("stop", app=app)
        return self.status()

    def set_media_uri(self, url):
        self.current_uri = str(url or "")
        self._record("set_uri", url=self.current_uri[:200])

    def set_volume(self, level):
        self.volume = max(0.0, min(1.0, float(level)))

    def set_muted(self, muted):
        self.muted = bool(muted)

    def _open_player(self, url, title="Media"):
        if self.media_callback:
            self._record("open_in_app", url=url[:200])
            try:
                self.media_callback(url, str(title))
            except Exception as exc:
                self._record("error", error=str(exc)[:200])
            return
        from urllib.parse import quote
        target = (
            f"http://127.0.0.1:{self.http_port}/player.html"
            f"?src={quote(url, safe='')}&title={quote(str(title), safe='')}"
        )
        self._record("open_player", url=target[:220])
        try:
            if os.name == "nt":
                subprocess.Popen(
                    ["cmd", "/c", "start", "", target],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                webbrowser.open(target)
        except Exception as exc:
            self._record("error", error=str(exc)[:200])

    # ---------------- lifecycle ----------------
    def start(self):
        if self.started:
            return True
        self.started = True
        self._stop.clear()
        self._tls_ready = False
        self._http_ready = False
        self.ssdp["started"] = True
        self.mdns["started"] = True
        threads = [
            ("ssdp", self._ssdp_loop),
            ("cast8008", self._cast_http_loop),
            ("tls", self._tls_loop),
        ]
        for name, target in threads:
            thread = threading.Thread(target=target, name="cast-" + name, daemon=True)
            thread.start()
            self._threads.append(thread)
        self._start_mdns()
        if self._tls_ready and self._http_ready:
            self._record("ready")
        else:
            self._record("partial", tls=self._tls_ready, http=self._http_ready)
        return True

    def _start_mdns(self):
        """Dùng zeroconf để quảng bá _googlecast._tcp.local (ổn định trên Windows)."""
        try:
            from zeroconf import ServiceInfo, Zeroconf

            ip = all_local_ips()[0] if all_local_ips() else "127.0.0.1"
            properties = {
                "id": UUID.replace("-", "").upper(),
                "fn": "PC NetShare Receiver",
                "md": "PC NetShare",
                "ve": "1.0",
                "ic": "",
                "rs": "0",
                "sf": "0x1",
            }
            info = ServiceInfo(
                "_googlecast._tcp.local.",
                INSTANCE_FQDN + ".",
                addresses=[socket.inet_aton(ip) for ip in all_local_ips()],
                port=self.tls_port,
                properties=properties,
                server=HOST_NAME + ".",
            )
            zc = Zeroconf()
            zc.register_service(info)
            self._zeroconf = zc
            self._service_info = info
            self.mdns["started"] = True
            self.mdns["replies"] += 1
            self.mdns["lastReplyBytes"] = len(str(info))
            self._record("mdns_ready", ip=ip, port=self.tls_port)
        except Exception as exc:
            self.mdns["started"] = False
            self.mdns["lastError"] = str(exc)[:200]
            self._record("error", error=f"mDNS: {str(exc)[:160]}")

    def stop(self):
        if not self.started:
            return True
        self._stop.set()
        for sock in (self._ssdp_sock, self._mdns_sock):
            try:
                if sock:
                    sock.close()
            except OSError:
                pass
        if self._http_server:
            try:
                self._http_server.shutdown()
            except Exception:
                pass
        if self._zeroconf:
            try:
                self._zeroconf.unregister_service(self._service_info)
                self._zeroconf.close()
            except Exception:
                pass
            self._zeroconf = None
            self._service_info = None
        if self._loop and self._tls_server:
            try:
                self._loop.call_soon_threadsafe(self._tls_server.close)
            except Exception:
                pass
        self.started = False
        self.ssdp["started"] = False
        self.mdns["started"] = False
        self._record("stop_service")
        return True

    # ---------------- SSDP ----------------
    @staticmethod
    def _join_group(sock, group):
        port = 1900 if group == SSDP_GROUP else 5353
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except OSError:
            pass
        try:
            sock.bind(("", port))
        except OSError:
            try:
                sock.bind(("", 0))
            except OSError:
                pass
        for ip in all_local_ips():
            try:
                sock.setsockopt(
                    socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                    socket.inet_aton(group) + socket.inet_aton(ip),
                )
                return True
            except OSError:
                continue
        try:
            sock.setsockopt(
                socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                socket.inet_aton(group) + socket.inet_aton("0.0.0.0"),
            )
            return True
        except OSError:
            return False

    def _ssdp_response(self, target, ip):
        lines = [
            "HTTP/1.1 200 OK",
            "CACHE-CONTROL: max-age=1800",
            "EXT:",
            f"LOCATION: http://{ip}:{self.http_port}/description.xml",
            'OPT: "http://schemas.upnp.org/upnp/1/0/"; ns=01',
            f"SERVER: {SERVER_HEADER}",
            f"ST: {target}",
            f"USN: uuid:{UUID}" + ("" if target == f"uuid:{UUID}" else f"::{target}"),
        ]
        if "dial" in target:
            lines.append(f"APPLICATION-URL: http://{ip}:{self.http_port}/dial")
        return "\r\n".join(lines) + "\r\n\r\n"

    def _ssdp_notify(self, target, ip, alive=True):
        lines = ["NOTIFY * HTTP/1.1", f"HOST: {SSDP_GROUP}:1900"]
        if alive:
            lines += [
                "CACHE-CONTROL: max-age=1800",
                f"LOCATION: http://{ip}:{self.http_port}/description.xml",
                f"NT: {target}",
                "NTS: ssdp:alive",
                f"SERVER: {SERVER_HEADER}",
            ]
        else:
            lines += ["NT: " + target, "NTS: ssdp:byebye"]
        lines.append(f"USN: uuid:{UUID}" + ("" if target == f"uuid:{UUID}" else f"::{target}"))
        if "dial" in target and alive:
            lines.append(f"APPLICATION-URL: http://{ip}:{self.http_port}/dial")
        return "\r\n".join(lines) + "\r\n\r\n"

    def _ssdp_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._join_group(sock, SSDP_GROUP)
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
        except OSError:
            pass
        sock.settimeout(0.5)
        self._ssdp_sock = sock
        next_notify = time.time()
        while not self._stop.is_set():
            try:
                data, address = sock.recvfrom(8192)
            except socket.timeout:
                data = None
            except OSError:
                break
            if data:
                text = data.decode("utf-8", "replace")
                if text.upper().startswith("M-SEARCH") and "ssdp:discover" in text.lower():
                    self.ssdp["searchCount"] += 1
                    ip = _subnet_ip(address[0])
                    self.ssdp["location"] = f"http://{ip}:{self.http_port}/description.xml"
                    st = "ssdp:all"
                    match = re.search(r"(?im)^ST:\s*(.+)$", text)
                    if match:
                        st = match.group(1).strip()
                    mx = 1
                    match = re.search(r"(?im)^MX:\s*(\d+)", text)
                    if match:
                        mx = max(0, min(5, int(match.group(1))))
                    targets = TARGETS if st in ("ssdp:all", "") else [st]
                    payload = "".join(self._ssdp_response(target, ip) for target in targets)
                    delay = random.uniform(0, min(1.0, mx))
                    threading.Timer(
                        delay,
                        lambda payload=payload, address=address: self._send_udp(sock, payload, address),
                    ).start()
                    self.ssdp["responseLog"].append({
                        "time": time.strftime("%H:%M:%S"), "st": st, "ip": ip,
                    })
            if time.time() >= next_notify:
                next_notify = time.time() + 30
                for ip in all_local_ips():
                    for target in TARGETS:
                        self._send_multicast(
                            sock, self._ssdp_notify(target, ip), SSDP_GROUP, 1900, ip
                        )
                self.ssdp["notifyCount"] += len(TARGETS)
        try:
            for ip in all_local_ips():
                for target in TARGETS:
                    self._send_udp(sock, self._ssdp_notify(target, ip, False), (SSDP_GROUP, 1900))
        except OSError:
            pass

    @staticmethod
    def _send_udp(sock, text, address):
        try:
            sock.sendto(text.encode("utf-8"), address)
        except OSError:
            pass

    @staticmethod
    def _send_multicast(sock, text, group, port, interface_ip):
        try:
            sock.setsockopt(
                socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                socket.inet_aton(interface_ip),
            )
        except OSError:
            pass
        try:
            sock.sendto(text.encode("utf-8"), (group, port))
        except OSError:
            pass

    def send_notify_now(self):
        """Gửi NOTIFY alive ngay trên mọi interface (để điện thoại quét thấy)."""
        if not self._ssdp_sock:
            return False
        for ip in all_local_ips():
            for target in TARGETS:
                self._send_multicast(
                    self._ssdp_sock, self._ssdp_notify(target, ip),
                    SSDP_GROUP, 1900, ip,
                )
        self.ssdp["notifyCount"] += len(TARGETS)
        self._record("notify_now", ips=all_local_ips())
        return True

    # ---------------- mDNS ----------------
    def _mdns_answers(self, name, rtype, ip):
        answer_type = rtype if rtype in (1, 12, 16, 33, 255) else 255
        records = []
        if name in ("_services._dns-sd._udp.local.", "_services._dns-sd._udp.local"):
            if answer_type in (12, 255):
                records.append((name, 12, 4500, _dns_name("_googlecast._tcp.local")))
        elif name.lower().startswith("_googlecast._tcp.local"):
            if answer_type in (12, 255):
                records.append((name, 12, 4500, _dns_name(INSTANCE_FQDN)))
        elif name.lower().startswith(INSTANCE.lower()):
            if answer_type in (33, 255):
                srv = struct.pack("!HHH", 0, 0, self.tls_port) + _dns_name(HOST_NAME)
                records.append((name, 33, 120, srv))
            if answer_type in (16, 255):
                txts = [
                    "id=" + UUID.replace("-", "").upper(),
                    "fn=PC NetShare Receiver", "md=PC NetShare", "ve=1.0",
                    "ic=", "rs=0", "sf=0x1",
                ]
                rdata = b"".join(bytes([len(item)]) + item.encode("utf-8") for item in txts)
                records.append((name, 16, 4500, rdata))
            if answer_type in (1, 255):
                records.append((name, 1, 120, socket.inet_aton(ip)))
        elif name.lower().startswith(HOST_NAME.lower()):
            if answer_type in (1, 255):
                records.append((name, 1, 120, socket.inet_aton(ip)))
        return records

    def _mdns_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._join_group(sock, MDNS_GROUP)
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
        except OSError:
            pass
        sock.settimeout(0.5)
        self._mdns_sock = sock
        while not self._stop.is_set():
            try:
                data, address = sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < 12:
                continue
            ident, flags, qd, an, ns, ar = struct.unpack("!HHHHHH", data[:12])
            if flags & 0x8000 or not (1 <= qd <= 32):
                continue
            offset = 12
            question_bytes = b""
            name, qtype = "", 255
            for index in range(qd):
                start = offset
                name, offset = _dns_read_name(data, offset)
                if offset + 4 > len(data):
                    break
                qtype, qclass = struct.unpack("!HH", data[offset:offset + 4])
                offset += 4
                if index == 0:
                    question_bytes = data[start:offset]
            if not name:
                continue
            self.mdns["queries"] += 1
            self.mdns["lastQuery"] = name
            ip = _subnet_ip(address[0])
            records = self._mdns_answers(name, qtype, ip)
            if not records:
                continue
            body = bytearray()
            for record_name, rtype, ttl, rdata in records:
                body.extend(_dns_rr(record_name, rtype, ttl, rdata, name))
            response = struct.pack("!HHHHHH", ident, 0x8400, 1, len(records), 0, 0)
            response += question_bytes + bytes(body)
            self.mdns["replies"] += 1
            self.mdns["lastReplyBytes"] = len(response)
            try:
                sock.sendto(response, (MDNS_GROUP, 5353))
            except OSError:
                pass
            try:
                sock.sendto(response, address)
            except OSError:
                pass

    # ---------------- HTTP on cast port (8008) ----------------
    def _cast_http_loop(self):
        manager = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/ssdp/device-desc.xml"):
                    body = manager.dial_descriptor().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/xml")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                elif self.path.startswith("/live/screen.ts"):
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp2t")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    from ..services import ams
                    ffmpeg_exe = ams.ffmpeg_bin()
                    cmd = [
                        ffmpeg_exe, "-hide_banner", "-loglevel", "quiet",
                        "-f", "gdigrab", "-framerate", "30", "-i", "desktop",
                        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                        "-pix_fmt", "yuv420p", "-f", "mpegts", "-"
                    ]
                    proc = subprocess.Popen(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    )
                    try:
                        while True:
                            chunk = proc.stdout.read(64 * 1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    except Exception:
                        pass
                    finally:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    return
                body = b"PC NetShare CastV2 receiver. WebSocket required."
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        try:
            server = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
            server.allow_reuse_address = True
            self._http_server = server
            self._http_ready = True
            server.serve_forever()
        except OSError as exc:
            self._http_ready = False
            self._record("error", error=f"HTTP {self.port}: {str(exc)[:150]}")

    def dial_descriptor(self):
        apps = "".join(f"<app><name>{name}</name></app>" for name in DIAL_APPS)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<root xmlns="urn:dial-multiscreen-org:schemas:dial" dialVer="2.1">'
            f'<name>{INSTANCE}</name><options allowStop="true"/>'
            f'<service>urn:dial-multiscreen-org:service:dial:1</service>'
            f'<applicationUrl>http://{_subnet_ip(all_local_ips()[0] if all_local_ips() else "127.0.0.1")}:'
            f'{self.http_port}/dial</applicationUrl>{apps}</root>'
        )

    # ---------------- CastV2 TLS ----------------
    def _ssl_context(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cert_dir = CONFIG_DIR / "cast"
        cert_dir.mkdir(parents=True, exist_ok=True)
        cert = cert_dir / "cast_cert.pem"
        key = cert_dir / "cast_key.pem"
        if not cert.exists():
            cert.write_text(CERT_PEM, encoding="utf-8")
        if not key.exists():
            key.write_text(KEY_PEM, encoding="utf-8")
        context.load_cert_chain(str(cert), str(key))
        return context

    def _tls_loop(self):
        asyncio.run(self._tls_serve())

    async def _tls_serve(self):
        manager = self
        try:
            server = await asyncio.start_server(
                manager._tls_client, "0.0.0.0", self.tls_port,
                ssl=manager._ssl_context(), reuse_address=True,
            )
            self._tls_server = server
            self._loop = asyncio.get_running_loop()
            manager._tls_ready = True
            manager._record("tls_ready", port=manager.tls_port)
            async with server:
                await server.serve_forever()
        except Exception as exc:
            manager._tls_ready = False
            manager._record("error", error=f"TLS {manager.tls_port}: {str(exc)[:160]}")

    async def _tls_client(self, reader, writer):
        manager = self
        manager.clients += 1
        manager._record("tls_connect")
        source = "sender-0"
        try:
            while True:
                header = await reader.readexactly(4)
                length = struct.unpack(">I", header)[0]
                if length > 4 * 1024 * 1024:
                    break
                payload = await reader.readexactly(length)
                message = decode_cast_message(payload)
                namespace = message.get(4, "")
                body = message.get(6) or {}
                source = message.get(2) or source
                if namespace == NS_CONNECTION and body.get("type") == "CONNECT":
                    await self._reply(writer, namespace, {"type": "CONNECT_RESPONSE"}, source)
                elif namespace == NS_HEARTBEAT and body.get("type") == "PING":
                    await self._reply(writer, namespace, {"type": "PONG"}, source)
                elif namespace == NS_RECEIVER:
                    manager._record("castv2", namespace=namespace,
                                    payload=json.dumps(body, ensure_ascii=False)[:240])
                    await self._handle_receiver(writer, body, source)
                elif namespace == NS_MEDIA:
                    manager._record("castv2", namespace=namespace,
                                    payload=json.dumps(body, ensure_ascii=False)[:240])
                    await self._handle_media(writer, body, source)
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        except Exception as exc:
            manager._record("error", error=str(exc)[:160])
        finally:
            manager.clients = max(0, manager.clients - 1)
            try:
                writer.close()
            except Exception:
                pass

    async def _reply(self, writer, namespace, payload, source):
        data = encode_cast_message(namespace, payload, destination=source)
        writer.write(struct.pack(">I", len(data)) + data)
        await writer.drain()

    async def _handle_receiver(self, writer, body, source):
        kind = body.get("type")
        request = body.get("requestId", 0)
        if kind == "GET_STATUS":
            await self._reply(writer, NS_RECEIVER, {
                "type": "RECEIVER_STATUS", "requestId": request,
                "status": {
                    "applications": [{
                        "appId": self.current_app or "CC1AD845",
                        "displayName": self.current_app or "CC1AD845",
                        "sessionId": self.session_id or "pcns-idle",
                        "statusText": "PC NetShare Receiver",
                        "transportId": "pcns-media-transport",
                    }],
                    "volume": {"level": self.volume, "muted": self.muted},
                    "isActiveInput": False, "isStandBy": False,
                },
            }, source)
        elif kind == "LAUNCH":
            app = body.get("appId") or "Browser"
            params = body.get("parameters") or {}
            url = self.resolve_url(params, app)
            self.launch(url, app, sender="CastV2")
            await self._handle_receiver(writer, {"type": "GET_STATUS", "requestId": request}, source)
        elif kind == "STOP":
            self.stop_app()
            await self._handle_receiver(writer, {"type": "GET_STATUS", "requestId": request}, source)
        elif kind == "GET_APP_AVAILABILITY":
            ids = body.get("appIds") or DIAL_APPS
            await self._reply(writer, NS_RECEIVER, {
                "type": "APP_AVAILABILITY", "requestId": request,
                "availability": [{"appId": item, "available": True} for item in ids],
            }, source)

    async def _handle_media(self, writer, body, source):
        kind = body.get("type")
        request = body.get("requestId", 0)
        if kind == "LOAD":
            media = body.get("media") or {}
            url = (media.get("contentId") or media.get("contentUrl")
                   or media.get("videoId") or "")
            title = (media.get("metadata") or {}).get("title") or "CC1AD845"
            if (not url and media.get("videoId")):
                url = str(media.get("videoId"))
            if url and not str(url).startswith(("http://", "https://")):
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", str(url)):
                    url = f"https://www.youtube.com/watch?v={url}"
            if url:
                self.launch(url, title, sender="CastV2/LOAD")
            else:
                self._record("launch_without_url", sender="CastV2/LOAD",
                             app=title, error="Sender không gửi URL media.")
        elif kind == "PLAY":
            self.transport_state = "PLAYING"
            if self.transport_callback:
                self.transport_callback("play")
        elif kind == "PAUSE":
            self.transport_state = "PAUSED_PLAYBACK"
            if self.transport_callback:
                self.transport_callback("pause")
        elif kind == "STOP":
            self.stop_app()
            if self.transport_callback:
                self.transport_callback("stop")
        await self._reply(writer, NS_MEDIA, {
            "type": "MEDIA_STATUS", "requestId": request,
            "status": [{
                "mediaSessionId": 1,
                "playerState": "PLAYING" if self.current_uri else "IDLE",
                "currentTime": 0.0,
                "volume": {"level": self.volume, "muted": self.muted},
                "media": {
                    "contentId": self.current_uri, "contentType": "video/mp4",
                    "duration": None,
                    "metadata": {"metadataType": 0, "title": self.current_app},
                },
            }],
        }, source)


CAST = CastManager()


# ---------------- HTTP API helpers cho server chính ----------------
def handle_cast_get(handler, route, query):
    if route == "/api/cast/status":
        handler._json(CAST.cast_status())
        return True
    if route == "/api/cast/player/current":
        handler._json(CAST.player_current())
        return True
    if route == "/api/cast/launch":
        CAST.launch((query.get("url") or [""])[0], (query.get("app") or ["Browser"])[0])
        handler._json(CAST.status())
        return True
    if route == "/player.html":
        from .cast_player import PLAYER_HTML
        handler._send_bytes(PLAYER_HTML.encode("utf-8"), "text/html; charset=utf-8",
                            cache="no-store")
        return True
    if route == "/description.xml":
        handler._send_bytes(CAST.dial_descriptor().encode("utf-8"),
                            "application/xml; charset=utf-8")
        return True
    return False


def handle_cast_post(handler, route, body):
    if route == "/api/cast/launch":
        url = body.get("url") or ""
        if not url:
            handler._json({"success": False, "error": "Thiếu URL cần phát"}, 400)
            return True
        if not CAST.started:
            handler._json({"success": False, "error": "Cast receiver chưa sẵn sàng"}, 503)
            return True
        handler._json(CAST.launch(url, body.get("app") or "Browser"))
        return True
    if route == "/api/cast/stop":
        handler._json(CAST.stop_app())
        return True
    if route == "/api/cast/player/heartbeat":
        handler._json(CAST.heartbeat_player())
        return True
    if route == "/api/media/open-window":
        url = body.get("url") or ""
        if url:
            CAST._open_player(url, body.get("title") or "Media")
        handler._json({"success": bool(url)})
        return True
    return False


def self_test():
    """Kiểm tra cổng receiver trên từng IP của máy (dùng để chẩn đoán)."""
    import urllib.request

    results = []
    for ip in all_local_ips():
        row = {"ip": ip, "tls": False, "http": False, "marker": False}
        try:
            with socket.create_connection((ip, CAST.tls_port), timeout=2):
                row["tls"] = True
        except OSError:
            pass
        try:
            with urllib.request.urlopen(
                f"http://{ip}:{CAST.port}/ssdp/device-desc.xml", timeout=3
            ) as response:
                body = response.read().decode("utf-8", "replace")
                row["http"] = response.status == 200
                row["marker"] = "urn:dial-multiscreen-org" in body.lower()
        except Exception:
            pass
        results.append(row)
    return results
