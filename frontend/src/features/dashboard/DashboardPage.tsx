import { useEffect, useMemo, useRef, useState } from "react";
import PageLayout from "@/layouts/PageLayout";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import Panel from "@/components/ui/Panel";
import Spinner from "@/components/ui/Spinner";
import ErrorBox from "@/components/ui/ErrorBox";
import EmptyState from "@/components/ui/EmptyState";
import RetryButton from "@/components/ui/RetryButton";
import RefreshControl from "@/components/ui/RefreshControl";
import StatusCards from "./components/StatusCards";
import ManagerTable from "./components/ManagerTable";
import WarningsBar from "./components/WarningsBar";
import LineupTable from "./components/LineupTable";
import InternalBlock from "./components/InternalBlock";
import ControlTable from "./components/ControlTable";
import MapSection from "@/features/map/MapSection";
import { buildStopOrder, phaseOf } from "@/features/map/stopOrder";
import { getStatus } from "@/api/status";
import { getDeliveries } from "@/api/deliveries";
import { getPreviewAll, getRouteLegs, previewRoute, startPreviewAll } from "@/api/routes";
import type { Depart, LineupMeta, LineupSummary, LngLat, PreviewAllStatus, RouteLegsResp, RouteSummary, StopPoint } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { usePolling } from "@/hooks/usePolling";
import { useAutoRefresh } from "@/hooks/useAutoRefresh";
import { todayISO } from "@/lib/date";
import { kstDateTime, num } from "@/lib/format";
import { useCan } from "@/layouts/perm";

const DWELL_KEY = "ll.dash.dwell";   // [S3-P2d-5c] 정차 시간 임의 설정(분), 빈 값 = 자동(중앙값)


/* [S3-P2d-2b-2] 실제 경로(route_legs) → 지도 형식. 완료 구간 = 실선(completed_path), 미리보기 = 점선(remaining_path)
   [D2-c4] 식사 탭: 전체 = 중식·석식 선을 따로(석식은 출발지에서), 중식/석식 = 그 식사의 구간·남은 경로·관제만 */
   type Meal = "all" | "lunch" | "dinner";
   type LegsMgr = RouteLegsResp["managers"][number];
   type MealBlock = { meal: string; remaining_stops: number; preview?: { path?: LngLat[] | null } | null; preview_stale?: boolean };
   const MEAL_TABS: Array<[Meal, string]> = [["all", "전체"], ["lunch", "중식"], ["dinner", "석식"]];
   const mealOfStop = (s: StopPoint) => (s.meal === "dinner" ? "dinner" : "lunch");
   const legMeal = (l: unknown) => ((l as { meal?: string }).meal === "dinner" ? "dinner" : "lunch");
   const numOf = (o: unknown, k: string) => Number((o as Record<string, unknown>)[k] ?? 0);
   const lenOf = (o: unknown, k: string) => {
     const v = (o as Record<string, unknown>)[k];
     return Array.isArray(v) ? v.length : 0;
   };
   
   const toPts = (p?: LngLat[] | null) =>
     (p ?? []).filter((x) => Array.isArray(x) && x.length >= 2).map(([lng, lat]) => ({ lat, lng }));
   
   function joinLegs(legs: LegsMgr["legs"]) {
     const out: Array<{ lat: number; lng: number }> = [];
     for (const l of legs) {
       const pts = toPts(l.path);
       out.push(...(out.length && pts.length ? pts.slice(1) : pts));   // 구간 끝 = 다음 구간 시작 → 겹치는 점 1개 제외
     }
     return out;
   }
   
   function blocksOf(m: LegsMgr): MealBlock[] {
     const b = (m as unknown as { meals?: MealBlock[] }).meals;
     return b?.length ? b : [{ meal: "lunch", remaining_stops: m.remaining_stops,
       preview: m.preview as unknown as MealBlock["preview"], preview_stale: Boolean(m.preview_stale) }];
   }
   
   /** 중식/석식 탭: 매니저별 그 식사 블록(남은 경로·관제)과 구간만 남김. 그 식사가 없는 매니저는 뺌. 전체 = 그대로 */
   function pickMeal(d: RouteLegsResp | null, meal: Meal): RouteLegsResp | null {
     if (!d || meal === "all") return d;
     const managers = d.managers.flatMap((m) => {
       const b = blocksOf(m).find((x) => x.meal === meal);
       const legs = m.legs.filter((l) => legMeal(l) === meal);
       if (!b && legs.length === 0) return [];
       return [{
         ...m, ...(b ?? { remaining_stops: 0, preview: null, preview_stale: false }), legs,
         distance_m: legs.reduce((a, l) => a + numOf(l, "distance_m"), 0),
         duration_ms: legs.reduce((a, l) => a + numOf(l, "duration_ms"), 0),
         stops: legs.reduce((a, l) => a + lenOf(l, "stop_ids"), 0),
         unreachable: legs.filter((l) => (l as unknown as { status?: string }).status === "unreachable").length,
       } as unknown as LegsMgr];
     });
     return { ...d, managers };
   }
   
   /** [P8-a-22g] 전체 탭: 식사별 출발 (legs_view 식사 블록 depart.at) → 지도 목록 '중식 출발→끝 / 석식 출발→끝' */
