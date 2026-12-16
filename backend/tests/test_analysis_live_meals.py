"""[P8-a-15] 카드 식수·1식당 물류비 = 취소 제외 (순위 1식당 단가와 같은 기준)."""
from app.services import analysis_calc as ac


def test_live_meals_excludes_cancelled():
    stops = [{"meals": 5}, {"meals": 5, "cancelled": False}, {"meals": 3, "cancelled": True}]
    out = ac.use_live_meals({"cost": 1000, "meals": 13, "cost_per_meal": 77}, stops)
    assert out["meals"] == 10
    assert out["meals_cancelled"] == 3
    assert out["cost_per_meal"] == 100


def test_live_meals_empty():
    out = ac.use_live_meals({"cost": 0, "meals": 0, "cost_per_meal": None}, [])
    assert out["meals"] == 0 and out["meals_cancelled"] == 0 and out["cost_per_meal"] is None
