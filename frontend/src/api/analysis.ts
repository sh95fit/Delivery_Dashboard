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
  stops: number; stops_raw?: number; meals: number; unit_total: number | null; unit_normal: number | null; unit_direct: number | null;
  cost_per_meal: number | null; meals_cancelled?: number; internal_cost: number; internal_n: number;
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
export interface Overview { meta: AnalysisMeta; cards: AnalysisCards; kinds: Kind[]; series: DayPoint[]; special: Special; est?: EstView | null; basis?: BasisView | null }
export interface RankRow {
  key: number; name: string | null; net_revenue: number; stops: number;
  direct: number; ops: number; exc: number; internal_cost: number; dist_m: number; drive_ms: number; fuel: number; charge: number;
  kinds: Kind[]; cost: number; contribution: number; cost_rate: number | null;
  contribution_direct: number; cost_rate_direct: number | null;
  unit_total: number | null; unit_direct: number | null; dist_km: number; drive_min: number;
  // [P8-a-10 · 12 · 13] stops = 실제로 간 횟수(통합) · raw_stops = 통합 전 · unit_n = 단가 분모(실제 방문 횟수)
  // equiv_n = 공유 주소 중복 없는 방문 수(합계 줄) · meals = 식수(취소 제외, 1식당 단가 분모)
  raw_stops?: number; unit_n?: number; equiv_n?: number; meals?: number; merged?: number; shared?: number; adj?: number; places?: Place[]; est?: number;
  // [P8-b-1e-3] unrec = 석식 노선 미기록 줄 · pin = 고정 줄(조정) · moved_net = 석식 이동 · dinner_est·judge = 고객사 석식 추정·판정
  unrec?: boolean; pin?: string; orig_net?: number; orig_rate?: number | null; moved_net?: number; moved_meals?: number; dinner_est?: number; judge?: Judge;
  dadd?: number;   // [P8-b-1e-4a] 석식 귀속 추정 반영분 (조정 줄 = 음수, 합 0)
}
/* [P8-a-10] 배송지 트리 — 도로명 주소 묶음 → 층별 배송지(members) · 날짜별 통합 건(day_rows) */
export interface PlaceMember { name: string; account: string; own: boolean; n: number; meals: number; direct: number }
export interface PlacePartner { account: string; own: boolean; pct: number }
export interface PlaceDay {
  date: string; meal: string | null; manager: string | null; names: string[]; n: number;
  group_direct: number; direct: number; share: number | null;
}
export interface Place {
  place: string; street: string; visits: number; equiv: number; raw: number; merged: number; shared: number;
  days: number; net_revenue: number; direct: number; ops: number; unit_direct: number | null; unit_full: number | null;
  how: string | null;
  members: PlaceMember[]; partners: PlacePartner[]; day_rows: PlaceDay[]; day_total: number;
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

/* [P8-a-20] 산출 상세 — /analysis/explain (금액 = 분석 화면 그대로 · 전체 식사 기준) */
export interface ExplainMatrixRow { kind: string; label: string; group: "direct" | "ops" | "exc"; n: number; time: number; est: number; vehicle: number; fuel: number; incentive: number; cost: number; gap: number }
export interface ExplainCap { date: string; key: number; name: string; direct: number; limit: number; ops_before: number; kept: number; over: number }
export interface ExplainGap { month: string; level: string; kind: string; amount: number; pct: number | null; msg: string }
export interface ExplainRecent { from: string; to: string; days: Array<{ date: string; cost: number }>; cost: number; net_revenue: number | null; cost_rate: number | null }
export interface ExplainReclass { from: string; from_label: string; to: string; to_label: string; shift: boolean; n: number; days: number; cost: number }   // [P8-a-21]
export interface ExplainData {
  meta: { from: string; to: string; asked_from: string; asked_to: string; last: string; cap: number; notes: string[] };
  summary: { cost: number; direct: number; ops: number; exc: number; ops_unalloc: number; moved: number };
  matrix: ExplainMatrixRow[];
  moved: Array<{ kind: string; label: string; cost: number }>;
  kinds: Kind[];
  caps: ExplainCap[];
  unalloc: Array<{ key: number; name: string; cost: number; kinds: Array<{ kind: string; label: string; cost: number }> }>;
  no_delivery: Array<{ key: number; name: string; days: number; cost: number; est: number }>;
  gaps: ExplainGap[];
  recent: ExplainRecent | null;
  excluded: { fuel_proxy: number; fuel_plan: number };
  reclass: ExplainReclass[];   // [P8-a-21] 백업 관리자 대기·결원(유급) 재분류
  checks: Array<{ name: string; left: number; right: number; diff: number }>;
}
export const getExplain = (from: string, to: string) =>
  http<ExplainData>(`/api/analysis/explain?from=${from}&to=${to}`);

/* [P8-a-22] 유류비 추정(마감 후 미추적)·예상(마감 전) — 물류비 합계 밖 참고 금액 */
export interface EstBasis { key: number; name: string | null; days: number; proxy: number; plan: number; km: number; per_km: number | null }
export interface EstView {
  total: number; proxy: number; plan: number; by_day: Record<string, number>;
  internal: number; common: number; acc_sum: number; mgr_diff: number; basis: EstBasis[];
}

/* [P8-b-1e-3] 2026-11-29 이전 석식 복원 · 판정 (backend analysis_basis) */
export interface Judge { state: "ok" | "note" | "hold"; ratio: number | null; amount: number; label?: string; reason?: string }
export interface BasisMonth {
  month: string; cost: number; uncertain: number; dinner_est: number; leak: number;
  ledger_est: { labor_est: number; ot_expected: number; fuel_est: number; fuel_proxy: number };
  checks: Array<{ key: string; label: string; ok: boolean }>;
  state: "hold" | "provisional" | "internal" | "fixed"; label: string; judge: Judge; failed: string[];
  unrec_net: number; net: number; attr: { state: "ok" | "note" | "hold"; label: string; cost: Judge; rev: Judge };   // [P8-b-1e-4a]
}
export interface BasisView {
  legacy: boolean; until: string; unrec_net: number; est_total: number;
  kinds: Array<{ kind: string; label: string; n: number; net: number; accounts: number }>;
  est: Array<{ account_id: number; days: number; unit: number; amount: number; sampled: boolean; by_month: Record<string, number> }>;
  months: BasisMonth[]; judge_ratio: number; judge_amount: number;
}

/* [P8-b-2] 매출·비용 지도 — /analysis/map (금액 = 고객사 순위 '공통비 포함' 기준 · 예외 비용·직원식 제외) */
export interface MapAccount { key: number; name: string; rev: number; cost: number; n: number }
export interface MapPoint {
  address_id: number; name: string | null; gu: string | null; lat: number | null; lng: number | null;
  rev: number; direct: number; common: number; est: number; cost: number; ratio: number | null; mul: number | null; band: number | null;
  excess: number; n: number; per_day: number | null; dist_m: number; km_per: number | null;
  route: number | null; route_name?: string | null; routes: Array<[number, number]>; accounts: MapAccount[];
  type: string; reasons: string[]; why: MapWhy; visit_days?: number;   // [P8-b-2c]
}
/* [P8-b-2c] 지도 해석 (backend analysis_map_insight) */
export interface MapWhy {
  cost: number; direct: number; common: number; other: number; rev: number;
  per: { rev: number | null; cost: number | null; km: number | null; dwell: number | null; visit_rate: number | null; visit_days: number };
}
export interface MapType { key: string; label: string; desc: string; n: number; rev: number; cost: number; excess: number }
export interface MapBase {
  n: number; days: number; avg_ratio: number | null; rev_per: number | null; cost_per: number | null; direct_per: number | null;
  common_per: number | null; other_per: number | null; km_med: number | null; km_q: number | null; dwell_med: number | null;
  dwell_q: number | null; rev_med: number | null; rev_q: number | null; rare: number; high: number; good: number;
}
export interface MapGu {
  gu: string; rev: number; cost: number; n: number; addr: number; excess: number; ratio: number | null; mul: number | null;
  band: number | null; per_day: number | null; km_per: number | null; types: Record<string, number>;
  top: Array<{ address_id: number; name: string | null; excess: number; type: string | null; mul: number | null }>;
  mgrs: Array<{ key: number; name: string; n: number; share: number | null }>;
}
export interface MapCellM {
  key: string; label: string; bounds: [number, number, number, number]; dist_km: number; gu: string[]; addr: number;
  rev: number; cost: number; n: number; mul: number | null; band: number | null; excess: number; per_day: number | null;
  km_per: number | null; types: Record<string, number>; top: { address_id: number; name: string | null; excess: number } | null;
}
export interface MapRoute {
  key: number; name: string; rev: number; cost: number; est: number; n: number; addr: number; per_day: number | null; km_per: number | null;
  mul: number | null; band: number | null; excess: number; hull: Array<[number, number]>;
  core?: Array<[number, number]>; center?: [number, number] | null; outside?: number;   // [P8-b-2i] 핵심 영역 (방문 90%)
  // [P8-b-2j-4] 500m 칸 묶음 영역 — cells = [i, j, 방문, 핵심 1/0, 배송지 수] · edges = 바깥 테두리 · cell_deg = 칸 크기(도)
  cells?: Array<[number, number, number, number, number]>; edges?: Array<Array<[number, number]>>;
  cell_outside?: number; cell_out_share?: number; cell_deg?: [number, number];
  // [P8-b-2j-6] 둥근 영역 고리 · 면적 · 영역 밖 · 겹침 [상대 노선, km², 내 영역 중 %]
  blob?: Array<Array<[number, number]>>; blob_km2?: number; blob_outside?: number; blob_out_share?: number; overlap?: Array<[number, number, number, (number | null)?]>;
  // [P8-b-2j-7] 노선 성격 — main 담당 · support 대신·임시 운행 · few 운행 적음 / 다른 노선 담당 배송지 방문 % / 운행일
  kind?: "main" | "support" | "few"; other_share?: number | null; run_days?: number | null;
}
/* [P8-b-2g-2] 데이터 대사 — 배송 건 전체 = 지도 반영 + 제외 사유 (금액: 직원식 = 직원식 매출, 취소 = 취소 손실) */
export interface MapReconRow { n: number; meals: number; net: number }
export interface MapRecon { map: MapReconRow; unlinked: MapReconRow; internal: MapReconRow; cancelled: MapReconRow; no_addr: MapReconRow; visits: number }
export interface MapWhole { total: number | null; share: number; exc: number; internal: number; ops_unalloc: number; off_map: number; ratio: number | null }   // [P8-b-2a-1]
export interface MapView {
  meta: AnalysisMeta & { est: boolean };
  bands: number[]; band_rows: Array<{ band: number; label: string; n: number; rev: number; excess: number }>;
  summary: {
    rev: number; rev_total: number; off_map_rev: number; cost: number; est: number; avg_ratio: number | null; points: number; days: number;
    n: number; unmapped_cost: number; est_unplaced: number; zero_rev: { n: number; cost: number }; unrec_rev: number; unlinked_rev?: number; whole?: MapWhole;
  };
  points: MapPoint[]; routes: MapRoute[];
  types: MapType[]; base: MapBase; gu: MapGu[]; origin: { lat: number; lng: number } | null; grid_m: Record<string, MapCellM[]>;   // [P8-b-2c]
  recon?: MapRecon;   // [P8-b-2g-2]
  gu_stats?: Record<string, { meals: number; accounts: number }>;   // [P8-b-2d] 권역 현황
  checks: { total?: number; gu?: number; grid?: number; off_map?: number; meals?: number; route_rev: number; cost: number; est: number };
}
export const getMap = (from: string, to: string, meal: Meal, est: boolean) =>
  http<MapView>(`/api/analysis/map?${q(from, to, meal)}&est=${est}`);

/* [P8-b-2d] 노선 일자별 경로·비용 순위 (backend analysis_route) */
export interface RouteReason { key: string; text: string }
/* [P8-b-2e] 지표별 순위 · 같은 달 비교 · 비용 구성 */
export type RouteMetric = "per_stop" | "cost" | "ratio";
export interface RouteRank { rank: number | null; band: number | null; value: number | null; high: boolean; reasons: RouteReason[] }
export type RouteParts = Record<"labor" | "incentive" | "extras" | "car" | "other", number>;
export interface RouteDay {
  date: string; wd: number; month: string; cost: number; extras: number; stops: number; addr: number; rev: number; ratio: number | null;
  km: number | null; km_per: number | null; per_stop: number | null; rank: number | null; band: number | null; high: boolean;
  no_delivery: boolean; few?: boolean; few_limit?: number; skip: "no_delivery" | "no_cost" | null; parts: RouteParts; by: Record<RouteMetric, RouteRank>;
  rare: Array<{ address_id: number; name: string | null; visits: number; km: number | null }>; reasons: RouteReason[]; line: Array<[number, number]>;
  road?: Array<[number, number]>; road_cov?: { n: number; road: number };   // [P8-b-2f] 실제 도로 경로 (줄임)
}
export interface RouteStop {
  order: number | null; stop_key: string; address_id: number | null; name: string | null;
  lat: number | null; lng: number | null; meal: string | null; rev: number; rare: boolean; visits?: number | null;
}
export interface RouteBase {
  n: number; n_work: number; cost: number | null; stops: number | null; km: number | null; km_per: number | null; extras: number | null;
  rev: number | null; per_stop: number | null; ratio: number | null; parts: Record<string, number | null>; p80?: Record<string, number | null>;
}
export interface RouteView {
  manager: number; name: string | null; from: string; to: string; origin: { lat: number; lng: number } | null;
  days: RouteDay[]; base: RouteBase; months: Record<string, RouteBase>;
  wd: Array<{ wd: number; label: string; n: number; avg: number; per_stop: number | null; ratio: number | null }>;
  spread: Record<RouteMetric, number | null>; flat: Record<RouteMetric, boolean>; min_gap: number; rare_max: number;
  no_delivery: { n: number; cost: number; dates: string[] }; no_cost: { n: number; dates: string[] };
  few?: { n: number; cost: number; dates: string[]; share: number; min: number };   // [P8-b-2f] 소량 배송일
  part_labels: Record<string, string>;
  rev_basis?: "lines" | "saved";   // [P8-b-2g-3] 순매출 기준
  detail: { date: string; path: Array<[number, number]>; stops: RouteStop[];
    segs?: Array<{ road: boolean; path: Array<[number, number]> }>; cov?: { n: number; road: number } } | null;
}
export const getRoute = (from: string, to: string, manager: number, day?: string) =>
  http<RouteView>(`/api/analysis/route?from=${from}&to=${to}&manager=${manager}${day ? `&day=${day}` : ""}`);
/* [P8-b-2i] 선택 일자 저장 도로 경로 (구간별 · 단순화 · 최대 10일) */
export interface DayPath { segs: Array<{ road: boolean; path: Array<[number, number]> }>; cov: { n: number; road: number } }
export const getRoutePaths = (from: string, to: string, manager: number, days: string[]) =>
  http<{ manager: number; paths: Record<string, DayPath> }>(`/api/analysis/route?from=${from}&to=${to}&manager=${manager}&paths=${days.join(",")}`);
/* [P8-b-2j-8] 노선 영역 = 저장 도로 경로 기반 (출발 이동 구간 제외 · 자주 다닌 길) · color = 붙은 노선끼리 다른 번호 */
export interface RouteArea {
  key: number; rings: Array<Array<[number, number]>>; km2: number; label: [number, number] | null; color: number | null;
  run_days: number; need_days: number; overlap: Array<[number, number, number]>;
}
export interface RouteAreasView {
  meta: { from: string; to: string; legs: number; dep_legs: number; origin: boolean; share: number; min_days: number; grow_m: number; shrink_m: number; read_s: number; calc_s: number; support?: number[]; simplify_m?: number; hole_fill?: number; finish_s?: number };
  routes: RouteArea[];
}
export const getRouteAreas = (from: string, to: string, olat?: number | null, olng?: number | null, support: number[] = []) =>   // [P8-b-2j-9] support = 대신·임시 노선 (색·이름표 순서 뒤로)
  http<RouteAreasView>(`/api/analysis/route-areas?from=${from}&to=${to}${olat != null && olng != null ? `&olat=${olat}&olng=${olng}` : ""}${support.length ? `&support=${support.join(",")}` : ""}`);
