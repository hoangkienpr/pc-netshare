"""Dịch vụ hệ thống Windows — thay thế phần backend Dart."""
from __future__ import annotations

import ctypes
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import logging
    import pyftpdlib.log
    logging.getLogger("pyftpdlib").setLevel(logging.CRITICAL)
    pyftpdlib.log.logger.info = lambda *a, **k: None
    pyftpdlib.log.logger.debug = lambda *a, **k: None
    pyftpdlib.log.logger.warning = lambda *a, **k: None
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer as ThreadingFTPServer
    ThreadingFTPServer._log_start = lambda self: None
    ThreadingFTPServer.allow_reuse_address = True
    FTP_AVAILABLE = True
except Exception:
    FTP_AVAILABLE = False
    DummyAuthorizer = None
    FTPHandler = None
    ThreadingFTPServer = None

APPDATA = os.environ.get("APPDATA", str(Path.home()))
CONFIG_DIR = Path(APPDATA) / "PCNetShare"
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = CONFIG_DIR / "config_py.json"

SHARE_NAME = "PCNetShare"
HTTP_PORT = 8080
SMB_PORT = 445

SERVICE_NAMES = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP",
    110: "POP3", 123: "NTP", 135: "MS-RPC", 139: "NetBIOS", 143: "IMAP",
    443: "HTTPS", 445: "SMB", 465: "SMTPS", 587: "SMTP", 631: "IPP",
    873: "rsync", 993: "IMAPS", 995: "POP3S", 1080: "SOCKS",
    1433: "MSSQL", 1521: "Oracle", 1883: "MQTT", 1900: "UPnP",
    2049: "NFS", 2121: "FTP", 3000: "Dev", 3128: "Proxy", 3306: "MySQL",
    3389: "RDP", 5060: "SIP", 5432: "PostgreSQL", 5900: "VNC",
    6379: "Redis", 8000: "HTTP", 8008: "Cast", 8009: "Cast TLS",
    8080: "HTTP", 8443: "HTTPS", 8888: "HTTP", 9090: "Admin",
    9200: "Elasticsearch", 27017: "MongoDB",
}

VENDORS = {
    "000c29": "VMware", "001a2b": "VMware", "005056": "VMware",
    "b827eb": "Raspberry Pi", "dca632": "Raspberry Pi",
    "3c22fb": "Apple", "a483e7": "Apple", "001b63": "Apple",
    "6cadf8": "Azurewave", "f09fc2": "Ubiquiti", "18b430": "Nest",
}


def run(cmd, timeout=10):
    """Chạy lệnh hệ thống mà không bật cửa sổ console lên."""
    kwargs = dict(capture_output=True, text=True, timeout=timeout, shell=False)
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, **kwargs)
        return r.stdout or ""
    except Exception:
        return ""


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _parse_interface_ips(text: str) -> list:
    result = []
    header = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if not raw.startswith((" ", "\t")) and line.endswith(":"):
            header = line[:-1]
        match = re.match(r"IPv4[^\r\n]*?:\s*(\d{1,3}(?:\.\d{1,3}){3})", line, re.I)
        if not match:
            continue
        ip = match.group(1)
        if ip.startswith(("127.", "169.254.")):
            continue
        name = (header + " " + line).lower()
        if any(key in name for key in ("wi-fi", "wifi", "wireless", "wlan", "không dây")):
            kind = "wifi"
        elif any(key in name for key in ("ethernet", "local area", "cục bộ")):
            kind = "lan"
        else:
            kind = "other"
        if not any(item["ip"] == ip for item in result):
            result.append({"ip": ip, "name": header, "kind": kind})
    order = {"wifi": 0, "lan": 1, "other": 2}
    result.sort(key=lambda item: order.get(item["kind"], 3))
    return result


_iface_cache = (0.0, [])


def interface_ips() -> list:
    """IP theo adapter, WiFi trước, dùng chung cho link và web."""
    global _iface_cache
    now = time.time()
    if _iface_cache[1] and now - _iface_cache[0] < 4:
        return list(_iface_cache[1])
    result = []
    try:
        result = _parse_interface_ips(run(["ipconfig"], timeout=8))
    except Exception:
        pass
    _iface_cache = (now, result)
    return list(result)


