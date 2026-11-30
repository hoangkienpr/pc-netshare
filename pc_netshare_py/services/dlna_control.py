"""Điều khiển DLNA/UPnP MediaRenderer: phát media từ PC sang TV."""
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
    import time

    from .system import all_local_ips

    targets = [
        SEARCH_TARGET,
        "upnp:rootdevice",
        "ssdp:all",
    ]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("", 0))
    except OSError:
        pass
    ips = all_local_ips()
    for ip in ips:
        try:
            sock.setsockopt(
                socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                socket.inet_aton(SSDP_GROUP) + socket.inet_aton(ip),
            )
        except OSError:
            pass
    if ips:
        try:
            sock.setsockopt(
                socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                socket.inet_aton(ips[0]),
            )
        except OSError:
            pass
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    except OSError:
        pass
    sock.settimeout(0.4)

    locations = set()
    for target in targets:
        message = (
            "M-SEARCH * HTTP/1.1\r\n"
            f"HOST: {SSDP_GROUP}:1900\r\n"
            'MAN: "ssdp:discover"\r\n'
            f"ST: {target}\r\n"
            "MX: 2\r\n\r\n"
        ).encode("utf-8")
        try:
            for ip in ips:
                try:
                    sock.setsockopt(
                        socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                        socket.inet_aton(ip),
                    )
                except OSError:
                    pass
                sock.sendto(message, (SSDP_GROUP, 1900))
        except OSError:
            pass
        end = time.time() + max(0.5, timeout / len(targets))
        while time.time() < end:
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
                xml, re.S,
            )
            if match:
                control = match.group(1).strip()
            if not control:
                continue
            devices.append({
                "location": location, "base": location,
                "name": name or urlparse(location).netloc,
                "controlURL": control,
            })
        except Exception:
            continue
    return devices


def set_media(device, url, title="PC NetShare"):
    metadata = (
        '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
        '<item id="0" parentID="-1" restricted="false">'
        '<res protocolInfo="http-get:*:video/mp4:DLNA.ORG_OP=01">'
        + url.replace("&", "&amp;") + "</res>"
        f"<dc:title xmlns:dc='http://purl.org/dc/elements/1.1/'>{title}</dc:title>"
        "</item></DIDL-Lite>"
    )
    return _soap(device, "SetAVTransportURI", {
        "InstanceID": 0,
        "CurrentURI": url.replace("&", "&amp;"),
        "CurrentURIMetaData": metadata.replace("&", "&amp;"),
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
