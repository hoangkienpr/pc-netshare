"""Windows Tweaks - safe, reversible tweaks with status detection."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import time
import winreg
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

try:
    from .system import CONFIG_DIR
except Exception:
    CONFIG_DIR = Path.home() / ".pcnetshare"

TWEAK_HISTORY_FILE = CONFIG_DIR / "tweak_history.json"
TWEAK_BACKUP_FILE = CONFIG_DIR / "tweak_backup.json"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run(cmd, timeout=30, shell=False):
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            timeout=timeout, shell=shell,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except Exception as e:
        return -1, "", str(e)


def ps(script: str, timeout=60):
    return run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], timeout=timeout)


def reg_get(root, path, name):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as k:
            val, typ = winreg.QueryValueEx(k, name)
            return val, typ
    except Exception:
        return None, None


def reg_set(root, path, name, typ, value):
    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, typ, value)


def reg_del(root, path, name):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
            return True
    except Exception:
        return False


def reg_del_key(root, path):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            while True:
                try:
                    child = winreg.EnumKey(k, 0)
                    reg_del_key(root, path + "\\" + child)
                except OSError:
                    break
        winreg.DeleteKey(root, path)
        return True
    except Exception:
        return False


HKCU = winreg.HKEY_CURRENT_USER
HKLM = winreg.HKEY_LOCAL_MACHINE


@dataclass
class Tweak:
    id: str
    name: str
    desc: str
    category: str
    risk: str = "safe"  # safe|advanced|risky
    admin: bool = False
    check: Callable[[], Optional[bool]] = field(default=lambda: None)
    apply: Callable[[], tuple[bool, str]] = field(default=lambda: (False, "Not implemented"))
    revert: Callable[[], tuple[bool, str]] = field(default=lambda: (False, "Not implemented"))


def _dword_check(root, path, name, expected):
    val, _ = reg_get(root, path, name)
    if val is None:
        return None
    return int(val) == int(expected)


def _dword_apply(root, path, name, value):
    reg_set(root, path, name, winreg.REG_DWORD, int(value))
    return True, "OK"


def _dword_revert(root, path, name, default_value=None, delete=False):
    if delete:
        reg_del(root, path, name)
    else:
        reg_set(root, path, name, winreg.REG_DWORD, int(default_value))
    return True, "OK"


def t_classic_context_menu():
    path = r"Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32"
    def check():
        try:
            with winreg.OpenKey(HKCU, path, 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, "")
                return val == ""
        except Exception:
            return False
    def apply():
        with winreg.CreateKeyEx(HKCU, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "")
        return True, "Đã bật menu chuột phải cổ điển. Restart Explorer để thấy rõ."
    def revert():
        reg_del_key(HKCU, r"Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}")
        return True, "Đã trả về menu Win11 mặc định. Restart Explorer để thấy rõ."
    return Tweak("classic_context_menu", "Menu chuột phải cổ điển (Win11)", "Khôi phục menu đầy đủ như Windows 10.", "UI & Explorer", "safe", False, check, apply, revert)


def t_show_file_ext():
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    return Tweak("show_file_ext", "Hiện đuôi file", "Hiển thị phần mở rộng file trong Explorer.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, path, "HideFileExt", 0),
                 lambda: _dword_apply(HKCU, path, "HideFileExt", 0),
                 lambda: _dword_revert(HKCU, path, "HideFileExt", 1))


def t_show_hidden_files():
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    return Tweak("show_hidden_files", "Hiện file ẩn", "Hiển thị file/folder ẩn trong Explorer.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, path, "Hidden", 1),
                 lambda: _dword_apply(HKCU, path, "Hidden", 1),
                 lambda: _dword_revert(HKCU, path, "Hidden", 2))


def t_show_system_files():
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    return Tweak("show_system_files", "Hiện file hệ thống", "Hiển thị file hệ thống được bảo vệ (cẩn thận).", "UI & Explorer", "advanced", False,
                 lambda: _dword_check(HKCU, path, "ShowSuperHidden", 1),
                 lambda: _dword_apply(HKCU, path, "ShowSuperHidden", 1),
                 lambda: _dword_revert(HKCU, path, "ShowSuperHidden", 0))


def t_explorer_this_pc():
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    return Tweak("explorer_this_pc", "Mở Explorer vào This PC", "File Explorer mở thẳng This PC thay vì Home.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, path, "LaunchTo", 1),
                 lambda: _dword_apply(HKCU, path, "LaunchTo", 1),
                 lambda: _dword_revert(HKCU, path, "LaunchTo", 2))


def t_disable_sticky_keys():
    path = r"Control Panel\Accessibility\StickyKeys"
    return Tweak("disable_sticky_keys", "Tắt Sticky Keys", "Ngăn popup Sticky Keys khi bấm Shift 5 lần.", "UI & Explorer", "safe", False,
                 lambda: (reg_get(HKCU, path, "Flags")[0] == "506") if reg_get(HKCU, path, "Flags")[0] is not None else None,
                 lambda: (reg_set(HKCU, path, "Flags", winreg.REG_SZ, "506"), (True, "OK"))[1],
                 lambda: (reg_set(HKCU, path, "Flags", winreg.REG_SZ, "510"), (True, "OK"))[1])


def t_menushowdelay():
    path = r"Control Panel\Desktop"
    def check():
        val, _ = reg_get(HKCU, path, "MenuShowDelay")
        return str(val) in ("0", "10")
    def apply():
        reg_set(HKCU, path, "MenuShowDelay", winreg.REG_SZ, "10")
        return True, "Đã giảm độ trễ menu. Đăng xuất/đăng nhập để áp dụng đầy đủ."
    def revert():
        reg_set(HKCU, path, "MenuShowDelay", winreg.REG_SZ, "400")
        return True, "Đã trả về mặc định (400ms)."
    return Tweak("menushowdelay", "Giảm độ trễ menu", "Giảm MenuShowDelay xuống 10ms.", "Hiệu năng", "safe", False, check, apply, revert)


def t_wait_to_kill():
    path = r"Control Panel\Desktop"
    def check():
        v1, _ = reg_get(HKCU, path, "WaitToKillAppTimeout")
        v2, _ = reg_get(HKCU, path, "HungAppTimeout")
        return str(v1) == "2000" and str(v2) == "2000"
    def apply():
        reg_set(HKCU, path, "WaitToKillAppTimeout", winreg.REG_SZ, "2000")
        reg_set(HKCU, path, "HungAppTimeout", winreg.REG_SZ, "2000")
        reg_set(HKCU, path, "AutoEndTasks", winreg.REG_SZ, "1")
        return True, "Đã giảm thời gian chờ đóng app treo."
    def revert():
        reg_set(HKCU, path, "WaitToKillAppTimeout", winreg.REG_SZ, "20000")
        reg_set(HKCU, path, "HungAppTimeout", winreg.REG_SZ, "5000")
        reg_set(HKCU, path, "AutoEndTasks", winreg.REG_SZ, "0")
        return True, "Đã trả về mặc định."
    return Tweak("wait_to_kill", "Tắt máy/đóng app nhanh hơn", "Giảm WaitToKillAppTimeout/HungAppTimeout, bật AutoEndTasks.", "Hiệu năng", "advanced", False, check, apply, revert)


def t_disable_game_dvr():
    p1 = r"System\GameConfigStore"
    p2 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR"
    def check():
        a = _dword_check(HKCU, p1, "GameDVR_Enabled", 0)
        b = _dword_check(HKCU, p2, "AppCaptureEnabled", 0)
        if a is None and b is None: return None
        return bool(a) and bool(b)
    def apply():
        _dword_apply(HKCU, p1, "GameDVR_Enabled", 0)
        _dword_apply(HKCU, p2, "AppCaptureEnabled", 0)
        try:
            _dword_apply(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0)
        except Exception:
            pass
        return True, "Đã tắt Game DVR/Game Bar chạy ngầm."
    def revert():
        _dword_apply(HKCU, p1, "GameDVR_Enabled", 1)
        _dword_apply(HKCU, p2, "AppCaptureEnabled", 1)
        try:
            reg_del(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR")
        except Exception:
            pass
        return True, "Đã bật lại Game DVR."
    return Tweak("disable_game_dvr", "Tắt Game DVR / Game Bar", "Giảm ghi nền, giải phóng tài nguyên.", "Hiệu năng", "safe", False, check, apply, revert)


def t_hibernation():
    def check():
        val, _ = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled")
        if val is None: return None
        return int(val) == 0
    def apply():
        code, _, err = run(["powercfg", "-h", "off"], timeout=30)
        return (code == 0, "Đã tắt Hibernate, giải phóng hiberfil.sys." if code == 0 else err or "Lỗi")
    def revert():
        code, _, err = run(["powercfg", "-h", "on"], timeout=30)
        return (code == 0, "Đã bật lại Hibernate." if code == 0 else err or "Lỗi")
    return Tweak("hibernate_off", "Tắt Hibernation (ngủ đông)", "Xóa hiberfil.sys, giải phóng dung lượng ổ C. Cần Admin.", "Hiệu năng", "safe", True, check, apply, revert)


def t_ultimate_performance():
    GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
    def check():
        code, out, _ = run(["powercfg", "/getactivescheme"], timeout=15)
        return GUID.lower() in out.lower() if code == 0 else None
    def apply():
        run(["powercfg", "-duplicatescheme", GUID], timeout=15)
        code, _, err = run(["powercfg", "/setactive", GUID], timeout=15)
        return (code == 0, "Đã kích hoạt Ultimate Performance." if code == 0 else err or "Lỗi")
    def revert():
        code, _, err = run(["powercfg", "/setactive", "381b4222-f694-41f0-9685-ff5bb260df2e"], timeout=15)
        return (code == 0, "Đã chuyển về Balanced." if code == 0 else err or "Lỗi")
    return Tweak("ultimate_perf", "Ultimate Performance power plan", "Kích hoạt gói nguồn hiệu suất cao nhất.", "Hiệu năng", "advanced", True, check, apply, revert)


def t_disable_telemetry():
    p = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
    def check():
        return _dword_check(HKLM, p, "AllowTelemetry", 0)
    def apply():
        _dword_apply(HKLM, p, "AllowTelemetry", 0)
        run(["sc", "stop", "DiagTrack"], timeout=15)
        run(["sc", "config", "DiagTrack", "start=", "disabled"], timeout=15)
        return True, "Đã tắt Telemetry (policy) và dịch vụ DiagTrack."
    def revert():
        reg_del(HKLM, p, "AllowTelemetry")
        run(["sc", "config", "DiagTrack", "start=", "auto"], timeout=15)
        return True, "Đã trả về mặc định Telemetry."
    return Tweak("disable_telemetry", "Tắt Telemetry / DiagTrack", "Giảm thu thập dữ liệu chẩn đoán. Cần Admin.", "Riêng tư & Debloat", "advanced", True, check, apply, revert)


def t_disable_advertising_id():
    p = r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo"
    return Tweak("advertising_id", "Tắt Advertising ID", "Tắt ID quảng cáo cá nhân hóa.", "Riêng tư & Debloat", "safe", False,
                 lambda: _dword_check(HKCU, p, "Enabled", 0),
                 lambda: _dword_apply(HKCU, p, "Enabled", 0),
                 lambda: _dword_revert(HKCU, p, "Enabled", 1))


def t_disable_tips():
    p = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
    names = ["SubscribedContent-338389Enabled","SubscribedContent-338388Enabled","SubscribedContent-338393Enabled","SubscribedContent-353694Enabled","SubscribedContent-353696Enabled"]
    def check():
        vals = [_dword_check(HKCU, p, n, 0) for n in names]
        known = [v for v in vals if v is not None]
        return all(known) if known else None
    def apply():
        for n in names: _dword_apply(HKCU, p, n, 0)
        return True, "Đã tắt gợi ý/mẹo trong Windows."
    def revert():
        for n in names: _dword_apply(HKCU, p, n, 1)
        return True, "Đã bật lại gợi ý."
    return Tweak("disable_tips", "Tắt gợi ý / quảng cáo hệ thống", "Tắt tips, suggestions, spotlight suggestions.", "Riêng tư & Debloat", "safe", False, check, apply, revert)


def t_disable_copilot():
    p = r"Software\Policies\Microsoft\Windows\WindowsCopilot"
    return Tweak("disable_copilot", "Tắt Copilot (Win11)", "Tắt nút/tính năng Copilot qua policy.", "Riêng tư & Debloat", "safe", True,
                 lambda: _dword_check(HKCU, p, "TurnOffWindowsCopilot", 1),
                 lambda: (_dword_apply(HKCU, p, "TurnOffWindowsCopilot", 1), _dword_apply(HKLM, p, "TurnOffWindowsCopilot", 1))[1],
                 lambda: (reg_del(HKCU, p, "TurnOffWindowsCopilot"), reg_del(HKLM, p, "TurnOffWindowsCopilot"), (True,"OK"))[2])


def t_delivery_optimization():
    p = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"
    return Tweak("delivery_opt", "Tắt Delivery Optimization P2P", "Ngăn Windows dùng băng thông chia sẻ update P2P. Cần Admin.", "Mạng & Update", "safe", True,
                 lambda: _dword_check(HKLM, p, "DODownloadMode", 0),
                 lambda: _dword_apply(HKLM, p, "DODownloadMode", 0),
                 lambda: (reg_del(HKLM, p, "DODownloadMode"), (True,"OK"))[1])


def t_no_auto_reboot():
    p = r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
    return Tweak("no_auto_reboot", "Không tự khởi động lại khi có user", "Ngăn Windows tự restart sau update khi đang đăng nhập. Cần Admin.", "Mạng & Update", "safe", True,
                 lambda: _dword_check(HKLM, p, "NoAutoRebootWithLoggedOnUsers", 1),
                 lambda: _dword_apply(HKLM, p, "NoAutoRebootWithLoggedOnUsers", 1),
                 lambda: (reg_del(HKLM, p, "NoAutoRebootWithLoggedOnUsers"), (True,"OK"))[1])


def t_disable_sysmain():
    def check():
        code, out, _ = run(["sc", "query", "SysMain"], timeout=15)
        if code != 0: return None
        return "DISABLED" in out.upper()
    def apply():
        run(["sc", "stop", "SysMain"], timeout=20)
        code, _, err = run(["sc", "config", "SysMain", "start=", "disabled"], timeout=20)
        return (code == 0, "Đã tắt SysMain." if code == 0 else err or "Lỗi")
    def revert():
        code, _, err = run(["sc", "config", "SysMain", "start=", "auto"], timeout=20)
        run(["sc", "start", "SysMain"], timeout=20)
        return (code == 0, "Đã bật lại SysMain." if code == 0 else err or "Lỗi")
    return Tweak("disable_sysmain", "Tắt SysMain (Superfetch)", "Giảm disk/CPU trên HDD/máy yếu. Cần Admin.", "Hiệu năng", "advanced", True, check, apply, revert)


def t_disable_wsearch():
    def check():
        code, out, _ = run(["sc", "query", "WSearch"], timeout=15)
        if code != 0: return None
        return "DISABLED" in out.upper()
    def apply():
        run(["sc", "stop", "WSearch"], timeout=20)
        code, _, err = run(["sc", "config", "WSearch", "start=", "disabled"], timeout=20)
        return (code == 0, "Đã tắt Windows Search Indexing." if code == 0 else err or "Lỗi")
    def revert():
        code, _, err = run(["sc", "config", "WSearch", "start=", "delayed-auto"], timeout=20)
        run(["sc", "start", "WSearch"], timeout=20)
        return (code == 0, "Đã bật lại Windows Search." if code == 0 else err or "Lỗi")
    return Tweak("disable_wsearch", "Tắt Windows Search Indexing", "Giảm disk/CPU; tìm kiếm file có thể chậm hơn. Cần Admin.", "Hiệu năng", "advanced", True, check, apply, revert)


def t_hags():
    p = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
    return Tweak("hags", "Bật HAGS (GPU Scheduling)", "Hardware Accelerated GPU Scheduling. Có thể cần restart.", "Hiệu năng", "advanced", True,
                 lambda: _dword_check(HKLM, p, "HwSchMode", 2),
                 lambda: _dword_apply(HKLM, p, "HwSchMode", 2),
                 lambda: _dword_apply(HKLM, p, "HwSchMode", 1))


def t_disable_bing_search():
    p = r"SOFTWARE\Policies\Microsoft\Windows\Explorer"
    return Tweak("disable_bing_search", "Tắt Bing/Cloud Search trong Start", "Tắt gợi ý tìm kiếm web trong Start/Search.", "Riêng tư & Debloat", "safe", True,
                 lambda: _dword_check(HKLM, p, "DisableSearchBoxSuggestions", 1),
                 lambda: _dword_apply(HKLM, p, "DisableSearchBoxSuggestions", 1),
                 lambda: (reg_del(HKLM, p, "DisableSearchBoxSuggestions"), (True, "OK"))[1])


def t_disable_finish_setup():
    p = r"SOFTWARE\Microsoft\Windows\CurrentVersion\UserProfileEngagement"
    p2 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
    def check():
        a = _dword_check(HKCU, p, "ScoobeSystemSettingEnabled", 0)
        b = _dword_check(HKCU, p2, "SubscribedContent-310093Enabled", 0)
        if a is None and b is None: return None
        return bool(a) and bool(b)
    def apply():
        _dword_apply(HKCU, p, "ScoobeSystemSettingEnabled", 0)
        _dword_apply(HKCU, p2, "SubscribedContent-310093Enabled", 0)
        return True, "Đã tắt nhắc 'Finish setting up your device'."
    def revert():
        _dword_apply(HKCU, p, "ScoobeSystemSettingEnabled", 1)
        _dword_apply(HKCU, p2, "SubscribedContent-310093Enabled", 1)
        return True, "Đã bật lại."
    return Tweak("disable_finish_setup", "Tắt nhắc 'Finish setting up'", "Tắt thông báo hoàn tất cài đặt thiết bị sau update.", "Riêng tư & Debloat", "safe", False, check, apply, revert)


def t_disable_tailored_experiences():
    p = r"Software\Microsoft\Windows\CurrentVersion\Privacy"
    return Tweak("tailored_experiences", "Tắt Tailored Experiences", "Giảm cá nhân hóa dựa trên dữ liệu chẩn đoán.", "Riêng tư & Debloat", "advanced", False,
                 lambda: _dword_check(HKCU, p, "TailoredExperiencesWithDiagnosticDataEnabled", 0),
                 lambda: _dword_apply(HKCU, p, "TailoredExperiencesWithDiagnosticDataEnabled", 0),
                 lambda: _dword_apply(HKCU, p, "TailoredExperiencesWithDiagnosticDataEnabled", 1))


def t_disable_more_ads():
    p = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
    names = ["SubscribedContent-338387Enabled","SubscribedContent-353698Enabled","SystemPaneSuggestionsEnabled","SoftLandingEnabled"]
    def check():
        vals = [_dword_check(HKCU, p, n, 0) for n in names]
        known = [v for v in vals if v is not None]
        return all(known) if known else None
    def apply():
        for n in names: _dword_apply(HKCU, p, n, 0)
        return True, "Đã tắt thêm quảng cáo/gợi ý Start/Lock screen."
    def revert():
        for n in names: _dword_apply(HKCU, p, n, 1)
        return True, "Đã bật lại."
    return Tweak("disable_more_ads", "Tắt thêm quảng cáo Start/Lock screen", "Tắt gợi ý bổ sung trong Start, lock screen, settings.", "Riêng tư & Debloat", "safe", False, check, apply, revert)


def t_explorer_checkbox():
    p = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    return Tweak("explorer_checkbox", "Hiện checkbox chọn file", "Hiển thị ô chọn khi chọn file trong Explorer.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, p, "AutoCheckSelect", 1),
                 lambda: _dword_apply(HKCU, p, "AutoCheckSelect", 1),
                 lambda: _dword_apply(HKCU, p, "AutoCheckSelect", 0))


def t_explorer_fullpath():
    p = r"Software\Microsoft\Windows\CurrentVersion\Explorer\CabinetState"
    return Tweak("explorer_fullpath", "Hiện full path trên title bar Explorer", "Hiển thị đường dẫn đầy đủ trên thanh tiêu đề Explorer.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, p, "FullPath", 1),
                 lambda: _dword_apply(HKCU, p, "FullPath", 1),
                 lambda: _dword_apply(HKCU, p, "FullPath", 0))


def t_end_task_taskbar():
    p = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings"
    return Tweak("end_task_taskbar", "Bật 'End Task' trên taskbar (Win11)", "Thêm tùy chọn End task khi chuột phải app trên taskbar.", "UI & Explorer", "safe", False,
                 lambda: _dword_check(HKCU, p, "TaskbarEndTask", 1),
                 lambda: _dword_apply(HKCU, p, "TaskbarEndTask", 1),
                 lambda: _dword_apply(HKCU, p, "TaskbarEndTask", 0))


def t_copy_as_path():
    p = r"Software\Classes\AllFilesystemObjects\shell\windows.copyaspath"
    def check():
        val, _ = reg_get(HKCU, p, "InvokeCommandOnSelection")
        # default Windows has it in HKCR; enabling explicitly in HKCU
        val2, _ = reg_get(HKCU, p, "")
        return val2 is not None or val is not None
    def apply():
        reg_set(HKCU, p, "", winreg.REG_SZ, "Copy as path")
        reg_set(HKCU, p, "InvokeCommandOnSelection", winreg.REG_DWORD, 1)
        reg_set(HKCU, p, "Icon", winreg.REG_SZ, "imageres.dll,-5302")
        reg_set(HKCU, p, "CommandStateHandler", winreg.REG_SZ, "{3B1599F9-E00A-4BBF-AD3E-B3F99FA87779}")
        reg_set(HKCU, p, "VerbHandler", winreg.REG_SZ, "{f3d06e7c-1e45-4a26-847e-f9fcdee59be0}")
        reg_set(HKCU, p, "VerbName", winreg.REG_SZ, "copyaspath")
        return True, "Đã thêm 'Copy as path' vào menu chuột phải."
    def revert():
        reg_del_key(HKCU, r"Software\Classes\AllFilesystemObjects\shell\windows.copyaspath")
        return True, "Đã gỡ 'Copy as path' (HKCU override)."
    return Tweak("copy_as_path", "Thêm 'Copy as path' menu chuột phải", "Thêm mục Copy as path cho file/folder.", "UI & Explorer", "safe", False, check, apply, revert)


def t_open_terminal_here():
    base = r"Software\Classes\Directory\shell\OpenTerminalHere"
    bg = r"Software\Classes\Directory\Background\shell\OpenTerminalHere"
    def check():
        v, _ = reg_get(HKCU, base, "")
        return v is not None
    def apply():
        for p in (base, bg):
            reg_set(HKCU, p, "", winreg.REG_SZ, "Open Terminal here")
            reg_set(HKCU, p, "Icon", winreg.REG_SZ, "wt.exe")
            reg_set(HKCU, p + r"\command", "", winreg.REG_SZ, 'wt.exe -d "%V"')
        return True, "Đã thêm 'Open Terminal here'."
    def revert():
        reg_del_key(HKCU, base)
        reg_del_key(HKCU, bg)
        return True, "Đã gỡ 'Open Terminal here'."
    return Tweak("open_terminal_here", "Thêm 'Open Terminal here'", "Mở Windows Terminal tại thư mục đang chọn.", "UI & Explorer", "safe", False, check, apply, revert)


def get_all_tweaks():
    return [
        t_ultimate_performance(), t_hibernation(), t_menushowdelay(), t_wait_to_kill(), t_disable_game_dvr(),
        t_disable_sysmain(), t_disable_wsearch(), t_hags(),
        t_disable_telemetry(), t_disable_advertising_id(), t_disable_tips(), t_disable_copilot(),
        t_disable_bing_search(), t_disable_finish_setup(), t_disable_tailored_experiences(), t_disable_more_ads(),
        t_classic_context_menu(), t_show_file_ext(), t_show_hidden_files(), t_show_system_files(),
        t_explorer_this_pc(), t_disable_sticky_keys(), t_explorer_checkbox(), t_explorer_fullpath(),
        t_end_task_taskbar(), t_copy_as_path(), t_open_terminal_here(),
        t_delivery_optimization(), t_no_auto_reboot(),
    ]


def create_restore_point(description="PC NetShare Tweak"):
    ps(r"Enable-ComputerRestore -Drive 'C:\' -ErrorAction SilentlyContinue", timeout=60)
    code, out, err = ps(f"Checkpoint-Computer -Description '{description}' -RestorePointType 'MODIFY_SETTINGS'", timeout=180)
    if code == 0:
        return True, "Đã tạo điểm khôi phục hệ thống."
    return False, err or out or "Không tạo được restore point (cần Admin / System Restore bật)."


def flush_dns():
    code, out, err = run(["ipconfig", "/flushdns"], timeout=20)
    return code == 0, out or err


def reset_winsock():
    code, out, err = run(["netsh", "winsock", "reset"], timeout=30)
    return code == 0, (out or err) + "\n(Có thể cần khởi động lại máy.)"


def clean_temp():
    removed = 0
    errors = 0
    targets = [os.environ.get("TEMP"), os.environ.get("TMP"), r"C:\Windows\Temp"]
    for t in targets:
        if not t or not os.path.isdir(t):
            continue
        for name in os.listdir(t):
            p = os.path.join(t, name)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.remove(p)
                if not os.path.exists(p):
                    removed += 1
            except Exception:
                errors += 1
    try:
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x00000001 | 0x00000002 | 0x00000004)
    except Exception:
        pass
    return True, f"Đã dọn temp. Mục đã xóa: {removed}, lỗi/bỏ qua: {errors}."


def create_god_mode(folder=None):
    base = folder or os.path.join(os.path.expanduser("~"), "Desktop")
    path = os.path.join(base, "GodMode.{ED7BA470-8E54-465E-825C-99712043E01C}")
    os.makedirs(path, exist_ok=True)
    return True, path


def restart_explorer():
    run(["taskkill", "/f", "/im", "explorer.exe"], timeout=15)
    subprocess.Popen(["explorer.exe"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True, "Đã restart Explorer."



def clean_windows_update_cache():
    # requires admin
    run(["net", "stop", "wuauserv"], timeout=30)
    run(["net", "stop", "bits"], timeout=30)
    target = r"C:\Windows\SoftwareDistribution\Download"
    removed = 0
    errors = 0
    if os.path.isdir(target):
        for name in os.listdir(target):
            p = os.path.join(target, name)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.remove(p)
                if not os.path.exists(p):
                    removed += 1
            except Exception:
                errors += 1
    run(["net", "start", "bits"], timeout=30)
    run(["net", "start", "wuauserv"], timeout=30)
    return True, f"Đã dọn cache Windows Update. Xóa: {removed}, lỗi: {errors}."


def set_dns(profile="auto"):
    # profile: auto|cloudflare|google
    # find active interface name best effort
    code, out, _ = run(["powershell", "-NoProfile", "-Command", "(Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -First 1 -ExpandProperty Name)"], timeout=20)
    iface = (out or "").strip()
    if not iface:
        return False, "Không tìm thấy network adapter đang hoạt động."
    if profile == "auto":
        code, _, err = run(["powershell", "-NoProfile", "-Command", f"Set-DnsClientServerAddress -InterfaceAlias '{iface}' -ResetServerAddresses"], timeout=30)
        return code == 0, "Đã đặt DNS về tự động (DHCP)." if code == 0 else err or "Lỗi"
    dns = ["1.1.1.1", "1.0.0.1"] if profile == "cloudflare" else ["8.8.8.8", "8.8.4.4"]
    code, _, err = run(["powershell", "-NoProfile", "-Command", f"Set-DnsClientServerAddress -InterfaceAlias '{iface}' -ServerAddresses ({','.join([repr(x) for x in dns])})"], timeout=30)
    return code == 0, f"Đã đặt DNS {profile} cho {iface}." if code == 0 else err or "Lỗi"


def reset_network():
    cmds = [
        (["ipconfig", "/flushdns"], 20),
        (["netsh", "winsock", "reset"], 30),
        (["netsh", "int", "ip", "reset"], 60),
    ]
    logs = []
    ok = True
    for cmd, t in cmds:
        code, out, err = run(cmd, timeout=t)
        logs.append(f"$ {' '.join(cmd)}\n{out or err}")
        ok = ok and (code == 0)
    logs.append("Có thể cần khởi động lại máy để áp dụng đầy đủ.")
    return ok, "\n\n".join(logs)


def pause_windows_update(days=7):
    days = max(1, min(35, int(days)))
    script = rf"""
