import { http, post } from "./client";

/* [P9-2] 신규 배송지 시뮬레이션 API — backend sim_routes (권한 simulation R, 저장 없음) · 판정 규칙 = SIMULATION_RULES.md */
export type SimKind = "all" | "period" | "weekday";
export type SimMeal = "lunch" | "dinner";
export type SimStatus = "ok" | "tight" | "conditional" | "far" | "none";
export type StopKey = string | number;

export interface GeoItem { road: string | null; jibun: string | null; lat: number; lng: number }
export interface GeoView { query: string; items: GeoItem[] }

export interface LateIgnored { mid: number; aid: number; name: string | null; n: number; late: number; target: string | null; slack_med: number }
export interface SimMeta {
  kind: SimKind; from: string; to: string; weekdays: number[]; meal: SimMeal; days: number; build_s: number;
  origin: [number, number] | null; late_ignored: LateIgnored[]; calc_s?: number; real?: RealMeta;
}
export interface SimRoute {
  mid: number; name: string; route_days: number; few: boolean; support: boolean; stops_med: number | null;
  finish_med: string | null; slack_med: number | null; slack_p10: number | null; cost_day: number | null;
  rev_day: number | null; ratio: number | null; cost_per_min: number | null; fuel_per_km: number | null;
}
export interface SimPoint { lat: number; lng: number; mid: number; name: string | null; n: number }
export interface BaseView { meta: SimMeta; routes: SimRoute[]; points: SimPoint[] }

export interface Criterion { key: string; label: string; first: number | null; second: number | null; tol: number }
export interface SimRow {
  mid: number; name: string; route_days: number; few: boolean; support: boolean; far: boolean; eligible: boolean;
  score: number | null; ok_share: number | null; safe_share: number | null; delta_med: number | null;
  delta_p25: number | null; delta_p75: number | null; after_med: number | null; late_med: number | null;
  dkm_med: number | null; add_cost: number | null; add_fuel: number | null; near_m: number | null; near_n: number | null;
  near_name: string | null; near_v?: number | null; near_basis?: string | null; far_m?: boolean; far_min?: boolean; fail_new: number | null; fail_down: number | null; blockers: Array<[string, number]> | null;
  ratio_before: number | null; ratio_after: number | null; new_ratio: number | null; d_total: number | null;
  sample?: SimSample; real?: number | null; same_addr?: boolean;
}
/* [P9-4c] 대표 날 배송 순서 · 실제 경로 반영 */
export type StepState = "origin" | "ok" | "new" | "late" | "base_late";
export interface RouteStep { no: number; name: string | null; lat: number; lng: number; eta: string | null; target: string | null; slack: number | null; new: boolean; state: StepState }
export interface SimSample { day: string; k: number; n_stops: number; delta: number | null; new_slack: number | null; eta: string | null; route?: RouteStep[] }
export interface RealMeta { on: boolean; calls: number; checked: number; note: string | null }
export interface SensCell { target: string; ok_share: number | null; safe_share: number | null }
export interface Sens { mid: number; name: string; by: SensCell[] }
export interface AdjShare { ok_share: number | null; safe_share: number | null; delta_med: number | null }
export interface AdjStop { key: StopKey; name: string | null; days: number; target: string | null; lat: number; lng: number }
export interface AdjRecv extends AdjShare { key: StopKey; name: string | null; mid: number; route: string }
export interface AdjustItem {
  kind: "move" | "reorder"; mid: number; route: string; stops: AdjStop[]; new: AdjShare & { n: number };
  recv: AdjRecv[]; safe_min: number | null; net_min: number | null; add_cost: number | null; base: AdjShare;
}
export interface AdjBlocker { key: StopKey; name: string | null; days: number; target: string | null; recv: number | null; recv_name: string | null; lat: number; lng: number }
export interface AdjustView { items: AdjustItem[]; note: string | null; blockers: AdjBlocker[]; alt_near?: number | null }
export interface EvalResult {
  id: string; name: string; lat: number; lng: number; target: string | null; weekdays: number[];
  criteria: Criterion[]; overall: number | null; fallback: number | null; reason: string | null; status: SimStatus;
  sens: Sens[] | null; sens_warn: string[] | null; adjust: AdjustView; rows: SimRow[];
}
export interface StepTop { mid: number; name: string; score: number | null; eligible: boolean; ok_share: number | null; safe_share: number | null; delta_med: number | null }
export interface Step {
  id: string; name: string; mid: number | null; route: string | null; order: number; reason?: string;
  delta_med?: number | null; ok_share?: number | null; eligible?: boolean; status?: SimStatus;
  solo?: number | null; solo_status?: SimStatus | null; changed?: boolean; top?: StepTop[];
}
export interface EvalView { meta: SimMeta; results: EvalResult[]; combined: Step[] | null }

export interface EvalCand { id: string; name: string; lat: number; lng: number; target: string | null; dwell: number | null; daily_revenue: number }
export interface EvalBody { kind: SimKind; from?: string; to?: string; weekdays?: number[]; meal: SimMeal; cands: EvalCand[]; real?: boolean }

export const geocode = (q: string) => http<GeoView>(`/api/simulation/geocode?q=${encodeURIComponent(q)}`);
export function getBase(kind: SimKind, from: string, to: string, weekdays: number[], meal: SimMeal) {
  const p = new URLSearchParams({ kind, meal });
  if (kind !== "all") { p.set("from", from); p.set("to", to); }
  if (kind === "weekday") p.set("weekdays", weekdays.join(","));
  return http<BaseView>(`/api/simulation/base?${p.toString()}`);
}
export const evaluate = (b: EvalBody) => post<EvalView>("/api/simulation/evaluate", b);

/* [P9-3] NAVER 길찾기 확인 — 신규 1곳 · 추천·기준별 1순위 최대 3노선 × 대표 날 2일 (호출 최대 6 · 같은 구간 6시간 재사용) */
export interface VerifyItem {
  day: string; k: number; prev_name: string | null; next_name: string | null; est_delta: number | null;
  real_delta: number | null; diff: number | null; est_fail: boolean; real_fail: boolean | null;
  newly: string[] | null; real_after: number | null; cached: boolean; error: string | null;
  tf?: number | null; tf_src?: string | null; base_now?: number | null;   // [P9-3c]
}
export interface VerifyRoute { mid: number; name: string; delta_med: number | null; ok_share: number | null; verdict: string; items: VerifyItem[] }
export interface VerifyView { meta: { kind: SimKind; from: string; to: string; days: number }; routes: VerifyRoute[]; calls: { new: number; today: number; cap: number } }
export interface VerifyBody { kind: SimKind; from?: string; to?: string; weekdays?: number[]; meal: SimMeal; cand: EvalCand; mids?: number[] }
export const verify = (b: VerifyBody) => post<VerifyView>("/api/simulation/verify", b);
