"""Worker threads are cleaned up from the GUI thread (no deadlock between Python's lock and Qt's)."""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from nervus.gui.threads import delete_when_finished


class _Worker(QObject):
    done = Signal()

    @Slot()
    def run(self) -> None:
        self.done.emit()


def test_a_finished_threads_worker_and_thread_are_deleted(qtbot) -> None:  # type: ignore[no-untyped-def]
    for delete_thread in (False, True):
        thread, worker = QThread(), _Worker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        delete_when_finished(thread, worker, delete_thread=delete_thread)
        thread.start()
        qtbot.waitUntil(lambda w=worker: not shiboken6.isValid(w), timeout=5000)  # deleted in the GUI thread
        assert shiboken6.isValid(thread) is not delete_thread
        if not delete_thread:
            thread.wait()
            shiboken6.delete(thread)
