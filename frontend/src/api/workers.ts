import { del, http, post, put } from "./client";
import { won } from "@/lib/format";
import type { PayType } from "./masters";

export type IncomeType = "regular" | "employee" | "business" | "freelancer";
export const INCOME_LABEL: Record<IncomeType, string> = {
  regular: "정규직", employee: "근로소득", business: "사업자", freelancer: "프리랜서",
};
/** 정규직 = 월급(+인센티브), 그 외 = 시급제 */
export const INCOME_PAY: Record<IncomeType, PayType> = {
  regular: "monthly", employee: "hourly", business: "hourly", freelancer: "hourly",
};

export interface WorkerRate {
  id: number; effective_from: string; pay_type: PayType; amount: number; vat_applied: boolean;
  work_start: string | null; work_end: string | null; break_min: number; break_paid: boolean;
  work_days: number; ot_unit_min: number; ot_unit_amount: number; paid_min: number; daily_base: number | null;
  memo?: string | null; created_by?: string | null;
  end_mode?: EndMode;   // [P8-0b-1b]
}
export interface WorkerAccount {
  id: number; manager_id: number | null; start_date: string;
  manager_name: string | null; manager_color: string | null; created_by?: string | null;
}
export interface WorkerRow {
  id: number; name: string; income_type: IncomeType; active: boolean; memo: string | null;
  legacy_manager_id: number | null; updated_at: string | null; updated_by: string | null;
  start_date: string | null;   // [S2-P4d-2] 입사일 (비우면 제한 없음)  
  end_date: string | null; last_pay_full: boolean; last_pay_amount: number | null;   // [S2-P0c] 퇴사일 · 정규직 마지막 달
  backup_manager?: boolean;   // [P8-a-21] 백업 관리자 (분석 분류용)
  rate: WorkerRate | null; account: WorkerAccount | null;
  vehicle: WorkerVehicleNow | null; vehicle_day: WorkerVehicleToday | null;   // [S3-P2h-3b-1] 고정 차량 · 오늘 대체
}
export interface WorkerDetail { rates: WorkerRate[]; accounts: WorkerAccount[] }

export type WorkerInput = {
  name: string; income_type: IncomeType; active: boolean; memo: string | null;
  start_date?: string | null;   // [S2-P4d-2] 서버가 항상 덮어쓰므로 저장 때마다 보내야 함  
  end_date?: string | null; last_pay_full?: boolean; last_pay_amount?: number | null;
};
export type WorkerRateInput = {
  effective_from: string; pay_type: PayType; amount: number; vat_applied: boolean; memo: string | null;
  work_start?: string; work_end?: string; break_min?: number; break_paid?: boolean;
  work_days?: number; ot_unit_min?: number; ot_unit_amount?: number;
  end_mode?: EndMode;
};
type Ok = { ok: boolean; id?: number };

export const listWorkers = () => http<{ items: WorkerRow[] }>("/api/workers");
export const getWorker = (id: number) => http<WorkerDetail>(`/api/workers/${id}`);
export const createWorker = (body: WorkerInput) => post<Ok>("/api/workers", body);
export const updateWorker = (id: number, body: WorkerInput) => put<Ok>(`/api/workers/${id}`, body);
export const setWorkerBackup = (id: number, on: boolean) => put<Ok>(`/api/workers/${id}/backup`, { on });   // [P8-a-21]
export const addWorkerRate = (id: number, body: WorkerRateInput) => post<Ok>(`/api/workers/${id}/rates`, body);
export const deleteWorkerRate = (rid: number) => del<Ok>(`/api/workers/rates/${rid}`);
export const assignWorkerAccount = (id: number, body: WorkerAccountInput) =>
  post<Ok>(`/api/workers/${id}/accounts`, body);
export const deleteWorkerAccount = (aid: number) => del<Ok>(`/api/workers/accounts/${aid}`);
export const updateWorkerRate = (rid: number, body: WorkerRateInput) => put<Ok>(`/api/workers/rates/${rid}`, body);
export const updateWorkerAccount = (aid: number, body: WorkerAccountInput) =>
  put<Ok>(`/api/workers/accounts/${aid}`, body);

export const rateText = (r: WorkerRate) =>
  r.pay_type === "none" ? "인건비 없음" : `${r.pay_type === "monthly" ? "월급" : "시급"} ${won(r.amount)}`;
/** 근무 요일 비트: 월=1 화=2 수=4 목=8 금=16 토=32 일=64 (기본 월~금 = 31) */
export const DAY_BITS: Array<[number, string]> = [[1, "월"], [2, "화"], [4, "수"], [8, "목"], [16, "금"], [32, "토"], [64, "일"]];
export const workDaysText = (mask: number) =>
  mask === 31 ? "월~금" : mask === 63 ? "월~토" : mask === 127 ? "매일"
    : DAY_BITS.filter(([b]) => mask & b).map(([, l]) => l).join("·") || "없음";
export const workText = (r: WorkerRate) => {
  if (!r.work_start || !r.work_end) return "-";
  const brk = r.break_min ? ` · 휴게 ${r.break_min}분 ${r.break_paid ? "유급" : "무급"}` : "";
  return `${r.work_start}–${r.work_end}${brk} · ${workDaysText(r.work_days ?? 31)}`;
};
export const otText = (r: WorkerRate) =>
  r.ot_unit_min > 0 && r.ot_unit_amount > 0 ? `${r.ot_unit_min}분당 ${won(r.ot_unit_amount)}` : "없음";
