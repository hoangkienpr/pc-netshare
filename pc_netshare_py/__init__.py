"""PC NetShare — phiên bản Python (PySide6)."""
from __future__ import annotations


def _raise_stdio_limit() -> None:
    """Nâng giới hạn file-handle CRT trên Windows.

    Windows giới hạn `fopen` ở 512 stream mỗi tiến trình (`maxstdio`).
    Qt mở ~1000 handle khi dựng giao diện nên OpenSSL không đọc được
    file CA (certifi) nữa → `OSError: [Errno 24] Too many open files`
    làm mọi HTTPS/TTS (edge-tts) thất bại. Python `open()` dùng bảng
    handle riêng nên vẫn chạy được, che mất lỗi này.
    """
    import sys

    if sys.platform != "win32":
        return
    try:
        import ctypes

        # ucrtbase có `_getmaxstdio`/`_setmaxstdio`; msvcrt cũ thì không.
        lib = None
        for name in ("ucrtbase", "msvcrt"):
            try:
                candidate = ctypes.CDLL(name)
            except OSError:
                continue
            if hasattr(candidate, "_setmaxstdio") and hasattr(candidate, "_getmaxstdio"):
                lib = candidate
                break
        if lib is None:
            return
        lib._getmaxstdio.restype = ctypes.c_int
        lib._setmaxstdio.argtypes = [ctypes.c_int]
        lib._setmaxstdio.restype = ctypes.c_int
        current = lib._getmaxstdio()
        if current >= 4096:
            return
        lib._setmaxstdio(4096)
    except Exception:  # noqa: BLE001 — chỉ là tối ưu, không được chặn khởi động
        pass


def _disable_lazy_imports() -> None:
    """Tắt lazy-import của Python 3.15 (lỗi ẩn khi chạy thread nền).

    Python 3.15 đánh dấu `lazy from .thread import ThreadPoolExecutor`
    trong `concurrent.futures`. Khi asyncio gọi `run_in_executor()` từ
    **thread không phải main** (QThread của chúng ta), proxy đó không được
    phân giải → `TypeError: 'lazy_import' object is not callable`.
    Filter trả False nghĩa là không lazy import nào được kích hoạt.
    """
    import sys

    if not hasattr(sys, "set_lazy_imports_filter"):
        return
    try:
        sys.set_lazy_imports_filter(lambda *args: False)
    except Exception:  # noqa: BLE001 — không được chặn khởi động
        pass


_raise_stdio_limit()
_disable_lazy_imports()
