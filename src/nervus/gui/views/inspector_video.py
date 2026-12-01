"""A video beside the Data Inspector's plots (a dashcam, a phone on the dashboard, an onboard camera), in step with
the log: playing it moves the cursor, moving the cursor shows the frame of that moment.

The video and the log are put in step once: find a moment you can see in both (pulling away, a brake light, a
gear change), put the video there and the cursor there, and press *In step here*. The offset is kept in the
project (*Save*)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

VIDEO_FILTER = "Videos (*.mp4 *.mov *.m4v *.avi *.mkv *.webm);;All files (*)"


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
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.slider.sliderMoved.connect(lambda ms: self.seek(ms / 1000))
        self.time = QLabel("")
        self.time.setObjectName("muted")
        self.status = QLabel("Open a video of the drive, then put it in step with the log: a moment you can see in "
                             "both, the video there and the cursor there, and In step here.")  # fmt: skip
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        self.video_view: QWidget = QLabel("No video")
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            from PySide6.QtMultimediaWidgets import QVideoWidget

            self.video_view = QVideoWidget()
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.audio.setVolume(0.0)  # the log is what matters; the sound is off to begin with
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.video_view)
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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.video_view, 1)
        layout.addLayout(bottom)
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
        for w in (self.play_button, self.sync_button, self.slider):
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