export const needsName = (w: WorkerRow) => w.name.startsWith("계정#");

// [S3-P2h-2a/2b] 차량 이용 이력 · 그날 예외
export type VehicleMode = "company" | "own" | "none";
export type DayReason = "breakdown" | "swap" | "other";
export const VEHICLE_MODE_LABEL: Record<VehicleMode, string> = { company: "회사 차량", own: "자차", none: "차량 없음" };
export const DAY_REASON_LABEL: Record<DayReason, string> = { breakdown: "고장·정비", swap: "교대·대체", other: "기타" };
export interface WorkerVehicle {
  id: number; start_date: string; mode: VehicleMode; mode_label: string;
  vehicle_id: number | null; plate_no: string | null; memo: string | null; created_by: string | null;
}
export interface WorkerVehicleDay {
  id: number; work_date: string; vehicle_id: number | null; plate_no: string | null;
  reason: DayReason; reason_label: string; memo: string | null; created_by: string | null;
}
export interface WorkerVehicles { history: WorkerVehicle[]; days: WorkerVehicleDay[] }
export interface WorkerVehicleNow { mode: VehicleMode; mode_label: string; vehicle_id: number | null; plate_no: string | null; start_date: string }
export interface WorkerVehicleToday { vehicle_id: number | null; plate_no: string | null; reason: DayReason; reason_label: string }
export type WorkerVehicleInput = { start_date: string; mode: VehicleMode; vehicle_id: number | null; memo: string | null; cut_prev?: boolean };
export type WorkerVehicleDayInput = { work_date: string; vehicle_id: number | null; reason: DayReason; memo: string | null };

export const getWorkerVehicles = (id: number) => http<WorkerVehicles>(`/api/workers/${id}/vehicles`);
export const addWorkerVehicle = (id: number, body: WorkerVehicleInput) => post<Ok>(`/api/workers/${id}/vehicles`, body);
export const updateWorkerVehicle = (hid: number, body: WorkerVehicleInput) => put<Ok>(`/api/workers/vehicles/${hid}`, body);
export const deleteWorkerVehicle = (hid: number) => del<Ok>(`/api/workers/vehicles/${hid}`);
export const addWorkerVehicleDay = (id: number, body: WorkerVehicleDayInput) => post<Ok>(`/api/workers/${id}/vehicle-days`, body);
export const deleteWorkerVehicleDay = (did: number) => del<Ok>(`/api/workers/vehicle-days/${did}`);

// [S3-P2h-3e] 저장 전 확인: 다른 사람이 쓰던 계정·차량이면 끊기는 앞사람 기간
export type WorkerAccountInput = { manager_id: number | null; start_date: string; cut_prev?: boolean };
export interface HandoverCut { worker_id: number; name: string; label: string; start: string; cut_on: string; end_on: string }
const skipQ = (skipId: number | null) => (skipId != null ? `?skip_id=${skipId}` : "");
export const checkWorkerVehicle = (id: number, body: WorkerVehicleInput, skipId: number | null) =>
  post<{ cuts: HandoverCut[] }>(`/api/workers/${id}/vehicles/check${skipQ(skipId)}`, body);
export const checkWorkerAccount = (id: number, body: WorkerAccountInput, skipId: number | null) =>
  post<{ cuts: HandoverCut[] }>(`/api/workers/${id}/accounts/check${skipQ(skipId)}`, body);

export type ImportStatus = "new" | "exists" | "dup" | "invalid";
export interface ImportRowPreview {
  sheet: string; row: number; month: string; name: string; rate: number | null; note: string;
  days: number; minutes: number; has_vat: boolean; income_type: IncomeType;
  work_start: string | null; work_end: string | null; status: ImportStatus; flags: string[];
  manager_id: number | null; manager_name: string | null;
}
export interface ImportSheet {
  sheet: string; month: string | null; people: number; errors: number; warns: number; skipped: boolean; msg: string;
}
export interface ImportPreview { sheets: ImportSheet[]; rows: ImportRowPreview[] }
export interface AccountCandidate {
  manager_id: number; name: string; color: string | null;
  status: "new" | "shared" | "exists" | "held"; holder: string | null;
}
export type ImportCommitRow = {
  name: string; income_type: IncomeType; memo?: string | null;
  rate?: WorkerRateInput | null; manager_id?: number | null; account_from?: string | null;
};

export const previewImportExcel = (body: { file_name: string; content_b64: string; file_income: "employee" | "business" }) =>
  post<ImportPreview>("/api/workers/import/excel", body);
export const importAccountCandidates = () => http<{ items: AccountCandidate[] }>("/api/workers/import/accounts");
export const commitImport = (rows: ImportCommitRow[]) =>
  post<{ ok: boolean; created: number; ids: number[] }>("/api/workers/import/commit", { rows });

// [P8-0b-1b] 퇴근 방식 — 그날 마지막 회차에만 적용 (비용 배분의 복귀 구간 판단)
export type EndMode = "return" | "last_stop";
export const END_MODE_LABEL: Record<EndMode, string> = { return: "복귀 후 퇴근", last_stop: "마지막 배송지에서 퇴근" };
