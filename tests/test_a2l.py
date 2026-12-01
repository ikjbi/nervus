import pytest

from nervus.a2l import A2lError


def test_formula_and_range_conversions() -> None:
    from nervus.a2l import parse_a2l

    text = """/begin PROJECT P "" /begin MODULE M ""
    /begin COMPU_METHOD CM_TEMP "" FORM "%6.1" "degC"
        /begin FORMULA "X1 * 0.75 - 48" FORMULA_INV "(X1 + 48) / 0.75" /end FORMULA
    /end COMPU_METHOD
    /begin COMPU_METHOD CM_SQRT "" FORM "%6.2" "" /begin FORMULA "sqrt(X1) * 2" /end FORMULA /end COMPU_METHOD
    /begin COMPU_METHOD CM_STATE "" TAB_VERB "%4.0" "" COMPU_TAB_REF VR_STATE /end COMPU_METHOD
    /begin COMPU_VTAB_RANGE VR_STATE "" 2  0 9 "low" 10 99 "normal" DEFAULT_VALUE "fault" /end COMPU_VTAB_RANGE
    /begin COMPU_METHOD CM_GEAR "" TAB_VERB "%4.0" "" COMPU_TAB_REF VT_GEAR /end COMPU_METHOD
    /begin COMPU_VTAB VT_GEAR "" TAB_VERB 2  0 "N" 1 "1st" DEFAULT_VALUE "?" /end COMPU_VTAB
    /end MODULE /end PROJECT"""
    a2l = parse_a2l(text)
    temp = a2l.compu_methods["CM_TEMP"]
    assert temp.to_physical(200) == pytest.approx(102) and temp.to_raw(102) == pytest.approx(200)
    root = a2l.compu_methods["CM_SQRT"]
    assert root.to_physical(16) == pytest.approx(8) and root.to_raw(8) == pytest.approx(16, rel=1e-6)
    state = a2l.compu_methods["CM_STATE"]
    assert (state.label(5), state.label(50), state.label(500)) == ("low", "normal", "fault")
    gear = a2l.compu_methods["CM_GEAR"]
    assert (gear.label(1), gear.label(7)) == ("1st", "?")
    bad = parse_a2l(text.replace("sqrt(X1) * 2", "__import__('os')"))
    with pytest.raises(A2lError):
        bad.compu_methods["CM_SQRT"].to_physical(1)
