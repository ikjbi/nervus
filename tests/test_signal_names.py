from nervus.signal_names import standard_name


def test_standard_names() -> None:
    assert standard_name("Fordonshastighet", "km/h") == "Vehicle speed"
    assert standard_name("Speed (OBD)", "km/h") == "Vehicle speed"
    assert standard_name("Motor RPM", "rpm") == "Engine speed"
    assert standard_name("Kylvätsketemperatur", "°C") == "Coolant temperature"
    assert standard_name("Engine Coolant Temperature", "℃") == "Coolant temperature"
    assert standard_name("Hastighet (GPS)", "km/h") is None  # the GPS speed is another value
    assert standard_name("Speed", "rpm") is None  # the unit does not fit
    assert standard_name("Something", "") is None
