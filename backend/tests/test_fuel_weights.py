"""[P8-0b-4] 유류비 날짜 배분 = 차량별 경로 거리 비중."""
from datetime import date

from app.services import fuel_log_calc as c


def D(n: int) -> date:
    return date(2026, 9, n)


def test_split_weighted_ratio():
    assert c.split_weighted(1000, {D(1): 100, D(2): 300}) == {D(1): 250, D(2): 750}


def test_split_weighted_remainder_keeps_sum():
    out = c.split_weighted(10, {D(1): 1, D(2): 1, D(3): 1})
    assert sum(out.values()) == 10 and sorted(out.values()) == [3, 3, 4]


def test_day_weights_fill_median_for_unrecorded_day():
    w = c.day_weights({7: {D(1): 100, D(2): 300, D(3): 200}}, {7: [D(1), D(2), D(3), D(4)]})
    assert w[7][D(4)] == 200 and w[7][D(2)] == 300


def test_day_weights_no_route_vehicle_empty():
    assert c.day_weights({}, {7: [D(1)]})[7] == {}


def test_allocate_month_weighted_and_fallback():
    days = [D(1), D(2)]
    assert c.allocate_month({7: 1000}, days, D(1), D(30)) == {D(1): {7: 500}, D(2): {7: 500}}
    out = c.allocate_month({7: 1000, 8: 600}, days, D(1), D(30), {7: {D(1): 1, D(2): 3}})
    assert out[D(1)] == {7: 250, 8: 300} and out[D(2)] == {7: 750, 8: 300}
