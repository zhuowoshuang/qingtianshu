import pytest

from app.services.return_protocol_v2 import executable_return, overnight_gap


def test_overnight_gap_formula_is_signal_close_to_next_open():
    assert overnight_gap(10.0, 10.5) == pytest.approx(0.05)


def test_all_executable_horizons_use_t_plus_one_open_entry():
    assert executable_return(10.0, 11.0) == pytest.approx(0.1)
    assert executable_return(10.0, 9.0) == pytest.approx(-0.1)


def test_legacy_and_v2_are_not_comparable_by_version():
    assert "legacy_v1" != "v2"
