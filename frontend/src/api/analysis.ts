import { http } from "./client";

/* [P8-a-1 · P8-a-4] 매출·비용 분석 API — backend analysis_service (권한 analysis R)
 * 용어: direct = 배송 직접비 · ops = 운영 공통비 · exc = 예외 비용 (features/analysis/terms.tsx) */
export type Meal = "all" | "lunch" | "dinner";
export type Dim = "manager" | "account" | "region";

export interface AnalysisMeta {
  from: string; to: string; meal: Meal; notes: string[]; analysis_from: string;
  pending?: unknown; failed?: unknown;
}
export interface AnalysisCards {
  net_revenue: number; cost: number; cost_rate: number | null; contribution: number;
  direct: number; ops: number; exc: number; direct_rate: number | null; contribution_direct: number;
  stops: number; meals: number; unit_total: number | null; unit_normal: number | null; unit_direct: number | null;
  cost_per_meal: number | null; internal_cost: number; internal_n: number;
  dist_km: number; drive_min: number; fuel: number; charge: number; oil: number; cost_per_km: number | null;
  no_meal: number | null; ops_unalloc: number; alloc_gap: number | null;
}
export interface Kind { kind: string; label: string; group: "ops" | "exc"; cost: number; n?: number; ms?: number }
export interface DayPoint {
  date: string; weekday: number; open: boolean;   // weekday: 월=0 … 일=6 (Python)
  net_revenue: number; cost: number; contribution: number; cost_rate: number | null;
}
export interface SpecialCell { n: number; net: number; cost: number; avg_net: number | null; avg_cost: number | null; contribution: number; rate: number | null }
export interface SpecialRow { kind: string; label: string; total: SpecialCell; cells: Array<SpecialCell & { col: string; label: string }> }
export interface Special { rows: SpecialRow[]; total: SpecialCell }
export interface Overview { meta: AnalysisMeta; cards: AnalysisCards; kinds: Kind[]; series: DayPoint[]; special: Special }
export interface RankRow {
  key: number; name: string | null; net_revenue: number; stops: number;
  direct: number; ops: number; exc: number; internal_cost: number; dist_m: number; drive_ms: number; fuel: number; charge: number;
  kinds: Kind[]; cost: number; contribution: number; cost_rate: number | null;
  contribution_direct: number; cost_rate_direct: number | null;
  unit_total: number | null; unit_direct: number | null; dist_km: number; drive_min: number;
}
export interface Breakdown { meta: AnalysisMeta; dim: Dim; rows: RankRow[] }

export interface DayBasis {
  day_cost: number; direct_day: number; ops_day: number; no_route: boolean;
  time_cost: number; time_min: number; time_per_min: number | null;
  veh_cost: number; veh_min: number; veh_per_min: number | null;
  fuel_cost: number; dist_km: number; fuel_per_km: number | null;
  inc_cost: number; live_n: number; inc_per_stop: number | null;
}
interface TimeCost {
  time_cost: number; veh_cost: number; fuel_cost: number; inc_cost: number;
  drive_ms: number; dwell_ms: number; extra_ms: number; entry_ms: number; dist_m: number; entry_m: number;
}
export interface DetailRow extends TimeCost {
  work_date: string; manager_key: number; manager_name: string | null; address_name: string | null;
  meal: string | null; meals: number; cluster_size: number | null; cost: number; ops_share: number; cost_full: number;
  flags: string[]; gap_ms: number; gap_cost: number; main: string | null; basis: DayBasis | null;
  stop_key: string | null; prev_name: string | null; plan_ms: number; over_ms: number; actual_ms: number | null; no_measure: string | null;
}
export interface DetailSummary extends TimeCost {
  n: number; cancelled: number; cost: number; ops: number; full: number;
  avg: number | null; median: number | null; avg_full: number | null; gap_n: number; gap_ms: number; gap_cost: number;
  over10_n: number; over30_n: number; measured_n: number;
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
