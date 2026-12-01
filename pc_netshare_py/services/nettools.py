"""Backend mở rộng cho Network Tools: hostname, banner, WoL, IP tools, Wi-Fi."""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.request import urlopen

from .system import (
    CONFIG_DIR, SERVICE_NAMES, VENDORS, arp_table, check_port, interface_ips,
    lan_scan, local_ip, ping, run,
)

DEVICE_FILE = os.path.join(CONFIG_DIR, "devices.json")


def _read_devices() -> dict:
    try:
        return json.loads(open(DEVICE_FILE, encoding="utf-8").read())
    except Exception:
        return {}


def _write_devices(data: dict):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(DEVICE_FILE, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except Exception:
        pass


def device_name(ip: str) -> str:
    return _read_devices().get(ip, "")


def set_device_name(ip: str, name: str):
    data = _read_devices()
    if name.strip():
        data[ip] = name.strip()
    else:
        data.pop(ip, None)
    _write_devices(data)


def hostname_of(ip: str) -> str:
    # NetBIOS nhanh hơn reverse-DNS (gethostbyaddr có thể treo nhiều giây).
    try:
        out = run(["nbtstat", "-A", ip], timeout=4)
        match = re.search(r"^\s*([A-Z0-9_\-]+)\s+<00>\s+UNIQUE", out, re.M | re.I)
        if match:
            return match.group(1).strip()
    except Exception:
        pass
    return ""


def open_ports_of(ip: str, ports=(21, 22, 80, 445, 2121, 8080, 8081, 8888)) -> list:
    found = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for port, ok in zip(ports, pool.map(lambda p: check_port(ip, p, 0.25), ports)):
            if ok:
                found.append(port)
    return found


def device_kind(vendor: str, ports, hostname: str) -> str:
    vendor = (vendor or "").lower()
    name = (hostname or "").lower()
    joined = f"{vendor} {name}"
    if any(key in joined for key in ("apple", "iphone", "ipad", "macbook")):
        return "Apple"
    if any(key in joined for key in ("xiaomi", "samsung", "huawei", "oppo", "vivo")):
        return "Điện thoại"
    if 445 in ports:
        return "Windows/PC"
    if any(key in joined for key in ("router", "tplink", "dlink", "netgear")):
        return "Router"
    if 80 in ports or 8080 in ports:
        return "Server/web"
    return "Thiết bị LAN"


def lan_devices(ping_sweep: bool = True) -> list:
    result = []

    def enrich(item):
        ip = item["ip"]
        hostname = socket.gethostname() if item["self"] else hostname_of(ip)
        ports = [] if item["self"] else open_ports_of(ip)
        latency = 0.0
        if not item["self"]:
            sample = ping(ip, count=1, timeout_ms=300)
            latency = sample.get("avgMs", 0) if sample.get("ok") else 0
        return {
            **item,
            "hostname": hostname,
            "saved": device_name(ip),
            "ports": ports,
            "latency": latency,
            "kind": device_kind(item.get("vendor", ""), ports, hostname),
        }

    with ThreadPoolExecutor(max_workers=20) as pool:
        result = list(pool.map(enrich, lan_scan(ping_sweep)))
    return result


def grab_banner(host: str, port: int) -> str:
    if port in (80, 8000, 8008, 8080, 8081, 8888):
        try:
            with urlopen(f"http://{host}:{port}/", timeout=1.5) as response:
                data = response.read(2048).decode("utf-8", "replace")
                server = response.headers.get("Server", "")
                title = re.search(r"<title[^>]*>(.*?)</title>", data, re.I | re.S)
                text = title.group(1).strip()[:50] if title else ""
                return " · ".join(x for x in (server, text) if x)
        except Exception:
            return ""
    if port in (21, 2121):
        try:
            sock = socket.create_connection((host, port), timeout=1.5)
            with sock:
                return sock.recv(128).decode("utf-8", "replace").strip()[:60]
        except Exception:
            return ""
    return SERVICE_NAMES.get(port, "")


def scan_port_list_progress(host, ports, progress_cb=None, cancel_cb=None):
    ports = list(ports)
    found = []
    tested = 0
    total = max(1, len(ports))
    with ThreadPoolExecutor(max_workers=160) as pool:
        futures = [pool.submit(check_port, host, port, 0.35) for port in ports]
        for port, future in zip(ports, as_completed(futures)):
            tested += 1
            if progress_cb:
                progress_cb(int(tested * 100 / total))
            if cancel_cb and cancel_cb():
                break
            try:
                if future.result():
                    found.append({
                        "port": port,
                        "service": SERVICE_NAMES.get(port, ""),
                        "banner": grab_banner(host, port),
                    })
            except Exception:
                pass
    found.sort(key=lambda item: item["port"])
    return found


def scan_ports_progress(host, start, end, progress_cb=None, cancel_cb=None):
    found = []
    tested = 0
    total = max(1, end - start + 1)
    ports = range(start, end + 1)
    with ThreadPoolExecutor(max_workers=160) as pool:
        futures = [pool.submit(check_port, host, port, 0.35) for port in ports]
        for port, future in zip(ports, as_completed(futures)):
            tested += 1
            if progress_cb:
                progress_cb(int(tested * 100 / total))
            if cancel_cb and cancel_cb():
                break
            try:
                if future.result():
                    found.append({
                        "port": port,
                        "service": SERVICE_NAMES.get(port, ""),
                        "banner": grab_banner(host, port),
                    })
            except Exception:
                pass
    found.sort(key=lambda item: item["port"])
    return found


def wifi_password(ssid: str) -> str:
    try:
        out = run(["netsh", "wlan", "show", "profile", f'name="{ssid}"', "key=clear"], timeout=8)
        match = re.search(r"Key Content\s*:\s*(.+)", out)
        return match.group(1).strip() if match else ""
    except Exception:
        return ""


def dns_lookup(host: str) -> list:
    try:
        return sorted({item[4][0] for item in socket.getaddrinfo(host, None)})
    except Exception:
        return []


def ip_calc(text: str) -> dict:
    try:
        value = text.strip()
        if "/" not in value:
            value += "/24"
        interface = ipaddress.ip_interface(value)
        network = interface.network
        hosts = list(network.hosts())
        return {
            "ok": True,
            "ip": str(interface.ip),
            "mask": str(network.netmask),
            "prefix": network.prefixlen,
            "network": str(network.network_address),
            "broadcast": str(network.broadcast_address),
            "first": str(hosts[0]) if hosts else "-",
            "last": str(hosts[-1]) if hosts else "-",
            "count": network.num_addresses - 2,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def default_gateway() -> str:
    try:
        out = run(["ipconfig"], timeout=8)
        match = re.search(r"Default Gateway[^\r\n]*?:\s*(\d+\.\d+\.\d+\.\d+)", out, re.I)
        return match.group(1) if match else ""
    except Exception:
        return ""


def subnet_broadcast() -> str:
    try:
        network = ipaddress.ip_interface(f"{local_ip()}/24").network
        return str(network.broadcast_address)
    except Exception:
        return "255.255.255.255"


def wake_on_lan(mac: str) -> tuple:
    try:
        clean = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
        if len(clean) != 12:
            return False, "MAC không hợp lệ."
        payload = bytes.fromhex("FF" * 6 + clean * 16)
        sent = 0
        for target in ("255.255.255.255", subnet_broadcast()):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                sock.sendto(payload, (target, 9))
                sent += 1
            except Exception:
                pass
            finally:
                sock.close()
        return sent > 0, f"Đã gửi magic packet tới {mac} ({sent} broadcast)."
    except Exception as exc:
        return False, str(exc)


def kill_pid(pid: str) -> tuple:
    try:
        run(["taskkill", "/PID", str(int(pid)), "/F"], timeout=8)
        return True, f"Đã kết thúc PID {pid}."
    except Exception as exc:
        return False, str(exc)


def download_speed(url: str) -> tuple:
    """Trả về (MB, giây) để UI tính tốc độ."""
    start = time.time()
    with urlopen(url, timeout=30) as response:
        data = response.read()
    return len(data) / (1024 * 1024), max(0.001, time.time() - start)


def upload_speed(url: str, megabytes: int = 2) -> tuple:
    from urllib.request import Request

    payload = b"PCNS" * (1024 * 1024 * max(1, megabytes) // 4)
    request = Request(url, data=payload, method="POST", headers={"Content-Type": "application/octet-stream"})
    start = time.time()
    with urlopen(request, timeout=30) as response:
        response.read()
    return len(payload) / (1024 * 1024), max(0.001, time.time() - start)


def get_hotspot_status() -> dict:
    """Lấy trạng thái Mobile Hotspot trên Windows."""
    if os.name != "nt":
        return {"active": False, "ssid": "", "error": "Chỉ hỗ trợ Windows"}
    try:
        out = run(["netsh", "wlan", "show", "hostednetwork"], timeout=5)
        status_match = re.search(r"Status\s*:\s*(\w+)", out, re.I)
        ssid_match = re.search(r"SSID name\s*:\s*\"([^\"]+)\"", out, re.I)
        clients_match = re.search(r"Number of clients\s*:\s*(\d+)", out, re.I)
        active = (status_match.group(1).lower() in ("started", "running")) if status_match else False
        ssid = ssid_match.group(1) if ssid_match else "PC_NetShare_Hotspot"
        clients = int(clients_match.group(1)) if clients_match else 0
        return {"active": active, "ssid": ssid, "clients": clients, "ok": True}
    except Exception as exc:
        return {"active": False, "ssid": "PC_NetShare_Hotspot", "clients": 0, "ok": False, "error": str(exc)}


def toggle_hotspot(enable: bool, ssid: str = "PC_NetShare_Hotspot", password: str = "12345678") -> tuple[bool, str]:
    """Bật/Tắt Mobile Hotspot trên Windows."""
    if os.name != "nt":
        return False, "Chỉ hỗ trợ hệ điều hành Windows."
    try:
        if enable:
            if len(password) < 8:
                return False, "Mật khẩu Wi-Fi phải có ít nhất 8 ký tự."
            run(["netsh", "wlan", "set", "hostednetwork", f"mode=allow", f"ssid={ssid}", f"key={password}"], timeout=6)
            out = run(["netsh", "wlan", "start", "hostednetwork"], timeout=8)
            if "started" in out.lower() or "đã khởi động" in out.lower():
                return True, f"Đã bật Wi-Fi Hotspot: {ssid}"
            ps_script = (
                "[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime];"
                "[Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime];"
                "$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
                "$manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile);"
                "AsyncNoResult($manager.StartTetheringAsync())"
            )
            run(["powershell", "-Command", ps_script], timeout=10)
            return True, f"Đã bật Wi-Fi Hotspot: {ssid}"
        else:
            run(["netsh", "wlan", "stop", "hostednetwork"], timeout=6)
            ps_script = (
                "[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime];"
                "[Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime];"
                "$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
                "$manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile);"
                "AsyncNoResult($manager.StopTetheringAsync())"
            )
            run(["powershell", "-Command", ps_script], timeout=10)
            return True, "Đã tắt Wi-Fi Hotspot."
    except Exception as exc:
        return False, f"Lỗi điều khiển Hotspot: {str(exc)}"
