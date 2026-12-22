"""[P8-b-1e-4a] 비교(귀속) 판정."""
from app.services import analysis_basis_calc as bc


def test_attr_judge():
    assert bc.attr_judge(50_000_000, 600_000_000, 0, 0)["state"] == "ok"
    r = bc.attr_judge(51_815_016, 600_000_000, 874_168, 28_000_000)
    assert r["state"] == "hold" and r["cost"]["state"] == "hold" and r["rev"]["state"] == "hold"
    assert bc.attr_judge(1_000_000, 0, 60_000, 0)["state"] == "note"
    assert bc.attr_judge(100_000_000, 600_000_000, 400_000, 3_000_000)["state"] == "ok"
