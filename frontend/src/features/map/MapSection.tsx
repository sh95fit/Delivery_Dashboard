import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent } from "react";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import ErrorBox from "@/components/ui/ErrorBox";
import type { RouteSummary, StatusState, StopPoint } from "@/api/types";
import { num, won } from "@/lib/format";
import { arrowPoints, metersPerPixel, offsetPath } from "./routeGeom";
import { buildStopOrder, byId, phaseOf, stopNo } from "./stopOrder";

const DEFAULT_CENTER = { lat: 37.5665, lng: 126.978 };
const FIT_MARGIN = { top: 56, right: 56, bottom: 56, left: 56 };
const FALLBACK_COLOR = "#2563eb";
const UNASSIGNED_COLOR = "#6b7280";
const DIM_LINE = "#9ca3af";
const LIST_KEY = "ll.map.list";
const OFFSET_PX = 3;        // [S3-P2d-2c] 경로선을 진행 방향 오른쪽으로 띄우는 폭(화면 px)
const ARROW_GAP_PX = 90;    // 선택 노선 화살표 간격(화면 px)
const MAX_ARROWS = 300;     // 선 하나당 화살표 최대 개수
const DN_STRIPE = "#ffffff";   // [D2-c10] 석식 경로 = 같은 굵기 선 + 가운데 가는 흰 줄 (점심보다 두드러지지 않게 구분만)
declare global {
  interface Window {
    naver?: any;
  }
}

type Phase = "preview" | "live" | "result";
type Pt = { lat: number; lng: number };
type StopGroup = { key: string; latitude: number; longitude: number; items: StopPoint[] };
type Entry = { marker: any; group: StopGroup };
type Row = {
  id: number; name: string; color: string; stops: number; done: number; meals: number; dinner: number;
  km: number; min: number; hasLine: boolean; hasOrder: boolean;
  depart: string | null; last: number; lastL: number;   // [P8-a-22b]
  lastD: number; departL: string | null; departD: string | null;   // [P8-a-22g] 석식 마지막 완료 · 식사별 출발 (전체 탭)
};
type SortKey = "name" | "todo" | "stops";

const NO_RULE: Record<Phase, string> = {
  preview: "숫자 = 예상 순서 (최근 배송 순서, 없으면 희망시간)",
  live: "숫자 = 완료 순서 → 미완료(빨간 테두리)는 배송 순서대로 이어서 · 완료되면 다시 매김",
  result: "숫자 = 실제 도착 순서 (완료 시각 기준)",
};

type Props = {
  stops: StopPoint[];
  /** 전체 노선 (선택 노선만 거르지 말 것 — 흐림 처리·번호 계산에 전체가 필요) */
  routes: RouteSummary[];
  state?: StatusState;
  selectedManagerId: number | null;
  onSelectManager?: (managerId: number | null) => void;
  /** 날짜/선택 노선이 바뀔 때만 바뀌는 키. 바뀌면 화면을 자동으로 맞춘다 (폴링 갱신 때는 유지) */
  autoFitKey: string;
  loading?: boolean;
  routesLoading?: boolean;
  /** [S3-P2d-5b] 관제 → 지도: 이 배송지(delivery_id) 마커로 이동. n은 같은 곳을 다시 눌러도 다시 실행하기 위한 번호 */
  focusStop?: { id: string; n: number } | null;
  /** [D2-c4] 대시보드 식사 탭 (all = 전체) */
  mealTab?: "all" | "lunch" | "dinner";
};

/* ---------- 유틸 ---------- */
const esc = (v: unknown) =>
  String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

const safeColor = (c?: string | null) => (c && /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : FALLBACK_COLOR);
const okPt = (p: any): p is Pt => Boolean(p) && Number.isFinite(p.lat) && Number.isFinite(p.lng);
const isPreviewStop = (s: StopPoint) => String(s.delivery_id).startsWith("preview-");
const isDinner = (s: StopPoint) => s.meal === "dinner";   // [D2-c]
const hasLine = (r?: RouteSummary) =>
  Boolean(r) && [r!.completed_path, r!.remaining_path, r!.dinner_completed_path, r!.dinner_remaining_path]
    .some((p) => (p?.length ?? 0) >= 2);   // [D2-c4] 석식 선 포함

const hhmm = (iso?: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Seoul" });
};

const fmtMin = (m: number) => {
  const r = Math.round(m);
  return r >= 60 ? `${Math.floor(r / 60)}시간 ${r % 60}분` : `${r}분`;
};

/** [P8-a-22d] 소요 = 출발 → 마지막 배송지 완료. 출발 = 첫 배송지 완료 − 출발지→첫 배송지 NAVER 운전 시간 (route_legs 첫 구간)
 *  전체 = 그날 첫 출발 → 석식까지 마지막 완료 (중식~석식 공백 포함) · 중식 = 첫 출발 → 중식 마지막 완료
 *  석식 = 석식 출발(석식 첫 구간 역산) → 석식 마지막 완료. 탭별 배송지·출발은 DashboardPage(pickMeal)가 넘김 */
const SPAN_TIP: Record<string, string> = {
  all: "총 소요 = 첫 출발(첫 배송지 완료 − 출발지→첫 배송지 운전 시간) → 마지막 배송지 완료 (석식이 있으면 석식 마지막까지 · 중식~석식 사이 공백 포함)",
  lunch: "중식 소요 = 첫 출발(역산) → 중식 마지막 배송지 완료",
  dinner: "석식 소요 = 석식 출발(석식 첫 배송지 완료 − 출발지→첫 배송지 운전 시간) → 석식 마지막 배송지 완료",
};
const SPAN_LBL: Record<string, string> = { all: "총", lunch: "중식", dinner: "석식" };
/** [P8-a-22e] 시간 줄 글 — 전체 탭 석식 있음: "07:09 출발 → 중식 11:53 → 석식 14:25" / 그 외: "07:09 출발 → 12:43 완료"
 *  석식 완료가 아직 없으면 "석식 전" (중식 끝 시각에 석식 라벨이 붙지 않게) */
