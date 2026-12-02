"""The Calibration window offline, with a TunerPro definition (XDF) and a raw image (.bin)."""

from __future__ import annotations


def test_an_xdf_definition_on_a_bin_image(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import shutil

    from nervus.examples import examples_dir
    from nervus.gui.views.calibration import OFFLINE
    from nervus.xdf import load_xdf

    data = examples_dir() / "data"
    shutil.copy(data / "demo_ecu.bin", tmp_path / "car.bin")
    cal = window.show_calibration()
    cal.target.setCurrentText(OFFLINE)
    assert cal.load_a2l(data / "demo_ecu.xdf") and "4 characteristics" in cal.a2l_label.text()
    cal.address.setText(str(tmp_path / "car.bin"))
    assert cal.connect_ecu() and cal.allow_writes.isChecked()
    cal.show_characteristic("Ignition_advance")
    assert cal.editor.rowCount() >= 6 and cal.read("Rev_limit") == 6500.0
    assert cal.write_value("Rev_limit", 0, 0, 6800.0, force=True)
    out = cal.save_image(str(tmp_path / "tuned.bin"))
    from nervus.datasets import MemoryImage

    a2l = load_xdf(data / "demo_ecu.xdf")
    rev = a2l.characteristics["Rev_limit"]
    assert rev.decode(MemoryImage.load(out).read(rev.address, rev.size(a2l)), a2l)["values"] == [6800.0]
    cal.disconnect_ecu()


def test_a_romraider_definition_finds_the_images_rom(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import shutil

    from nervus.examples import examples_dir
    from nervus.gui.views.calibration import OFFLINE

    data = examples_dir() / "data"
    shutil.copy(data / "demo_ecu.bin", tmp_path / "car.bin")
    cal = window.show_calibration()
    cal.target.setCurrentText(OFFLINE)
    cal.address.setText(str(tmp_path / "car.bin"))
    assert cal.load_a2l(data / "demo_ecu_romraider.xml") and "4 characteristics" in cal.a2l_label.text()
    assert cal.a2l.characteristics["Rev_limit"].address == 0x100  # NERVDEMO1, the image's ROM
    assert cal.load_a2l(data / "demo_ecu_romraider.xml", rom="NERVDEMO2")
    assert cal.a2l.characteristics["Rev_limit"].address == 0x200
    assert cal.load_a2l(data / "demo_ecu_romraider.xml")
    assert cal.connect_ecu() and cal.read("Rev_limit") == 6500.0
    cal.disconnect_ecu()


def test_checksums_beside_the_image_are_corrected_on_save(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import shutil

    from nervus.datasets import MemoryImage
    from nervus.examples import examples_dir
    from nervus.gui.views.calibration import OFFLINE
    from nervus.image_checksums import check, load_blocks

    data = examples_dir() / "data"
    shutil.copy(data / "demo_ecu.bin", tmp_path / "car.bin")
    shutil.copy(data / "demo_ecu.nervsum", tmp_path / "car.nervsum")  # next to the image: used by itself
    cal = window.show_calibration()
    cal.target.setCurrentText(OFFLINE)
    assert cal.load_a2l(data / "demo_ecu.xdf")
    cal.address.setText(str(tmp_path / "car.bin"))
    assert cal.connect_ecu()
    assert "Calibration matches" in cal.status.text() and "corrected" in cal.status.text()
    assert cal.write_value("Rev_limit", 0, 0, 7000.0, force=True)
    assert cal.checksum_text() == "Calibration wrong"  # edited, not yet saved
    out = cal.save_image(str(tmp_path / "tuned.bin"))
    assert check(MemoryImage.load(out), load_blocks(data / "demo_ecu.nervsum"))[0][1]
    assert "checksums corrected: Calibration" in cal.log[-2]
    cal.disconnect_ecu()
    cal.checksums = []
