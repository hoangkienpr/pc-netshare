"""Entry point cho PyInstaller / python main_py.py."""
import sys

# PHẢI chạy trước mọi import khác.
# Python 3.15 bật lazy-import; `concurrent.futures` dùng
# `lazy from .thread import ThreadPoolExecutor`. Khi asyncio gọi
# run_in_executor() từ QThread (không phải main thread) thì proxy không
# phân giải được → `TypeError: 'lazy_import' object is not callable`,
# làm mọi TTS/HTTPS chạy nền thất bại. Filter tắt lazy-import nếu nó
# chưa từng được bật trước đó.
if hasattr(sys, "set_lazy_imports_filter"):
    try:
        sys.set_lazy_imports_filter(lambda *args: False)
    except Exception:
        pass

from pc_netshare_py.main import main

if __name__ == "__main__":
    main()
