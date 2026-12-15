from app.services.depart_calc import depart, earliest

O = {"lat": 37.5, "lng": 127.0}


def leg(**k):
    base = {"from_lat": 37.5, "from_lng": 127.0, "status": "ok", "duration_ms": 1_200_000,
            "delivered_at": "2026-12-01T10:30:00+09:00"}
    return {**base, **k}


def test_ok():
    d = depart(leg(), O)
    assert d["basis"] == "ok" and d["drive_min"] == 20.0
    assert d["at"].startswith("2026-12-01T10:10:00")


def test_none_before_done():
    assert depart(None, O) is None
    assert depart(leg(delivered_at=None), O) is None


def test_not_origin():
    d = depart(leg(from_lat=37.6), O)
    assert d["basis"] == "not_origin" and d["at"] is None


def test_unreachable_and_same():
    assert depart(leg(status="unreachable"), O)["at"] is None
    s = depart(leg(status="same", duration_ms=0), O)
    assert s["basis"] == "same" and s["at"].startswith("2026-12-01T10:30:00")


def test_earliest():
    a = depart(leg(delivered_at="2026-12-01T16:00:00+09:00"), O)
    b = depart(leg(), O)
    assert earliest([a, b]) is b
    assert earliest([None, None]) is None
