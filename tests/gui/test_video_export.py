"""The Data Inspector's video with the log's values on it: drawn on the frame and exported as a new video."""

from __future__ import annotations

import pytest


def _clip(path, seconds: float = 2.0, fps: float = 10.0):  # type: ignore[no-untyped-def]
    """A made-up video: grey frames getting lighter, so each moment can be told apart."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QImage

    from nervus.gui.views.video_export import VideoWriter

    writer = VideoWriter(path, QSize(320, 240), fps)
    for k in range(int(seconds * fps)):
        image = QImage(320, 240, QImage.Format.Format_ARGB32)
        image.fill(QColor(40 + 8 * k, 40 + 8 * k, 40 + 8 * k))
        writer.add(image)
    if not writer.close():
        pytest.skip(f"no video encoder here: {writer.error}")
    return path


def test_overlay_and_export(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    try:  # Qt Multimedia needs the system's sound libraries (libpulse on Linux) even to write a video
        from PySide6.QtMultimedia import QMediaRecorder  # noqa: F401
    except ImportError as exc:
        pytest.skip(f"no Qt Multimedia here: {exc}")
    from PySide6.QtCore import QUrl

    from nervus.examples import examples_dir
    from nervus.gui.views.video_export import FrameReader

    clip = _clip(tmp_path / "dashcam.mp4")
    reader = FrameReader(clip)
    try:
        assert reader.ok and reader.duration == pytest.approx(2.0, abs=0.15)
        early, late = reader.frame_at(0.2), reader.frame_at(1.5)
        assert early is not None and late is not None
        assert late.pixelColor(10, 10).red() > early.pixelColor(10, 10).red() + 50  # the right moments
    finally:
        reader.close()

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Engine RPM"], ["Speed (OBD)"]])
    values = insp.overlay_values(40.0)
    assert [n for n, _v, _c in values] == ["Engine RPM", "Speed (OBD)"]
    assert values[0][1].endswith(" rpm") and values[1][1].endswith(" km/h")
    assert insp.overlay_values(-5.0)[0][1] == "–"  # before the log: nothing made up

    video = insp.video_panel()
    try:
        assert video.open_video(str(clip), offset=40.0)
        video.seek(1.0)
        video.values.setChecked(True)
        video._draw_overlay()
        assert video.video_view.overlay and video.video_view.corner
        insp.show_time(40.5, 41.5)  # the plots show 0.5 to 1.5 s of the video
        assert video.export_range() == pytest.approx((0.5, 1.5))
        out = video.export_dialog(str(tmp_path / "with_values.mp4"))
        assert out is not None and out.is_file(), video.status.text()
        back = FrameReader(out)
        try:
            assert back.duration == pytest.approx(1.0, abs=0.2)
            frame = back.frame_at(0.3)
            assert frame is not None
            box = frame.pixelColor(12, frame.height() - 12)  # the dark box of the values, bottom left
            plain = frame.pixelColor(frame.width() // 2, frame.height() // 2)
            assert box.red() < plain.red() - 20
        finally:
            back.close()
    finally:
        if video.player is not None:
            video.player.stop()
            video.player.setSource(QUrl())
        insp.close_side("video")
