"""Quảng bá pcnetshare.local qua mDNS (Zeroconf)."""
import socket

try:
    from zeroconf import ServiceInfo, Zeroconf

    ZEROCONF_AVAILABLE = True
except Exception:  # pragma: no cover - tùy chọn
    Zeroconf = ServiceInfo = None
    ZEROCONF_AVAILABLE = False


def start_mdns(ips, port=8080):
    """Trả về đối tượng Zeroconf để giữ dịch vụ, hoặc None nếu không có."""
    if not ZEROCONF_AVAILABLE:
        return None
    addresses = []
    for ip in ips or []:
        try:
            addresses.append(socket.inet_aton(ip))
        except Exception:
            continue
    if not addresses:
        return None
    try:
        zeroconf = Zeroconf()
        info = ServiceInfo(
            "_http._tcp.local.",
            "PC NetShare._http._tcp.local.",
            addresses=addresses,
            port=int(port),
            properties={"path": "/", "app": "PC NetShare Python"},
            server="pcnetshare.local.",
        )
        zeroconf.register_service(info)
        return zeroconf
    except Exception:
        return None


def stop_mdns(zeroconf):
    if zeroconf is None:
        return
    try:
        zeroconf.unregister_all_services()
        zeroconf.close()
    except Exception:
        pass
