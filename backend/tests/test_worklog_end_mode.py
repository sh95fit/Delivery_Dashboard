import pytest
from pydantic import ValidationError

from app.schemas.worklogs import WorkLogDay, WorkLogItem
from app.services.worklog_calc import end_mode_of


def test_keep_when_missing():
    assert end_mode_of(None, "last_stop") == "last_stop"
    assert end_mode_of(None, None) is None


def test_contract_clears():
    assert end_mode_of("contract", "last_stop") is None


def test_set():
    assert end_mode_of("last_stop", None) == "last_stop"
    assert end_mode_of("return", "last_stop") == "return"


def test_schema():
    assert WorkLogItem(worker_id=1, clock_out="15:00").end_mode is None
    assert WorkLogDay(work_date="2026-12-01", clock_out="15:00", end_mode="contract").end_mode == "contract"
    with pytest.raises(ValidationError):
        WorkLogItem(worker_id=1, clock_out="15:00", end_mode="home")
