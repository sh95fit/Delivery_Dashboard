"""[P8-0b-5e] 유류비 0원 원인 판정 (순수 함수)"""
import pytest

pytest.importorskip("starlette")
from app.services import logistics_detail as ld  # noqa: E402


def test_fuel_reason():
    assert ld.fuel_reason({"vehicle_id": 3, "basis": "company", "worker_id": 1}, True, "96수3835") == ("96수3835 유류비 배분", "ok")
    assert ld.fuel_reason({"vehicle_id": 3, "basis": "company", "worker_id": 1}, False, "96수3835")[1] == "warn"
    assert ld.fuel_reason({"vehicle_id": None, "basis": "own", "worker_id": 1}, False, None)[1] == "info"
    assert ld.fuel_reason({"vehicle_id": None, "basis": "none", "worker_id": 1}, False, None)[1] == "info"
    assert ld.fuel_reason({"vehicle_id": None, "basis": "unknown", "worker_id": 1}, False, None)[1] == "warn"
    assert "담당 인력 없음" in ld.fuel_reason(None, False, None)[0]
