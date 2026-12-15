export type StatusState = "PREVIEW" | "LIVE" | "RESULT" | "NONE";

export interface DayTotals {
  stops: number;
  accounts: number;
  meals: number;
  lunch_meals: number;
  dinner_meals: number;
  web_qty: number;
  admin_qty: number;
  app_qty: number;
  app_converted_qty: number;
  app_pending_qty: number;
  refund_qty: number;
  gross_revenue: number;
  refund_amount: number;
  net_revenue: number;
  estimated_revenue: number;
  completed_stops: number;
  unassigned_stops: number;
  no_coord_stops: number;
  internal_stops: number;
  internal_meals: number;
  internal_gross: number;
  internal_refund: number;
  internal_net: number;
  cancel_stops?: number;   // [S3-P2f] 배송 취소
  cancel_meals?: number;
  cancel_loss?: number;
}

export interface DayWarnings {
  cancelled_orders?: number;
  cancelled_qty?: number;
  cancelled_stops?: number;
  cancelled_by_source?: Record<string, { orders: number; qty: number }>;
  unconverted_app_qty?: number;
  insufficient_records?: number | null;
  app_unmatched_address_qty?: number;
  app_unmapped_product_qty?: number;
  app_blocked_qty?: number;
  unplaced_lines?: number;
  unplaced_qty?: number;
  no_coord_stops?: number;
  delivery_cancel_stops?: number;   // [S3-P2f]
  delivery_cancel_loss?: number;
}

export interface InternalPlace {
  address_id: number | null;
  address_name?: string | null;
  manager_name?: string | null;
  meals: number;
  net_revenue: number;
  delivered: boolean;
}

export interface InternalView {
  enabled: boolean;
  stops: number;
  meals: number;
  gross_revenue: number;
  refund_amount: number;
  net_revenue: number;
  by_lineup: Record<string, { name: string; meal: string; qty: number; net_revenue: number }>;
  places: InternalPlace[];
}

export interface StatusResp {
  date: string;
  state: StatusState;
  incomplete: number;
  cutoff_at: string;
  now: string;
  progress: { completed: number; total: number; unassigned: number };
  estimate: null | {
    total: number;
    estimated_meals: number;
    estimated_accounts: number;
    estimated_net_revenue: number;
  };
  source?: string | null;
  mode?: string | null;
  cutoff_source?: string | null;
  estimated?: boolean;
  totals?: DayTotals | null;
  warnings?: DayWarnings | null;
  internal?: InternalView | null;
}

export interface StopLineup {
  name: string;
  qty: number;
  amount?: number | null;
  internal_qty?: number;
}

export interface LineupSummary {
  name: string;
  meal: "lunch" | "dinner" | string;
  qty: number;
  refund_qty: number;
  gross_revenue: number;
  refund_amount: number;
  net_revenue: number;
  internal_qty: number;
  internal_net: number;
}

export interface ManagerRow {
  manager_id: number | null;
  manager_name?: string | null;
  color?: string | null;
  stops: number;
  meals: number;
  accounts: number;
  net_revenue: number;
  gross_revenue: number;
  refund_amount: number;
  lunch_meals: number;
  dinner_meals: number;
  web_qty: number;
  admin_qty: number;
  app_qty: number;
  app_pending_qty: number;
  internal_stops: number;
  internal_meals: number;
  internal_net: number;
  cancel_stops?: number;   // [S3-P2f]
  cancel_loss?: number;
  lineups?: Record<string, StopLineup>;
}

export interface StopPoint {
  delivery_id: string;
  address_id: number | null;
  address_name?: string | null;
  detail_address?: string | null;
  latitude: number | null;
  longitude: number | null;
  has_coord?: boolean;
  delivery_hour_raw?: string | null;
  delivery_time?: string | null;
  manager_id?: number | null;
  manager_name?: string | null;
  manager_color?: string | null;
  delivered_at?: string | null;
  seq?: number | null;
  accounts: number;
  meals: number;
  lunch_meals: number;
  dinner_meals: number;
  app_qty: number;
  app_pending_qty: number;
  net_revenue: number;
  is_internal: boolean;
  meal?: "lunch" | "dinner" | string;   // [D2-c] 배송 건 식사 (11/29 이전·혼합 배송 = lunch)
  cancelled?: boolean;     // [S3-P2f] 배송 취소
  cancel_loss?: number;  
  internal_meals: number;
  internal_net: number;
  lineups: Record<string, StopLineup>;
}

export interface LineupMeta {
  id: string;
  meal: "lunch" | "dinner" | string;
  label: string;
  group?: string;          // [D2-c12] 라인업 묶음 (gajung/fresh/light/pilot)
  group_label?: string;  
}

export interface DeliveryResp {
  date: string;
  source: string;
  mode?: string | null;
  estimated?: boolean;
  cutoff_at?: string | null;
  summary: DayTotals & { total_qty?: number; unconfirmed_stops?: number; unconfirmed_qty?: number };
  managers: ManagerRow[];
  unassigned?: { stops: number };
  stops: StopPoint[];
  by_lineup?: Record<string, LineupSummary>;
  lineup_meta?: LineupMeta[]  
  managers_by_meal?: Partial<Record<"lunch" | "dinner", ManagerRow[]>>;   // [D2-c11] 배송 건 식사별
  warnings?: DayWarnings;
  internal?: InternalView;
}

