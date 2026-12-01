from nervus.help import search_help, sections

PAGES = {
    "page:can": (
        "CAN communication",
        "# CAN\n\nIntro text.\n\n## The CAN Monitor\n\nA **live** bus: frames.\n\n"
        "## CAN Bus Trace\n\nThe frames of a *simulated* run.\n\n```\n# not a heading\n```\n",
    ),
    "page:obd": ("OBD-II live data", "# OBD\n\nScan the car. A CAN adapter or Bluetooth.\n"),
}


def test_sections_split_at_headings() -> None:
    names = [h for h, _ in sections(PAGES["page:can"][1])]
    assert names == ["CAN", "The CAN Monitor", "CAN Bus Trace"]  # a # line in code is not a heading


def test_search_finds_sections_best_first() -> None:
    hits = search_help(PAGES, "can")
    assert {h.heading for h in hits[:3]} == {"CAN Bus Trace", "The CAN Monitor", "CAN"}
    assert hits[-1].key == "page:obd"  # "CAN" only in its text: last
    trace = next(h for h in hits if h.heading == "CAN Bus Trace")
    assert trace.anchor == "can-bus-trace" and "simulated" in trace.snippet and "*" not in trace.snippet
    assert [h.heading for h in search_help(PAGES, "monitor live")] == ["The CAN Monitor"]  # every word
    assert search_help(PAGES, "nothing like this") == [] and search_help(PAGES, "  ") == []
