"""QThread chạy tác vụ media có progress/hủy, dùng chung cho Media Studio."""
from __future__ import annotations

import atexit
import inspect

from PySide6.QtCore import QThread, Signal

from ..services import ams


class MediaJob(QThread):
    progress = Signal(float)
    done = Signal(object)
    error = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.controller = {"cancel": False}

    def cancel(self):
        self.controller["cancel"] = True

    def cancelled(self):
        return self.controller["cancel"]

    def run(self):
        try:
            kwargs = dict(self.kwargs)
            try:
                params = inspect.signature(self.fn).parameters
                if "progress_cb" in params:
                    kwargs["progress_cb"] = self.progress.emit
                if "cancel_cb" in params:
                    kwargs["cancel_cb"] = lambda: self.controller["cancel"]
            except Exception:
                pass
            self.done.emit(self.fn(*self.args, **kwargs))
        except ams.JobCancelled:
            self.done.emit("Đã hủy.")
        except Exception as exc:
            self.error.emit(str(exc))


def _shutdown_running_jobs():
    """Chặn `QThread destroyed while thread is still running` khi thoát app.

    Quét GC để tìm mọi QThread (MediaJob, YtDlpWorker, PingMonitor...)
    thay vì phải sửa từng class worker.
    """
    import gc

    try:
        from PySide6.QtCore import QThread
    except Exception:  # noqa: BLE001
        return
    for obj in gc.get_objects():
        try:
            if not isinstance(obj, QThread) or not obj.isRunning():
                continue
            cancel = getattr(obj, "cancel", None)
            if callable(cancel):
                cancel()
            if not obj.wait(3000):
                obj.terminate()
                obj.wait(1000)
        except Exception:  # noqa: BLE001 — object có thể đang bị destroy
            continue


atexit.register(_shutdown_running_jobs)