/** [P8-a-22g] 운전 시간 짧게: 80 → "1h 20′", 45 → "45′" */
const fmtShort = (m: number) => {
  const r = Math.round(m);
  return r >= 60 ? `${Math.floor(r / 60)}h ${String(r % 60).padStart(2, "0")}′` : `${r}′`;
};
/** [P8-a-22g] 시간 흐름 줄 — 전체 탭 석식 있음: ["중식 07:09 → 11:53", "석식 13:16 → 14:25"] (석식 시작 전 "석식 대기")
 *  그 외: ["07:16 출발 → 12:43 완료"] (진행 중이면 "완료" 없이 지금까지 마지막 완료 시각) */
function flowLines(r: Row, tab: string): string[] {
  if (!r.depart) return [];
  const at = (ms: number) => (ms ? hhmm(new Date(ms).toISOString()) : "-");
  if (tab === "all" && r.dinner > 0) {
    const out: string[] = [];
    if (r.departL || r.lastL) out.push(`중식 ${hhmm(r.departL ?? r.depart)} → ${at(r.lastL)}`);
    out.push(r.departD ? `석식 ${hhmm(r.departD)} → ${at(r.lastD)}` : "석식 대기");
    return out;
  }
  return [`${hhmm(r.depart)} 출발${r.last ? ` → ${at(r.last)}${r.done >= r.stops ? " 완료" : ""}` : ""}`];
}
function spanText(r: Row, tab: string): string {
  return flowLines(r, tab).join(" · ");
}
function spanMin(r: { depart: string | null; last: number; lastL: number; dinner: number }, _tab: string): number {
  if (!r.depart) return 0;
  const end = r.last;
  const d = Date.parse(r.depart);
  return end && Number.isFinite(d) && end > d ? (end - d) / 60000 : 0;
}

export function loadNaverMaps(): Promise<void> {   // [P8-b-2] 분석 지도에서 재사용
  return new Promise((resolve, reject) => {
    if (window.naver?.maps) return resolve();
    const existing = document.getElementById("naver-maps-script") as HTMLScriptElement | null;
    if (existing) {
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () => reject(new Error("NAVER Maps 스크립트 로드 실패")));
      return;
    }
    const clientId = import.meta.env.VITE_NAVER_MAP_CLIENT_ID;
    if (!clientId) return reject(new Error("VITE_NAVER_MAP_CLIENT_ID가 없습니다"));
    const script = document.createElement("script");
    script.id = "naver-maps-script";
    script.src = `https://oapi.map.naver.com/openapi/v3/maps.js?ncpKeyId=${clientId}`;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("NAVER Maps 스크립트 로드 실패"));
    document.head.appendChild(script);
  });
}

const visibleItems = (g: StopGroup, sel: number | null) =>
  sel == null ? g.items : g.items.filter((x) => x.manager_id === sel);

function groupNos(g: StopGroup, order: Map<string, number>, sel: number | null) {
  const set = new Set<number>();
  for (const it of visibleItems(g, sel)) {
    const n = stopNo(it, order);
    if (n != null) set.add(n);
  }
  return [...set].sort((a, b) => a - b);
}

/** [5] → "5", [5,6,7] → "5-7", [5,9] → "5,9", [3,5,9] → "3,5…" */
function noLabel(nums: number[]) {
  if (nums.length === 0) return "";
  if (nums.length === 1) return String(nums[0]);
  const consecutive = nums.every((n, i) => i === 0 || n === nums[i - 1] + 1);
  if (consecutive) return `${nums[0]}-${nums[nums.length - 1]}`;
  return nums.length === 2 ? `${nums[0]},${nums[1]}` : `${nums[0]},${nums[1]}…`;
}

function groupColor(g: StopGroup, sel: number | null) {
  const pick = (sel != null && g.items.find((x) => x.manager_id === sel)) || g.items[0];
  if (!pick || pick.manager_id == null) return UNASSIGNED_COLOR;
  return safeColor(pick.manager_color);
}

/** 같은 건물·바로 옆(15m 이내)은 한 마커로. 좌표가 몇 m 다른 같은 건물 고객사가 겹쳐 가려지는 것 방지 */
const NEAR_M = 15;
const meters = (aLat: number, aLng: number, bLat: number, bLng: number) => {
  const dy = (aLat - bLat) * 111_320;
  const dx = (aLng - bLng) * 111_320 * Math.cos((aLat * Math.PI) / 180);
  return Math.hypot(dx, dy);
};

function groupStops(stops: StopPoint[]): StopGroup[] {
  const groups: StopGroup[] = [];
  const valid = stops
    .filter((s) => typeof s.latitude === "number" && typeof s.longitude === "number" &&
      Number.isFinite(s.latitude) && Number.isFinite(s.longitude))
    .sort(byId); // 폴링마다 같은 순서 → 마커 키·정보창 유지
  for (const s of valid) {
    const lat = s.latitude as number;
    const lng = s.longitude as number;
    const g = groups.find((x) => meters(x.latitude, x.longitude, lat, lng) <= NEAR_M);
    if (g) g.items.push(s);
    else groups.push({ key: `${lat.toFixed(6)},${lng.toFixed(6)}`, latitude: lat, longitude: lng, items: [s] });
  }
  return groups;
}

function mergeWithStaleRoutes(current: RouteSummary[], previous: RouteSummary[]): RouteSummary[] {
  return current.map((route) => {
    if (hasLine(route)) return route;
    const stale = previous.find((p) => p.manager_id === route.manager_id);
    if (!hasLine(stale)) return route;
    return {
      ...stale!,
      completed_stops: route.completed_stops,
      remaining_stops: route.remaining_stops,
      completed_stop_ids: route.completed_stop_ids ?? stale!.completed_stop_ids,
      remaining_stop_ids: route.remaining_stop_ids ?? stale!.remaining_stop_ids,
      source: "cache",
    } as RouteSummary;
  });
}

/* ---------- 마커 ---------- */
type MkState = "done" | "miss" | "plan" | "cancel";

