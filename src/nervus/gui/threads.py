"""Cleaning up after a worker thread without a deadlock.

The usual Qt pattern, ``thread.finished.connect(worker.deleteLater)``, deletes the worker from Qt's event loop,
where Python's lock (the GIL) is not held. Deleting a QObject removes its connections; Qt holds one of its
connection locks meanwhile and PySide calls into Python (``disconnectNotify``), which waits for the GIL. If another
thread holds the GIL then and wants a Qt connection lock (any one: they are shared by many objects), both wait for
ever, or PySide crashes on the way. Seen as rare hangs and segmentation faults when several threads ran at once.

:func:`delete_when_finished` deletes the worker (and the thread) in the GUI thread, from Python code, which holds
the GIL already: then nothing ever waits for the GIL while holding a Qt lock.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Slot


class _Reaper(QObject):
    """Lives in the GUI thread; deletes finished threads' workers when their ``finished`` signal arrives."""

    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[int, tuple[QThread, QObject, bool]] = {}

    def watch(self, thread: QThread, worker: QObject, delete_thread: bool) -> None:
        import shiboken6

        self._pending[shiboken6.getCppPointer(thread)[0]] = (thread, worker, delete_thread)
        thread.finished.connect(self._reap)  # queued: runs in the GUI thread, after the slots connected before

    @Slot()
    def _reap(self) -> None:
        import shiboken6

        thread = self.sender()
        if thread is None:
            return
        entry = self._pending.pop(shiboken6.getCppPointer(thread)[0], None)
        if entry is None:
            return
        thread_, worker, delete_thread = entry
        thread_.wait()  # finished is emitted just before the thread really ends
        for obj in (worker, thread_) if delete_thread else (worker,):
            if shiboken6.isValid(obj):
                shiboken6.delete(obj)  # here, with the GIL: no deadlock (see the module docs)


_REAPER: _Reaper | None = None


def delete_when_finished(thread: QThread, worker: QObject, delete_thread: bool = False) -> None:
    """Delete *worker* (and *thread* with *delete_thread*) once *thread* has finished, safely (see the module docs).
    Call it from the GUI thread, after connecting the slots that must still see them on ``finished``."""
    global _REAPER
    if _REAPER is None:
        _REAPER = _Reaper()
    _REAPER.watch(thread, worker, delete_thread)
