"""Small foreground job registry. A single lane serializes mutations of the library."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Event, RLock
import logging
import time
import uuid

from .vault import Busy, Conflict


def explain(exc):
    if isinstance(exc, FileNotFoundError):
        return "文件或目录已移走，请刷新后重试" + (f" · {exc.filename}" if exc.filename else "")
    if isinstance(exc, FileExistsError):
        return "文件已经存在，请选择新的保存位置"
    if isinstance(exc, PermissionError):
        return str(exc) if not exc.errno else "文件被占用或当前用户没有访问权限，请关闭占用程序后重试"
    if isinstance(exc, OSError) and (exc.errno == 28 or getattr(exc, "winerror", 0) == 112):
        return "磁盘可用空间不足，请选择可用空间更大的目录"
    return str(exc) or type(exc).__name__


@dataclass
class Task:
    title: str
    action: str
    key: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    _event: Event = field(default_factory=Event)
    _lock: RLock = field(default_factory=RLock)
    status: str = "waiting"
    progress: float = 0
    detail: str = "等待开始"
    error: str = ""
    result: object = None
    created: float = field(default_factory=time.time)
    finished: float = 0
    cancellable: bool = True

    def update(self, percent, detail):
        with self._lock:
            self.progress = max(self.progress, min(float(percent), 1.0))
            self.detail = detail

    def portion(self, start=0., end=1., prefix=""):
        return lambda p, t: self.update(start + (end-start)*p, prefix+t)

    def cancel(self):
        with self._lock:
            if self.cancellable and not self.finished:
                self._event.set()
                self.detail = "正在安全取消"
                return True
            return False

    def cancelled(self):
        return self._event.is_set()

    def check(self):
        if self.cancelled():
            raise CancelledError("操作已取消")

    def protect(self):
        """Once a commit begins it must finish or roll back, even on window close."""
        with self._lock:
            self.check()
            self.cancellable = False

    def public(self, result=False):
        with self._lock:
            view = dict(id=self.id, title=self.title, action=self.action, status=self.status,
                        progress=round(self.progress, 5), detail=self.detail, error=self.error,
                        created=self.created, finished=self.finished, canCancel=self.cancellable
                        and not self.finished and not self.cancelled())
            if result:
                view["result"] = self.result
            if self.error and (self.action in ("backup","verify","recover")
                    or any(word in self.error for word in ("备份","接管","中断的写入","补充存档"))):
                view["recovery"] = "backup"
            return view

    def run(self, handler):
        with self._lock:
            self.status = "working"
            self.detail = "准备中"
        try:
            self.check()
            value = handler(self)
        except (CancelledError, InterruptedError):
            with self._lock:
                self.status, self.detail = "cancelled", "操作已取消"
        except Exception as exc:
            logging.exception("Failed %s, task %s", self.action, self.id)
            with self._lock:
                self.status = "conflict" if isinstance(exc, (Conflict, Busy)) else "failed"
                self.detail, self.error = "操作未完成", explain(exc)
        else:
            with self._lock:
                self.status, self.progress, self.detail = "done", 1., "已完成"
                self.result = value
        finally:
            with self._lock:
                self.finished = time.time()
                self.cancellable = False


class Jobs:
    def __init__(self):
        self._jobs: OrderedDict[str, Task] = OrderedDict()
        self._readers = ThreadPoolExecutor(2, thread_name_prefix="preview")
        self._writer = ThreadPoolExecutor(1, thread_name_prefix="studio")
        self._lock = RLock()
        self.closing = False

    def submit(self, action, title, handler, *, key="", parallel=False):
        with self._lock:
            if self.closing:
                raise Busy("工作室正在关闭")
            if key:
                for old in self._jobs.values():
                    if old.key == key and not old.finished and not old.cancelled():
                        return old.id
            if sum(not j.finished for j in self._jobs.values()) >= 20:
                raise Busy("任务较多，请等待当前任务结束后再操作")
            for job in list(self._jobs.values()):
                if len(self._jobs) >= 60 and job.finished and job.finished < time.time() - 60:
                    del self._jobs[job.id]
            task = Task(title, action, key)
            self._jobs[task.id] = task
            (self._readers if parallel else self._writer).submit(task.run, handler)
            return task.id

    def get(self, tid):
        with self._lock:
            if tid not in self._jobs:
                raise ValueError("任务已结束，请刷新素材库")
            return self._jobs[tid]

    def recent(self):
        with self._lock:
            return [j.public() for j in reversed(self._jobs.values())
                    if not j.finished or time.time() - j.finished < 900]

    def busy(self, *actions):
        with self._lock:
            return any(j.action in actions and not j.finished for j in self._jobs.values())

    def begin_close(self):
        with self._lock:
            self.closing = True
            for j in self._jobs.values():
                j.cancel()

    def close(self):
        self.begin_close()
        self._writer.shutdown(wait=True)
        self._readers.shutdown(wait=True)