def all_local_ips() -> list:
    result = [item["ip"] for item in interface_ips()]
    try:
        for iface in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = iface[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                if ip not in result:
                    result.append(ip)
    except Exception:
        pass
    try:
        for iface in __import__("socket").gethostbyname_ex(socket.gethostname())[2]:
            if iface not in result and not iface.startswith("127."):
                result.append(iface)
    except Exception:
        pass
    return result or [local_ip_auto()]


def pick_ip_for_subnet(target_ip="") -> str:
    """Chọn IP LAN cùng subnet với thiết bị đích (TV), ưu tiên WiFi."""
    parts = str(target_ip or "").split(".")
    prefix = ".".join(parts[:3]) if len(parts) == 4 else ""
    if prefix:
        for item in interface_ips():
            if item["ip"].startswith(prefix + "."):
                return item["ip"]
    for item in interface_ips():
        if item.get("kind") == "wifi":
            return item["ip"]
    local = all_local_ips()
    return local[0] if local else "127.0.0.1"


def local_ip_auto() -> str:
    adapters = interface_ips()
    if adapters:
        return adapters[0]["ip"]
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# IP ưu tiên do người dùng chọn; rỗng = tự phát hiện.
_preferred_ip = ""


def set_preferred_ip(ip: str):
    global _preferred_ip
    _preferred_ip = ip.strip()


def _ip_is_local(ip: str) -> bool:
    """Kiểm tra nhanh IP có còn tồn tại trên máy không (bind UDP thử)."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((ip, 0))
        sock.close()
        return True
    except OSError:
        return False


def local_ip() -> str:
    # IP cũ có thể đã biến mất (đổi adapter/VPN) -> luôn fallback về IP thật.
    if _preferred_ip and _ip_is_local(_preferred_ip):
        return _preferred_ip
    return local_ip_auto()


def public_ip() -> str:
    try:
        with urllib.request.urlopen("https://api.ipify.org?format=json", timeout=4) as r:
            return json.loads(r.read().decode()).get("ip", "")
    except Exception:
        return ""


def ping(host: str, count: int = 3, timeout_ms: int = 800) -> dict:
    if not host.strip():
        return {"ok": False, "error": "Chưa nhập host."}
    out = run(["ping", "-n", str(count), "-w", str(timeout_ms), host.strip()], timeout=12)
    times = [float(x) for x in re.findall(r"time[=<]?\s*([\d.]+)\s*ms", out, re.I)]
    return {
        "ok": bool(times),
        "host": host,
        "sent": count,
        "received": len(times),
        "avgMs": round(sum(times) / len(times), 1) if times else 0,
        "minMs": min(times) if times else 0,
        "maxMs": max(times) if times else 0,
    }


def check_port(host: str, port: int, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def scan_ports(host: str, start: int, end: int, workers: int = 160):
    found = []
    def task(port):
        if check_port(host, port, 0.35):
            return {"port": port, "service": SERVICE_NAMES.get(port, "")}
        return None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(task, p) for p in range(start, end + 1)]
        for future in as_completed(futures):
            result = future.result()
            if result:
                found.append(result)
    found.sort(key=lambda x: x["port"])
    return found


def arp_table() -> dict:
    result = {}
    out = run(["arp", "-a"], timeout=8)
    for m in re.finditer(
        r"^\s*(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{2}(?:[-:][0-9a-fA-F]{2}){5})",
        out, re.M,
    ):
        mac = m.group(2).lower().replace(":", "-")
        if mac.startswith(("ff-ff", "00-00-00", "01-00-5e")):
            continue
        result[m.group(1)] = mac
    return result


def lan_scan(ping_sweep: bool = True) -> list:
    ip = local_ip()
    arp = arp_table()
    alive = set(arp) | {ip}
    if ping_sweep and ip.count(".") == 3:
        prefix = ".".join(ip.split(".")[:3])
        targets = [f"{prefix}.{i}" for i in range(1, 255)]
        with ThreadPoolExecutor(max_workers=48) as pool:
            for host, ok in zip(targets, pool.map(
                lambda h: ping(h, count=1, timeout_ms=200)["ok"], targets
            )):
                if ok:
                    alive.add(host)
    devices = []
    for host in sorted(alive, key=lambda x: tuple(int(p) for p in x.split(".") if p.isdigit())):
        mac = arp.get(host, "")
        devices.append({
            "ip": host,
            "mac": mac,
            "vendor": VENDORS.get(mac[:8].replace("-", ""), ""),
            "self": host == ip,
        })
    return devices


def netstat() -> list:
    out = run(["netstat", "-ano", "-p", "TCP"], timeout=10)
    task = run(["tasklist", "/FO", "CSV", "/NH"], timeout=10)
    names = {}
    for line in task.splitlines():
        m = re.search(r'"([^"]+)","(\d+)"', line)
        if m:
            names[m.group(2)] = m.group(1)
    rows = []
    for line in out.splitlines():
        cols = line.split()
        if len(cols) < 5 or cols[3] not in ("LISTENING", "ESTABLISHED", "TIME_WAIT", "CLOSE_WAIT"):
            continue
        local = cols[1]
        if ":" not in local:
            continue
        host, port = local.rsplit(":", 1)
        pid = cols[4]
        rows.append({
            "local": host, "port": int(port) if port.isdigit() else 0,
            "state": cols[3], "remote": cols[2], "pid": pid,
            "process": names.get(pid, ""),
        })
    rows.sort(key=lambda r: (r["state"], r["port"]))
    return rows


def wifi_networks() -> dict:
    out = run(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout=10)
    networks = {}
    ssid = None
    key = None
    for raw in out.splitlines():
        line = raw.strip()
        if line.startswith("SSID "):
            ssid = line.split(":", 1)[-1].strip() if ":" in line else ""
            key = None
            continue
        if not ssid or ":" not in line:
            continue
        value = line.split(":", 1)[-1].strip()
        if line.startswith("BSSID "):
            key = value
            networks.setdefault(key, {
                "ssid": ssid, "bssid": value, "auth": "", "signal": 0,
                "channel": "", "band": "",
            })
            continue
        if key is None:
            continue
        entry = networks[key]
        if line.startswith("Authentication"):
            entry["auth"] = value
        elif line.startswith("Signal"):
            entry["signal"] = int(re.sub(r"\D", "", value) or 0)
        elif line.startswith("Channel"):
            entry["channel"] = value
        elif line.startswith("Band") or line.startswith("Radio type"):
            entry["band"] = value
    current = ""
    ifaces = run(["netsh", "wlan", "show", "interfaces"], timeout=8)
    for line in ifaces.splitlines():
        if line.strip().startswith("SSID") and ":" in line:
            current = line.split(":", 1)[-1].strip()
            if current:
                break
    items = sorted(networks.values(), key=lambda x: (-x["signal"], x["ssid"]))
    return {"current": current, "networks": items}


def traceroute(host: str, max_hops: int = 15) -> list:
    out = run(["tracert", "-d", "-h", str(max_hops), "-w", "400", host.strip()], timeout=35)
    hops = []
    for line in out.splitlines():
        m = re.match(r"^\s*(\d{1,2})\s+(.+)$", line.strip())
        if not m:
            continue
        rest = m.group(2)
        times = [float(x) for x in re.findall(r"(?:<\s*)?([\d.]+)\s*ms", rest)]
        parts = rest.split()
        target = parts[-1] if parts else ""
        hops.append({
            "hop": int(m.group(1)),
            "timesMs": times,
            "host": target if "." in target or ":" in target else "",
            "line": line.strip(),
        })
    return hops


def dns_lookup(host: str, record_type: str = "A") -> dict:
    out = run(["nslookup", f"-type={record_type}", host.strip()], timeout=12)
    answers = []
    for line in out.splitlines():
        line = line.strip()
        if any(k in line for k in ("Address", "Addresses", "Canonical name", "Mail exchanger", "Name server")):
            answers.append(line.split(":", 1)[-1].strip() if ":" in line else line)
    return {"host": host, "type": record_type, "answers": answers[:30], "raw": out[:2000]}


_traffic_cache: list = []
_traffic_time: float = 0.0


def traffic(force: bool = False) -> list:
    """Cache 1.5s để timer 2s không spawn PowerShell liên tục."""
    global _traffic_cache, _traffic_time
    now = time.time()
    if not force and _traffic_cache and now - _traffic_time < 1.5:
        return _traffic_cache
    ps = ("Get-NetAdapterStatistics | Select-Object Name,ReceivedBytes,SentBytes "
          "| ConvertTo-Json -Compress")
    out = run(["powershell", "-NoProfile", "-Command", ps], timeout=10)
    try:
        data = json.loads(out or "[]")
    except Exception:
        data = []
    if isinstance(data, dict):
        data = [data]
    _traffic_cache = [
        {
            "name": str(item.get("Name", "")),
            "received": int(item.get("ReceivedBytes") or 0),
            "sent": int(item.get("SentBytes") or 0),
        }
        for item in data if isinstance(item, dict)
    ]
    _traffic_time = now
    return _traffic_cache


def shares() -> list:
    out = run(["net", "share"], timeout=8)
    return [
        line.strip().split()[0]
        for line in out.splitlines()
        if line.strip() and not line.startswith(" ") and "Share name" not in line
        and "-----" not in line
    ]


def share_exists() -> bool:
    return SHARE_NAME.lower() in [s.lower() for s in shares()]


def set_share(start: bool, path: str) -> tuple:
    if not is_admin():
        return False, "Cần quyền Admin để dùng net share."
    if start:
        if not os.path.isdir(path):
            return False, f"Thư mục không tồn tại: {path}"
        if share_exists():
            return True, "Share đã tồn tại."
        out = run(["net", "share", f"{SHARE_NAME}={path}"], timeout=12)
    else:
        if not share_exists():
            return True, "Share đã tắt."
        out = run(["net", "share", f"{SHARE_NAME}", "/delete", "/y"], timeout=12)
    return True, out.strip() or "OK"


class HttpFileServer:
    """HTTP share đơn giản, thay cho HttpServerManager."""
    def __init__(self, root: str, port: int = HTTP_PORT):
        self.root = root
        self.port = port
        self._server = None
        self._thread = None
        self.hits = 0

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self):
        if self.running:
            return
        import hashlib
        import mimetypes
        import shutil
        import string
        import tempfile
        from urllib.parse import parse_qs, quote, unquote, urlparse

        from .webui import INDEX_HTML

        root = os.path.abspath(self.root)
        server = self
        thumb_dir = os.path.join(tempfile.gettempdir(), "pcns_http_thumbs")

        video_ext = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts"}
        music_ext = {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"}
        image_ext = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".ico", ".svg"}

        def kind_of(name):
            ext = os.path.splitext(name)[1].lower()
            if ext in video_ext:
                return "video"
            if ext in music_ext:
                return "music"
            if ext in image_ext:
                return "image"
            return "file"

        def list_drives():
            drives = []
            for letter in string.ascii_uppercase:
                path = f"{letter}:\\"
                if not os.path.isdir(path):
                    continue
                try:
                    usage = shutil.disk_usage(path)
                    drives.append({"path": path, "free": usage.free, "total": usage.total})
                except OSError:
                    drives.append({"path": path, "free": 0, "total": 0})
            return drives

        def quick_folders():
            home = os.path.expanduser("~")
            out = []
            for name, folder in (
                ("Desktop", "Desktop"), ("Downloads", "Downloads"), ("Documents", "Documents"),
                ("Pictures", "Pictures"), ("Music", "Music"), ("Videos", "Videos"),
            ):
                path = os.path.join(home, folder)
                if os.path.isdir(path):
                    out.append({"name": name, "path": path})
            return out

        def resolve_dir(path):
            if not path:
                return root
            target = os.path.abspath(path)
            valid = target.startswith("\\\\") or (
                len(target) >= 3 and target[1] == ":" and target[2] in ("\\", "/")
            )
            if not valid:
                raise ValueError("Đường dẫn không hợp lệ.")
            if not os.path.isdir(target):
                raise ValueError("Thư mục không tồn tại.")
            return target

        def parent_of(path):
            stripped = path.rstrip("\\/")
            if len(stripped) <= 2:
                return ""
            parent = os.path.dirname(stripped)
            return parent if parent and parent != stripped else ""

        def abs_of_virtual(path):
            rel = (path or "/").lstrip("/")
            target = os.path.abspath(os.path.join(root, rel.replace("/", "\\")))
            if os.path.commonpath([root, target]) != root:
                raise ValueError("Đường dẫn nằm ngoài thư mục chia sẻ.")
            return target

        def virtual_of(path):
            target = os.path.abspath(path)
            try:
                rel = os.path.relpath(target, root)
            except ValueError:
                return "/" + target.replace("\\", "/").lstrip("/")
            if rel == ".":
                return "/"
            return "/" + rel.replace("\\", "/")

        def resolve_path(path):
            """Chấp nhận cả đường dẫn ảo '/a/b' lẫn đường dẫn tuyệt đối."""
            text = unquote(str(path or ""))
            if not text or text == "/":
                return root
            if text.startswith("/"):
                return abs_of_virtual(text)
            target = os.path.abspath(text)
            valid = target.startswith("\\\\") or (
                len(target) >= 3 and target[1] == ":" and target[2] in ("\\", "/")
            )
            if not valid:
                raise ValueError("Đường dẫn không hợp lệ.")
            return target

        def resolve_any(path):
            text = unquote(str(path or ""))
            if not text or text == "/":
                return root
            if text.startswith("/"):
                return abs_of_virtual(text)
            return resolve_dir(text)

        def entry_for(folder, name):
            full = os.path.join(folder, name)
            is_dir = os.path.isdir(full)
            try:
                st = os.stat(full)
                size = st.st_size
                mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
            except OSError:
                size, mtime = 0, ""
            kind = "dir" if is_dir else kind_of(name)
            return {
                "name": name,
                "path": full,
                "is_dir": is_dir,
                "size": size,
                "mtime": mtime,
                "kind": kind,
                "thumb": (not is_dir) and kind == "image" and size <= 25 * 1024 * 1024,
            }

        def thumb_for(path):
            try:
                st = os.stat(path)
            except OSError:
                return None
            key = hashlib.md5(
                f"{path}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8", "ignore")
            ).hexdigest()
            try:
                os.makedirs(thumb_dir, exist_ok=True)
            except OSError:
                return None
            out = os.path.join(thumb_dir, key + ".jpg")
            if os.path.exists(out):
                return out
            try:
                from PIL import Image, ImageOps
            except Exception:
                return None
            try:
                with Image.open(path) as image:
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((240, 240))
                    if image.mode not in ("RGB", "L"):
                        image = image.convert("RGB")
                    image.save(out, "JPEG", quality=82)
                return out
            except Exception:
                return None

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            head_only = False

            def log_message(self, *_):
                pass

            # ---------- helpers ----------
            def _json(self, obj, status=200):
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if not self.head_only:
                    self.wfile.write(body)

            def _err(self, message, status=400):
                self._json({"error": message}, status)

            def _send_bytes(self, data, ctype, status=200, cache=None):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                if cache:
                    self.send_header("Cache-Control", cache)
                else:
                    self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if not self.head_only:
                    self.wfile.write(data)

            # ---------- verbs ----------
            def do_HEAD(self):
                self.head_only = True
                self._handle_get(True)

            def do_GET(self):
                self.head_only = False
                self._handle_get(False)

            def do_POST(self):
                self._handle_post()

            def do_DELETE(self):
                self.head_only = False
                route = urlparse(self.path).path.rstrip("/") or "/"
                try:
                    from .cast_upnp import handle_dial_delete
                    if handle_dial_delete(self, route):
                        return
                except Exception:
                    pass
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            # ---------- routes ----------
            def _handle_get(self, head_only):
                self.head_only = head_only
                server.hits += 1
                try:
                    parsed = urlparse(self.path)
                    route = parsed.path.rstrip("/") or "/"
                    query = parse_qs(parsed.query)

                    try:
                        from .adb_api import handle_adb_get
                        from .cast_service import handle_cast_get
                        from .cast_upnp import handle_upnp_get
                        if (handle_adb_get(self, route)
                                or handle_cast_get(self, route, query)
                                or handle_upnp_get(self, route)):
                            return
                    except Exception:
                        pass

                    if route in ("/", "/index.html"):
                        self._send_bytes(INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
                        return
                    if route == "/favicon.ico":
                        self.send_response(204)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if route == "/api/drives":
                        self._json({
                            "drives": list_drives(),
                            "quick": quick_folders(),
                            "root": root,
                            "ips": interface_ips(),
                        })
                        return
                    if route == "/api/list":
                        raw_path = unquote((query.get("path") or [""])[0])
                        is_virtual = raw_path.startswith("/") or raw_path == ""
                        folder = abs_of_virtual(raw_path) if is_virtual else resolve_dir(raw_path)
                        try:
                            names = sorted(
                                os.listdir(folder),
                                key=lambda n: (not os.path.isdir(os.path.join(folder, n)), n.lower()),
                            )
                        except OSError as exc:
                            self._err(f"Không đọc được thư mục: {exc}", 403)
                            return
                        items = []
                        for name in names:
                            entry = entry_for(folder, name)
                            virtual = virtual_of(entry["path"])
                            item = dict(entry)
                            item["path"] = virtual if is_virtual else entry["path"]
                            item["virtualPath"] = virtual
                            item["realPath"] = entry["path"]
                            item["type"] = "dir" if entry["is_dir"] else "file"
                            items.append(item)
                        self._json({
                            "path": raw_path or "/",
                            "parent": parent_of(folder) if not is_virtual else (
                                "/" if folder == root else virtual_of(parent_of(folder))
                            ),
                            "items": items,
                        })
                        return
                    if route == "/api/speed":
                        megabytes = min(64, max(1, int((query.get("size") or ["4"])[0] or 4)))
                        total = megabytes * 1024 * 1024
                        block = b"PCNS" * 16384
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(total))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        if not self.head_only:
                            sent = 0
                            while sent < total:
                                chunk = block[: min(len(block), total - sent)]
                                self.wfile.write(chunk)
                                sent += len(chunk)
                        return
                    if route == "/api/thumb":
                        path = os.path.abspath(unquote((query.get("path") or [""])[0]))
                        if not os.path.isfile(path):
                            self._err("Không tìm thấy ảnh.", 404)
                            return
                        thumb = thumb_for(path)
                        if thumb:
                            self._file(thumb, False, cache="public, max-age=86400", ctype="image/jpeg")
                        else:
                            self._file(path, False, cache="public, max-age=3600")
                        return
                    if route == "/api/file":
                        path = os.path.abspath(unquote((query.get("path") or [""])[0]))
                        if not os.path.isfile(path):
                            self._err("Không tìm thấy file.", 404)
                            return
                        download = (query.get("dl") or ["0"])[0] == "1"
                        self._file(path, download)
                        return
                    if route == "/api/info":
                        path = resolve_path((query.get("path") or [""])[0])
                        if not os.path.exists(path):
                            self._err("Không tìm thấy mục.", 404)
                            return
                        st = os.stat(path)
                        is_dir = os.path.isdir(path)
                        self._json({
                            "name": os.path.basename(path.rstrip("\\/")) or path,
                            "path": virtual_of(path),
                            "realPath": path,
                            "type": "dir" if is_dir else "file",
                            "is_dir": is_dir,
                            "size": 0 if is_dir else st.st_size,
                            "extension": "" if is_dir else os.path.splitext(path)[1].lower().lstrip("."),
                            "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                        })
                        return
                    # Đường dẫn file trực tiếp: /ten_file (client HK-Super dùng dạng này).
                    if not route.startswith("/api/"):
                        target = abs_of_virtual(unquote(parsed.path))
                        if os.path.isfile(target):
                            self._file(target, False)
                            return
                    self._err("Không tìm thấy.", 404)
                except ValueError as exc:
                    self._err(str(exc), 400)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as exc:
                    self._err(f"Lỗi: {exc}", 500)

            def _handle_post(self):
                server.hits += 1
                try:
                    parsed = urlparse(self.path)
                    route = parsed.path.rstrip("/")
                    query = parse_qs(parsed.query)
                    length = int(self.headers.get("Content-Length") or 0)
                    if length > 2 * 1024 * 1024 * 1024:
                        self._err("File quá lớn.", 413)
                        return

                    json_routes = (
                        route.startswith("/api/adb/") or route.startswith("/api/cast/")
                        or route.startswith("/api/media/")
                        or route in ("/avtransport/control", "/upnp/control/AVTransport1",
                                     "/renderingcontrol/control", "/upnp/control/RenderingControl1")
                        or route.startswith("/dial/apps/")
                    )
                    if json_routes:
                        raw = self.rfile.read(length) if length else b""
                        try:
                            body = json.loads(raw.decode("utf-8", "replace")) if raw else {}
                        except Exception:
                            body = {}
                        if not isinstance(body, dict):
                            body = {}
                        try:
                            from .adb_api import handle_adb_post
                            from .cast_service import handle_cast_post
                            from .cast_upnp import handle_upnp_post
                            if (handle_adb_post(self, route, body)
                                    or handle_cast_post(self, route, body)
                                    or handle_upnp_post(self, route, raw)):
                                return
                        except Exception:
                            self._err("Lỗi xử lý lệnh.", 500)
                            return

                    if route == "/api/speed":
                        remaining = length
                        while remaining > 0:
                            chunk = self.rfile.read(min(262144, remaining))
                            if not chunk:
                                break
                            remaining -= len(chunk)
                        self._json({"ok": True, "bytes": length})
                        return

                    if route == "/api/upload":
                        raw_dir = unquote((query.get("path") or query.get("dir") or [""])[0])
                        folder = resolve_any(raw_dir)
                        content_type = self.headers.get("Content-Type", "")
                        if "multipart/form-data" in content_type.lower():
                            # HK-Super gửi multipart: field "file", filename trong header.
                            match = re.search(r"boundary=([^;]+)", content_type, re.I)
                            if not match:
                                self._err("Thiếu boundary multipart.")
                                return
                            boundary = b"--" + match.group(1).strip().strip('"').encode()
                            body = self.rfile.read(length)
                            name, payload = "", b""
                            for part in body.split(boundary):
                                if b"Content-Disposition" not in part:
                                    continue
                                header, _, data = part.partition(b"\r\n\r\n")
                                if b'name="file"' not in header and b"name=file" not in header:
                                    continue
                                filename = re.search(rb'filename="([^"]*)"', header)
                                if filename:
                                    name = filename.group(1).decode("utf-8", "replace")
                                payload = data[:-2] if data.endswith(b"\r\n") else data
                                break
                            name = os.path.basename(name.replace("/", "\\")).strip()
                            if not name or name in (".", ".."):
                                self._err("Tên file không hợp lệ.")
                                return
                            with open(os.path.join(folder, name + ".uploading"), "wb") as handle:
                                handle.write(payload)
                            os.replace(
                                os.path.join(folder, name + ".uploading"),
                                os.path.join(folder, name),
                            )
                            self._json({"ok": True, "path": os.path.join(folder, name)})
                            return
                        name = os.path.basename(unquote((query.get("name") or [""])[0]).replace("/", "\\")).strip()
                        if not name or name in (".", ".."):
                            self._err("Tên file không hợp lệ.")
                            return
                        dest = os.path.join(folder, name)
                        temp = dest + ".uploading"
                        remaining = length
                        with open(temp, "wb") as handle:
                            while remaining > 0:
                                chunk = self.rfile.read(min(262144, remaining))
                                if not chunk:
                                    break
                                handle.write(chunk)
                                remaining -= len(chunk)
                        os.replace(temp, dest)
                        self._json({"ok": True, "path": dest})
                        return

                    body = self.rfile.read(length) if length else b"{}"
                    data = json.loads(body.decode("utf-8") or "{}")
                    if not isinstance(data, dict):
                        raise ValueError("Dữ liệu không hợp lệ.")

                    if route == "/api/mkdir":
                        folder = resolve_any(data.get("dir", data.get("path", "")))
                        name = os.path.basename(str(data.get("name", "")).replace("/", "\\")).strip()
                        if not name or name in (".", ".."):
                            raise ValueError("Tên thư mục không hợp lệ.")
                        dest = os.path.join(folder, name)
                        if os.path.exists(dest):
                            self._err("Thư mục đã tồn tại.", 409)
                            return
                        os.makedirs(dest)
                        self._json({"ok": True, "path": virtual_of(dest)})
                        return

                    if route == "/api/rename":
                        source = resolve_path(data.get("oldPath", data.get("path", "")))
                        if not os.path.exists(source):
                            self._err("Không tìm thấy mục cần đổi tên.", 404)
                            return
                        name = os.path.basename(
                            str(data.get("newName", data.get("name", ""))).replace("/", "\\")
                        ).strip()
                        if not name or name in (".", ".."):
                            raise ValueError("Tên không hợp lệ.")
                        dest = os.path.join(os.path.dirname(source.rstrip("\\/")), name)
                        if os.path.exists(dest):
                            self._err("Tên đã tồn tại.", 409)
                            return
                        os.rename(source, dest)
                        self._json({"ok": True, "path": virtual_of(dest)})
                        return

                    if route == "/api/delete":
                        source = resolve_path(data.get("path", ""))
                        if not os.path.exists(source):
                            self._err("Không tìm thấy mục cần xóa.", 404)
                            return
                        if len(source.rstrip("\\/")) <= 2:
                            self._err("Không thể xóa ổ đĩa.", 403)
                            return
                        if os.path.isdir(source):
                            shutil.rmtree(source)
                        else:
                            os.remove(source)
                        self._json({"ok": True})
                        return

                    if route == "/api/copy":
                        source = resolve_path(data.get("path", ""))
                        if not os.path.exists(source):
                            self._err("Không tìm thấy mục cần nhân bản.", 404)
                            return
                        base = source.rstrip("\\/")
                        stem, ext = os.path.splitext(base)
                        index = 1
                        while True:
                            suffix = f" (copy {index})" if index > 1 else " (copy)"
                            dest = stem + suffix + ext
                            if not os.path.exists(dest):
                                break
                            index += 1
                        if os.path.isdir(source):
                            shutil.copytree(source, dest)
                        else:
                            shutil.copy2(source, dest)
                        self._json({"ok": True, "path": virtual_of(dest)})
                        return

                    if route == "/api/move":
                        source = resolve_path(data.get("path", ""))
                        dest_dir = resolve_path(data.get("destDir", data.get("dest", "")))
                        if not os.path.exists(source) or not os.path.isdir(dest_dir):
                            self._err("Đường dẫn nguồn hoặc đích không hợp lệ.", 404)
                            return
                        dest = os.path.join(dest_dir, os.path.basename(source.rstrip("\\/")))
                        if os.path.exists(dest):
                            self._err("Tên đã tồn tại ở thư mục đích.", 409)
                            return
                        shutil.move(source, dest)
                        self._json({"ok": True, "path": virtual_of(dest)})
                        return

                    self._err("Không tìm thấy.", 404)
                except ValueError as exc:
                    self._err(str(exc), 400)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as exc:
                    self._err(f"Lỗi: {exc}", 500)

            # ---------- file streaming ----------
            def _file(self, path, download=False, cache=None, ctype=None):
                try:
                    size = os.path.getsize(path)
                except OSError:
                    self._err("Không tìm thấy file.", 404)
                    return
                if ctype is None:
                    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
                start, end, status = 0, size - 1, 200
                rng = self.headers.get("Range", "")
                if rng.startswith("bytes=") and size > 0:
                    part = rng[6:].split(",")[0].strip()
                    first, _, last = part.partition("-")
                    try:
                        if first:
                            start = int(first)
                            if last:
                                end = int(last)
                        elif last:
                            start = max(0, size - int(last))
                        end = min(end, size - 1)
                        if start < 0 or start > end:
                            raise ValueError
                        status = 206
                    except ValueError:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                length = max(0, end - start + 1)
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", cache or "no-store")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                if download:
                    filename = quote(os.path.basename(path))
                    self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{filename}")
                self.end_headers()
                if self.head_only or not length:
                    return
                try:
                    with open(path, "rb") as handle:
                        handle.seek(start)
                        remaining = length
                        while remaining > 0:
                            chunk = handle.read(min(262144, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        self._server = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class BinaryFTPHandler(FTPHandler):
    """Tương thích client raw-socket (HK-Super): binary sau login, 150 thay 125."""

    def ftp_PASS(self, line):
        super().ftp_PASS(line)
        if getattr(self, "authenticated", False):
            self._current_type = "i"

    def respond(self, resp, *args, **kwargs):
        # Client chỉ chấp nhận response bắt đầu bằng '150' sau RETR/STOR.
        # pyftpdlib trả '125' khi data socket đã mở sẵn sau PASV.
        if isinstance(resp, str) and resp.startswith("125 "):
            resp = "150 " + resp[4:]
        return super().respond(resp, *args, **kwargs)


class FtpFileServer:
    """FTP share qua pyftpdlib."""
    def __init__(self, root: str = "C:\\", port: int = 2121, user: str = "admin", password: str = "admin"):
        self.root = root
        self.port = port
        self.user = user
        self.password = password
        self._server = None
        self._thread = None
        self.last_error = ""

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self):
        if self.running:
            return
        if not FTP_AVAILABLE:
            raise RuntimeError("pyftpdlib chưa được cài (pip install pyftpdlib).")
        if not os.path.isdir(self.root):
            raise FileNotFoundError(f"Thư mục không tồn tại: {self.root}")
        authorizer = DummyAuthorizer()
        authorizer.add_user(self.user, self.password, self.root, perm="elradfmwMT")
        handler = BinaryFTPHandler
        handler.authorizer = authorizer
        handler.banner = "PC NetShare FTP"
        # Firewall đã mở sẵn 2122-2140 → dùng đúng khoảng PASV để client điện thoại
        # (HK-Super FTP client) mở được data channel.
        handler.passive_ports = range(2122, 2141)
        self._server = ThreadingFTPServer(("0.0.0.0", self.port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        if self._server:
            self._server.close_all()
            self._server = None

def discover_servers() -> dict:
    """Quét LAN tìm HTTP/FTP/SMB server đang mở cổng."""
    ip = local_ip()
    arp = arp_table()
    alive = set(arp)
    if ip.count(".") == 3:
        prefix = ".".join(ip.split(".")[:3])
        targets = [f"{prefix}.{i}" for i in range(1, 255)]
        with ThreadPoolExecutor(max_workers=64) as pool:
            for host, ok in zip(targets, pool.map(
                lambda h: ping(h, count=1, timeout_ms=250)["ok"], targets
            )):
                if ok:
                    alive.add(host)

    http_srv, ftp_srv, smb_srv = [], [], []

    def check(host):
        for port in (80, 8000, 8008, 8080, 8081, 8888):
            if check_port(host, port, 0.35):
                url = f"http://{host}:{port}"
                title = ""
                try:
                    import urllib.request
                    with urllib.request.urlopen(url, timeout=2) as r:
                        data = r.read(512).decode("utf-8", "replace")
                        m = re.search(r"<title[^>]*>(.*?)</title>", data, re.I | re.S)
                        if m:
                            title = m.group(1).strip()[:60]
                except Exception:
                    pass
                http_srv.append({"host": host, "port": port, "url": url, "title": title})
        for port in (21, 2121):
            if check_port(host, port, 0.35):
                ftp_srv.append({"host": host, "port": port})
        if check_port(host, 445, 0.35):
            smb_srv.append({"host": host, "port": 445})

    with ThreadPoolExecutor(max_workers=96) as pool:
        list(pool.map(check, sorted(alive)))
    http_srv.sort(key=lambda x: (x["host"], x["port"]))
    ftp_srv.sort(key=lambda x: (x["host"], x["port"]))
    smb_srv.sort(key=lambda x: x["host"])
    return {"http": http_srv, "ftp": ftp_srv, "smb": smb_srv}


class AppState:
    def __init__(self):
        self.http = HttpFileServer(r"C:\\")
        self.ftp = FtpFileServer(r"C:\\", port=2121, user="admin", password="admin")
        self.media_enabled = True
        self.http_root = "C:\\"
        self.smb_path = "C:\\"
        self.smb_running = share_exists()
        self._public_ip = ""
        threading.Thread(target=self._fetch_public_ip, daemon=True).start()
        self.load()
        self.mdns = None
        try:
            from .mdns import start_mdns

            self.mdns = start_mdns([item["ip"] for item in interface_ips()], HTTP_PORT)
        except Exception:
            pass

    def _fetch_public_ip(self):
        self._public_ip = public_ip()

    def load(self):
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            self.http_root = data.get("http_root", self.http_root)
            self.smb_path = data.get("smb_path", self.smb_path)
            self.media_enabled = data.get("media_enabled", True)
            preferred = data.get("preferred_ip", "")
            if preferred and not _ip_is_local(preferred):
                # IP đã biến mất (đổi adapter/VPN) -> dùng tự động.
                preferred = ""
            set_preferred_ip(preferred)
        except Exception:
            pass

    def save(self):
        try:
            CONFIG_FILE.write_text(json.dumps({
                "http_root": self.http_root,
                "smb_path": self.smb_path,
                "media_enabled": self.media_enabled,
                "preferred_ip": _preferred_ip,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def set_mdns(self, enabled: bool):
        try:
            from .mdns import start_mdns, stop_mdns

            if enabled and self.mdns is None:
                self.mdns = start_mdns([item["ip"] for item in interface_ips()], HTTP_PORT)
            elif not enabled and self.mdns is not None:
                stop_mdns(self.mdns)
                self.mdns = None
        except Exception:
            pass
        return self.mdns is not None

    def status(self) -> dict:
        ip = local_ip()
        return {
            "ip": ip,
            "admin": is_admin(),
            "http": self.http.running,
            "ftp": self.ftp.running,
            "smb": self.smb_running,
            "media": self.media_enabled,
            "pclinkUnc": f"\\\\{ip}\\{SHARE_NAME}",
            "httpUrl": f"http://{ip}:{HTTP_PORT}",
            "publicIp": self._public_ip,
            "lanIps": all_local_ips(),
            "interfaces": interface_ips(),
            "mdns": self.mdns is not None,
        }


STATE = AppState()
