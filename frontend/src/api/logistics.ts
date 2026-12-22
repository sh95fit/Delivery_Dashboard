import { download, http } from "./client";

/* S3-P2a 물류비 (계정 × 일자) — 백엔드 logistics_service.cost_view 결과 */
export type CostKey = "labor" | "labor_est" | "ot_expected" | "incentive" | "extras" | "vat" | "vehicle" | "fuel" | "fuel_est";
export type CostRow = Record<CostKey, number> & {
    net_revenue: number; cost_total: number; profit: number; cost_ratio: number | null;
    ncp_fuel: number; calc_fuel: number; route_m: number; route_km: number;   // S3-P2b 참고 (합계 제외)
    route_ms: number; route_min: number;                                       // S3-P2d-3 주행 시간 (NAVER 예상, 정차 제외)
    cancel_loss: number; rev_order?: number;   // [P8-0b-7] 오늘 이후 접수 주문 (참고, 순매출 아님)
    fuel_plan: number; fuel_proxy: number;   // [P8-0b-6] 유류비 예상 추가(마감 전)·추정(마감 후 미추적) — 합계 미포함
    future?: Partial<Record<CostKey | "fuel_plan", number>> | null;   // [P8-0b-6] 오늘 이후 날짜 몫                                                       // S3-P2f 배송 취소로 받지 못한 매출 (순매출에서 이미 뺌)

};
export type CostAccount = CostRow & { manager_id: number | null; manager_name: string; fuel_tags?: string[] | null; dinner_in?: number | null };   // [P8-b-1e-4b] dinner_in = 석식 포함 매출(참고)   // [P8-0b-6] 자차·회사 충전 추정 등
export type CostDay = CostRow & { date: string; open?: boolean; day_note?: string | null };   // [P8-0b-5a] 휴무일 표시
export interface CostView {
  from: string; to: string; days: number; today: string; open_days: number;
  timing: Record<string, number>;
  accounts: CostAccount[]; by_day: CostDay[]; totals: CostRow;
  rev_plan?: { by_day: Record<string, number>; total: number; samples: number; window?: string[] | null;
    basis: Array<{ wd: string; how: string; avg: number; days: number }> } | null;   // [P8-0b-7] 순매출 예상 (요일별)
  fuel_months?: Array<{ month: string; closed: boolean }>;                          // [P8-0b-7] 유류비 마감 여부
  issues: Array<{ level: "warn" | "info"; msg: string; link?: { to: string; label: string } | null }>;   // [S3-P2j] 바로가기
}

/** 표 칸 순서 = 엑셀 순서 */
export const COST_COLS: Array<[CostKey, string]> = [
  ["labor", "인건비"], ["labor_est", "인건비 예상"], ["ot_expected", "연장 예상"],
  ["incentive", "인센티브"], ["extras", "특수 수당"], ["vat", "부가세"], ["vehicle", "차량비"],
  ["fuel", "유류비"], ["fuel_est", "유류비 예상"],
];

export const getCostView = (from: string, to: string) =>
  http<CostView>(`/api/logistics/cost?from=${from}&to=${to}`);
/* [P8-0b-5e] 막대 클릭 상세 */
export type CostDetailRow = CostRow & {
  manager_id: number | null; manager_name: string; days: number; workers: string[];
  vehicles: Array<{ label: string; days: number }>; reasons: Array<{ text: string; level: "ok" | "warn" | "info"; days: number }>;
};
export interface CostDetail {
  d1: string; d2: string; today: string; rows: CostDetailRow[]; total: number; bar_total: number; match: boolean;
  fuel_months: Array<{ month: string; state: string }>; stops_ok: boolean;
}
export const getCostDetail = (from: string, to: string, d1: string, d2: string) =>
  http<CostDetail>(`/api/logistics/detail?from=${from}&to=${to}&d1=${d1}&d2=${d2}`);
export const exportCostView = (from: string, to: string) =>
  download(`/api/logistics/export?from=${from}&to=${to}`, `물류비_${from}_${to}.xlsx`);

/* [P8-0b-10] 산출 상세 (GET /logistics/explain = 백엔드 logistics_explain.explain) */
export interface ExplainMonth {
  month: string; closed: boolean; kind: string; rec: number; rec_n: number; run_days: number; routed_days: number; avg: number;
  base: number; ratio: number | null; adj_ref: number | null; rec_ratio: number | null; applied: number; adj_month_total?: number | null;
  formula: null | { type: "proxy" | "plan"; run_days: number; routed_days?: number; avg: number; total?: number; so_far?: number;
    past_open?: number; fut_days?: number; rate?: number; future?: number; month_total?: number; rec?: number; extra?: number };
}
export interface ExplainVehicle {
  vehicle_id: number; plate: string; fuel_type: string; eff: number; eff_unit: string; eff_src: string; run_days: number; routed_days: number;
  route_km: number; base: number; vehicle_cost: number; fuel: number; moved_days: number; months: ExplainMonth[];
  days: Array<{ date: string; accounts: string[]; operated: boolean; route_km: number; route_min: number; base: number;
    vehicle_cost: number; fuel: number; fuel_kind: string | null; moved: boolean }>;
}
export interface ExplainLabor {
  worker_id: number; name: string; actual: number; est: number; ot: number; days: number; missing: number; ride_along: number;
  vat_applied: boolean; accounts: Array<{ account: string; amount: number }>;
  items: Array<{ date: string; account: string; kind: string; state: string; clock_in: string | null; clock_out: string | null;
    end_mode: string | null; labor: number; ot: number; ride_along: boolean }>;
}
export interface CostExplain {
  from: string; to: string; today: string;
  summary: { rec: number; proxy_add: number; with_proxy: number; future_cost: number; plan_add: number; with_plan: number;
    rev_actual: number; rev_plan: number; rev_order: number };
  flow: Array<{ key: string; label: string; state: string; formula: string; source: string; amount: number; future: number }>;
  labor: ExplainLabor[]; vehicles: ExplainVehicle[];
  fuel_ratio: { months: string[]; rule: string; groups: Record<string, { ratio: number; n: number; vehicles: number;
    samples: Array<{ vehicle_id: number; month: string; rec: number; base: number; ratio: number }> }> };
  plan: { rev: CostView["rev_plan"]; future: Record<string, number> };
  excluded: Array<{ key: string; label: string; amount: number; note: string; n?: number; km?: number; months?: string[];
    items?: Array<{ date: string; account: string; km: number; base: number }> }>;
  checks: Array<{ label: string; detail: number; view: number; diff: number }>;
  notes: string[]; timing: Record<string, number>;
}
export const getCostExplain = (from: string, to: string) =>
  http<CostExplain>(`/api/logistics/explain?from=${from}&to=${to}`);
