"""ADB WiFi — port từ backend Dart (adb_service.dart) sang Python."""
from __future__ import annotations

import base64
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ..services.system import CONFIG_DIR, all_local_ips

_CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _flags():
    return _CREATE


class AdbService:
    def __init__(self):
        self._exe = ""
        self._scrcpy = ""
        self._aapt2 = ""
        self.icon_cache: dict[str, str] = {}
        self.icon_dir = CONFIG_DIR / "icon_cache"
        self.icon_dir.mkdir(parents=True, exist_ok=True)

    # ---------------- executables ----------------
    def find_adb(self) -> str:
        if self._exe and os.path.exists(self._exe):
            return self._exe
        candidates = [r"C:\platform-tools\adb.exe"]
        for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
            value = os.environ.get(env)
            if value:
                candidates.append(os.path.join(value, "platform-tools", "adb.exe"))
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        candidates.append(os.path.join(local, "Android", "Sdk", "platform-tools", "adb.exe"))
        program = os.environ.get("ProgramFiles") or r"C:\Program Files"
        candidates.append(os.path.join(program, "Android", "android-sdk", "platform-tools", "adb.exe"))
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                self._exe = candidate
                return candidate
        return ""

    def find_scrcpy(self) -> str:
        if self._scrcpy and os.path.exists(self._scrcpy):
            return self._scrcpy

        candidates = []
        # PATH / env
        which = shutil.which("scrcpy") or shutil.which("scrcpy.exe")
        if which:
            candidates.append(which)
        for key in ("SCRCPY", "SCRCPY_PATH", "SCRCPY_HOME"):
            value = os.environ.get(key)
            if not value:
                continue
            value = value.strip('"')
            candidates.append(value)
            candidates.append(os.path.join(value, "scrcpy.exe"))

        # Cạnh adb / platform-tools
        adb = self.find_adb()
        if adb:
            adb_dir = os.path.dirname(adb)
            candidates.append(os.path.join(adb_dir, "scrcpy.exe"))
            candidates.append(os.path.join(os.path.dirname(adb_dir), "scrcpy.exe"))

        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        home = os.path.expanduser("~")
        candidates.extend([
            os.path.join(local, "Programs", "scrcpy", "scrcpy.exe"),
            os.path.join(local, "scrcpy", "scrcpy.exe"),
            os.path.join(local, "Microsoft", "WinGet", "Links", "scrcpy.exe"),
            r"C:\scrcpy\scrcpy.exe",
            r"C:\platform-tools\scrcpy.exe",
            os.path.join(home, "Downloads", "scrcpy.exe"),
            os.path.join(home, "Desktop", "scrcpy.exe"),
        ])

        # Thư mục scrcpy* phổ biến (scrcpy-win64-vX.Y, v.v.)
        search_roots = [
            r"C:\\", home, os.path.join(home, "Downloads"),
            os.path.join(home, "Desktop"), local, os.path.join(local, "Programs"),
        ]
        for root in search_roots:
            try:
                if not os.path.isdir(root):
                    continue
                for entry in os.listdir(root):
                    p = os.path.join(root, entry)
                    # Match trực tiếp file/folder tên có scrcpy
                    if "scrcpy" in entry.lower():
                        if os.path.isfile(p) and p.lower().endswith(".exe"):
                            candidates.append(p)
                        elif os.path.isdir(p):
                            candidates.append(os.path.join(p, "scrcpy.exe"))
                            try:
                                for sub in os.listdir(p):
                                    if sub.lower() == "scrcpy.exe":
                                        candidates.append(os.path.join(p, sub))
                            except OSError:
                                pass
                    # Quét 1 cấp trong Downloads/Desktop/Programs cho thư mục bất kỳ chứa scrcpy.exe
                    elif root != r"C:\\" and os.path.isdir(p):
                        maybe = os.path.join(p, "scrcpy.exe")
                        if os.path.isfile(maybe):
                            candidates.append(maybe)
            except OSError:
                continue

        seen = set()
        for candidate in candidates:
            if not candidate:
                continue
            norm = os.path.normcase(os.path.normpath(candidate))
            if norm in seen:
                continue
            seen.add(norm)
            if os.path.isfile(candidate) and candidate.lower().endswith(".exe"):
                self._scrcpy = candidate
                return candidate
        return ""

    def find_aapt2(self) -> str:
        if self._aapt2 and os.path.exists(self._aapt2):
            return self._aapt2
        roots = []
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        roots.append(os.path.join(local, "Android", "Sdk", "build-tools"))
        for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
            value = os.environ.get(env)
            if value:
                roots.append(os.path.join(value, "build-tools"))
        roots.append(r"C:\Android\Sdk\build-tools")
        for root in roots:
            if not os.path.isdir(root):
                continue
            versions = sorted(
                (entry.path for entry in os.scandir(root) if entry.is_dir()), reverse=True
            )
            for version in versions:
                candidate = os.path.join(version, "aapt2.exe")
                if os.path.exists(candidate):
                    self._aapt2 = candidate
                    return candidate
        return ""

    # ---------------- core runner ----------------
    def run(self, args, timeout=20, binary=False, encoding="utf-8"):
        exe = self.find_adb()
        if not exe:
            return {"success": False, "error": "Không tìm thấy adb.exe", "stdout": "", "stderr": ""}
        try:
            if binary:
                process = subprocess.Popen(
                    [exe] + list(args), stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, creationflags=_flags(),
                )
                stdout, stderr = process.communicate(timeout=timeout)
                return {
                    "success": process.returncode == 0,
                    "stdout": stdout or b"",
                    "stderr": (stderr or b"").decode("utf-8", "replace").strip(),
                    "exitCode": process.returncode,
                }
            result = subprocess.run(
                [exe] + list(args), capture_output=True, text=True,
                encoding=encoding, errors="replace", timeout=timeout,
                creationflags=_flags(),
            )
            return {
                "success": result.returncode == 0,
                "stdout": (result.stdout or "").strip(),
                "stderr": (result.stderr or "").strip(),
                "exitCode": result.returncode,
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "ADB timeout", "stdout": "", "stderr": ""}
        except Exception as exc:
            return {"success": False, "error": str(exc), "stdout": "", "stderr": ""}

    def shell(self, serial, command, timeout=30):
        command = str(command or "").strip()
        if not command:
            return {"success": False, "error": "Lệnh trống", "output": "", "stderr": ""}
        args = ["-s", serial, "shell", command] if serial else ["shell", command]
        result = self.run(args, timeout=timeout)
        output = result.get("stdout") or result.get("stderr") or ""
        return {
            "success": result.get("success", False),
            "output": output.strip(),
            "error": result.get("error") or (result.get("stderr") or ""),
        }

    # ---------------- devices / connection ----------------
    def _parse_devices(self, text):
        devices = []
        for line in str(text or "").splitlines():
            line = line.strip()
            if not line or line.lower().startswith("daemon") or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial = parts[0]
            model = ", ".join(part.split(":", 1)[1] for part in parts if part.startswith("model:"))
            devices.append({
                "serial": serial,
                "state": parts[1],
                "model": model,
                "wireless": ":" in serial,
            })
        return devices

    def status(self):
        exe = self.find_adb()
        if not exe:
            return {"success": False, "error": "Không tìm thấy adb.exe"}
        version = self.run(["version"]).get("stdout", "").splitlines()
        devices = self._parse_devices(self.run(["devices", "-l"]).get("stdout", ""))
        return {
            "success": True,
            "path": exe,
            "version": version[0] if version else "",
            "devices": devices,
        }

    @staticmethod
    def _target(host, port):
        host = str(host or "").strip()
        port = int(port or 5555)
        if ":" in host:
            tail = host.rsplit(":", 1)[1]
            if tail.isdigit():
                return host
        return f"{host}:{port}"

    def connect(self, host, port=5555):
        host = str(host or "").strip()
        if not host:
            return {"success": False, "message": "", "error": "Thiếu địa chỉ IP"}
        target = self._target(host, port)
        result = self.run(["connect", target])
        text = (result.get("stdout", "") + " " + result.get("stderr", "")).lower()
        ok = "connected to" in text and "unable to connect" not in text
        message = result.get("stdout") or result.get("stderr") or result.get("error", "")
        return {"success": ok, "message": message.strip(), "error": None if ok else message.strip()}

    def pair(self, host, port=4444, code=""):
        host = str(host or "").strip()
        code = re.sub(r"\s+", "", str(code or ""))
        if not host:
            return {"success": False, "message": "", "error": "Thiếu địa chỉ IP ghép đôi"}
        if not code:
            return {"success": False, "message": "", "error": "Thiếu mã ghép đôi"}
        target = self._target(host, port)
        result = self.run(["pair", target, code])
        text = (result.get("stdout", "") + " " + result.get("stderr", "")).lower()
        ok = any(token in text for token in ("successfully paired", "paired to", "pairing successful"))
        message = result.get("stdout") or result.get("stderr") or result.get("error", "")
        return {"success": ok, "message": message.strip(), "error": None if ok else message.strip()}

    def disconnect(self, target):
        result = self.run(["disconnect", str(target or "")])
        return {"success": result.get("success", False), "message": result.get("stdout", "").strip()}

    def server(self, action="start"):
        args = ["kill-server"] if str(action) == "stop" else ["start-server"]
        result = self.run(args)
        return {"success": result.get("success", False), "output": result.get("stdout") or result.get("stderr") or ""}

    def tcpip(self, port=5555):
        result = self.run(["tcpip", str(int(port or 5555))])
        return {"success": result.get("success", False), "output": result.get("stdout") or result.get("stderr") or ""}

    def reboot(self, serial, mode="normal"):
        args = ["-s", serial, "reboot"]
        if mode and mode != "normal":
            args.append(str(mode))
        result = self.run(args)
        return {"success": result.get("success", False), "message": result.get("stdout") or result.get("stderr") or ""}

    # ---------------- scan ----------------
    def _lan_scan(self):
        nets = set()
        mine = set()
        for ip in all_local_ips():
            mine.add(ip)
            parts = ip.split(".")
            if len(parts) == 4:
                nets.add(".".join(parts[:3]))
        targets = [f"{net}.{index}" for net in nets for index in range(1, 255)]
        targets = [target for target in targets if target not in mine]

        def probe(host):
            try:
                with socket.create_connection((host, 5555), timeout=0.45):
                    return {"host": host, "port": 5555}
            except OSError:
                return None

        found = []
        with ThreadPoolExecutor(max_workers=48) as pool:
            futures = [pool.submit(probe, host) for host in targets]
            for future in as_completed(futures):
                result = future.result()
                if result:
                    found.append(result)
        return found

    def scan(self):
        result = self.run(["mdns", "services"], timeout=25)
        services = []
        for line in str(result.get("stdout", "")).splitlines():
            line = line.strip()
            if not line or "discovered" in line.lower():
                continue
            parts = line.split()
            if len(parts) < 3:
                continue
            endpoint = parts[-1]
            if ":" not in endpoint:
                continue
            host, port_text = endpoint.rsplit(":", 1)
            try:
                port = int(port_text)
            except ValueError:
                continue
            services.append({
                "name": parts[0], "type": parts[1], "host": host, "port": port,
                "endpoint": endpoint, "source": "mDNS", "wireless": True, "connected": False,
            })
        known = {item["endpoint"] for item in services}
        for item in self._lan_scan():
            endpoint = f"{item['host']}:{item['port']}"
            if endpoint not in known:
                services.append({
                    "name": "Thiết bị WiFi", "type": "_adb._tcp", "host": item["host"],
                    "port": item["port"], "endpoint": endpoint, "source": "LAN",
                    "wireless": True, "connected": False,
                })
        devices = self._parse_devices(self.run(["devices", "-l"]).get("stdout", ""))
        serials = [device["serial"] for device in devices]
        for item in services:
            item["connected"] = item["endpoint"] in serials or any(
                serial.startswith(item["name"] + "-") for serial in serials
            )
        return {
            "success": True,
            "services": services,
            "raw": result.get("stdout", ""),
            "error": (result.get("stderr") or None) if not services else None,
        }

    # ---------------- media / apps ----------------
    def screenshot(self, serial):
        result = self.run(
            ["-s", serial, "exec-out", "screencap", "-p"], timeout=20, binary=True
        ) if serial else self.run(["exec-out", "screencap", "-p"], timeout=20, binary=True)
        data = result.get("stdout") or b""
        if not result.get("success") or not data:
            return {"success": False, "error": result.get("error") or result.get("stderr") or "Không chụp được màn hình"}
        uri = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
        return {"success": True, "image": uri, "bytes": len(data)}

    def stats(self, serial):
        props = {}
        for key in ("ro.product.model", "ro.product.brand", "ro.build.version.release",
                    "ro.build.version.sdk", "ro.serialno"):
            props[key] = self.shell(serial, f"getprop {key}").get("output", "")
        battery = self.shell(serial, "dumpsys battery").get("output", "")
        def number(pattern):
            match = re.search(pattern, battery)
            return int(match.group(1)) if match else 0
        return {
            "success": True,
            "model": props.get("ro.product.model", ""),
            "brand": props.get("ro.product.brand", ""),
            "android": props.get("ro.build.version.release", ""),
            "sdk": props.get("ro.build.version.sdk", ""),
            "serial": props.get("ro.serialno", "") or serial,
            "batteryLevel": number(r"level:\s*(\d+)"),
            "voltage": number(r"voltage:\s*(\d+)"),
            "charge": number(r"plugType:\s*(\d+)"),
        }

    def packages(self, serial):
        result = self.shell(serial, "pm list packages -3")
        packages = []
        for line in str(result.get("output", "")).splitlines():
            line = line.strip()
            if line.startswith("package:"):
                name = line[8:].strip()
                if name:
                    packages.append(name)
        return {
            "success": result.get("success", True),
            "packages": sorted(packages),
            "error": result.get("error") or None,
        }

    def permissions(self, serial, package):
        text = self.shell(serial, f"dumpsys package {package}").get("output", "")
        granted = []
        current = []
        for line in text.splitlines():
            if "permissions:" in line:
                current = []
                continue
            match = re.match(r"^\s*([A-Za-z0-9_.]+):\s*granted=(true|false)", line)
            if match:
                granted.append({
                    "permission": match.group(1),
                    "granted": match.group(2) == "true",
                })
                continue
            if current and not re.match(r"^\s*[A-Za-z0-9_.]+\s*$", line):
                current = []
        return {"success": True, "permissions": granted}

    def grant(self, serial, package, permission):
        return self.shell(serial, f"pm grant {package} {permission}")

    def revoke(self, serial, package, permission):
        return self.shell(serial, f"pm revoke {package} {permission}")

    def install(self, serial, local_path):
        if not local_path or not os.path.exists(local_path):
            return {"success": False, "message": "", "error": "File APK không tồn tại"}
        args = (["-s", serial] if serial else []) + ["install", "-r", local_path]
        result = self.run(args, timeout=180)
        output = result.get("stdout") or result.get("stderr") or result.get("error", "")
        ok = result.get("success", False) and "Failure" not in output
        return {"success": ok, "message": output.strip(), "error": output.strip()}

    def push(self, serial, local_path, remote_path="/sdcard/Download/"):
        if not local_path or not os.path.exists(local_path):
            return {"success": False, "output": "File không tồn tại"}
        args = (["-s", serial] if serial else []) + ["push", local_path, remote_path or "/sdcard/Download/"]
        result = self.run(args, timeout=180)
        return {"success": result.get("success", False),
                "output": result.get("stdout") or result.get("stderr") or result.get("error", "")}

    def pull(self, serial, remote_path, save_dir=""):
        directory = self.resolve_save_dir(save_dir)
        args = (["-s", serial] if serial else []) + ["pull", remote_path, directory]
        result = self.run(args, timeout=180)
        return {"success": result.get("success", False),
                "output": result.get("stdout") or result.get("stderr") or result.get("error", ""),
                "savedPath": directory}

    @staticmethod
    def resolve_save_dir(save_dir=""):
        path = str(save_dir or "").strip() or str(Path.home() / "Downloads")
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            path = tempfile.gettempdir()
        return os.path.abspath(path)

    def script(self, serial, local_path):
        try:
            text = Path(local_path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return {"success": False, "error": str(exc), "output": ""}
        return self.shell(serial, text, timeout=30)

    def logcat(self, serial, lines=200):
        count = max(20, min(2000, int(lines or 200)))
        return self.shell(serial, f"logcat -d -t {count}", timeout=30)

    def forward(self, serial, local, remote):
        args = (["-s", serial] if serial else []) + ["forward", str(local).strip(), str(remote).strip()]
        result = self.run(args)
        return {"success": result.get("success", False),
                "output": result.get("stdout") or result.get("stderr") or result.get("error", "")}

    def reverse(self, serial, remote, local):
        args = (["-s", serial] if serial else []) + ["reverse", str(remote).strip(), str(local).strip()]
        result = self.run(args)
        return {"success": result.get("success", False),
                "output": result.get("stdout") or result.get("stderr") or result.get("error", "")}

    def screenrecord(self, serial, seconds=10, save_dir=""):
        limit = max(1, min(180, int(seconds or 10)))
        stamp = int(time.time() * 1000)
        remote = f"/sdcard/pcnetshare_record_{stamp}.mp4"
        args = (["-s", serial] if serial else []) + [
            "shell", "screenrecord", "--time-limit", str(limit), remote
        ]
        result = self.run(args, timeout=limit + 20)
        if not result.get("success"):
            return {"success": False, "error": result.get("error") or result.get("stderr") or "Ghi hình thất bại"}
        directory = self.resolve_save_dir(save_dir)
        local = os.path.join(directory, f"pcnetshare_record_{int(time.time() * 1000)}.mp4")
        pull = self.pull(serial, remote, directory)
        self.shell(serial, f"rm {remote}")
        return {
            "success": pull.get("success", False),
            "path": local,
            "output": pull.get("output", ""),
        }

    def scrcpy(self, serial, audio=False):
        exe = self.find_scrcpy()
        if not exe:
            return {"success": False, "error": "Không tìm thấy scrcpy.exe. Cài scrcpy hoặc đặt scrcpy.exe vào PATH / C:\\scrcpy / cạnh adb."}
        args = [exe, "-s", serial]
        if not audio:
            args.append("--no-audio")
        try:
            subprocess.Popen(args, creationflags=_flags())
            return {"success": True, "output": f"Đã khởi động scrcpy: {exe}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ---------------- icon (đơn giản hoá, cache 2 tầng) ----------------
    def app_icon(self, serial, package):
        if not serial or not package:
            return {"success": False, "error": "Thiếu serial hoặc package"}
        key = f"{serial}|{package}"
        if key in self.icon_cache:
            value = self.icon_cache[key]
            return ({"success": True, "image": value, "entry": "cache", "apk": ""}
                    if value else {"success": False, "error": "Không có icon"})
        cache_name = base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii").rstrip("=")
        cache_file = self.icon_dir / (cache_name + ".txt")
        if cache_file.exists():
            try:
                value = cache_file.read_text(encoding="utf-8").strip()
                if value.startswith("data:image/"):
                    self.icon_cache[key] = value
                    return {"success": True, "image": value, "entry": "disk", "apk": ""}
            except OSError:
                pass
        apks = []
        result = self.shell(serial, f"pm path {package}")
        for line in str(result.get("output", "")).splitlines():
            if line.startswith("package:") and line.endswith(".apk"):
                apks.append(line[8:].strip())
        if not apks:
            self._cache_icon(key, cache_file, "")
            return {"success": False, "error": f"Không tìm thấy APK của {package}"}
        for apk in apks:
            listing = self.shell(serial, f"unzip -l {apk}", timeout=25).get("output", "")
            best = ""
            best_score = 0
            for line in listing.splitlines():
                index = line.find("res/")
                if index < 0:
                    continue
                entry = line[index:].strip()
                lower = entry.lower()
                if not (lower.endswith(".png") or lower.endswith(".webp")):
                    continue
                if any(word in lower for word in ("foreground", "background", "monochrome",
                                                   "notification", "splash")):
                    continue
                score = -1
                if "ic_launcher.png" in lower or "ic_launcher.webp" in lower:
                    score = 130
                elif "ic_launcher_round" in lower:
                    score = 100
                elif "ic_launcher" in lower:
                    score = 90
                elif "app_icon" in lower or "appicon" in lower:
                    score = 80
                for density, bonus in (("xxxhdpi", 60), ("xxhdpi", 50), ("xhdpi", 40),
                                        ("hdpi", 30), ("mdpi", 20)):
                    if density in lower:
                        score += bonus
                        break
                if "/mipmap" in lower:
                    score += 10
                elif "/drawable" in lower:
                    score += 5
                if score > best_score:
                    best_score, best = score, entry
            if best_score < 80 or not best:
                continue
            raw = self.run(
                ["-s", serial, "exec-out", "unzip", "-p", apk, best],
                timeout=25, binary=True,
            ).get("stdout") or b""
            uri = self._image_uri(raw)
            if uri:
                self._cache_icon(key, cache_file, uri)
                return {"success": True, "image": uri, "entry": "zip", "apk": apk}
        self._cache_icon(key, cache_file, "")
        return {"success": False, "error": "Không tìm thấy icon trong APK"}

    @staticmethod
    def _image_uri(data):
        if data.startswith(b"\x89PNG"):
            mime = "image/png"
        elif data.startswith(b"\xff\xd8"):
            mime = "image/jpeg"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return ""
        return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")

    def _cache_icon(self, key, cache_file, value):
        self.icon_cache[key] = value
        try:
            cache_file.write_text(value, encoding="utf-8")
        except OSError:
            pass

    # ---------------- batch APK & App Management ----------------
    def install_apks_batch(self, serial, apk_paths):
        results = []
        for path in apk_paths:
            res = self.install(serial, path)
            results.append({"path": path, "name": Path(path).name, **res})
        return results

    def get_installed_apps(self, serial, filter_type="-3"):
        cmd = f"pm list packages -f {filter_type}".strip()
        res = self.shell(serial, cmd, timeout=30)
        lines = (res.get("output") or "").splitlines()
        apps = []
        for line in lines:
            line = line.strip()
            if line.startswith("package:"):
                parts = line[8:].rsplit("=", 1)
                if len(parts) == 2:
                    apk_path, pkg = parts
                    apps.append({
                        "package": pkg,
                        "path": apk_path,
                        "name": pkg.split(".")[-1].capitalize(),
                    })
        return apps

    def backup_apk(self, serial, package, save_dir=""):
        res = self.shell(serial, f"pm path {package}", timeout=20)
        output = res.get("output") or ""
        lines = [l.strip() for l in output.splitlines() if l.startswith("package:")]
        if not lines:
            return {"success": False, "error": f"Không tìm thấy file APK của {package}"}
        remote_apk = lines[0][8:].strip()
        directory = self.resolve_save_dir(save_dir)
        local_filename = os.path.join(directory, f"{package}.apk")
        pull_res = self.pull(serial, remote_apk, directory)
        if pull_res.get("success"):
            pulled_file = os.path.join(directory, Path(remote_apk).name)
            if os.path.exists(pulled_file) and pulled_file != local_filename:
                try:
                    os.replace(pulled_file, local_filename)
                except OSError:
                    local_filename = pulled_file
            return {"success": True, "savedPath": local_filename, "package": package}
        return {"success": False, "error": pull_res.get("output") or "Lỗi tải APK về PC"}

    def set_app_state(self, serial, package, enable=True):
        cmd = f"pm enable {package}" if enable else f"pm disable-user --user 0 {package}"
        res = self.shell(serial, cmd, timeout=20)
        output = (res.get("output") or "").lower()
        ok = "new state" in output or "enabled" in output or "disabled" in output or res.get("success")
        return {"success": ok, "output": res.get("output") or "", "package": package}


ADB = AdbService()
