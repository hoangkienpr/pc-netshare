"""Route HTTP /api/adb/* dùng chung (port từ routes.dart)."""
from __future__ import annotations

from .android_adb import ADB


def handle_adb_get(handler, route):
    if route == "/api/adb/status":
        handler._json(ADB.status())
        return True
    return False


def handle_adb_post(handler, route, body):
    if not route.startswith("/api/adb/"):
        return False
    action = route[len("/api/adb/"):]
    serial = str(body.get("serial") or "")
    result = None
    if action == "connect":
        result = ADB.connect(body.get("host", ""), body.get("port") or 5555)
    elif action == "pair":
        result = ADB.pair(body.get("host", ""), body.get("port") or 4444, body.get("code", ""))
    elif action == "scan":
        result = ADB.scan()
    elif action == "disconnect":
        result = ADB.disconnect(body.get("target", ""))
    elif action == "server":
        result = ADB.server(body.get("action") or "start")
    elif action == "tcpip":
        result = ADB.tcpip(body.get("port") or 5555)
    elif action == "reboot":
        result = ADB.reboot(serial, body.get("mode") or "normal")
    elif action == "status":
        result = ADB.status()
    elif action == "shell":
        result = ADB.shell(serial, body.get("command", ""))
    elif action == "screenshot":
        result = ADB.screenshot(serial)
    elif action == "stats":
        result = ADB.stats(serial)
    elif action == "packages":
        result = ADB.packages(serial)
    elif action == "icon":
        result = ADB.app_icon(serial, body.get("package", ""))
    elif action == "permissions":
        result = ADB.permissions(serial, body.get("package", ""))
    elif action == "grant":
        result = ADB.grant(serial, body.get("package", ""), body.get("permission", ""))
    elif action == "revoke":
        result = ADB.revoke(serial, body.get("package", ""), body.get("permission", ""))
    elif action == "install":
        result = ADB.install(serial, body.get("localPath", ""))
    elif action == "push":
        result = ADB.push(serial, body.get("localPath", ""),
                          body.get("remotePath") or "/sdcard/Download/")
    elif action == "pull":
        result = ADB.pull(serial, body.get("remotePath", ""), body.get("saveDir", ""))
    elif action == "script":
        result = ADB.script(serial, body.get("localPath", ""))
    elif action == "logcat":
        result = ADB.logcat(serial, body.get("lines") or 200)
    elif action == "forward":
        result = ADB.forward(serial, body.get("local", ""), body.get("remote", ""))
    elif action == "reverse":
        result = ADB.reverse(serial, body.get("remote", ""), body.get("local", ""))
    elif action == "screenrecord":
        result = ADB.screenrecord(serial, body.get("seconds") or 10, body.get("saveDir", ""))
    elif action == "scrcpy":
        result = ADB.scrcpy(serial, bool(body.get("audio")))
    else:
        return False
    handler._json(result if result is not None else {"success": False, "error": "unknown"})
    return True
