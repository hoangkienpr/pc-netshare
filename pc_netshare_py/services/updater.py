"""Tự cập nhật app từ thư mục share trên LAN."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .system import CONFIG_DIR, STATE

VERSION_FILE = CONFIG_DIR / "app_version.txt"
UPDATE_DIR_NAME = "PCNetShareUpdates"


def current_version():
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "2.0"
    except OSError:
        return "2.0"


def update_folder():
    root = STATE.http_root or str(Path.home())
    return Path(root) / UPDATE_DIR_NAME


def check_update():
    folder = update_folder()
    manifest = folder / "update.json"
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except Exception:
        return None
    version = str(data.get("version") or "").strip()
    if not version or version == current_version():
        return None
    filename = str(data.get("file") or "PC NetShare Python.exe")
    exe = folder / filename
    if not exe.is_file():
        return None
    return {
        "version": version,
        "path": str(exe),
        "notes": str(data.get("notes") or "")[:300],
    }


def apply_update(info):
    target_dir = CONFIG_DIR / "updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "PC NetShare Python.exe"
    shutil.copy2(info["path"], target)
    VERSION_FILE.write_text(str(info["version"]), encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    subprocess.Popen([str(target)], creationflags=flags)
    return str(target)
