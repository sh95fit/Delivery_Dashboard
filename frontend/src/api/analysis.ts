import { http } from "./client";

/* [P8-a-1] 매출·비용 분석 API — backend analysis_service (권한 analysis R)
 * 화면 용어: stop_cost = 직접비, extra_cost = 간접비 ([P8-a-3]) */
export type Meal = "all" | "lunch" | "dinner";
export type Dim = "manager" | "account";

export interface AnalysisMeta {
  from: string; to: string; meal: Meal; notes: string[]; analysis_from: string;
  pending?: unknown; failed?: unknown;
}
export interface AnalysisCards {
  net_revenue: number; cost: number; cost_rate: number | null; contribution: number;
  stops: number; meals: number; cost_per_stop: number | null; cost_per_meal: number | null;
  stop_cost: number; extra_cost: number; internal_cost: number; internal_n: number;
  alloc_gap: number | null;           // 전체 탭만 (물류비 − 배분 합계)
  extra_no_meal?: number | null;      // [P8-a-2] 식사 탭만: 식사 미지정 간접비
}
export interface ExtraRow { kind: string; label: string; n: number; cost: number }
export interface DayPoint {
  date: string; weekday: number; open: boolean;   // weekday: 월=0 … 일=6 (Python)
  net_revenue: number; cost: number; contribution: number; cost_rate: number | null;
}
export interface Overview { meta: AnalysisMeta; cards: AnalysisCards; extras: ExtraRow[]; series: DayPoint[] }
export interface RankRow {
  key: number; name: string | null; net_revenue: number; stops: number;
  stop_cost: number; extra_cost: number; internal_cost: number;
  cost: number; contribution: number; cost_rate: number | null; cost_per_stop: number | null;
}
export interface Breakdown { meta: AnalysisMeta; dim: Dim; rows: RankRow[] }

/* [P8-a-3] 고객사 직접비 근거 */
interface TimeCost {
  time_cost: number; veh_cost: number; fuel_cost: number; inc_cost: number;
  drive_ms: number; dwell_ms: number; extra_ms: number; entry_ms: number; dist_m: number; entry_m: number;
}
export interface DetailRow extends TimeCost {
  work_date: string; manager_key: number; manager_name: string | null; address_name: string | null;
  meal: string | null; meals: number; cluster_size: number | null;
  cost: number; flags: string[]; gap_ms: number; gap_cost: number; main: string | null;
}
export interface DetailSummary extends TimeCost {
  n: number; cancelled: number; cost: number; avg: number | null; median: number | null;
  gap_n: number; gap_ms: number; gap_cost: number;
}
export interface DetailFlag { flag: string; n: number; cost: number; share: number | null }
export interface AccountDetail {
  meta: { from: string; to: string; meal: Meal; notes: string[] };
  account_id: number; summary: DetailSummary; flags: DetailFlag[]; rows: DetailRow[]; total_rows: number;
}

const q = (from: string, to: string, meal: Meal) => `from=${from}&to=${to}&meal=${meal}`;
export const getOverview = (from: string, to: string, meal: Meal) =>
  http<Overview>(`/api/analysis/overview?${q(from, to, meal)}`);
export const getBreakdown = (dim: Dim, from: string, to: string, meal: Meal) =>
  http<Breakdown>(`/api/analysis/breakdown?dim=${dim}&${q(from, to, meal)}`);
export const getAccountDetail = (accountId: number, from: string, to: string, meal: Meal) =>
  http<AccountDetail>(`/api/analysis/account?account_id=${accountId}&${q(from, to, meal)}`);
