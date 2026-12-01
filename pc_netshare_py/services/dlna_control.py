"""Äiá»u khiá»ƒn DLNA/UPnP MediaRenderer: phÃ¡t media tá»« PC sang TV."""
from __future__ import annotations

import re
import socket
import urllib.request
from urllib.parse import urlparse

SSDP_GROUP = "239.255.255.250"
SEARCH_TARGET = "urn:schemas-upnp-org:device:MediaRenderer:1"


def _soap(device, action, arguments, service="AVTransport"):
    control = device.get("controlURL") or "/avtransport/control"
    base = device.get("base") or device.get("location") or ""
    parsed = urlparse(base)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme else base.rstrip("/")
    url = origin + control if control.startswith("/") else control
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
        + "".join(f"<{key}>{value}</{key}>" for key, value in arguments.items())
        + f"</u:{action}></s:Body></s:Envelope>"
    )
    request = urllib.request.Request(
        url, data=body.encode("utf-8"),
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f'"urn:schemas-upnp-org:service:{service}:1#{action}"',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            return response.status, response.read().decode("utf-8", "replace")[:400]
    except Exception as exc:
        return 0, str(exc)[:300]


def discover_renderers(timeout=4):
    """Tìm DLNA/UPnP MediaRenderer qua SSDP (gửi nhiều đợt để ổn định hơn)."""
    import time

    from .system import all_local_ips

    timeout = max(2, float(timeout or 4))
    targets = [
        SEARCH_TARGET,
        "urn:schemas-upnp-org:service:AVTransport:1",
        "upnp:rootdevice",
        "ssdp:all",
    ]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("", 0))
    except OSError:
        pass
    ips = all_local_ips() or []
    for ip in ips:
        try:
            sock.setsockopt(
                socket.IPPROTO_IP,
                socket.IP_ADD_MEMBERSHIP,
                socket.inet_aton(SSDP_GROUP) + socket.inet_aton(ip),
            )
        except OSError:
            pass
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    except OSError:
        pass
    sock.settimeout(0.3)

    def _send_burst():
        for target in targets:
            message = (
                "M-SEARCH * HTTP/1.1\r\n"
                f"HOST: {SSDP_GROUP}:1900\r\n"
                'MAN: "ssdp:discover"\r\n'
                f"ST: {target}\r\n"
                "MX: 2\r\n\r\n"
            ).encode("utf-8")
            for ip in ips or [""]:
                try:
                    if ip:
                        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                    sock.sendto(message, (SSDP_GROUP, 1900))
                except OSError:
                    pass

    locations = set()
    deadline = time.time() + timeout
    next_send = 0.0
    while time.time() < deadline:
        now = time.time()
        if now >= next_send:
            _send_burst()
            next_send = now + 1.0
        try:
            data, _ = sock.recvfrom(8192)
        except socket.timeout:
            continue
        except OSError:
            break
        text = data.decode("utf-8", "replace")
        if not text.upper().startswith("HTTP/1.1"):
            continue
        match = re.search(r"(?im)^LOCATION:\s*(.+)$", text)
        if match:
            locations.add(match.group(1).strip())
    sock.close()

    devices = []
    for location in locations:
        try:
            with urllib.request.urlopen(location, timeout=4) as response:
                xml = response.read().decode("utf-8", "replace")
            name = ""
            match = re.search(r"<friendlyName>(.*?)</friendlyName>", xml, re.S)
            if match:
                name = match.group(1).strip()
            control = ""
            match = re.search(
                r"<serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>"
                r".*?<controlURL>(.*?)</controlURL>",
                xml,
                re.S,
            )
            if match:
                control = match.group(1).strip()
            if not control:
                continue
            devices.append({
                "location": location,
                "base": location,
                "name": name or urlparse(location).netloc,
                "controlURL": control,
                "type": "dlna",
            })
        except Exception:
            continue
    return devices