$pause = (Get-Date).AddDays({days}).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
$now = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
New-Item -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Force | Out-Null
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseUpdatesExpiryTime' -Value $pause -Type String
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseFeatureUpdatesEndTime' -Value $pause -Type String
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseQualityUpdatesEndTime' -Value $pause -Type String
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseUpdatesStartTime' -Value $now -Type String
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseFeatureUpdatesStartTime' -Value $now -Type String
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseQualityUpdatesStartTime' -Value $now -Type String
Write-Output $pause
"""
    code, out, err = ps(script, timeout=60)
    return code == 0, (f"Đã tạm dừng Windows Update đến {out}" if code == 0 else err or out or "Lỗi")


def resume_windows_update():
    script = r"""
Remove-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name 'PauseUpdatesExpiryTime','PauseFeatureUpdatesEndTime','PauseQualityUpdatesEndTime','PauseUpdatesStartTime','PauseFeatureUpdatesStartTime','PauseQualityUpdatesStartTime' -ErrorAction SilentlyContinue
Write-Output OK
"""
    code, out, err = ps(script, timeout=60)
    return code == 0, "Đã tiếp tục Windows Update." if code == 0 else err or out or "Lỗi"


def run_sfc():
    code, out, err = run(["sfc", "/scannow"], timeout=1800)
    text = (out or err).strip()
    return code == 0, text[-2000:] if text else "SFC hoàn tất."


def run_dism():
    code, out, err = run(["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"], timeout=3600)
    text = (out or err).strip()
    return code == 0, text[-2000:] if text else "DISM hoàn tất."


def schedule_chkdsk():
    # schedule on next reboot for C:
    code, out, err = run(["cmd", "/c", "echo Y|chkdsk C: /F"], timeout=120)
    text = (out or err).strip()
    return code == 0 or "scheduled" in text.lower() or "lên lịch" in text.lower(), text[-1200:] if text else "Đã lên lịchh chkdsk."


def activation_status():
    code, out, err = run(["cscript", "//Nologo", r"C:\Windows\System32\slmgr.vbs", "/xpr"], timeout=30)
    if code != 0 or not out.strip():
        code, out, err = run(["cscript", "//Nologo", r"C:\Windows\System32\slmgr.vbs", "/dli"], timeout=30)
    return code == 0, (out or err).strip() or "Không lấy được trạng thái."


def open_activation_settings():
    try:
        os.startfile("ms-settings:activation")
        return True, "Đã mở Windows Activation."
    except Exception as e:
        return False, str(e)



# ---------- history / backup / profiles ----------

def load_history():
    try:
        data = json.loads(TWEAK_HISTORY_FILE.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_history(items):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        TWEAK_HISTORY_FILE.write_text(json.dumps(items[-200:], ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


def record_history(tweak_id, name, action, ok, msg, before=None, after=None):
    items = load_history()
    items.append({
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "id": tweak_id, "name": name, "action": action,
        "ok": bool(ok), "msg": str(msg)[:500],
        "before": before, "after": after,
    })
    save_history(items)


def undo_last():
    items = load_history()
    for i in range(len(items) - 1, -1, -1):
        it = items[i]
        if it.get("action") == "apply" and it.get("ok"):
            tw = next((t for t in get_all_tweaks() if t.id == it.get("id")), None)
            if not tw:
                return False, "Không tìm thấy tweak để hoàn tác."
            ok, msg = tw.revert()
            record_history(tw.id, tw.name, "revert", ok, msg, before="applied", after="reverted")
            return ok, f"Đã hoàn tác: {tw.name}. {msg}"
        if it.get("action") == "revert" and it.get("ok"):
            tw = next((t for t in get_all_tweaks() if t.id == it.get("id")), None)
            if not tw:
                return False, "Không tìm thấy tweak để hoàn tác."
            ok, msg = tw.apply()
            record_history(tw.id, tw.name, "apply", ok, msg, before="reverted", after="applied")
            return ok, f"Đã hoàn tác: {tw.name}. {msg}"
    return False, "Không có thay đổi để hoàn tác."


def backup_tweak_states(path=None):
    target = Path(path) if path else TWEAK_BACKUP_FILE
    data = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "states": {}}
    for t in get_all_tweaks():
        try:
            data["states"][t.id] = t.check()
        except Exception:
            data["states"][t.id] = None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return True, str(target)


def restore_tweak_states(path=None, apply_changes=True):
    target = Path(path) if path else TWEAK_BACKUP_FILE
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except Exception as e:
        return False, f"Không đọc được backup: {e}"
    states = data.get("states", {}) if isinstance(data, dict) else {}
    results = []
    for t in get_all_tweaks():
        if t.id not in states:
            continue
        want = states[t.id]
        if want is not True and want is not False:
            continue
        try:
            cur = t.check()
        except Exception:
            cur = None
        if cur == want:
            continue
        if not apply_changes:
            results.append(f"{t.name}: {cur} -> {want}")
            continue
        if t.admin and not is_admin():
            results.append(f"SKIP {t.name}: cần Admin")
            continue
        ok, msg = (t.apply() if want else t.revert())
        record_history(t.id, t.name, "apply" if want else "revert", ok, msg, before=cur, after=want)
        results.append(("OK " if ok else "ERR ") + t.name + ": " + msg)
    return True, "\n".join(results) if results else "Không có thay đổi cần áp dụng."


TWEAK_PROFILES_FILE = CONFIG_DIR / "tweak_profiles.json"

PROFILES = {
    "safe": {"label": "An to?n", "desc": "Tweak giao di?n/ri?ng t? an to?n, ?t r?i ro.",
             "ids": ["show_file_ext","show_hidden_files","explorer_this_pc","disable_sticky_keys","explorer_checkbox","explorer_fullpath","end_task_taskbar","copy_as_path","open_terminal_here","classic_context_menu","advertising_id","disable_tips","disable_more_ads","disable_finish_setup","menushowdelay","disable_game_dvr"]},
    "performance": {"label": "Hi?u n?ng", "desc": "?u ti?n ph?n h?i v? t?i nguy?n. M?t s? m?c c?n Admin.",
             "ids": ["ultimate_perf","hibernate_off","menushowdelay","wait_to_kill","disable_game_dvr","disable_sysmain","delivery_opt","no_auto_reboot"]},
    "privacy": {"label": "Ri?ng t?", "desc": "Gi?m telemetry/qu?ng c?o/g?i ?.",
             "ids": ["disable_telemetry","advertising_id","disable_tips","disable_copilot","disable_bing_search","disable_finish_setup","tailored_experiences","disable_more_ads","delivery_opt"]},
}


def load_custom_profiles():
    try:
        data = json.loads(TWEAK_PROFILES_FILE.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_custom_profiles(data):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    TWEAK_PROFILES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def all_profiles():
    out = dict(PROFILES)
    for k, v in load_custom_profiles().items():
        if isinstance(v, dict): out[k] = v
    return out


def save_custom_profile(profile_id, label, ids):
    data = load_custom_profiles()
    data[profile_id] = {"label": label, "desc": "Profile t?y ch?nh", "ids": list(ids), "custom": True}
    save_custom_profiles(data)
    return True, profile_id


def delete_custom_profile(profile_id):
    data = load_custom_profiles()
    if profile_id in data:
        del data[profile_id]; save_custom_profiles(data)
        return True, "?? x?a profile."
    return False, "Kh?ng t?m th?y profile t?y ch?nh."


def profile_preview(profile_id):
    prof = all_profiles().get(profile_id)
    if not prof: return []
    ids = set(prof.get("ids", []))
    out = []
    for t in get_all_tweaks():
        want = t.id in ids
        try: cur = t.check()
        except Exception: cur = None
        if cur in (True, False) and cur != want:
            out.append({"id": t.id, "name": t.name, "current": cur, "target": want, "admin": t.admin, "risk": t.risk})
    return out


def apply_profile(profile_id):
    prof = all_profiles().get(profile_id)
    if not prof: return False, "Kh?ng c? profile."
    ids = set(prof.get("ids", []))
    results = []
    for t in get_all_tweaks():
        want = t.id in ids
        try: cur = t.check()
        except Exception: cur = None
        if cur != want:
            if t.admin and not is_admin():
                results.append(f"SKIP {t.name}: c?n Admin"); continue
            ok, msg = (t.apply() if want else t.revert())
            record_history(t.id, t.name, "apply" if want else "revert", ok, msg, before=cur, after=want)
            results.append(("OK " if ok else "ERR ") + t.name)
    return True, "\n".join(results) if results else "Profile ?? kh?p tr?ng th?i hi?n t?i."


def tweak_diff(t: Tweak):
    try: cur = t.check()
    except Exception: cur = None
    target = (not cur) if isinstance(cur, bool) else True
    return {"id": t.id, "name": t.name, "current": cur, "target": target, "action": "?p d?ng" if target else "Ho?n t?c", "admin": t.admin, "risk": t.risk}


def tweak_compat(t: Tweak):
    notes = []
    if t.admin and not is_admin(): notes.append("C?n Admin")
    if "Win11" in t.name or t.id in ("end_task_taskbar", "disable_copilot"): notes.append("T?t nh?t tr?n Win11")
    try:
        state = t.check()
        if state is None: notes.append("Kh?ng x?c ??nh tr?ng th?i")
    except Exception:
        notes.append("Kh?ng ??c ???c tr?ng th?i")
    return notes


def cleanup_preview():
    targets = []
    def size_of(p):
        total = 0
        if not p or not os.path.exists(p):
            return 0
        if os.path.isfile(p):
            try: return os.path.getsize(p)
            except Exception: return 0
        for root, dirs, files in os.walk(p):
            for f in files:
                try: total += os.path.getsize(os.path.join(root, f))
                except Exception: pass
        return total
    for label, p in [("Temp người dùng", os.environ.get("TEMP")), ("Temp Windows", r"C:\Windows\Temp"), ("WU Download cache", r"C:\Windows\SoftwareDistribution\Download")]:
        targets.append({"label": label, "path": p, "bytes": size_of(p)})
    # recycle bin - best effort, can't easily size without shell; show unknown
    targets.append({"label": "Recycle Bin", "path": "RecycleBin", "bytes": None})
    return targets


def export_diagnostics(out_path):
    info = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "admin": is_admin(),
        "platform": os.name,
        "cwd": os.getcwd(),
        "tweaks": [],
        "history_tail": load_history()[-50:],
    }
    try:
        import platform
        info["platform_detail"] = platform.platform()
    except Exception:
        pass
    for t in get_all_tweaks():
        try:
            state = t.check()
        except Exception:
            state = None
        info["tweaks"].append({"id": t.id, "name": t.name, "state": state, "risk": t.risk, "admin": t.admin})
    try:
        from .system import STATE, local_ip, interface_ips
        info["network"] = {"local_ip": local_ip(), "interfaces": interface_ips()}
        info["services"] = STATE.status() if hasattr(STATE, "status") else {}
    except Exception as e:
        info["network_error"] = str(e)
    try:
        from .cast_service import cast_service
        info["cast"] = cast_service.debug_snapshot() if hasattr(cast_service, "debug_snapshot") else {}
    except Exception as e:
        info["cast_error"] = str(e)
    Path(out_path).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
    return True, out_path