function blockDep(m: LegsMgr, meal: string, split: boolean): string | null {
  if (!split) return null;
  const b = blocksOf(m).find((x) => x.meal === meal) as unknown as { depart?: { at?: string | null } | null } | undefined;
  return b?.depart?.at ?? null;
}

function toRoutes(raw: RouteLegsResp | null, stops: StopPoint[], meal: Meal): RouteSummary[] {
     const d = pickMeal(raw, meal);
     if (!d) return [];
     const meta = new Map<number, { name?: string | null; color?: string | null }>();
     for (const s of stops) {
       if (s.manager_id != null && !meta.has(s.manager_id)) meta.set(s.manager_id, { name: s.manager_name, color: s.manager_color });
     }
     const split = meal === "all";
     return d.managers.map((m) => {
       const bl = split ? blocksOf(m) : [];
       const pv = (x: string) => toPts(bl.find((b) => b.meal === x)?.preview?.path);
       return {
         manager_id: m.manager_id,
         manager_name: meta.get(m.manager_id)?.name ?? null,
         manager_color: meta.get(m.manager_id)?.color ?? null,
         mode: m.remaining_stops > 0 ? (m.stops > 0 ? "live" : "preview") : "result",
         completed_path: joinLegs(split ? m.legs.filter((l) => legMeal(l) === "lunch") : m.legs),
         remaining_path: split ? pv("lunch") : toPts(m.preview?.path),
         dinner_completed_path: split ? joinLegs(m.legs.filter((l) => legMeal(l) === "dinner")) : [],
         dinner_remaining_path: split ? pv("dinner") : [],
         distance_m: m.distance_m,
         duration_ms: m.duration_ms,
         completed_stops: m.stops,
         remaining_stops: m.remaining_stops,
         toll_fare: 0,
         fuel_price_naver: 0,          // 연비 없으면 NAVER 기본 연비 값 → 지도에서는 표시 안 함 (물류비 화면 참고 칸에서만)
         origin_name: "출발지",
         origin_latitude: d.origin.lat,
         origin_longitude: d.origin.lng,
         source: "cache",
         depart_at: m.depart?.at ?? null, lunch_depart_at: blockDep(m, "lunch", split), dinner_depart_at: blockDep(m, "dinner", split),   // [P8-0b-3] · [P8-a-22g]
       } as RouteSummary;
     });
   }   


/** [D2-c11] 섹션용 작은 식사 탭 (매니저별·라인업별) */
function MealSeg({ value, onChange, counts, label }: { value: Meal; onChange: (m: Meal) => void; counts?: Record<Meal, number>; label: string }) {
  return (
    <div className="seg seg-sm" role="tablist" aria-label={label}>
      {MEAL_TABS.map(([k, t]) => (
        <button key={k} type="button" role="tab" aria-selected={value === k}
          className={`seg-btn seg-${k}${value === k ? " on" : ""}`} onClick={() => onChange(k)}>
          {t}{counts && <span className="seg-n">{num(counts[k])}</span>}
        </button>
      ))}
    </div>
  );
}
   

