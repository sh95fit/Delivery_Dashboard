from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import get_current_email
from app.deps import guard, memo, require_admin
from app.schemas.workers import (ImportCommitIn, ImportExcelIn, WorkerAccountIn, WorkerIn, WorkerRateIn,
                                 WorkerVehicleDayIn, WorkerVehicleIn)
from app.services import dash_db, worker_import
from app.services import worker_service as svc
from app.services import worker_vehicle_service as wv

router = APIRouter(prefix="/workers", tags=["workers"])


@router.get("")
def list_workers(_: str = Depends(get_current_email)):
    return {"items": guard(svc.list_workers, fail="인력 조회 실패")}


@router.post("/import/excel")
def import_excel_preview(body: ImportExcelIn, _: str = Depends(require_admin)):
    return guard(worker_import.preview_excel, body.content_b64, body.file_income, fail="근무표 읽기 실패")


@router.get("/import/accounts")
def import_account_candidates(_: str = Depends(require_admin)):
    return {"items": guard(worker_import.account_candidates, fail="운영 계정 조회 실패")}


@router.post("/import/commit")
def import_commit(body: ImportCommitIn, email: str = Depends(require_admin)):
    rows = [r.model_dump() for r in body.rows]
    for r in rows:
        r["memo"] = memo(r.get("memo"))
    return guard(worker_import.commit, rows, email, fail="일괄 등록 실패")


@router.get("/{wid}")
def worker_detail(wid: int, _: str = Depends(get_current_email)):
    return guard(svc.worker_detail, wid, fail="인력 상세 조회 실패")


@router.post("")
def create_worker(body: WorkerIn, email: str = Depends(require_admin)):
    new_id = guard(svc.save_worker, None, body.name, body.income_type, body.active, memo(body.memo), email,
                   body.end_date, body.last_pay_full, body.last_pay_amount, body.start_date, fail="인력 등록 실패")
    return {"ok": True, "id": new_id}


@router.put("/{wid}")
def update_worker(wid: int, body: WorkerIn, email: str = Depends(require_admin)):
    guard(svc.save_worker, wid, body.name, body.income_type, body.active, memo(body.memo), email,
          body.end_date, body.last_pay_full, body.last_pay_amount, body.start_date, fail="인력 저장 실패")          
    return {"ok": True, "id": wid}


@router.post("/{wid}/rates")
def add_rate(wid: int, body: WorkerRateIn, email: str = Depends(require_admin)):
    data = body.model_dump()
    data["memo"] = memo(body.memo)
    return {"ok": True, "id": guard(svc.add_rate, wid, data, email, fail="계약 조건 저장 실패")}


@router.put("/rates/{rid}")
def update_rate(rid: int, body: WorkerRateIn, email: str = Depends(require_admin)):
    data = body.model_dump()
    data["memo"] = memo(body.memo)
    return {"ok": True, "id": guard(svc.update_rate, rid, data, email, fail="계약 조건 수정 실패")}


@router.delete("/rates/{rid}")
def delete_rate(rid: int, email: str = Depends(require_admin)):
    guard(svc.delete_rate, rid, email, fail="삭제 실패")
    return {"ok": True}


@router.post("/{wid}/accounts")
def assign_account(wid: int, body: WorkerAccountIn, email: str = Depends(require_admin)):
    new_id = guard(svc.assign_account, wid, body.manager_id, body.start_date, email, body.cut_prev, fail="계정 배정 실패")
    return {"ok": True, "id": new_id}


@router.post("/{wid}/accounts/check")
def check_account(wid: int, body: WorkerAccountIn, skip_id: int | None = None, _: str = Depends(require_admin)):
    """[S3-P2h-3e] 저장 전 확인 — 끊기는 앞사람 기간 (저장 안 함)"""
    return guard(svc.account_cut_preview, wid, body.manager_id, body.start_date, skip_id, fail="인계 확인 실패")


@router.put("/accounts/{aid}")
def update_account(aid: int, body: WorkerAccountIn, email: str = Depends(require_admin)):
    new_id = guard(svc.update_account, aid, body.manager_id, body.start_date, email, body.cut_prev, fail="계정 이력 수정 실패")
    return {"ok": True, "id": new_id}


@router.delete("/accounts/{aid}")
def delete_account(aid: int, email: str = Depends(require_admin)):
    guard(svc.delete_account, aid, email, fail="삭제 실패")
    return {"ok": True}


# ---------- S3-P2h-2a 차량 이용 이력 · 그날 예외 ----------
@router.get("/{wid}/vehicles")
def worker_vehicles(wid: int, _: str = Depends(get_current_email)):
    return guard(wv.list_vehicles, wid, fail="차량 이용 이력 조회 실패")


@router.post("/{wid}/vehicles")
def add_worker_vehicle(wid: int, body: WorkerVehicleIn, email: str = Depends(require_admin)):
    data = body.model_dump()
    data["memo"] = memo(body.memo)
    return {"ok": True, "id": guard(wv.add_history, wid, data, email, fail="차량 이용 이력 저장 실패")}


@router.post("/{wid}/vehicles/check")
def check_worker_vehicle(wid: int, body: WorkerVehicleIn, skip_id: int | None = None, _: str = Depends(require_admin)):
    """[S3-P2h-3e] 저장 전 확인 — 끊기는 앞사람 기간 (저장 안 함)"""
    return guard(wv.cut_preview, wid, body.model_dump(), skip_id, fail="인계 확인 실패")


@router.put("/vehicles/{hid}")
def update_worker_vehicle(hid: int, body: WorkerVehicleIn, email: str = Depends(require_admin)):
    data = body.model_dump()
    data["memo"] = memo(body.memo)
    return {"ok": True, "id": guard(wv.update_history, hid, data, email, fail="차량 이용 이력 수정 실패")}


@router.delete("/vehicles/{hid}")
def delete_worker_vehicle(hid: int, email: str = Depends(require_admin)):
    guard(wv.delete_history, hid, email, fail="삭제 실패")
    return {"ok": True}


@router.post("/{wid}/vehicle-days")
def add_worker_vehicle_day(wid: int, body: WorkerVehicleDayIn, email: str = Depends(require_admin)):
    data = body.model_dump()
    data["memo"] = memo(body.memo)
    return {"ok": True, "id": guard(wv.add_day, wid, data, email, fail="그날 예외 저장 실패")}


@router.delete("/vehicle-days/{did}")
def delete_worker_vehicle_day(did: int, email: str = Depends(require_admin)):
    guard(wv.delete_day, did, email, fail="삭제 실패")
    return {"ok": True}


# ---------- P8-a-21 백업 관리자 (분석 분류용)
class BackupIn(BaseModel):
    on: bool


@router.put("/{wid}/backup")
def set_backup(wid: int, body: BackupIn, email: str = Depends(require_admin)):
    guard(svc.set_backup_manager, wid, body.on, email, fail="백업 관리자 저장 실패")
    return {"ok": True}
