"""A video beside the Data Inspector's plots (a dashcam, a phone on the dashboard, an onboard camera), in step with
the log: playing it moves the cursor, moving the cursor shows the frame of that moment.

The video and the log are put in step once: find a moment you can see in both (pulling away, a brake light, a
gear change), put the video there and the cursor there, and press *In step here*. The offset is kept in the
project (*Save*).

*Values on the video* draws the plotted signals' values of the moment on the frame; *Export…* writes the stretch
of the video under the plots (or the selection) with those values as a new MP4 (:mod:`video_export`)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QProgressDialog,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.views.video_export import Overlay, export_video, paint_overlay

VIDEO_FILTER = "Videos (*.mp4 *.mov *.m4v *.avi *.mkv *.webm);;All files (*)"


class _VideoCanvas(QWidget):
    """The video's frame, as large as fits, with the values of its moment drawn on it."""

    def __init__(self) -> None:
        super().__init__()
        self.image: QImage | None = None
        self.overlay: Overlay = []
        self.corner = ""

    def frame_rect(self) -> QRectF:
        if self.image is None or self.image.isNull():
            return QRectF(self.rect())
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(),
                      size.height())  # fmt: skip

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("black"))
        if self.image is not None and not self.image.isNull():
            rect = self.frame_rect()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(rect, self.image)
            paint_overlay(painter, rect, self.overlay, self.corner)
        else:
            painter.setPen(QColor("#aaaaaa"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No video")
        painter.end()


def _clock(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    return f"{int(m)}:{s:04.1f}"


class VideoPanel(QWidget):
    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.player: Any = None
        self._following = False
        """True while the panel moves the cursor (so the cursor's move does not seek the video back)."""
        open_button = QPushButton("Video…")
        open_button.setToolTip("Open a video of the drive (MP4, MOV)")
        open_button.clicked.connect(self._open)
        self.play_button = QPushButton("Play")
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self.toggle)
        self.sync_button = QPushButton("In step here")
        self.sync_button.setEnabled(False)
        self.sync_button.setToolTip("The video's frame now and the Data Inspector's cursor show the same moment")
        self.sync_button.clicked.connect(lambda: self.sync_here())
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-1e6, 1e6)
        self.offset.setDecimals(2)
        self.offset.setSuffix(" s")
        self.offset.setPrefix("log time at the start: ")
        self.offset.setToolTip("The log time at the video's first frame (set by In step here, or by hand)")
        self.offset.valueChanged.connect(self._offset_changed)
        self.values = QCheckBox("Values on the video")
        self.values.setToolTip("The plotted signals' values of the moment, drawn on the frame (and in the export)")
        self.values.setChecked(True)
        self.values.toggled.connect(lambda _on: self._draw_overlay())
        self.export_button = QPushButton("Export…")
        self.export_button.setEnabled(False)
        self.export_button.setToolTip("Write the video of the time under the plots (or the selection) as an MP4, "
                                      "with the values on it")  # fmt: skip
        self.export_button.clicked.connect(lambda: self.export_dialog())
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.slider.sliderMoved.connect(lambda ms: self.seek(ms / 1000))
        self.time = QLabel("")
        self.time.setObjectName("muted")
        self.status = QLabel("Open a video of the drive, then put it in step with the log: a moment you can see in "
                             "both, the video there and the cursor there, and In step here.")  # fmt: skip
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        self.video_view = _VideoCanvas()
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.audio.setVolume(0.0)  # the log is what matters; the sound is off to begin with
            self.player.setAudioOutput(self.audio)
            self.sink = QVideoSink(self)
            self.player.setVideoSink(self.sink)
            self.sink.videoFrameChanged.connect(self._frame)
            self.player.mediaStatusChanged.connect(self._status_changed)
            self.player.positionChanged.connect(self._position_changed)
            self.player.durationChanged.connect(lambda ms: self.slider.setRange(0, int(ms)))
            self.player.playbackStateChanged.connect(self._state_changed)
            self.player.errorOccurred.connect(lambda _e, text: self.status.setText(f"The video: {text}"))
        except ImportError:
            self.status.setText("Videos need Qt Multimedia, which this installation of Nervus does not have.")
            open_button.setEnabled(False)
        self.video_view.setMinimumHeight(160)
        top = QHBoxLayout()
        top.addWidget(open_button)
        top.addWidget(self.play_button)
        top.addWidget(self.sync_button)
        top.addWidget(self.offset, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.slider, 1)
        bottom.addWidget(self.time)
        extra = QHBoxLayout()
        extra.addWidget(self.values)
        extra.addStretch(1)
        extra.addWidget(self.export_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.video_view, 1)
        layout.addLayout(bottom)
        layout.addLayout(extra)
        layout.addWidget(self.status)
        video = inspector.project.video
        if video.get("path") and Path(video["path"]).is_file():
            self.open_video(video["path"], float(video.get("offset", 0.0)))

    # ------------------------------------------------------------------ the video

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "A video of the drive", "", VIDEO_FILTER)
        if path:
            self.open_video(path)

    def open_video(self, path: str, offset: float | None = None) -> bool:
        if self.player is None:
            return False
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        self.path = str(Path(path).resolve())
        for w in (self.play_button, self.sync_button, self.slider, self.export_button):
            w.setEnabled(True)
        if offset is None:
            offset = float(self.inspector.project.video.get("offset", 0.0)) if self.inspector.project.video.get(
                "path") == self.path else 0.0  # fmt: skip
        self.offset.blockSignals(True)
        self.offset.setValue(offset)
        self.offset.blockSignals(False)
        self.inspector.project.video = {"path": self.path, "offset": offset}
        self.status.setText(f"{Path(path).name}. Put it in step with the log: In step here.")
        return True

    def position(self) -> float:
        """Where the video is, in seconds from its start."""
        return self.player.position() / 1000 if self.player is not None else 0.0

    def seek(self, seconds: float) -> None:
        if self.player is not None:
            self.player.setPosition(int(max(0.0, seconds) * 1000))

    def toggle(self) -> None:
        if self.player is None:
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _state_changed(self, state: Any) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        self.play_button.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play")

    # ------------------------------------------------------------------ in step with the log

    def log_time(self, video_seconds: float | None = None) -> float:
        """The log time of a moment of the video (now, if not given)."""
        return (self.position() if video_seconds is None else video_seconds) + self.offset.value()

    def sync_here(self, cursor: float | None = None) -> float:
        """The video's frame now and the cursor (or *cursor*) are the same moment; returns the offset."""
        at = self.inspector.cursor_t if cursor is None else cursor
        if at is None:
            self.status.setText("Put the cursor (Cursor) on the moment the video shows, then In step here.")
            return self.offset.value()
        self.offset.setValue(float(at) - self.position())
        self.status.setText(f"In step: the video starts at {self.offset.value():.2f} s of the log.")
        return self.offset.value()

    def _offset_changed(self, value: float) -> None:
        if self.inspector.project.video.get("path"):
            self.inspector.project.video["offset"] = float(value)

    # ------------------------------------------------------------------ the values on it

    def _status_changed(self, status: Any) -> None:
        """A video that has loaded is paused, not stopped: a paused player shows the frame it is moved to."""
        from PySide6.QtMultimedia import QMediaPlayer

        if (status == QMediaPlayer.MediaStatus.LoadedMedia and self.player is not None
                and self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState):  # fmt: skip
            self.player.pause()
            if self.inspector.cursor_t is not None:
                self.follow(self.inspector.cursor_t)

    def _frame(self, frame: Any) -> None:
        if frame.isValid():
            self.video_view.image = frame.toImage()
            self._draw_overlay()

    def overlay(self, log_t: float) -> Overlay:
        """The values drawn on the frame of log time *log_t* (none with *Values on the video* off)."""
        return self.inspector.overlay_values(log_t) if self.values.isChecked() else []

    def _draw_overlay(self) -> None:
        t = self.log_time()
        on = self.values.isChecked()
        self.video_view.overlay = self.overlay(t)
        self.video_view.corner = self.inspector.time_text(t) if on else ""
        self.video_view.update()

    def export_range(self) -> tuple[float, float]:
        """The stretch to export, in the video's seconds: the selection, else the time under the plots."""
        sel = getattr(self.inspector, "selection", None)
        if sel is not None:
            a, b = sel
        else:
            plots = self.inspector._time_plots()
            a, b = plots[0].vb.viewRange()[0] if plots else (self.offset.value(), self.offset.value() + 1e9)
        lo, hi = sorted((float(a), float(b)))
        return max(0.0, lo - self.offset.value()), hi - self.offset.value()

    def export_dialog(self, target: str | None = None) -> Path | None:
        """Export the video of the stretch with its values (asks where); returns the file written."""
        if not getattr(self, "path", None):
            return None
        if target is None:
            name = str(Path(self.path).with_name(Path(self.path).stem + "_values.mp4"))
            target, _ = QFileDialog.getSaveFileName(self, "Export the video with its values", name,
                                                    "MP4 video (*.mp4)")  # fmt: skip
            if not target:
                return None
        if self.player is not None:
            self.player.pause()
        start, end = self.export_range()
        bar = QProgressDialog("Exporting the video…", "Stop", 0, 1000, self)
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(300)

        def progress(f: float) -> bool:
            bar.setValue(round(f * 1000))
            return not bar.wasCanceled()

        on = self.values.isChecked()
        try:
            frames = export_video(self.path, target, start, end, self.offset.value(),
                                  self.overlay if on else None, self.inspector.time_text if on else None,
                                  progress=progress)  # fmt: skip
        except OSError as exc:
            self.status.setText(f"Not exported: {exc}")
            return None
        finally:
            bar.close()
        self.status.setText(f"Exported {frames} frames to {Path(target).name}.")
        return Path(target)

    def _position_changed(self, ms: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(ms))
        self.slider.blockSignals(False)
        self.time.setText(f"{_clock(ms / 1000)} · log {self.log_time(ms / 1000):.1f} s")
        from PySide6.QtMultimedia import QMediaPlayer

        if self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._following = True
            try:
                self.inspector.move_cursor_to(self.log_time(ms / 1000))
            finally:
                self._following = False

    def follow(self, t: float | None) -> None:
        """The cursor moved to log time *t*: show that frame (unless the video itself moved the cursor)."""
        if self._following or t is None or self.player is None or not math.isfinite(t):
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.seek(t - self.offset.value())
