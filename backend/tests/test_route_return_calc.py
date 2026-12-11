from datetime import date

from app.services import route_return_calc as calc

O = {"lat": 37.5, "lng": 127.0}
D = date(2026, 12, 1)


def leg(mid, seq, frm, to, d=D):
    return {"route_date": d, "manager_id": mid, "seq": seq,
            "from_lat": frm[0], "from_lng": frm[1], "to_lat": to[0], "to_lng": to[1]}


def test_point_key():
    assert calc.point_key(37.123456, 127.000049) == "37.1235,127.0000"


def test_block_ends_lunch_dinner_and_managers():
    o = (O["lat"], O["lng"])
    legs = [
        leg(1, 1, o, (37.51, 127.01)), leg(1, 2, (37.51, 127.01), (37.52, 127.02)),   # 중식
        leg(1, 3, o, (37.53, 127.03)), leg(1, 4, (37.53, 127.03), (37.54, 127.04)),   # 석식 (출발지에서 다시)
        leg(2, 1, o, (37.55, 127.05)),                                                # 다른 계정
        leg(2, 1, o, (37.56, 127.06), d=date(2026, 12, 2)),                           # 다른 날
    ]
    ends = calc.block_ends(legs, O)
    assert [(e["manager_id"], e["seq"], e["key"]) for e in ends] == [
        (1, 2, "37.5200,127.0200"), (1, 4, "37.5400,127.0400"), (2, 1, "37.5500,127.0500"), (2, 1, "37.5600,127.0600")]


def test_continued_dinner_is_one_block():
    o = (O["lat"], O["lng"])
    legs = [leg(1, 1, o, (37.51, 127.01)), leg(1, 2, (37.51, 127.01), (37.52, 127.02))]
    assert [e["seq"] for e in calc.block_ends(legs, O)] == [2]