export interface RouteSummary {
  dinner_completed_path?: Array<{ lat: number; lng: number }>;   // [D2-c4] 전체 탭: 석식 실선·점선 (중식과 따로 그림)
  dinner_remaining_path?: Array<{ lat: number; lng: number }>;
  manager_id: number;
  manager_name?: string | null;
  manager_color?: string | null;
  mode: "preview" | "live" | "result";
  completed_path: Array<{ lat: number; lng: number }>;
  remaining_path: Array<{ lat: number; lng: number }>;
  distance_m: number;
  duration_ms: number;
  completed_stops: number;
  remaining_stops: number;
  toll_fare: number;
  fuel_price_naver: number;
  fuel_price_opinet?: number | null;
  origin_name?: string | null;
  origin_latitude?: number | null;
  origin_longitude?: number | null;
  source: "cache" | "naver" | "pending" | "unavailable";
  completed_stop_ids?: Array<string | number>;
  remaining_stop_ids?: Array<string | number>;
  payload?: Record<string, unknown>;
  status?: string;
  depart_at?: string | null;   // [P8-0b-3]
}

export interface AllRoutesResp {
  date: string;
  state: "PREVIEW" | "LIVE" | "RESULT" | "NONE";
  source: "delivery" | "orders_estimate";
  routes: RouteSummary[];
}

export type CrudOp = "R" | "C" | "U" | "D";
export type Grants = Record<string, Partial<Record<CrudOp, boolean>>>;

export interface MeResp {
  email: string;
  is_super?: boolean;        // 시스템 마스터
  grants?: Grants | null;    // 화면키별 C/R/U/D (백엔드 PAGE_KEYS 기준)
}

/* S3-P2d-2b-2 실제 경로(route_legs, 실선) · 남은 경로 미리보기(점선) — 좌표는 NAVER 형식 [경도, 위도] */
export type LngLat = [number, number];

export interface RouteLeg {
  seq: number;
  status: "ok" | "same" | "unreachable";
  distance_m: number;
  duration_ms: number;
  stop_ids: string[];
  delivered_at?: string | null;
  path: LngLat[];
}

export interface RoutePreview {
  manager_id: number;
  sig: string;
  stops: number;
  path: LngLat[];
  distance_m: number;
  duration_ms: number;
  calls: number;
  skipped: number;
  cached: boolean;
  calc_at?: string;
}

export interface ManagerLegs {
  manager_id: number;
  legs: RouteLeg[];
  distance_m: number;
  duration_ms: number;
  fuel_price_naver: number;
  stops: number;
  unreachable: number;
  remaining_stops: number;
  preview_sig: string | null;
  preview: RoutePreview | null;
  preview_stale: boolean;
  control?: RouteControl;
  depart?: Depart | null;   // [P8-0b-3] 첫 출발 (식사 탭이면 그 회차)  
}

export interface RouteLegsResp {
  date: string;
  origin: { lat: number; lng: number };
  enabled: boolean;
  calls_today: number;
  daily_limit: number;
  stall_min: number;
  eta_every_min: number;
  dwell_manual_min: number | null;   // [S3-P2d-5c]
  excludes: ControlExclude[];  
  managers: ManagerLegs[];
}

export interface PreviewAllStatus {
  status: "idle" | "running" | "done";
  total?: number;
  done?: number;
  calls?: number;
  failed?: Array<{ manager_id: number; error: string | null }>;
}

/* S3-P2d-4b 노선 관제 (legs_view.control) — 배송지별 희망 시각 대비 */
export interface ControlStop {
  id: string;
  name: string;
  seq: number | null;
  address_id?: number | null; // S3-P2d-5 관제 제외 기준  
  target_at: string | null;
  eta?: string | null;        // 남은 곳: 예상 도착
  done_at?: string | null;    // 완료한 곳: 완료 시각
  delay_min: number | null;   // 희망 대비 분 (+ 지연, 0 정시, − 여유), 희망 시각 없으면 null
  skipped?: boolean;
  dwell_min?: number | null;  // [S3-P2d-5c] 완료한 곳: 추정 정차(분), 첫 곳은 null
}

export interface RouteControl {
  state: "done" | "ok" | "late" | "stalled" | "wait" | "before" | "incomplete";
  done: number;
  remaining: number;
  remaining_m: number;
  remaining_drive_ms: number;
  finish_at: string | null;
  next_eta: string | null;
  behind_min: number | null;
  stops: ControlStop[];
  done_stops: ControlStop[];
  excluded: ControlStop[];    // S3-P2d-5 관제 제외 배송지 (이 노선)  
  cancelled?: ControlStop[];  // [S3-P2f] 배송 취소 (관제 제외, 상세에만 표시)  
  late: ControlStop[];
  max_delay_min: number;
  no_time: string[];
  late_done: number;
  uncalc_n: number;
  skipped_n: number;
  last_at: string | null;
  idle_min: number | null;
  dwell_min: number;          // 예상에 쓴 곳당 정차(분)
  dwell_auto_min: number;     // [S3-P2d-5c] 오늘 완료 간격 중앙값(분)
  dwell_manual: boolean;      // 화면에서 임의 설정한 값으로 계산했는지
  calc_at: string | null;
}


/* S3-P2d-5 관제 제외 배송지 (지도에는 그대로, 관제에서만 뺌) */
export interface ControlExclude {
  id: number;
  address_id: number;
  label: string | null;
  memo: string | null;
  created_by: string | null;
  created_at: string | null;
}

/* [P8-0b-3] 첫 출발 = 첫 배송지 완료 - 출발지->첫 배송지 NAVER 운전 시간 */
export interface Depart {
  at: string | null;
  first_done: string | null;
  drive_min: number;
  basis: "ok" | "same" | "not_origin" | "unreachable";
}