/** 바탕 = 매니저 색(노선), 빨강 링 = 미완료(delivered_at 없음). 같은 위치는 하나라도 미완료면 링 */
function markerState(vis: StopPoint[], phase: Phase): MkState {
  if (phase === "preview" || vis.every(isPreviewStop)) return "plan";
  const act = vis.filter((x) => !x.cancelled);          // [S3-P2f] 배송 취소는 완료·미완료 판단에서 뺌
  if (act.length === 0) return "cancel";
  return act.every((x) => x.delivered_at) ? "done" : "miss";
}

function markerStyle(naver: any, g: StopGroup, order: Map<string, number>, sel: number | null, phase: Phase) {
  const focus = sel != null && g.items.some((x) => x.manager_id === sel);
  const dim = sel != null && !focus;
  const vis = visibleItems(g, sel);
  const nums = dim ? [] : groupNos(g, order, sel);
  const color = groupColor(g, sel);
  const st: MkState | null = dim ? null : markerState(vis, phase);
  const extra = !dim && nums.length <= 1 && vis.length > 1 ? vis.length - 1 : 0;
  const dn = dim ? 0 : vis.filter(isDinner).length;   // [D2-c] 글자색만: 중식 흰색 / 섞임 옅은 남색 / 석식 짙은 남색
  const mealCls = dn === 0 ? "" : dn === vis.length ? " meal-dn" : " meal-mix";
  const cls = ["mk", focus && "focus", dim && "dim"].filter(Boolean).join(" ");
  const numCls = (st ? `mk-num st-${st}` : "mk-num") + mealCls;
  const style = dim ? "" : `background:${color}`;
  const content =
    `<div class="${cls}"><span class="${numCls}" style="${style}">${dim ? "" : esc(noLabel(nums))}` +
    `${extra > 0 ? `<span class="mk-more">+${extra}</span>` : ""}</span></div>`;
  const zIndex = dim ? 10 : (focus ? 300 : 100) + (st === "miss" ? 20 : 0);
  return { icon: { content, anchor: new naver.maps.Point(16, 16) }, zIndex };
}

/* ---------- 정보창 ---------- */
function statusChip(s: StopPoint, phase: Phase) {
  if (phase === "preview" || isPreviewStop(s)) return `<span class="chip chip-warn">예상</span>`;
  if (s.cancelled) return `<span class="chip chip-danger">배송 취소</span>`;  
  if (s.delivered_at) return `<span class="chip chip-ok">완료 ${esc(hhmm(s.delivered_at))}</span>`;
  return `<span class="chip chip-danger">미완료</span>`;
}

function itemHtml(s: StopPoint, no: number | undefined, phase: Phase, multi: boolean, multiMgr: boolean, mealTag: boolean) {
  const mealChip = !mealTag ? "" : isDinner(s)   // [D2-c] 석식이 있는 곳: 점심 / 저녁 배지
    ? `<span class="chip chip-dinner">저녁</span>` : `<span class="chip chip-lunch">점심</span>`;
  const meals =
    (s.dinner_meals ?? 0) > 0
      ? `${num(s.meals)}식 (중식 ${num(s.lunch_meals ?? 0)} · 석식 ${num(s.dinner_meals)})`
      : `${num(s.meals)}식`;
  const lineups =
    Object.values(s.lineups ?? {})
      .filter((x) => x.qty > 0)
      .map((x) => `${esc(x.name)} ${num(x.qty)}`)
      .join(" · ") || "-";
  const rows: Array<[string, string]> = [
    ["배송시간", (() => {
      const t = s.delivery_time ?? "-";
      const raw = (s.delivery_hour_raw ?? "").trim();
      return raw && raw !== t ? `${esc(t)} <span class="iw-raw">${esc(raw)}</span>` : esc(t);
    })()],
    ...(multiMgr ? ([["매니저", esc(s.manager_name ?? "미배정")]] as Array<[string, string]>) : []),
    ["식수", meals],
    ["고객사", `${num(s.accounts)}곳`],
    ["매출", esc(won(s.net_revenue ?? 0))],
    ["라인업", lineups],
  ];
  const name = s.address_name?.trim() || `주소ID ${s.address_id}`;
  const color = s.manager_id == null ? UNASSIGNED_COLOR : safeColor(s.manager_color);
  const badge = multi && no != null ? `<span class="iw-no iw-no-sm" style="background:${color}">${no}</span>` : "";
  return `<div class="iw-item">
    ${multi ? `<div class="iw-name">${badge}${esc(name)}</div>` : ""}
    ${s.detail_address?.trim() ? `<div class="iw-detail">${esc(s.detail_address)}</div>` : ""}
    <div class="iw-chips">${mealChip}${statusChip(s, phase)}${s.is_internal ? `<span class="chip chip-internal">직원식</span>` : ""}</div>
    <dl class="iw-grid">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
  </div>`;
}

