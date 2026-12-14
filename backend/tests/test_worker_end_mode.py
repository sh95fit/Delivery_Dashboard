import pytest

from app.services.worker_calc import check_rate

BASE = {"effective_from": "2026-12-01", "pay_type": "monthly", "amount": 3000000}


def test_default_return():
    assert check_rate("regular", dict(BASE))["end_mode"] == "return"
    assert check_rate("regular", {**BASE, "end_mode": None})["end_mode"] == "return"


def test_last_stop_kept():
    assert check_rate("regular", {**BASE, "end_mode": "last_stop"})["end_mode"] == "last_stop"
    r = check_rate("employee", {"effective_from": "2026-12-01", "pay_type": "hourly", "amount": 12000,
                                "work_start": __import__("datetime").time(7), "work_end": __import__("datetime").time(13),
                                "end_mode": "last_stop"})
    assert r["end_mode"] == "last_stop"
    assert check_rate("employee", {**BASE, "pay_type": "none", "end_mode": "last_stop"})["end_mode"] == "last_stop"


def test_invalid():
    with pytest.raises(ValueError):
        check_rate("regular", {**BASE, "end_mode": "home"})