export default function DashboardPage() {
  const [date, setDate] = useState(todayISO());
  const [selectedManagerId, setSelectedManagerId] = useState<number | null>(null);
  const [routesData, setRoutesData] = useState<RouteLegsResp | null>(null);
  const [pvBusy, setPvBusy] = useState(false);
  const [pvMsg, setPvMsg] = useState("");
  const [routesLoading, setRoutesLoading] = useState(false);
  const [routesError, setRoutesError] = useState("");
  const [lastAt, setLastAt] = useState<Date | null>(null);
  const [focusStop, setFocusStop] = useState<{ id: string; n: number } | null>(null);   // [S3-P2d-5] 관제 → 지도 마커
  const [meal, setMeal] = useState<Meal>("all");   // [D2-c4] 전체 / 중식 / 석식 탭
  const [mgrMeal, setMgrMeal] = useState<Meal>("all");   // [D2-c11] 매니저별 현황 탭
  const [luMeal, setLuMeal] = useState<Meal>("all");     // [D2-c11] 라인업별 탭  
  const canExclude = useCan("dashboard", "C");   // 관제 제외 추가 (서버: POST /control-excludes = C)
  const canRelease = useCan("dashboard", "D");   // 관제 제외 해제 (서버: DELETE /control-excludes = D)
  const [dwellOpt, setDwellOpt] = useState<number | null>(() => {
    try { const v = Number(localStorage.getItem(DWELL_KEY)); return v >= 1 && v <= 30 ? v : null; } catch { return null; }
  });
  const dwellFirst = useRef(true);
  const auto = useAutoRefresh();
  const status = useAsync(() => getStatus(date), [date]);
  const delivery = useAsync(() => getDeliveries(date), [date]);

  const st = status.data;
  const live = st?.state === "PREVIEW" || st?.state === "LIVE";
  const est = st ? st.state === "PREVIEW" || Boolean(st.estimated) : false;
  const showProgress = st?.state === "LIVE" || st?.state === "RESULT";
  const internalOn = Boolean(st?.internal?.enabled);
  const liveNow = st?.state === "LIVE" && date === todayISO();   // [S3-P2d-5] 지연 예상은 오늘 · 진행 중일 때만

  const rows = delivery.data?.managers ?? [];
  const stops = delivery.data?.stops ?? [];
  const byLineup = delivery.data?.by_lineup ?? {};
  // [D2-c4] 식사 탭: 지도·남은 경로·관제만 거름 (상단 카드·매니저 표·라인업 표는 전체 그대로)
  const viewStops = useMemo(() => (meal === "all" ? stops : stops.filter((s) => mealOfStop(s) === meal)), [stops, meal]);
  const mealCount = useMemo(() => {
    const act = stops.filter((s) => !s.cancelled);
    return { all: act.length, lunch: act.filter((s) => mealOfStop(s) === "lunch").length, dinner: act.filter((s) => mealOfStop(s) === "dinner").length };
  }, [stops]);
  // [D2-c11] 매니저별 탭: 배송 건 식사 기준 (혼합 배송은 운영이 정한 배송 건 식사를 따름)
  const mgrRows = mgrMeal === "all" ? rows : (delivery.data?.managers_by_meal?.[mgrMeal] ?? []);
  const mgrStops = useMemo(() => (mgrMeal === "all" ? stops : stops.filter((s) => mealOfStop(s) === mgrMeal)), [stops, mgrMeal]);
  const lineupMeta = useMemo<LineupMeta[]>(() => {   // [D2-c12] 타입 고정 (group 읽기)
    const d = delivery.data;
    if (d?.lineup_meta?.length) return d.lineup_meta;
    return Object.entries(d?.by_lineup ?? {}).map(([id, v]) => ({ id, meal: v.meal, label: v.name }));
  }, [delivery.data]);
  // [D2-c12] 라인업별 = 상품 기준(배송 건 무관). 중식/석식 = 상품 식사(meal_rules ID), 전체 = 같은 라인업(4·2·35 등) 합산
  const luTabs = useMemo(() => {
    const ent = Object.entries(byLineup);
    const metaOf = new Map(lineupMeta.map((m) => [m.id, m]));
    const groupOf = (k: string) => metaOf.get(k)?.group || k;
    const mealsOf = new Map<string, Set<string>>();
    for (const m of lineupMeta) {
      const g = m.group || m.id;
      if (!mealsOf.has(g)) mealsOf.set(g, new Set());
      mealsOf.get(g)!.add(m.meal);
    }
    const all: Record<string, LineupSummary> = {};
    for (const [k, v] of ent) {
      const g = groupOf(k);
      const a = all[g] || (all[g] = {
        name: metaOf.get(k)?.group_label || v.name,
        meal: (mealsOf.get(g)?.size ?? 0) > 1 ? "mix" : v.meal,
        qty: 0, refund_qty: 0, gross_revenue: 0, refund_amount: 0, net_revenue: 0, internal_qty: 0, internal_net: 0,
      });
      a.qty += v.qty || 0;
      a.refund_qty += v.refund_qty || 0;
      a.gross_revenue += v.gross_revenue || 0;
      a.refund_amount += v.refund_amount || 0;
      a.net_revenue += v.net_revenue || 0;
      a.internal_qty += v.internal_qty || 0;
      a.internal_net += v.internal_net || 0;
    }
    const pick = (m: "lunch" | "dinner") =>
      Object.fromEntries(ent.filter(([, v]) => (v.meal === "dinner" ? "dinner" : "lunch") === m)) as Record<string, LineupSummary>;
    const lunch = pick("lunch");
    const dinner = pick("dinner");
    const tq = (o: Record<string, LineupSummary>) => Object.values(o).reduce((s, v) => s + (v.qty || 0), 0);
    const tabs: Record<Meal, Record<string, LineupSummary>> = { all, lunch, dinner };
    return {
      ...tabs,
      counts: { all: tq(all), lunch: tq(lunch), dinner: tq(dinner) } as Record<Meal, number>,
      allOrder: [...new Set(lineupMeta.map((m) => m.group || m.id))],
    };
  }, [byLineup, lineupMeta]);
  const noData = !status.loading && !delivery.loading && !status.error && !delivery.error && rows.length === 0;
  const mgrNames = useMemo(
    () => new Map(rows.filter((r) => r.manager_id != null).map((r) => [r.manager_id as number, r.manager_name ?? `계정 ${r.manager_id}`])),
    [rows],
  );

  async function loadRoutes() {
    setRoutesLoading(true);
    setRoutesError("");
    try {
      setRoutesData(await getRouteLegs(date, dwellOpt));
    } catch (e) {
      setRoutesError(e instanceof Error ? e.message : String(e));
      setRoutesData(null);
    } finally {
      setRoutesLoading(false);
    }
  }

  const refreshAll = () => {
    status.refetch().catch(() => {});
    delivery.refetch().catch(() => {});
    loadRoutes().catch(() => {});
  };

  useEffect(() => {
    setSelectedManagerId(null);
    setMeal("all");   // [D2-c4] 날짜 바꾸면 전체 탭
    setMgrMeal("all"); setLuMeal("all");   // [D2-c11]    
    setFocusStop(null);    
    loadRoutes().catch(() => {});
  }, [date]);

  // [S3-P2d-5c] 정차 시간 옵션을 바꾸면 바로 다시 불러옴 (서버가 예상 도착만 다시 계산, NAVER 호출 없음)
  useEffect(() => {
    try { localStorage.setItem(DWELL_KEY, dwellOpt ? String(dwellOpt) : ""); } catch { /* 무시 */ }
    if (dwellFirst.current) { dwellFirst.current = false; return; }
    loadRoutes().catch(() => {});
  }, [dwellOpt]);

  useEffect(() => {
    if (status.data) setLastAt(new Date());
  }, [status.data]);

  useEffect(() => {
    if (selectedManagerId == null) return;
    if (!rows.some((m) => m.manager_id === selectedManagerId)) setSelectedManagerId(null);
  }, [rows, selectedManagerId]);

  useEffect(() => {   // [D2-c4] 중식/석식 탭에 배송지가 없는 매니저는 선택 해제
    if (meal === "all" || selectedManagerId == null || stops.length === 0) return;
    if (!viewStops.some((s) => s.manager_id === selectedManagerId)) setSelectedManagerId(null);
  }, [meal, viewStops, selectedManagerId, stops.length]);

  // 자동 갱신: 오늘·진행 중 날짜 + 사용자가 켠 경우에만
  usePolling(refreshAll, auto.sec * 1000, Boolean(live) && auto.on);

  const busy = status.loading || delivery.loading || routesLoading;
  const error = status.error || delivery.error || routesError;

  // [S3-P2d-2b-2] 남은 경로 미리보기 (버튼으로만 NAVER 호출, 저장·물류비 반영 안 함)
  const viewData = useMemo(() => pickMeal(routesData, meal), [routesData, meal]);   // [D2-c4]
  const routes = useMemo(() => toRoutes(routesData, stops, meal), [routesData, stops, meal]);
  // [P8-0b-3] 매니저별 현황 = 그 표의 식사 탭 기준 첫 출발 (전체 = 가장 이른 회차)
  const mgrDeparts = useMemo(() => new Map<number, Depart | null>(
    (pickMeal(routesData, mgrMeal)?.managers ?? []).map((m) => [m.manager_id, m.depart ?? null])), [routesData, mgrMeal]);
  // [S3-P2k] 지도 마커와 같은 계산 → 노선 상세·지연 목록의 '번호'
  const stopOrder = useMemo(
    () => buildStopOrder(viewStops, phaseOf(st?.state), routesData?.origin ?? null),
    [viewStops, st?.state, routesData?.origin],
  );  
  const pvRows = viewData?.managers.filter((m) => m.remaining_stops > 0) ?? [];
  const pvTarget = selectedManagerId == null ? pvRows : pvRows.filter((m) => m.manager_id === selectedManagerId);
  const pvStale = pvTarget.filter((m) => m.preview_stale).length;

  useEffect(() => { setPvMsg(""); }, [date, selectedManagerId]);

  async function runPreview() {
    setPvBusy(true);
    setPvMsg("");
    try {
      if (selectedManagerId != null) {
        const r = await previewRoute(date, selectedManagerId, meal === "all" ? undefined : meal);   // [D2-c4] 탭 식사로 계산
        setPvMsg(r.cached
          ? "바뀐 곳이 없어 이전 계산을 그대로 표시합니다"
          : `계산 완료 · 호출 ${r.calls}회${r.skipped ? ` · ${r.skipped}곳 연결 불가` : ""}`);
      } else {
        let st: PreviewAllStatus = await startPreviewAll(date);
        while (st.status === "running") {
          setPvMsg(`전체 노선 계산 중 ${st.done ?? 0}/${st.total ?? 0}`);
          await new Promise((res) => setTimeout(res, 2000));
          st = await getPreviewAll(date);
        }
        const failed = st.failed?.length ?? 0;
        setPvMsg(`전체 노선 계산 완료 · 호출 ${st.calls ?? 0}회${failed ? ` · 실패 ${failed}개 노선` : ""}`);
      }
      await loadRoutes();
    } catch (e) {
      setPvMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setPvBusy(false);
    }
  }

  return (
    <PageLayout
      title="배송 대시보드"
      right={
        <>
          <div className="toolbar">
            <input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} />
            {st && <Badge state={st.state} />}
            {est && <Chip tone="warn">예상치 기준</Chip>}
          </div>
          <div className="toolbar toolbar-end">
            {st && (
              <span className="muted small">
                주문 마감 {kstDateTime(st.cutoff_at)} KST{st.cutoff_source === "default" ? " (기본값)" : ""}
              </span>
            )}
            <RefreshControl
              live={Boolean(live)} on={auto.on} sec={auto.sec} busy={busy} lastAt={lastAt}
              onToggle={auto.setOn} onSec={auto.setSec} onRefresh={refreshAll}
            />
          </div>
        </>
      }
    >
      {error && (
        <div className="stack">
          <ErrorBox message={error} />
          <div><RetryButton onClick={refreshAll} /></div>
        </div>
      )}

      {busy && !st && <Spinner />}

      {!error && st && (
        <>
          <StatusCards status={st} byLineup={byLineup} />
          <WarningsBar warnings={st.warnings} />
        </>
      )}

      {/* [D2-c4] 전체 / 중식 / 석식 탭 (석식이 있는 날만) · [D2-c5] 세그먼트 탭 모양 */}
      {!error && mealCount.dinner > 0 && (
        <div className="meal-tabs">{/* [P7-3a-3] 다른 섹션과 같은 작은 탭 · 오른쪽 */}
          <MealSeg value={meal} onChange={setMeal} counts={mealCount} label="식사 구분" />
          <span className="muted small">지도·남은 경로·관제에 적용 · 중식·석식 노선은 각각 출발지에서 시작</span>
        </div>
      )}

      {!error && stops.length > 0 && routesData && (   /* [D2-c8] 호출 수·설명은 항상, 버튼은 남은 경로 있을 때만 */
        <div className="toolbar" style={{ marginTop: 12, flexWrap: "wrap", rowGap: 8 }}>
          {pvTarget.length > 0 && (
            <Button size="sm" variant="primary" disabled={pvBusy || !routesData.enabled} onClick={() => { runPreview().catch(() => {}); }}>
              {pvBusy ? "계산 중…" : selectedManagerId == null ? "전체 노선 남은 경로 미리보기" : "이 노선 남은 경로 미리보기"}
            </Button>
          )}
          {pvStale > 0 && <Chip tone="warn">새 완료 반영 필요 {pvStale}개 노선</Chip>}
          <span className="muted small">
            {pvMsg || `실선 = 완료 순서대로 이은 실제 경로 · 점선 = 남은 경로 예상(물류비 미반영) · 오늘 호출 ${routesData.calls_today}/${routesData.daily_limit}`}
          </span>
        </div>
      )}

      {!error && stops.length > 0 && (
        <MapSection
          stops={viewStops}
          mealTab={meal}
          routes={routes}

          state={st?.state}          
          selectedManagerId={selectedManagerId}
          onSelectManager={setSelectedManagerId}
          autoFitKey={`${date}:${meal}:${selectedManagerId ?? "all"}`}
          loading={delivery.loading}
          routesLoading={routesLoading}
          focusStop={focusStop}
        />        
      )}

      <div id="dash-map-anchor" />
      {!error && viewData && viewData.managers.length > 0 && (
        <ControlTable
          data={viewData}
          names={mgrNames}
          selected={selectedManagerId}
          onSelect={setSelectedManagerId}
          live={liveNow}
          dwellOpt={dwellOpt}
          onDwell={setDwellOpt}
          noOf={(mid, id) => stopOrder.get(`${mid}:${id}`)}          
          canExclude={canExclude} canRelease={canRelease}
          onFocusStop={(id) => {
            setFocusStop((p) => ({ id, n: (p?.n ?? 0) + 1 }));
            document.querySelector(".map-box")?.scrollIntoView({ behavior: "smooth", block: "center" });
          }}
          onChanged={() => { void loadRoutes(); }}
        />
      )}


      {!error && noData && (
        <EmptyState
          title="해당 날짜 데이터가 없습니다"
          description="주문/배송 데이터가 없는 날짜이거나 아직 집계되지 않았습니다."
        />
      )}

{!error && rows.length > 0 && (
        <Panel
          title={`매니저별 현황${est ? " (예상)" : ""}`}
          right={
            <div className="sec-tools">{/* [D2-c11] */}
              {mealCount.dinner > 0 && <MealSeg value={mgrMeal} onChange={setMgrMeal} counts={mealCount} label="매니저별 식사 구분" />}
              <span className="muted small">금액 VAT 제외{internalOn ? " · 직원식 금액 제외" : ""}</span>
            </div>
          }
        >
          <ManagerTable rows={mgrRows} stops={mgrStops} showProgress={showProgress} meta={lineupMeta} departs={mgrDeparts} />
        </Panel>
      )}

      {!error && Object.keys(byLineup).length > 0 && (
        <Panel
          title={`라인업별${est ? " (예상)" : ""}`}
          right={
            <div className="sec-tools">{/* [D2-c12] 상품 기준 탭 · 탭 숫자 = 판매 수량 */}
              {luTabs.counts.dinner > 0 && <MealSeg value={luMeal} onChange={setLuMeal} counts={luTabs.counts} label="라인업별 식사 구분" />}
              <span className="muted small">VAT 제외 · {luMeal === "all" ? "같은 라인업 중식·석식 합산" : "상품 식사 기준"}</span>
            </div>
          }
        >
          <LineupTable byLineup={luTabs[luMeal]} internalOn={internalOn} order={luMeal === "all" ? luTabs.allOrder : lineupMeta.map((m) => m.id)} />
        </Panel>
      )}

      {!error && <InternalBlock internal={st?.internal} est={est} />}
    </PageLayout>
  );
}