def _xml_escape(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _guess_dlna_protocol(url: str, content_type: str = "") -> tuple[str, str]:
    ct = (content_type or "").lower().strip()
    u = (url or "").lower().split("?", 1)[0]
    if not ct:
        if u.endswith((".mp3",)):
            ct = "audio/mpeg"
        elif u.endswith((".m4a", ".aac")):
            ct = "audio/mp4"
        elif u.endswith((".wav",)):
            ct = "audio/wav"
        elif u.endswith((".flac",)):
            ct = "audio/flac"
        elif u.endswith((".png",)):
            ct = "image/png"
        elif u.endswith((".jpg", ".jpeg")):
            ct = "image/jpeg"
        elif u.endswith((".gif",)):
            ct = "image/gif"
        else:
            ct = "video/mp4"
    if ct.startswith("audio/"):
        upnp_class = "object.item.audioItem.musicTrack"
    elif ct.startswith("image/"):
        upnp_class = "object.item.imageItem.photo"
    else:
        upnp_class = "object.item.videoItem.movie"
    # DLNA.ORG_OP=01 cho phép range/seek một số renderer yêu cầu; an toàn cho http-get.
    protocol = f"http-get:*:{ct}:DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"
    return protocol, upnp_class


def set_media(device, url, title="PC NetShare", content_type=""):
    protocol, upnp_class = _guess_dlna_protocol(url, content_type)
    safe_url = _xml_escape(url)
    safe_title = _xml_escape(title or "PC NetShare")
    metadata = (
        '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
        '<item id="1" parentID="0" restricted="1">'
        f'<dc:title>{safe_title}</dc:title>'
        f'<upnp:class>{upnp_class}</upnp:class>'
        f'<res protocolInfo="{_xml_escape(protocol)}">{safe_url}</res>'
        "</item></DIDL-Lite>"
    )
    return _soap(device, "SetAVTransportURI", {
        "InstanceID": "0",
        "CurrentURI": safe_url,
        "CurrentURIMetaData": _xml_escape(metadata),
    })


def play(device):
    return _soap(device, "Play", {"InstanceID": 0, "Speed": 1})


def pause(device):
    return _soap(device, "Pause", {"InstanceID": 0})


def stop(device):
    return _soap(device, "Stop", {"InstanceID": 0})


def seek(device, seconds):
    seconds = max(0, int(seconds))
    target = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
    return _soap(device, "Seek", {
        "InstanceID": 0, "Unit": "REL_TIME", "Target": target,
    })


def set_volume(device, level):
    level = max(0, min(100, int(level)))
    return _soap(device, "SetVolume", {
        "InstanceID": 0, "Channel": "Master", "DesiredVolume": level,
    }, service="RenderingControl")


def discover_chromecasts(timeout=4):
    """Tìm Google Cast / Chromecast qua mDNS _googlecast._tcp."""
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except Exception:
        return []
    import time

    found = {}

    class Listener(ServiceListener):
        def add_service(self, zc, type_, name):
            try:
                info = zc.get_service_info(type_, name, timeout=1500)
            except Exception:
                info = None
            if not info:
                return
            host = ""
            for addr in info.addresses or []:
                try:
                    host = socket.inet_ntoa(addr)
                    break
                except Exception:
                    continue
            if not host:
                host = info.server.rstrip(".") if info.server else ""
            props = {}
            for k, v in (info.properties or {}).items():
                key = k.decode("utf-8", "replace") if isinstance(k, (bytes, bytearray)) else str(k)
                val = v.decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else str(v)
                props[key] = val
            fname = props.get("fn") or props.get("md") or name.split("._googlecast")[0]
            found[name] = {
                "name": fname,
                "host": host,
                "port": int(info.port or 8009),
                "type": "chromecast",
                "model": props.get("md", ""),
                "id": props.get("id", ""),
                "location": f"http://{host}:{int(info.port or 8009)}",
            }

        def remove_service(self, *_args):
            pass

        def update_service(self, *_args):
            pass

    zc = None
    try:
        zc = Zeroconf()
        ServiceBrowser(zc, "_googlecast._tcp.local.", Listener())
        time.sleep(max(1, float(timeout or 4)))
    except Exception:
        return list(found.values())
    finally:
        try:
            if zc:
                zc.close()
        except Exception:
            pass
    return list(found.values())


def discover_all(timeout=4):
    """Tìm cả DLNA renderer và Chromecast (song song để nhanh hơn)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    devices = []
    timeout = max(2, float(timeout or 4))

    def _dlna():
        try:
            return discover_renderers(timeout=timeout)
        except Exception:
            return []

    def _cast():
        try:
            return discover_chromecasts(timeout=timeout)
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(_dlna), pool.submit(_cast)]
        # DLNA có thể thêm vài giây fetch description; cho đủ headroom.
        for fut in as_completed(futs, timeout=timeout + 10):
            try:
                devices.extend(fut.result(timeout=2))
            except Exception:
                pass

    # Deduplicate theo host+type/name
    seen = set()
    out = []
    for d in devices:
        host = str(d.get("host") or urlparse(str(d.get("base") or d.get("location") or "")).hostname or "")
        key = (host, d.get("type"), str(d.get("name") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out
