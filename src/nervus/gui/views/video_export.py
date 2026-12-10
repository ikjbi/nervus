"""A video of the drive with the log's values drawn on it, read and written with Qt Multimedia (its FFmpeg, so no
other program is needed).

:class:`FrameReader` gives the frame of a video at any moment (it seeks a paused player), :class:`VideoWriter`
writes images as an MP4 (H.264 where the system has it, else MPEG-4), :func:`paint_overlay` draws the values on a
frame (the same in the Data Inspector's video panel and in the exported file) and :func:`export_video` puts them
together: every frame of a stretch of the video, with the values at its moment in the log."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEventLoop, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QApplication

Overlay = Sequence[tuple[str, str, str]]
"""What is drawn on a frame: (name, value with its unit, colour) of each signal."""


def paint_overlay(painter: QPainter, rect: QRectF, lines: Overlay, corner: str = "") -> None:
    """The values in a dark box at the bottom left of *rect* (a frame), each name in its signal's colour, and
    *corner* (the log time) at the top right. The text grows with the frame."""
    if not lines and not corner:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont()
    font.setPixelSize(max(11, round(rect.height() / 26)))
    font.setBold(True)
    painter.setFont(font)
    fm = QFontMetricsF(font)
    pad, line_h = fm.height() * 0.45, fm.height() * 1.15
    if lines:
        name_w = max(fm.horizontalAdvance(n) for n, _v, _c in lines)
        value_w = max(fm.horizontalAdvance(v) for _n, v, _c in lines)
        w = name_w + value_w + 3 * pad
        h = line_h * len(lines) + pad
        box = QRectF(rect.left() + pad, rect.bottom() - pad - h, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawRoundedRect(box, pad / 1.5, pad / 1.5)
        for k, (name, value, color) in enumerate(lines):
            y = box.top() + pad / 2 + k * line_h
            painter.setPen(QColor(color).lighter(130))
            painter.drawText(QRectF(box.left() + pad, y, name_w, line_h), Qt.AlignmentFlag.AlignVCenter, name)
            painter.setPen(QColor("white"))
            painter.drawText(QRectF(box.left() + 2 * pad + name_w, y, value_w, line_h),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, value)  # fmt: skip
    if corner:
        w = fm.horizontalAdvance(corner) + 2 * pad
        box = QRectF(rect.right() - pad - w, rect.top() + pad, w, line_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawRoundedRect(box, pad / 1.5, pad / 1.5)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, corner)
    painter.restore()


def _wait(done: Callable[[], bool], seconds: float) -> bool:
    """Let Qt work until *done* or *seconds* passed; whether it was done."""
    app = QApplication.instance()
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            return False
        if app is not None:
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        time.sleep(0.002)
    return True


class FrameReader:
    """The frames of a video at the moments asked for, from a paused player that seeks (slower than playing,
    but every frame is there)."""

    def __init__(self, path: str | Path) -> None:
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

        self.player = QMediaPlayer()
        self.sink = QVideoSink()
        self.player.setVideoSink(self.sink)
        self.image: QImage | None = None
        self.at = -1.0
        """The video time of :attr:`image`, in seconds."""
        self._count = 0
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        status = QMediaPlayer.MediaStatus
        _wait(lambda: self.player.mediaStatus() in (status.LoadedMedia, status.InvalidMedia), 10.0)
        self.ok = self.player.mediaStatus() == status.LoadedMedia
        self.duration = self.player.duration() / 1000
        rate = self.player.metaData().value(self.player.metaData().Key.VideoFrameRate)
        self.fps = float(rate) if isinstance(rate, (int, float)) and rate > 0 else 30.0
        if self.ok:
            self.player.pause()  # a paused player shows the frame it is moved to
            _wait(lambda: self._count > 0, 3.0)

    def _frame(self, frame: Any) -> None:
        if frame.isValid():
            self.image = frame.toImage()
            self.at = self.player.position() / 1000
            self._count += 1

    @property
    def size(self) -> QSize:
        return self.image.size() if self.image is not None else QSize(0, 0)

    def frame_at(self, seconds: float) -> QImage | None:
        """The frame shown at *seconds* into the video (the last one read, if it is still that frame)."""
        if not self.ok:
            return None
        if self.image is not None and self.at <= seconds < self.at + 0.98 / self.fps:
            return self.image
        n = self._count
        self.player.setPosition(round(seconds * 1000))
        _wait(lambda: self._count > n, 1.0)  # no new frame in a second: the last one is still shown
        return self.image

    def close(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())


class VideoWriter:
    """Images written as an MP4 video at *fps* frames a second (H.264 if the system can, else MPEG-4)."""

    def __init__(self, path: str | Path, size: QSize, fps: float) -> None:
        from PySide6.QtMultimedia import (
            QMediaCaptureSession,
            QMediaFormat,
            QMediaRecorder,
            QVideoFrameFormat,
            QVideoFrameInput,
        )

        self.path = Path(path)
        self.size = QSize(size.width() // 2 * 2, size.height() // 2 * 2)  # the encoders want even sizes
        self.fps = fps
        self.error = ""
        self.frames = 0
        fmt = QVideoFrameFormat(self.size, QVideoFrameFormat.PixelFormat.Format_BGRA8888)
        fmt.setStreamFrameRate(fps)
        self.input = QVideoFrameInput(fmt)
        self.session = QMediaCaptureSession()
        self.session.setVideoFrameInput(self.input)
        self.recorder = QMediaRecorder()
        self.session.setRecorder(self.recorder)
        media = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        codecs = media.supportedVideoCodecs(QMediaFormat.ConversionMode.Encode)
        media.setVideoCodec(QMediaFormat.VideoCodec.H264 if QMediaFormat.VideoCodec.H264 in codecs
                            else QMediaFormat.VideoCodec.MPEG4)  # fmt: skip
        self.recorder.setMediaFormat(media)
        self.recorder.setQuality(QMediaRecorder.Quality.HighQuality)
        self.recorder.setVideoFrameRate(fps)
        self.recorder.setVideoResolution(self.size)
        self.recorder.setOutputLocation(QUrl.fromLocalFile(str(self.path.resolve())))
        self.recorder.errorOccurred.connect(lambda _e, text: setattr(self, "error", text or "the recording failed"))
        self.recorder.record()

    def add(self, image: QImage) -> bool:
        """One more frame (scaled to the video's size); False if the recording failed."""
        from PySide6.QtMultimedia import QVideoFrame

        if self.error:
            return False
        if image.size() != self.size:
            image = image.scaled(self.size, Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)  # fmt: skip
        frame = QVideoFrame(image.convertToFormat(QImage.Format.Format_ARGB32))
        step = round(1e6 / self.fps)
        frame.setStartTime(self.frames * step)
        frame.setEndTime((self.frames + 1) * step)
        if not _wait(lambda: self.input.sendVideoFrame(frame) or bool(self.error), 10.0):
            self.error = "the encoder does not take more frames"
        self.frames += 1
        return not self.error

    def close(self) -> bool:
        """Finish the file; whether it was written."""
        from PySide6.QtMultimedia import QMediaRecorder

        self.recorder.stop()
        _wait(lambda: self.recorder.recorderState() == QMediaRecorder.RecorderState.StoppedState, 15.0)
        _wait(lambda: self.path.is_file() and self.path.stat().st_size > 0, 5.0)
        return not self.error and self.path.is_file()


def export_video(source: str | Path, target: str | Path, start: float, end: float, offset: float,
                 values: Callable[[float], Overlay] | None, corner: Callable[[float], str] | None = None,
                 fps: float | None = None, width: int = 1280,
                 progress: Callable[[float], bool] | None = None) -> int:  # fmt: skip
    """Write the video *source* from *start* to *end* (its own seconds) to *target*, with *values* (of the log
    time, the video time + *offset*) drawn on every frame. *fps*: the video's (up to 30) if not given; *width*:
    at most this wide. *progress* gets 0..1 and stops the export by returning False. Returns the frames written;
    raises OSError if the video cannot be read or written."""
    if Path(target).resolve() == Path(source).resolve():
        raise OSError("the video cannot be exported onto itself: choose another file name")
    reader = FrameReader(source)
    if not reader.ok or reader.image is None:
        reader.close()
        raise OSError(f"{Path(source).name}: the video cannot be read")
    end = min(end, reader.duration)
    if end <= start:
        reader.close()
        raise OSError("nothing to export: the stretch is outside the video")
    rate = fps or min(reader.fps, 30.0)
    src = reader.size
    scale = min(1.0, width / max(1, src.width()))
    writer = VideoWriter(target, QSize(round(src.width() * scale), round(src.height() * scale)), rate)
    n = max(1, int((end - start) * rate))
    try:
        for k in range(n):
            at = start + k / rate
            image = reader.frame_at(at)
            if image is None:
                continue
            frame = image.scaled(writer.size, Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation).convertToFormat(
                QImage.Format.Format_ARGB32)  # fmt: skip
            if values is not None or corner is not None:
                painter = QPainter(frame)
                paint_overlay(painter, QRectF(frame.rect()), values(at + offset) if values else [],
                              corner(at + offset) if corner else "")  # fmt: skip
                painter.end()
            if not writer.add(frame):
                break
            if progress is not None and not progress((k + 1) / n):
                break
    finally:
        reader.close()
        written = writer.close()
    if not written:
        raise OSError(f"{Path(target).name}: {writer.error or 'the video could not be written'}")
    return writer.frames