function popupEl(
  g: StopGroup, order: Map<string, number>, sel: number | null, phase: Phase,
  onClose: () => void, onFocus: (id: number) => void,
) {
  const items = g.items
    .map((s) => ({ s, no: stopNo(s, order) }))
    .sort((a, b) => {
      if (a.no != null && b.no != null && a.no !== b.no) return a.no - b.no;
      if ((a.no == null) !== (b.no == null)) return a.no == null ? 1 : -1;
      return (a.s.delivery_time ?? "99:99").localeCompare(b.s.delivery_time ?? "99:99");
    });
  const multi = items.length > 1;
  const multiMgr = new Set(items.map((x) => x.s.manager_id ?? null)).size > 1;
  const mealTag = items.some((x) => isDinner(x.s));   // [D2-c]
  const sameAddr = multi && items.every((x) => x.s.address_id != null && x.s.address_id === items[0].s.address_id);
  const first = items[0].s;
  const color = groupColor(g, sel);
  const label = noLabel(groupNos(g, order, null));
  const title = multi && !sameAddr
    ? `같은 건물·인근 ${items.length}곳`
    : first.address_name?.trim() || `주소ID ${first.address_id}`;   // [D2-c] 같은 배송지 중식·석식 = 배송지 이름
  const mgr = multiMgr ? "매니저 여러 명" : first.manager_name ?? "미배정";
  const focusId = !multiMgr && typeof first.manager_id === "number" && first.manager_id !== sel ? first.manager_id : null;

  const el = document.createElement("div");
  el.className = "iw";
  el.innerHTML = `
    <div class="iw-head">
      ${label ? `<span class="iw-no" style="background:${color}">${esc(label)}</span>` : ""}
      <div class="iw-title" title="${esc(title)}">${esc(title)}</div>
      <button type="button" class="iw-close" aria-label="닫기">✕</button>
    </div>
    <div class="iw-sub"><span class="dot" style="background:${color}"></span>${esc(mgr)}</div>
    <div class="iw-body">${items.map((x) => itemHtml(x.s, x.no, phase, multi, multiMgr, mealTag)).join("")}</div>
    ${focusId != null ? `<div class="iw-foot"><button type="button" class="btn btn-sm btn-primary iw-focus">이 노선만 보기</button></div>` : ""}
  `;
  el.querySelector(".iw-close")?.addEventListener("click", onClose);
  el.querySelector(".iw-focus")?.addEventListener("click", () => onFocus(focusId!));
  ["click", "mousedown", "dblclick", "touchstart", "wheel"].forEach((t) =>
    el.addEventListener(t, (e) => e.stopPropagation()),
  );
  return el;
}

/* ---------- 컴포넌트 ---------- */
export default function MapSection({
  stops, routes, state, selectedManagerId, onSelectManager, autoFitKey, loading = false, routesLoading = false,
  focusStop = null, mealTab = "all",
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<any>(null);
  const infoRef = useRef<any>(null);
  const entriesRef = useRef<Entry[]>([]);
  const linesRef = useRef<any[]>([]);
  const arrowsRef = useRef<any[]>([]);
  const originRef = useRef<any>(null);
  const openKeyRef = useRef<string | null>(null);
  const fitKeyRef = useRef<string | null>(null);
  const overlayClickAt = useRef(0);
  const lastGoodRoutesRef = useRef<{ tab: string; routes: RouteSummary[] }>({ tab: "all", routes: [] });   // [D2-c6] 탭별로만 이전 선 재사용
  const [ready, setReady] = useState(false);
  const [built, setBuilt] = useState(0);
  const [sized, setSized] = useState(0);
  const [mapError, setMapError] = useState("");
  const [zoom, setZoom] = useState(11);
  const [listOpen, setListOpen] = useState(() => {
    try { return localStorage.getItem(LIST_KEY) !== "0"; } catch { return true; }
  });
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<SortKey>(state === "LIVE" ? "todo" : "name");

  const phase = phaseOf(state);
  const select = onSelectManager ?? (() => {});
  const groups = useMemo(() => groupStops(stops), [stops]);
  const effectiveRoutes = useMemo(
    () => mergeWithStaleRoutes(routes, lastGoodRoutesRef.current.tab === mealTab ? lastGoodRoutesRef.current.routes : []),
    [routes, mealTab],
  );   // [D2-c6] 다른 탭(중식) 선을 석식 탭에 쓰지 않음
  const originRoute = effectiveRoutes.find((r) => Number.isFinite(r.origin_latitude) && Number.isFinite(r.origin_longitude));
  const oLat = originRoute?.origin_latitude ?? null;
  const oLng = originRoute?.origin_longitude ?? null;
  const order = useMemo(
    () => buildStopOrder(stops, phase, oLat != null && oLng != null ? { lat: oLat, lng: oLng } : null),
    [stops, phase, oLat, oLng],
  );
  const colorById = useMemo(() => {
    const m = new Map<number, string>();
    for (const s of stops) if (s.manager_id != null && !m.has(s.manager_id)) m.set(s.manager_id, safeColor(s.manager_color));
    return m;
  }, [stops]);


  useEffect(() => {
    if (routes.some(hasLine)) lastGoodRoutesRef.current = { tab: mealTab, routes };   // [D2-c6]
  }, [routes, mealTab]);

  useEffect(() => {
    try { localStorage.setItem(LIST_KEY, listOpen ? "1" : "0"); } catch { /* 무시 */ }
  }, [listOpen]);

  const live = useRef({ sel: selectedManagerId, order, select, phase });
  live.current = { sel: selectedManagerId, order, select, phase };

  /* 노선 목록 데이터 */
  const rows = useMemo<Row[]>(() => {
    const m = new Map<number, Row>();
    for (const s of stops) {
      if (s.manager_id == null) continue;
      const it = m.get(s.manager_id) ?? {
        id: s.manager_id, name: s.manager_name ?? String(s.manager_id), color: safeColor(s.manager_color),
        stops: 0, done: 0, meals: 0, dinner: 0, km: 0, min: 0, hasLine: false, hasOrder: false, depart: null, last: 0, lastL: 0, lastD: 0, departL: null, departD: null,
      };
      if (!s.cancelled) it.stops += 1;     // [S3-P2f] 배송 취소는 완료/전체 수에서 뺌
      if (!s.cancelled && isDinner(s)) it.dinner += 1;   // [D2-c] 석식 배송지 수
      it.meals += s.meals ?? 0;
      if (s.delivered_at) it.done += 1;
      if (s.delivered_at && !s.cancelled) {   // [P8-a-22b] 마지막 완료 (중식만 따로)
        const t = Date.parse(s.delivered_at);
        if (Number.isFinite(t)) { it.last = Math.max(it.last, t); if (!isDinner(s)) it.lastL = Math.max(it.lastL, t); else it.lastD = Math.max(it.lastD, t); }
      }
      if (stopNo(s, order) != null) it.hasOrder = true;       
      m.set(s.manager_id, it);
    }
    for (const r of effectiveRoutes) {
      const it = m.get(r.manager_id);
      if (!it) continue;
      it.km = (r.distance_m ?? 0) / 1000;
      it.min = (r.duration_ms ?? 0) / 60000;
      it.hasLine = hasLine(r);
      it.depart = r.depart_at ?? null; const ex = r as RouteSummary & { lunch_depart_at?: string | null; dinner_depart_at?: string | null }; it.departL = ex.lunch_depart_at ?? null; it.departD = ex.dinner_depart_at ?? null;   // [P8-a-22g]
    }
    return [...m.values()];
  }, [stops, effectiveRoutes, order]);

  const listRows = useMemo(() => {
    const key = q.trim().toLowerCase();
    const filtered = key ? rows.filter((r) => r.name.toLowerCase().includes(key)) : rows;
    const byName = (a: Row, b: Row) => a.name.localeCompare(b.name, "ko", { numeric: true });
    return filtered.slice().sort((a, b) => {
      if (sort === "todo") return b.stops - b.done - (a.stops - a.done) || byName(a, b);
      if (sort === "stops") return b.stops - a.stops || byName(a, b);
      return byName(a, b);
    });
  }, [rows, q, sort]);

  const totals = useMemo(
    () => ({
      stops: stops.filter((s) => !s.cancelled).length,
      done: stops.filter((s) => s.delivered_at).length,
      unassigned: stops.filter((s) => s.manager_id == null).length,
      dinner: stops.filter((s) => !s.cancelled && isDinner(s)).length,
    }),
    [stops],
  );

  function step(d: 1 | -1) {
    if (listRows.length === 0) return;
    const i = listRows.findIndex((r) => r.id === selectedManagerId);
    const next = i < 0 ? (d === 1 ? 0 : listRows.length - 1) : (i + d + listRows.length) % listRows.length;
    select(listRows[next].id);
  }

  function onListKey(e: KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
    else if (e.key === "Escape") { e.preventDefault(); select(null); }
  }

  useEffect(() => {
    const el = listRef.current?.querySelector(`[data-id="${selectedManagerId ?? "all"}"]`);
    el?.scrollIntoView({ block: "nearest" });
  }, [selectedManagerId, listOpen]);

  /* 지도 */
  function closeInfo() {
    infoRef.current?.close();
    openKeyRef.current = null;
  }

  function openInfo(entry: Entry) {
    const map = mapRef.current;
    if (!map || !infoRef.current) return;
    const { sel, order: ord, phase: ph } = live.current;
    infoRef.current.setContent(popupEl(entry.group, ord, sel, ph, closeInfo, (id) => live.current.select(id)));
    infoRef.current.open(map, entry.marker);
    openKeyRef.current = entry.group.key;
  }

  function fit(onlySelected: boolean) {
    const naver = window.naver;
    const map = mapRef.current;
    if (!naver?.maps || !map) return false;
    const sz = map.getSize?.();
    if (sz && (sz.width < 50 || sz.height < 50)) return false; // 크기 확정 전 맞춤 금지 (최저 배율 방지)
    const sel = onlySelected ? selectedManagerId : null;
    const pts: Array<[number, number]> = [];
    for (const g of groups) if (sel == null || g.items.some((x) => x.manager_id === sel)) pts.push([g.latitude, g.longitude]);
    for (const r of effectiveRoutes) {
      if (sel != null && r.manager_id !== sel) continue;
      for (const p of [...(r.completed_path ?? []), ...(r.remaining_path ?? []),
        ...(r.dinner_completed_path ?? []), ...(r.dinner_remaining_path ?? [])]) if (okPt(p)) pts.push([p.lat, p.lng]);   // [D2-c4]
    }
    if (pts.length === 0) return false;
    if (pts.length === 1) {
      map.setCenter(new naver.maps.LatLng(pts[0][0], pts[0][1]));
      map.setZoom(15);
      return true;
    }
    const p0 = new naver.maps.LatLng(pts[0][0], pts[0][1]);
    const bounds = new naver.maps.LatLngBounds(p0, p0);
    for (const [la, ln] of pts) bounds.extend(new naver.maps.LatLng(la, ln));
    map.fitBounds(bounds, FIT_MARGIN);
    return true;
  }

  // 1) 초기화
  useEffect(() => {
    let cancelled = false;
    loadNaverMaps()
      .then(() => {
        if (cancelled || !containerRef.current || mapRef.current) return;
        const naver = window.naver;
        const box = boxRef.current;
        const map = new naver.maps.Map(containerRef.current, {
          ...(box && box.clientWidth > 0 ? { size: new naver.maps.Size(box.clientWidth, box.clientHeight) } : {}),
          center: new naver.maps.LatLng(DEFAULT_CENTER.lat, DEFAULT_CENTER.lng),        
          zoom: 11,
          zoomControl: true,
          zoomControlOptions: { position: naver.maps.Position.TOP_RIGHT },
          mapDataControl: false,
          scaleControl: true,
        });
        infoRef.current = new naver.maps.InfoWindow({
          content: "", backgroundColor: "transparent", borderWidth: 0, disableAnchor: true,
          pixelOffset: new naver.maps.Point(0, -18),
        });
        naver.maps.Event.addListener(map, "click", () => {
          if (Date.now() - overlayClickAt.current < 300) return;
          closeInfo();
        });
        naver.maps.Event.addListener(map, "zoom_changed", () => setZoom(map.getZoom()));   // [S3-P2d-2c]
        mapRef.current = map;
        setReady(true);
      })
      .catch((e) => setMapError(e instanceof Error ? e.message : String(e)));
    return () => { cancelled = true; };
  }, []);

  // 1-1) 크기 변화(사이드바·목록 접기) 시 지도 크기 재계산
  //  - 바깥 상자(boxRef)만 감시: 지도가 안쪽 상자 크기를 바꿔도 다시 감지되지 않음
  //  - 크기가 실제로 달라졌을 때만, 한 프레임에 한 번만 setSize
  useEffect(() => {
    const box = boxRef.current;
    if (!ready || !box || typeof ResizeObserver === "undefined") return;
    let raf = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const naver = window.naver;
        const map = mapRef.current;
        if (!map || !naver?.maps) return;
        const w = box.clientWidth;
        const h = box.clientHeight;
        if (w < 10 || h < 10) return;
        const cur = map.getSize?.();
        if (cur && Math.round(cur.width) === w && Math.round(cur.height) === h) return;
        map.setSize(new naver.maps.Size(w, h));
        setSized((v) => v + 1); // 크기 확정 → 미뤄둔 자동 맞춤 재시도
      });
    });
    ro.observe(box);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, [ready]);

  // 2) 마커 생성 — 배송 데이터 변경 시
  useEffect(() => {
    const naver = window.naver;
    const map = mapRef.current;
    if (!ready || !naver?.maps || !map) return;
    entriesRef.current.forEach((e) => e.marker.setMap(null));
    const { sel, order: ord, phase: ph } = live.current;
    entriesRef.current = groups.map((group) => {
      const st = markerStyle(naver, group, ord, sel, ph);
      const marker = new naver.maps.Marker({
        map, position: new naver.maps.LatLng(group.latitude, group.longitude),
        icon: st.icon, zIndex: st.zIndex,
        title: group.items[0]?.address_name || String(group.items[0]?.address_id ?? ""),
      });
      const entry: Entry = { marker, group };
      naver.maps.Event.addListener(marker, "click", () => {
        overlayClickAt.current = Date.now();
        openInfo(entry);
      });
      return entry;
    });
    const key = openKeyRef.current;
    if (key) {
      const e = entriesRef.current.find((x) => x.group.key === key);
      if (e) openInfo(e);
      else closeInfo();
    }
    setBuilt((v) => v + 1);
  }, [ready, groups]);

  // 3) 마커 모양 — 선택·번호·상태 변경 시 (재생성 없이 아이콘만)
  useEffect(() => {
    const naver = window.naver;
    if (!ready || !naver?.maps) return;
    for (const e of entriesRef.current) {
      const st = markerStyle(naver, e.group, order, selectedManagerId, phase);
      e.marker.setIcon(st.icon);
      e.marker.setZIndex(st.zIndex);
    }
    const key = openKeyRef.current;
    if (key) {
      const e = entriesRef.current.find((x) => x.group.key === key);
      if (e) openInfo(e);
    }
  }, [ready, built, order, selectedManagerId, phase]);

  // 4) 경로선 — [S3-P2d-2c] 진행 방향 오른쪽으로 OFFSET_PX만큼 띄워 그림 → 같은 길을 왕복하면 두 줄로 갈라짐
  //    선택한 노선은 진행 방향 화살표 추가. 확대 단계가 바뀌면 다시 계산 (화면 기준 폭·간격 유지)
  useEffect(() => {
    const naver = window.naver;
    const map = mapRef.current;
    if (!ready || !naver?.maps || !map) return;
    linesRef.current.forEach((l) => l.setMap(null));
    linesRef.current = [];
    arrowsRef.current.forEach((a) => a.setMap(null));
    arrowsRef.current = [];
    const sel = selectedManagerId;
    for (const r of effectiveRoutes) {
      const focus = sel != null && r.manager_id === sel;
      const dim = sel != null && !focus;
      const opacity = focus ? 1 : dim ? 0.18 : 0.85;
      const color = dim ? DIM_LINE : colorById.get(r.manager_id) ?? safeColor(r.manager_color);
      const dnTab = mealTab === "dinner";
      const segments: Array<[Array<Pt> | undefined, boolean, boolean]> = [[r.completed_path, false, dnTab], [r.remaining_path, true, dnTab],
        [r.dinner_completed_path, false, true], [r.dinner_remaining_path, true, true]];   // [D2-c4] 중식·석식 선 따로 · [D2-c7] 셋째 값 = 석식
      for (const [path, dashed, dn] of segments) {
        const raw = (path ?? []).filter(okPt);
        if (raw.length < 2) continue;
        const mpp = metersPerPixel(zoom, raw[0].lat);
        const pts = offsetPath(raw, OFFSET_PX * mpp);
        if (dn && !dim && !dashed) {   // [D2-c10] 석식 실선 위 가운데 흰 줄 (굵기는 점심과 같음, 점선은 그대로)
          linesRef.current.push(new naver.maps.Polyline({
            map, path: pts.map((p) => new naver.maps.LatLng(p.lat, p.lng)),
            strokeColor: DN_STRIPE, strokeOpacity: 0.85, strokeWeight: focus ? 2 : 1.5,
            strokeLineCap: "round", strokeLineJoin: "round", zIndex: (focus ? 50 : 20) + 1, clickable: false,
          }));
        }
        const line = new naver.maps.Polyline({
          map,
          path: pts.map((p) => new naver.maps.LatLng(p.lat, p.lng)),
          strokeColor: color,
          strokeOpacity: opacity,
          strokeWeight: focus ? 6 : dim ? 3 : 4,
          strokeLineCap: "round",
          strokeLineJoin: "round",
          zIndex: focus ? 50 : dim ? 5 : 20,
          clickable: true,
          ...(dashed ? { strokeStyle: "shortdash" } : {}),
        });
        naver.maps.Event.addListener(line, "click", () => {
          overlayClickAt.current = Date.now();
          live.current.select(r.manager_id);
        });
        linesRef.current.push(line);
        if (!focus) continue;
        for (const a of arrowPoints(pts, ARROW_GAP_PX * mpp, MAX_ARROWS)) {
          arrowsRef.current.push(new naver.maps.Marker({
            map,
            position: new naver.maps.LatLng(a.lat, a.lng),
            clickable: false,
            zIndex: 60,
            icon: {
              content: `<div class="mk-arrow" style="color:${color};transform:rotate(${Math.round(a.deg)}deg)">▲</div>`,
              anchor: new naver.maps.Point(6, 6),
            },
          }));
        }
      }
    }
  }, [ready, effectiveRoutes, selectedManagerId, colorById, zoom, mealTab]);   // [D2-c7]

  // 5) 출발지
  useEffect(() => {
    const naver = window.naver;
    const map = mapRef.current;
    if (!ready || !naver?.maps || !map) return;
    const r = effectiveRoutes.find((x) => Number.isFinite(x.origin_latitude) && Number.isFinite(x.origin_longitude));
    if (!r) {
      originRef.current?.setMap(null);
      originRef.current = null;
      return;
    }
    const pos = new naver.maps.LatLng(r.origin_latitude as number, r.origin_longitude as number);
    if (originRef.current) {
      originRef.current.setPosition(pos);
      return;
    }
    originRef.current = new naver.maps.Marker({
      map, position: pos,
      icon: { content: `<div class="mk-origin">출발</div>`, anchor: new naver.maps.Point(22, 31) },
      title: r.origin_name ?? "출발지", zIndex: 400,
    });
  }, [ready, effectiveRoutes]);

  // 6) 자동 맞춤 — 날짜·선택 변경 시에만
  //    지도 크기가 확정되기 전에는 fit()이 false를 돌려주므로 키를 기록하지 않고,
  //    크기가 정해지면(sized 증가) 다시 시도한다.
  useEffect(() => {
    if (!ready || loading || fitKeyRef.current === autoFitKey) return;
    if (fit(true)) fitKeyRef.current = autoFitKey;
  }, [ready, loading, autoFitKey, groups, effectiveRoutes, sized]);

  
  // 7) [S3-P2d-5b] 관제 → 지도: 그 배송지 마커로 이동 + 정보창 (폴링으로 마커가 다시 만들어져도 다시 이동하지 않음)
  useEffect(() => {
    const naver = window.naver;
    const map = mapRef.current;
    if (!ready || !naver?.maps || !map || !focusStop) return;
    const e = entriesRef.current.find((x) => x.group.items.some((s) => String(s.delivery_id) === focusStop.id));
    if (!e) return;
    map.setZoom(Math.max(map.getZoom?.() ?? 0, 16));
    map.panTo(new naver.maps.LatLng(e.group.latitude, e.group.longitude));
    overlayClickAt.current = Date.now();
    openInfo(e);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, focusStop]);


  const onShowAll = () => {
    if (selectedManagerId != null) select(null);
    else fit(false);
  };

  const sr = selectedManagerId == null ? null : effectiveRoutes.find((r) => r.manager_id === selectedManagerId) ?? null;
  const selRow = rows.find((r) => r.id === selectedManagerId) ?? null;
  const missingNo = useMemo(() => {
    if (selectedManagerId == null || phase !== "result") return 0;
    return stops.filter((s) => s.manager_id === selectedManagerId && !s.cancelled && stopNo(s, order) == null).length;
  }, [stops, order, selectedManagerId, selRow, phase]);
  const srcLabel: Record<string, string> = { cache: "캐시", naver: "새 계산", pending: "경로 계산 전", unavailable: "경로선 없음" };

  return (
    <Panel
      title="배송 지도"
      right={
        <>
          {routesLoading && <span className="muted small">경로 불러오는 중…</span>}
          <Button size="sm" variant="ghost" onClick={() => setListOpen((v) => !v)}>
            {listOpen ? "목록 접기" : "노선 목록"}
          </Button>
          {selectedManagerId != null && (
            <>
              <Button size="sm" onClick={() => step(-1)} aria-label="이전 노선">‹</Button>
              <Button size="sm" onClick={() => step(1)} aria-label="다음 노선">›</Button>
              <Button size="sm" onClick={() => fit(true)}>노선 맞춤</Button>
            </>
          )}
          <Button size="sm" onClick={onShowAll}>전체 보기</Button>
        </>
      }
    >
      {mapError && <div className="stack"><ErrorBox message={mapError} /></div>}

      <div className={`map-layout${listOpen && rows.length > 0 ? "" : " no-list"}`}>
        {listOpen && rows.length > 0 && (
          <aside className="rl" aria-label="노선 목록">
            <div className="rl-tools">
              <input className="input input-sm grow" value={q} onChange={(e) => setQ(e.target.value)} placeholder="매니저 검색" />
              <select className="input input-sm" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="정렬">
                <option value="name">이름순</option>
                <option value="todo">미완료 많은 순</option>
                <option value="stops">배송지 많은 순</option>
              </select>
            </div>
            <div className="rl-body" ref={listRef} tabIndex={0} onKeyDown={onListKey}>
              <button
                type="button" data-id="all"
                className={`rl-row${selectedManagerId == null ? " active" : ""}`}
                onClick={() => select(null)}
              >
                <div className="rl-line">
                  <span className="rl-name">전체 노선 {num(rows.length)}개</span>
                  <span className="rl-count">{phase === "preview" ? num(totals.stops) : `${num(totals.done)}/${num(totals.stops)}`}{mealTab === "all" && totals.dinner > 0 && <span className="rl-dn">(석식 {num(totals.dinner)})</span>}</span>
                </div>
              </button>
              {listRows.map((r) => {
                const active = r.id === selectedManagerId;
                const pct = r.stops > 0 ? Math.round((r.done / r.stops) * 100) : 0;
                return (
                  <button
                    key={r.id} type="button" data-id={r.id}
                    className={`rl-row${active ? " active" : ""}${selectedManagerId != null && !active ? " faded" : ""}`}
                    style={{ "--c": r.color } as CSSProperties}
                    onClick={() => select(active ? null : r.id)}
                    title={active ? "다시 누르면 전체 보기" : `${r.name} 노선만 보기`}
                  >
                    <div className="rl-line">
                      <span className="dot" style={{ background: r.color }} />
                      <span className="rl-name">{r.name}</span>
                      <span className="rl-count">{phase === "preview" ? `${num(r.stops)}곳` : `${num(r.done)}/${num(r.stops)}`}{mealTab === "all" && r.dinner > 0 && <span className="rl-dn">(석식 {num(r.dinner)})</span>}</span>
                    </div>
                    {phase !== "preview" && <div className="rl-bar"><i style={{ width: `${pct}%` }} /></div>}
                    {/* [P8-a-22h] 줄마다 좌우: 1줄 = 식수·거리·운전 | 진행 중 / 마지막 시간 줄 | 소요 시간
                        (오른쪽 칸이 위아래 줄 너비를 서로 뺏지 않게 · 전체 탭은 "총" 생략) */}
                    {(() => {
                      const both = mealTab === "all" && r.dinner > 0;
                      const t = r.depart ? spanMin(r, mealTab) : 0;
                      const going = phase !== "preview" && r.done < r.stops;
                      const lines = flowLines(r, mealTab);
                      const tip = (SPAN_TIP[mealTab] ?? SPAN_TIP.all) + (lines.length ? ` · ${lines.join(" · ")}` : "");
                      const row: CSSProperties = { display: "flex", alignItems: "baseline", gap: 6 };
                      const one: CSSProperties = { flex: "1 1 auto", minWidth: 0, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" };
                      const side: CSSProperties = { flex: "0 0 auto", whiteSpace: "nowrap" };
                      const lbl = mealTab === "all" ? "" : `${SPAN_LBL[mealTab] ?? ""} `;
                      return (
                        <>
                          <div className="rl-meta" style={row} title={`운전 = NAVER 경로 운전 시간 합 (정차·처리·대기 제외)${both ? " · 중식+석식" : ""}`}>
                            <span style={one}>
                              {num(r.meals)}식
                              {r.hasLine && r.km > 0 ? ` · ${r.km.toFixed(1)}km` : ""}
                              {r.hasLine && r.min > 0 ? ` · 운전 ${fmtShort(r.min)}` : ""}
                              {!r.hasLine ? " · 경로선 없음" : ""}
                            </span>
                            {going && <span style={{ ...side, color: "#b45309" }}>진행 중</span>}
                          </div>
                          {lines.map((x, i) => (
                            <div key={i} className="rl-meta" style={row} title={tip}>
                              <span style={one}>{x}</span>
                              {i === lines.length - 1 && t > 0 && (
                                <span style={side}>{lbl && <span className="muted">{lbl}</span>}<b>{fmtMin(t)}</b></span>
                              )}
                            </div>
                          ))}
                        </>
                      );
                    })()}
                  </button>
                );
              })}
              {listRows.length === 0 && <div className="rl-foot">검색 결과가 없습니다.</div>}
            </div>
            <div className="rl-foot">
              ↑↓ 노선 이동 · Esc 전체{totals.unassigned > 0 ? ` · 미배정 ${num(totals.unassigned)}곳` : ""}
            </div>
          </aside>
        )}
        <div ref={boxRef} className="map-box">
          <div ref={containerRef} className="map-canvas" />
        </div>        
      </div>

      <div className="map-foot">
        {sr || selRow ? (
          <>
            <Chip>
              <span className="dot" style={{ background: selRow?.color ?? safeColor(sr?.manager_color) }} />
              {selRow?.name ?? sr?.manager_name ?? selectedManagerId}
            </Chip>
            {sr && sr.distance_m > 0 && <Chip>총 {(sr.distance_m / 1000).toFixed(1)}km</Chip>}
            {selRow && spanMin(selRow, mealTab) > 0 && (() => {
              const lbl = mealTab === "lunch" ? "중식 소요" : mealTab === "dinner" ? "석식 소요" : "총 소요";
              return <Chip title={SPAN_TIP[mealTab] ?? SPAN_TIP.all}>{lbl} {fmtMin(spanMin(selRow, mealTab))} ({spanText(selRow, mealTab)}{selRow.done < selRow.stops ? " · 진행 중" : ""})</Chip>;
            })()}
            {sr && sr.duration_ms > 0 && <Chip title="NAVER 경로 운전 시간 합 (정차·대기 제외)">운전 {fmtMin(sr.duration_ms / 60000)}</Chip>}
            {sr?.depart_at && <Chip>{mealTab === "dinner" ? "석식 출발" : "첫 출발"} {hhmm(sr.depart_at)}</Chip>}
            {phase !== "preview" && selRow && <Chip tone="ok">완료 {num(selRow.done)}</Chip>}
            {phase !== "preview" && selRow && (
              <Chip tone="danger">미완료 {num(selRow.stops - selRow.done)}</Chip>
            )}
            {sr && sr.toll_fare > 0 && <Chip>통행료 {won(sr.toll_fare)}</Chip>}
            {sr && (sr.fuel_price_naver ?? 0) > 0 && <Chip>유류비(NAVER) {won(sr.fuel_price_naver)}</Chip>}
            {sr && (sr.fuel_price_opinet ?? 0) > 0 && <Chip>유류비(오피넷) {won(sr.fuel_price_opinet as number)}</Chip>}
            {missingNo > 0 && <Chip tone="caution" title="완료 시각이 없어 순서를 매기지 않은 배송지">완료시각 없음 {num(missingNo)}곳</Chip>}
            {sr?.origin_name && <span className="muted small">출발지 {sr.origin_name}</span>}
            {sr && <span className="muted small">· {srcLabel[sr.source] ?? sr.source}</span>}
          </>
        ) : (
          <div className="map-legend">
            {/* [D2-c] 마커 번호 글자색 = 식사 (석식 있는 날만) */}
            {mealTab === "all" && totals.dinner > 0 && (
              <>
                <span className="lg"><b className="lg-num">1</b>중식</span>
                <span className="lg"><b className="lg-num meal-mix">1</b>중식+석식</span>
                <span className="lg"><b className="lg-num meal-dn">1</b>석식</span>
              </>
            )}            
            {phase === "preview" ? (
              <span className="lg"><i className="lg-mk" />예상 배송지</span>
            ) : (
              <>
                <span className="lg"><i className="lg-mk" />완료</span>
                <span className="lg"><i className="lg-mk st-miss" />미완료</span>
                {totals.dinner > 0 && mealTab !== "lunch" && <span className="lg"><i className="lg-line-dn" />석식 경로</span>}{/* [D2-c7] */}
              </>
            )}
            <span className="muted small">{NO_RULE[phase]} · 같은 위치는 5-6 · 실선 완료 / 점선 미완료 경로</span>
          </div>
        )}
      </div>
    </Panel>
  );
}
