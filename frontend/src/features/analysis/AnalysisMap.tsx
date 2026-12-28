import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Panel from "@/components/ui/Panel";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/analysis";
import type { BasisView, MapBase, MapCellM, MapGu, MapPoint, MapRoute, MapView, Meal, RouteMetric, RouteView } from "@/api/analysis";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";
import { loadNaverMaps } from "@/features/map/MapSection";
import { arrowPoints, metersPerPixel, offsetPath, type GeoPt } from "@/features/map/routeGeom";   // [P8-b-2j-2] 대시보드 배송 지도와 같은 선 그리기

/* [P8-b-2d · P8-b-2e · P8-b-2f] 매출·비용 지도 — 탭 [권역 현황 | 배송지 | 권역 분석 | 격자 | 노선]. 금액 = /analysis/map·/analysis/route 그대로 (합계·저장값 불변)
 * 선택 = 그림자 + 진한 색 + 흰 테두리로 띄움 · 해제 = 같은 대상 다시 클릭 · 빈 지도 클릭 · Esc · '해제' 버튼 */
type Tab = "stat" | "points" | "gu" | "grid" | "routes";
type StatKey = "meals" | "addr" | "accounts" | "rev" | "cost" | "ratio";
type GuMetric = "mul" | "excess" | "density";
type GridMetric = "excess" | "density";
type GeoFeature = { properties: { gu: string }; geometry: { type: string; coordinates: any } };
type Shape = { rings: number[][][]; bounds: [number, number, number, number]; center: [number, number] };
type Fill = { color: string; opacity: number };
type LL2 = [number, number];

const BAND_COLOR = ["#1d4ed8", "#60a5fa", "#a3a3a3", "#f59e0b", "#dc2626"];
const ZERO_COLOR = "#374151";
const TYPE_ORDER = ["zero", "far", "dwell", "rare", "small", "high", "normal", "good"];
const HIGH_TYPES = ["zero", "far", "dwell", "rare", "small", "high"];
const TYPE_COLOR: Record<string, string> = {
  zero: "#111827", far: "#dc2626", dwell: "#ea580c", rare: "#9333ea", small: "#d97706", high: "#be123c", normal: "#9ca3af", good: "#2563eb",
};
const DENS_COLOR = ["#bfe6fb", "#7dd3fc", "#38bdf8", "#0ea5e9", "#0369a1"];   // [P8-b-2f] 2d 계열 · 낮은 단계 한 톤 진하게 · 높은 단계 밝게
const STAT_COLOR = ["#d4dcff", "#c7d2fe", "#a5b4fc", "#818cf8", "#4f46e5"];
const ROUTE_PAL = ["#2563eb", "#16a34a", "#9333ea", "#ea580c", "#0891b2", "#c026d3", "#65a30d", "#d97706", "#4f46e5", "#0d9488", "#db2777", "#7c3aed", "#059669", "#b45309", "#0284c7", "#a21caf", "#15803d", "#e11d48"];   // 노선 구분 색
const RANK_COLOR = ["#b91c1c", "#f97316", "#eab308", "#60a5fa", "#1d4ed8"];
const RANK_LABEL = ["선택 지표 상위 20%", "20~40%", "40~60%", "60~80%", "하위 20%"];
/* [P8-b-2e] 노선 비교 지표 · 비용 구성 */
const RMETRICS: Array<[RouteMetric, string]> = [["per_stop", "건당 비용"], ["cost", "일 비용"], ["ratio", "물류비율"]];
const RMETRIC_NAME: Record<RouteMetric, string> = { per_stop: "건당 비용", cost: "일 비용", ratio: "물류비율" };
const RMETRIC_DESC: Record<RouteMetric, string> = {
  per_stop: "건당 비용 = 그날 노선 물류비 ÷ 배송 곳 수",
  cost: "일 비용 = 그날 노선 물류비 전체 (물류비 화면과 같음 · 인건비 비중이 커서 날짜 차이가 작음)",
  ratio: "물류비율 = 그날 노선 물류비 ÷ 그날 배송 순매출",
};
const REASON_SHORT: Record<string, string> = { parts: "구성", stops_low: "건수↓", stops_high: "건수↑", rev_low: "매출↓", km: "거리", density: "분산", rare: "드문 곳" };
type PartKey = "labor" | "incentive" | "extras" | "car" | "other";
const PART_KEYS: PartKey[] = ["labor", "incentive", "extras", "car", "other"];
const PART_COLOR: Record<PartKey, string> = { labor: "#64748b", incentive: "#0ea5e9", extras: "#f97316", car: "#a855f7", other: "#cbd5e1" };
const DET: CSSProperties = { border: "1px solid #e2e8f0", borderRadius: 6, padding: "4px 8px", margin: "4px 0" };
const SUM: CSSProperties = { cursor: "pointer", fontWeight: 600, fontSize: 13 };
const mFmt = (m: RouteMetric, v: number | null | undefined) => (v == null ? "-" : m === "ratio" ? `${v}%` : won(Math.round(v)));
const GRID_SIZES = ["500", "1000", "3000", "5000"] as const;
type GridSize = (typeof GRID_SIZES)[number];
const STATS: Array<[StatKey, string]> = [["meals", "식수"], ["addr", "배송지 수"], ["accounts", "고객사 수"], ["rev", "순매출"], ["cost", "물류비"], ["ratio", "물류비율"]];
const WDS = "월화수목금토일";
const GEO_URL = `${import.meta.env.BASE_URL}geo/seoul_gu_20261001.json`;
const NO_GU = "구 미확인";
const CENTER = { lat: 37.5172, lng: 127.0473 };
const SHADOW: Array<[number, number]> = [[1.8, 0.07], [1.2, 0.1], [0.6, 0.14]];   // [P8-b-2f] 부드러운 그림자 3겹 (오프셋 배수, 진하기)
const SEOUL_TABS: Tab[] = ["stat", "gu", "grid"];   // [P8-b-2f] 처음·전체 = 서울 구 전체
const M_PER_DEG = (Math.PI * 6_371_008.8) / 180;
const DOT: CSSProperties = { display: "inline-block", width: 10, height: 10, borderRadius: "50%", marginRight: 4, verticalAlign: "middle" };
const CLICK: CSSProperties = { cursor: "pointer" };
const DASHED: CSSProperties = { border: "1px dashed #94a3b8", borderRadius: 6, padding: "4px 8px" };
const BOX: CSSProperties = { background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: "6px 10px", margin: "6px 0" };
const CTRL: CSSProperties = { position: "absolute", top: 10, right: 10, zIndex: 100, display: "flex", flexDirection: "column", gap: 4 };
const CTRL_BTN: CSSProperties = { minWidth: 56, height: 30, background: "#fff", border: "1px solid #cbd5e1", borderRadius: 6, cursor: "pointer", fontSize: 13, boxShadow: "0 1px 2px rgba(0,0,0,.15)" };
const CREDIT: CSSProperties = { position: "absolute", left: 8, bottom: 8, zIndex: 100, fontSize: 10, background: "rgba(255,255,255,.85)", padding: "1px 6px", borderRadius: 4 };
const PILL: CSSProperties = { border: "1px solid #cbd5e1", borderRadius: 14, padding: "2px 10px", background: "#fff", fontSize: 12, cursor: "pointer", margin: "0 4px 4px 0" };
const PILL_ON: CSSProperties = { ...PILL, background: "#1e293b", color: "#fff", borderColor: "#1e293b" };
const KPI_GRID: CSSProperties = { display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 6, marginBottom: 8 };
const KPI: CSSProperties = { background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 8, padding: "6px 8px" };
const ORIGIN_HTML = `<div style="transform:translate(-50%,-50%);background:#111827;color:#fff;font-size:11px;padding:2px 6px;border-radius:4px;white-space:nowrap">출발지</div>`;

const bandColor = (b: number | null | undefined) => (b == null ? ZERO_COLOR : BAND_COLOR[b] ?? ZERO_COLOR);
const typeColor = (t: string | null | undefined) => TYPE_COLOR[t ?? ""] ?? ZERO_COLOR;
const mulTxt = (m: number | null | undefined) => (m == null ? "-" : `×${m}`);
const pctTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}%`);
const kmTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}km`);
const minTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}분`);
const wonN = (v: number | null | undefined) => (v == null ? "-" : won(Math.round(v)));
const signedWon = (v: number) => (v > 0 ? `+${won(v)}` : won(v));
const manWon = (v: number) => `${v > 0 ? "+" : ""}${num(Math.round(v / 10000))}만`;
const sizeLabel = (s: string) => (Number(s) >= 1000 ? `${Number(s) / 1000}km` : `${s}m`);
const ringsOf = (f: GeoFeature): number[][][] => {
  const g = f.geometry;
  if (g?.type === "Polygon") return [g.coordinates[0]];
  if (g?.type === "MultiPolygon") return (g.coordinates as number[][][][]).map((p) => p[0]);
  return [];
};
const breaks = (vals: Array<number | null>) => {
  const xs = vals.filter((v): v is number => v != null && v > 0).sort((a, b) => a - b);
  if (!xs.length) return [] as number[];
  return [0.2, 0.4, 0.6, 0.8].map((f) => Math.round(xs[Math.min(xs.length - 1, Math.floor(xs.length * f))] * 10) / 10);
};
const scale = (v: number | null, br: number[], pal: string[]) => {
  if (!br.length) return pal[0];
  const i = br.findIndex((t) => (v ?? 0) <= t);
  return pal[i < 0 ? br.length : i];
};
const excFill = (v: number, max: number): Fill => ({ color: v >= 0 ? "#dc2626" : "#2563eb", opacity: 0.3 + 0.55 * (max ? Math.min(1, Math.abs(v) / max) : 0) });
const tagHtml = (title: string, sub: string, strong: boolean) =>
  `<div style="transform:translate(-50%,-50%);white-space:nowrap;text-align:center;font-size:${strong ? 13 : 11}px;line-height:1.25;color:#111827;`
  + `text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff;font-weight:${strong ? 800 : 500};pointer-events:none">${title}<br/><span style="font-size:${strong ? 12 : 10}px">${sub}</span></div>`;
const cellKey = (lat: number, lng: number, size: number, o: { lat: number; lng: number }) => {
  const kx = M_PER_DEG * Math.cos((o.lat * Math.PI) / 180);
  return `${Math.floor(((lat - o.lat) * M_PER_DEG) / size)}:${Math.floor(((lng - o.lng) * kx) / size)}`;
};

function Kv({ items }: { items: Array<[string, string]> }) {
  return (
    <table className="small" style={{ width: "100%" }}>
      <tbody>{items.map(([k, v]) => <tr key={k}><td className="muted">{k}</td><td className="num">{v}</td></tr>)}</tbody>
    </table>
  );
}

function TypeBar({ types, names }: { types: Record<string, number>; names: Record<string, string> }) {
  const ks = TYPE_ORDER.filter((k) => types[k]);
  const tot = ks.reduce((a, k) => a + types[k], 0);
  if (!tot) return null;
  return (
    <div style={{ margin: "6px 0" }}>
      <div style={{ display: "flex", height: 10, borderRadius: 4, overflow: "hidden" }}>
        {ks.map((k) => <div key={k} title={`${names[k] ?? k} ${types[k]}곳`} style={{ width: `${(types[k] * 100) / tot}%`, background: typeColor(k) }} />)}
      </div>
      <div className="small">{ks.map((k) => <span key={k} style={{ marginRight: 8 }}><span style={{ ...DOT, background: typeColor(k) }} />{names[k] ?? k} {types[k]}</span>)}</div>
    </div>
  );
}

function Factor({ label, v, max, note }: { label: string; v: number; max: number; note: string | null }) {
  const w = max ? Math.min(100, (Math.abs(v) * 100) / max) : 0;
  return (
    <div style={{ margin: "6px 0" }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}><span>{label}</span><b>{signedWon(v)}</b></div>
      <div style={{ height: 8, background: "#e2e8f0", borderRadius: 4 }}>
        <div style={{ width: `${w}%`, height: 8, borderRadius: 4, background: v > 0 ? "#dc2626" : "#2563eb" }} />
      </div>
      {note && <div className="muted">{note}</div>}
    </div>
  );
}

function PtList({ list, names, onPick }: { list: MapPoint[]; names: Record<string, string>; onPick: (p: MapPoint) => void }) {
  return (
    <DataTable columns={[{ label: `배송지 ${list.length}곳 (초과 비용 순)` }, { label: "평균 대비", num: true }, { label: "초과", num: true }]}>
      {[...list].sort((a, b) => b.excess - a.excess).map((p) => (
        <tr key={p.address_id} style={CLICK} onClick={() => onPick(p)}>
          <td><span style={{ ...DOT, background: typeColor(p.type) }} />{p.name ?? p.address_id}
            <div className="small muted">{names[p.type] ?? "-"} · 하루 {p.per_day ?? "-"}건 · {kmTxt(p.km_per)}/건</div></td>
          <td className="num">{mulTxt(p.mul)}</td><td className="num">{num(p.excess)}</td>
        </tr>
      ))}
    </DataTable>
  );
}

/* [P8-b-2e] 권역 상세 펼침 목록 — 지도 점 기준 (금액 = 지도 몫 · 고객사 금액 = 배송지 안 고객사 몫 합) */
function GuLists({ g, list, names, onPick, statAcc }: { g: MapGu; list: MapPoint[]; names: Record<string, string>; onPick: (p: MapPoint) => void; statAcc?: number | null }) {
  const acc = new Map<number, { key: number; name: string; rev: number; cost: number; n: number; addr: number; pts: MapPoint[] }>();
  for (const p of list) for (const a of p.accounts) {
    const x = acc.get(a.key) ?? { key: a.key, name: a.name, rev: 0, cost: 0, n: 0, addr: 0, pts: [] as MapPoint[] };
    x.rev += a.rev; x.cost += a.cost; x.n += a.n; x.addr += 1; x.pts.push(p);
    acc.set(a.key, x);
  }
  const rows = [...acc.values()].sort((a, b) => b.rev - a.rev);
  const byType = TYPE_ORDER.map((k) => [k, list.filter((p) => p.type === k)] as [string, MapPoint[]]).filter(([, l]) => l.length > 0);
  return (
    <div style={{ marginTop: 6 }}>
      <details style={DET}>
        <summary style={SUM}>포함 고객사 목록 ({num(rows.length)}곳)</summary>
        {statAcc != null && statAcc !== rows.length && <p className="small muted">권역 현황 고객사 수 {num(statAcc)}곳과 다름 — 이 목록은 좌표가 있는 지도 점 기준 (권역 현황은 배송 기록 기준)</p>}
        <DataTable columns={[{ label: "고객사 (클릭 = 배송지 상세)" }, { label: "배송지", num: true }, { label: "방문", num: true }, { label: "순매출", num: true }, { label: "물류비율", num: true }]}>
          {rows.map((a) => (
            <tr key={a.key} style={CLICK} onClick={() => { if (a.pts[0]) onPick(a.pts[0]); }}>
              <td>{a.name}</td><td className="num">{a.addr}</td><td className="num">{num(a.n)}</td><td className="num">{num(a.rev)}</td>
              <td className="num">{a.rev > 0 ? `${Math.round((a.cost * 1000) / a.rev) / 10}%` : "-"}</td>
            </tr>
          ))}
        </DataTable>
      </details>
      <details style={DET} open>
        <summary style={SUM}>포함 배송지 목록 ({num(list.length)}곳)</summary>
        <PtList list={list} names={names} onPick={onPick} />
      </details>
      <details style={DET}>
        <summary style={SUM}>유형별 배송지</summary>
        {byType.map(([k, l]) => (
          <div key={k} className="small" style={{ margin: "4px 0" }}>
            <span style={{ ...DOT, background: typeColor(k) }} /><b>{names[k] ?? k} {l.length}곳</b>{" "}
            {[...l].sort((a, b) => b.excess - a.excess).slice(0, 30).map((p, i) => (
              <span key={p.address_id} style={CLICK} onClick={() => onPick(p)}>{i ? " · " : ""}{p.name ?? p.address_id}</span>
            ))}
            {l.length > 30 ? " 외" : ""}
          </div>
        ))}
      </details>
      <details style={DET}>
        <summary style={SUM}>담당 노선 ({g.mgrs.length}개 · 이 구 방문 점유)</summary>
        <DataTable columns={[{ label: "노선" }, { label: "방문", num: true }, { label: "점유", num: true }]}>
          {g.mgrs.map((m) => <tr key={m.key}><td>{m.name}</td><td className="num">{num(m.n)}</td><td className="num">{pctTxt(m.share)}</td></tr>)}
        </DataTable>
      </details>
    </div>
  );
}

function PointDetail({ p, base, names, descs, avg }: { p: MapPoint; base: MapBase | null; names: Record<string, string>; descs: Record<string, string>; avg: number | null }) {
  const w = p.why;
  const mx = Math.max(Math.abs(w.cost), Math.abs(w.rev), Math.abs(p.excess), 1);
  const has = (k: string) => p.reasons.includes(k);
  const rows: Array<[string, string, string, boolean]> = base ? [
    ["건당 매출", wonN(w.per.rev), `평균 ${wonN(base.rev_per)} · 중앙 ${wonN(base.rev_med)} · 하위 25% ${wonN(base.rev_q)}`, has("small")],
    ["건당 물류비", wonN(w.per.cost), `평균 ${wonN(base.cost_per)} (직접 ${num(base.direct_per ?? 0)} + 공통 ${num(base.common_per ?? 0)})`, (p.mul ?? 0) > base.high],
    ["건당 이동 거리", kmTxt(w.per.km), `중앙 ${kmTxt(base.km_med)} · 상위 10% ${kmTxt(base.km_q)}`, has("far")],
    ["건당 처리 시간", minTxt(w.per.dwell), `중앙 ${minTxt(base.dwell_med)} · 상위 10% ${minTxt(base.dwell_q)}`, has("dwell")],
    ["방문율", w.per.visit_rate == null ? "-" : `${w.per.visit_rate}% (${num(w.per.visit_days)}/${num(base.days)}일)`, `저빈도 = ${Math.round(base.rare * 100)}% 미만`, has("rare")],
  ] : [];
  return (
    <>
      <p><span style={{ ...DOT, background: typeColor(p.type) }} /><b>{p.name ?? `배송지 ${p.address_id}`}</b> <span className="muted small">{p.gu ?? ""} · {p.route_name ?? "노선 -"}</span></p>
      <p className="small">
        {p.reasons.map((k) => <span key={k} style={{ marginRight: 4 }}><Chip tone={k === "normal" || k === "good" ? "neutral" : "caution"} title={descs[k]}>{names[k] ?? k}</Chip></span>)}
        <span className="muted"> {descs[p.type] ?? ""}</span>
      </p>
      <div style={BOX} className="small">
        <div>평균 물류비율 {pctTxt(avg)}이면 적정 물류비 <b>{won(p.cost - p.excess)}</b> → 실제 <b>{won(p.cost)}</b> · 초과 <b>{signedWon(p.excess)}</b> ({mulTxt(p.mul)})</div>
        <Factor label={`비용 요인 — 건당 물류비가 기준보다 ${w.cost > 0 ? "높음" : "낮음"}`} v={w.cost} max={mx}
          note={`직접비 ${signedWon(w.direct)} · 공통비 몫 ${signedWon(w.common)}${w.other ? ` · 추정 ${signedWon(w.other)}` : ""}`} />
        <Factor label={`매출 요인 — 건당 매출이 기준보다 ${w.rev > 0 ? "낮음" : "높음"}`} v={w.rev} max={mx} note={null} />
        <div className="muted">비용 요인 + 매출 요인 = 초과 비용 (원 단위 일치) · 음수 = 기준보다 유리</div>
      </div>
      {rows.length > 0 && (
        <DataTable columns={[{ label: "항목" }, { label: "이 배송지", num: true }, { label: "기준 (이 기간 배송지 분포)" }]}>
          {rows.map(([k, v, b, flag]) => (
            <tr key={k}><td>{k}{flag && <> <Chip tone="caution">해당</Chip></>}</td><td className="num">{v}</td><td className="small muted">{b}</td></tr>
          ))}
        </DataTable>
      )}
      <Kv items={[["방문", `${num(p.n)}회 (하루 ${p.per_day ?? "-"}건)`], ["순매출", won(p.rev)],
        ["물류비 구성", `직접 ${num(p.direct)} + 공통 ${num(p.common)}${p.est ? ` + 추정 ${num(p.est)}` : ""}`]]} />
      {p.accounts.length > 0 && (
        <DataTable columns={[{ label: "고객사" }, { label: "순매출", num: true }, { label: "물류비", num: true }, { label: "방문", num: true }]}>
          {p.accounts.map((a) => <tr key={a.key}><td>{a.name}</td><td className="num">{num(a.rev)}</td><td className="num">{num(a.cost)}</td><td className="num">{num(a.n)}</td></tr>)}
        </DataTable>
      )}
    </>
  );
}

export default function AnalysisMap({ from, to, meal, est, bs }: { from: string; to: string; meal: Meal; est: boolean; bs: BasisView | null }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<any>(null);
  const overlaysRef = useRef<any[]>([]);
  const fitRef = useRef("");
  const hitRef = useRef(false);
  const clearRef = useRef<() => void>(() => {});
  const [ready, setReady] = useState(false);
  const [mapErr, setMapErr] = useState("");
  const [data, setData] = useState<MapView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("stat");
  const [stat, setStat] = useState<StatKey>("rev");
  const [typeOn, setTypeOn] = useState<string[]>([]);
  const [colorBy, setColorBy] = useState<"type" | "band">("type");
  const [guMetric, setGuMetric] = useState<GuMetric>("mul");
  const [size, setSize] = useState<GridSize>("1000");
  const [gridMetric, setGridMetric] = useState<GridMetric>("excess");
  const [pt, setPt] = useState<MapPoint | null>(null);
  const [guSel, setGuSel] = useState<string | null>(null);
  const [cellSel, setCellSel] = useState<string | null>(null);
  const [routeSel, setRouteSel] = useState<number | null>(null);
  const [daySel, setDaySel] = useState<string | null>(null);
  const [rmetric, setRmetric] = useState<RouteMetric>("per_stop");   // [P8-b-2e]
  const [rtHover, setRtHover] = useState<number | null>(null);   // [P8-b-2f] 목록 마우스 = 그 노선만 강조
  const [rv, setRv] = useState<RouteView | null>(null);
  const [rvLoading, setRvLoading] = useState(false);
  const [rvErr, setRvErr] = useState("");
  const [geo, setGeo] = useState<GeoFeature[] | null>(null);
  const [geoErr, setGeoErr] = useState("");

  const clearAll = () => { setPt(null); setGuSel(null); setCellSel(null); setRouteSel(null); setDaySel(null); setRv(null); };
  const [pick, setPick] = useState<string[]>([]);   // [P8-b-2i] 지도에 그릴 일자 (최대 PICK_MAX일, 날짜별 색)
  const [paths, setPaths] = useState<Record<string, DayPathI>>({});
  const [dayHover, setDayHover] = useState<string | null>(null);
  const [zoom, setZoom] = useState(12);   // [P8-b-2j-2] 화면 px 기준 띄우기·화살표 간격
  const fxRef = useRef<any[]>([]);
  // [P8-b-2j-8] 노선 영역 (저장 도로 경로 기반) · 색 = 붙은 노선끼리 다른 색
  const [areas, setAreas] = useState<AreaV | null>(null);
  const [areaErr, setAreaErr] = useState("");
  const areaColor = (k: number): string => {
    const c = areas?.routes.find((x) => x.key === k)?.color;
    return c != null ? AREA_PAL[c % AREA_PAL.length] : routeColor.get(k) ?? "#64748b";
  };
  const ovList = (r: { key: number; kind?: string; overlap?: Array<[number, number, number, (number | null)?]> }): Array<[number, number, number, (number | null)?]> => {
    const ar = areas?.routes.find((x) => x.key === r.key);
    if (!ar) return r.overlap ?? [];
    const same = new Map((r.overlap ?? []).map((x) => [x[0], x[3] ?? null] as [number, number | null]));
    const kindOf = (k: number) => routes.find((y) => y.key === k)?.kind;
    return ar.overlap.filter((x) => kindOf(x[0]) !== "few" && (r.kind !== "main" || kindOf(x[0]) === "main"))
      .map((x) => [x[0], x[1], x[2], same.get(x[0]) ?? null] as [number, number, number, number | null]);
  };
  // [P8-b-2j-3a] 노선 고정 · 여러 날 색 기준 · 한 날씩 보기 · 받은 경로 재사용
  const lockRef = useRef(false);
  const [dayFocus, setDayFocus] = useState<string | null>(null);
  const [dcol, setDcol] = useState<DayColorBy>("metric");
  const dayLineRef = useRef<Map<string, Array<{ pl: any; road: boolean }>>>(new Map());
  const pathsRef = useRef<Record<string, DayPathI>>({});
  const pathKeyRef = useRef("");
  const togglePick = (ds: string) => setPick((cur) => (cur.includes(ds) ? cur.filter((x) => x !== ds) : cur.length >= PICK_MAX ? cur : [...cur, ds]));
  const clearOne = () => {
    if (pt) setPt(null);
    else if (daySel) setDaySel(null);
    else if (routeSel != null) { setRouteSel(null); setRv(null); }
    else { setGuSel(null); setCellSel(null); }
  };
  clearRef.current = clearOne;
  lockRef.current = tab === "routes" && routeSel != null;   // [P8-b-2j-3a] 노선을 고른 동안 지도 빈 곳 클릭으로 해제하지 않음
  const hit = (fn: () => void) => () => { hitRef.current = true; window.setTimeout(() => { hitRef.current = false; }, 60); fn(); };

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    clearAll();
    api.getMap(from, to, meal, est)
      .then((v) => { if (alive) setData(v); })
      .catch((e) => { if (alive) { setData(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [from, to, meal, est]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (routeSel == null) return;
    let alive = true;
    setRvLoading(true);
    setRvErr("");
    api.getRoute(from, to, routeSel, daySel ?? undefined)
      .then((v) => { if (alive) setRv(v); })
      .catch((e) => { if (alive) setRvErr(errText(e)); })
      .finally(() => { if (alive) setRvLoading(false); });
    return () => { alive = false; };
  }, [routeSel, daySel, from, to]);

  useEffect(() => {
    let alive = true;
    fetch(GEO_URL)
      .then((r) => { if (!r.ok) throw new Error(`구 경계 파일을 읽지 못했습니다 (${r.status})`); return r.json(); })
      .then((j) => { if (alive) setGeo((j?.features ?? []) as GeoFeature[]); })
      .catch((e) => { if (alive) setGeoErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") clearRef.current(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  useEffect(() => {
    let alive = true;
    loadNaverMaps().then(() => {
      if (!alive || !boxRef.current || mapRef.current) return;
      const nv = (window as any).naver;
      const map = new nv.maps.Map(boxRef.current, { center: new nv.maps.LatLng(CENTER.lat, CENTER.lng), zoom: 12, scaleControl: true, mapDataControl: false });
      nv.maps.Event.addListener(map, "click", () => { if (!hitRef.current && !lockRef.current) clearRef.current(); });   // [P8-b-2j-3a]
      nv.maps.Event.addListener(map, "zoom_changed", () => setZoom(map.getZoom()));   // [P8-b-2j-2]
      mapRef.current = map;
      setReady(true);
    }).catch((e) => { if (alive) setMapErr(e instanceof Error ? e.message : String(e)); });
    return () => {
      alive = false;
      overlaysRef.current.forEach((o) => o.setMap(null));
      overlaysRef.current = [];
      mapRef.current?.destroy?.();
      mapRef.current = null;
      fitRef.current = "";
      setReady(false);
    };
  }, []);

  const pts = useMemo(() => (data?.points ?? []).filter((p) => p.lat != null && p.lng != null), [data]);
  const typeName = useMemo(() => Object.fromEntries((data?.types ?? []).map((t) => [t.key, t.label])) as Record<string, string>, [data]);
  const typeDesc = useMemo(() => Object.fromEntries((data?.types ?? []).map((t) => [t.key, t.desc])) as Record<string, string>, [data]);
  const gus = useMemo(() => data?.gu ?? [], [data]);
  const gst = useMemo(() => data?.gu_stats ?? {}, [data]);
  const guBy = useMemo(() => new Map(gus.map((g) => [g.gu, g])), [gus]);
  const cells = useMemo(() => data?.grid_m?.[size] ?? [], [data, size]);
  const routes: MapRoute[] = useMemo(() => data?.routes ?? [], [data]);
  const origin = data?.origin ?? null;
  const routeColor = useMemo(() => new Map(routes.map((r, i) => [r.key, ROUTE_PAL[i % ROUTE_PAL.length]] as [number, string])), [routes]);
  const maxRev = useMemo(() => pts.reduce((m, p) => Math.max(m, p.rev), 0), [pts]);
  const hot = useMemo(() => {   // 노선별 비용률을 끌어올리는 배송지 1~3위 (초과 비용 > 0)
    const m = new Map<number, MapPoint[]>();
    for (const r of routes) m.set(r.key, pts.filter((p) => p.route === r.key && p.excess > 0).sort((a, b) => b.excess - a.excess).slice(0, 3));
    return m;
  }, [routes, pts]);

  const statOf = (g: MapGu, k: StatKey): number | null => (k === "meals" ? gst[g.gu]?.meals ?? null : k === "accounts" ? gst[g.gu]?.accounts ?? null
    : k === "addr" ? g.addr : k === "rev" ? g.rev : k === "cost" ? g.cost : g.ratio);
  const statTxt = (k: StatKey, v: number | null) => (v == null ? "-" : k === "rev" || k === "cost" ? `${num(Math.round(v / 10000))}만`
    : k === "ratio" ? `${v}%` : k === "meals" ? `${num(v)}식` : `${num(v)}곳`);
  const statBr = useMemo(() => breaks(gus.map((g) => statOf(g, stat))), [gus, stat, gst]);   // eslint-disable-line react-hooks/exhaustive-deps
  const guBr = useMemo(() => breaks(gus.map((g) => g.per_day)), [gus]);
  const guMax = useMemo(() => gus.reduce((m, g) => Math.max(m, Math.abs(g.excess)), 0), [gus]);
  const cellBr = useMemo(() => breaks(cells.map((c) => c.per_day)), [cells]);
  const cellMax = useMemo(() => cells.reduce((m, c) => Math.max(m, Math.abs(c.excess)), 0), [cells]);

  const guShapes = useMemo(() => {
    const m = new Map<string, Shape>();
    for (const f of geo ?? []) {
      const rings = ringsOf(f);
      if (!rings.length || !f.properties?.gu) continue;
      let s = 90, w = 180, n = -90, e = -180;
      for (const r of rings) for (const [ln, la] of r) { s = Math.min(s, la); n = Math.max(n, la); w = Math.min(w, ln); e = Math.max(e, ln); }
      const big = rings.reduce((a, r) => (r.length > a.length ? r : a), rings[0]);
      m.set(f.properties.gu, { rings, bounds: [s, w, n, e], center: [big.reduce((t, c) => t + c[1], 0) / big.length, big.reduce((t, c) => t + c[0], 0) / big.length] });
    }
    return m;
  }, [geo]);

  const shown = useMemo(() => {
    if (tab === "points") return typeOn.length ? pts.filter((p) => typeOn.includes(p.type)) : pts;
    if (tab === "gu" || tab === "stat") return guSel ? pts.filter((p) => (p.gu ?? NO_GU) === guSel) : [];
    if (tab === "grid") return cellSel && origin ? pts.filter((p) => cellKey(p.lat as number, p.lng as number, Number(size), origin) === cellSel) : [];
    return [] as MapPoint[];
  }, [tab, pts, typeOn, guSel, cellSel, origin, size]);

  const guFill = (g: MapGu): Fill => (guMetric === "mul" ? { color: bandColor(g.band), opacity: 0.55 }
    : guMetric === "excess" ? excFill(g.excess, guMax) : { color: scale(g.per_day, guBr, DENS_COLOR), opacity: 0.7 });
  const guValue = (g: MapGu) => (guMetric === "mul" ? mulTxt(g.mul) : guMetric === "excess" ? manWon(g.excess) : `하루 ${g.per_day ?? "-"}건`);
  const cellFill = (c: MapCellM): Fill => (gridMetric === "excess" ? excFill(c.excess, cellMax) : { color: scale(c.per_day, cellBr, DENS_COLOR), opacity: 0.65 });

  const fitBox = (s: number, w: number, n: number, e: number, pad = 40) => {
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!map || !nv) return;
    map.fitBounds(new nv.maps.LatLngBounds(new nv.maps.LatLng(s, w), new nv.maps.LatLng(n, e)), { top: pad, right: pad, bottom: pad, left: pad });
  };
  const fitCoords = (xs: LL2[]) => {
    if (xs.length < 2) return;
    const la = xs.map(([a]) => a), ln = xs.map(([, b]) => b);
    fitBox(Math.min(...la), Math.min(...ln), Math.max(...la), Math.max(...ln));
  };
  const fitSeoul = () => {   // [P8-b-2f] 서울 구 경계 전체
    if (!guShapes.size) return false;
    let s0 = 90, w0 = 180, n0 = -90, e0 = -180;
    guShapes.forEach((sh) => { const [a, b, c, d] = sh.bounds; s0 = Math.min(s0, a); w0 = Math.min(w0, b); n0 = Math.max(n0, c); e0 = Math.max(e0, d); });
    fitBox(s0, w0, n0, e0, 12);
    return true;
  };
  const fitAll = (t: Tab = tab) => {
    if (SEOUL_TABS.includes(t) && fitSeoul()) return;
    if (pts.length === 0) return;
    const q = (xs: number[], f: number) => xs[Math.min(xs.length - 1, Math.max(0, Math.floor(xs.length * f)))];
    const la = pts.map((p) => p.lat as number).sort((a, b) => a - b);
    const ln = pts.map((p) => p.lng as number).sort((a, b) => a - b);
    fitBox(q(la, 0.025), q(ln, 0.025), q(la, 0.975), q(ln, 0.975), 30);
  };
  const go = (lat: number | null, lng: number | null, zoom = 15) => {
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!map || !nv || lat == null || lng == null) return;
    map.setCenter(new nv.maps.LatLng(lat, lng));
    map.setZoom(zoom);
  };
  const zoomBy = (d: number) => { const map = mapRef.current; if (map) map.setZoom(map.getZoom() + d, true); };

  const pickGu = (g: MapGu) => {
    setPt(null);
    if (guSel === g.gu) { setGuSel(null); return; }
    setGuSel(g.gu);
    const sh = guShapes.get(g.gu);
    if (sh) fitBox(...sh.bounds);
  };
  const pickCell = (c: MapCellM) => {
    setPt(null);
    if (cellSel === c.key) { setCellSel(null); return; }
    setCellSel(c.key);
    fitBox(...c.bounds, 80);
  };
  const pickRoute = (k: number) => {
    setPt(null); setDaySel(null); setRv(null); setRtHover(null); setDayFocus(null);
    setRouteSel(routeSel === k ? null : k);
  };
  const pickPt = (p: MapPoint) => { setPt(p); go(p.lat, p.lng); };
  const changeTab = (t: Tab) => { setTab(t); clearAll(); };
  const hasSel = !!(pt || guSel || cellSel || routeSel != null || daySel);

  useEffect(() => {   // [P8-b-2i] 노선을 고르면 기본 = 현재 지표 상위 5일
    if (!rv || rv.detail) return;
    setPick(rv.days.filter((d) => d.by[rmetric]?.rank != null).sort((a, b) => (a.by[rmetric].rank ?? 0) - (b.by[rmetric].rank ?? 0)).slice(0, 5).map((d) => d.date));
  }, [rv?.manager, rv?.from, rv?.to, rmetric]);   // eslint-disable-line react-hooks/exhaustive-deps

  const supKeys = useMemo(() => routes.filter((r) => r.kind === "support").map((r) => r.key).sort((x, y) => x - y).join(","), [routes]);   // [P8-b-2j-9]
  useEffect(() => {   // [P8-b-2j-8] 노선 탭을 열 때 노선 영역 받기 (서버 30분 재사용) · [P8-b-2j-9] 지도 결과(출발지·대신 노선)가 온 뒤에만
    if (tab !== "routes" || data == null) return;
    if (areas && areas.meta.from === from && areas.meta.to === to && (areas.meta.support ?? []).join(",") === supKeys) return;
    let alive = true;
    setAreas(null); setAreaErr("");
    api.getRouteAreas(from, to, origin?.lat ?? null, origin?.lng ?? null, supKeys ? supKeys.split(",").map(Number) : [])
      .then((v) => { if (alive) setAreas(v); })
      .catch((e) => { if (alive) setAreaErr(errText(e)); });
    return () => { alive = false; };
  }, [tab, data, supKeys]);   // eslint-disable-line react-hooks/exhaustive-deps

  const pathKey = `${routeSel ?? ""}|${from}|${to}`;
  useEffect(() => {   // [P8-b-2j-3a] 선택 일자 저장 도로 경로 — 받은 날은 다시 받지 않음 (노선·기간 바뀌면 비움) · PATHS_CHUNK일씩 동시 요청
    if (pathKeyRef.current !== pathKey) { pathKeyRef.current = pathKey; pathsRef.current = {}; setPaths({}); }
    if (routeSel == null || !rv || rv.manager !== routeSel || pick.length === 0) return;
    const need = pick.filter((d) => !pathsRef.current[d]);
    if (need.length === 0) return;
    let alive = true;
    const chunks: string[][] = [];
    for (let i = 0; i < need.length; i += PATHS_CHUNK) chunks.push(need.slice(i, i + PATHS_CHUNK));
    Promise.all(chunks.map((c) => api.getRoutePaths(from, to, routeSel, c)))
      .then((vs) => {
        if (!alive) return;
        const nx: Record<string, DayPathI> = { ...pathsRef.current };
        for (const d of need) nx[d] = { segs: [], cov: { n: 0, road: 0 } };   // 경로 없는 날도 표시해 다시 묻지 않음
        vs.forEach((v) => Object.assign(nx, v.paths));
        pathsRef.current = nx;
        setPaths(nx);
      })
      .catch((e) => { if (alive) setRvErr(errText(e)); });
    return () => { alive = false; };
  }, [pathKey, pick, rv?.manager]);   // eslint-disable-line react-hooks/exhaustive-deps

  const dayColor = useMemo(() => {   // [P8-b-2j-3a] 선택한 날 색 — 지표 값(선택한 날 안 낮음→높음) · 요일 · 날짜
    const m = new Map<string, string>();
    if (!rv) return m;
    const ds = [...pick].sort();
    const by: Record<string, { wd: number; v: number | null }> = {};
    for (const d of rv.days) by[d.date] = { wd: d.wd, v: d.by[rmetric]?.value ?? null };
    if (dcol === "wd") ds.forEach((x) => m.set(x, WD_PAL[by[x]?.wd ?? 0] ?? "#64748b"));
    else if (dcol === "date") ds.forEach((x, i) => m.set(x, ds.length <= PICK_PAL.length ? PICK_PAL[i] : `hsl(${Math.round((i * 330) / ds.length)}, 72%, 42%)`));
    else {
      const ok = ds.map((x) => by[x]?.v).filter((v): v is number => v != null);
      const lo = ok.length ? Math.min(...ok) : 0, hi = ok.length ? Math.max(...ok) : 0;
      ds.forEach((x) => { const v = by[x]?.v; m.set(x, v == null ? "#94a3b8" : seqColor(hi > lo ? (v - lo) / (hi - lo) : 0.5)); });
    }
    return m;
  }, [rv, pick, dcol, rmetric]);
  const dayEff = dayHover ?? (dayFocus && pick.includes(dayFocus) ? dayFocus : null);

  useEffect(() => {   // [P8-b-2j-3a] 여러 날 선 — 날짜별 Polyline 보관 (강조 변경은 아래 효과에서 setOptions만)
    const map = mapRef.current;
    const nv = (window as any).naver;
    const m = new Map<string, Array<{ pl: any; road: boolean }>>();
    if (ready && map && nv && tab === "routes" && routeSel != null && rv && !rv.detail) {
      for (const ds of [...pick].sort()) {
        const p = paths[ds];
        if (!p) continue;
        const col = dayColor.get(ds) ?? "#64748b";
        const arr: Array<{ pl: any; road: boolean }> = [];
        for (const g of p.segs) {
          if (g.path.length < 2) continue;
          const pl = new nv.maps.Polyline({ map, path: g.path.map(([la, ln]) => new nv.maps.LatLng(la, ln)), strokeColor: col, strokeWeight: 2, strokeOpacity: 0.6,
            strokeStyle: g.road ? "solid" : "shortdash", strokeLineCap: "round", strokeLineJoin: "round", clickable: true, zIndex: 10 });
          nv.maps.Event.addListener(pl, "click", hit(() => setDaySel(ds)));
          nv.maps.Event.addListener(pl, "mouseover", () => setDayHover(ds));
          nv.maps.Event.addListener(pl, "mouseout", () => setDayHover(null));
          arr.push({ pl, road: g.road });
        }
        m.set(ds, arr);
      }
    }
    dayLineRef.current = m;
    return () => { m.forEach((arr) => arr.forEach((x) => x.pl.setMap(null))); };
  }, [ready, tab, routeSel, rv, pick, paths, dayColor]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {   // [P8-b-2j-3a] 강조 = 그날만 (띄운 선·▲는 노선 선 효과) · 나머지 흐리게 · 날 수 많을수록 기본 선 연하게 → 겹친 길이 진해 보임
    const n = dayLineRef.current.size;
    const op = n <= 8 ? 0.85 : n <= 16 ? 0.6 : 0.42;
    const w = n <= 8 ? 2.5 : 2;
    dayLineRef.current.forEach((arr, ds) => arr.forEach(({ pl, road }) => {
      const on = dayEff === ds, dim = dayEff != null && !on;
      pl.setOptions({ strokeWeight: road ? (on ? 2 : w) : (on ? 2.5 : 1.5), strokeOpacity: on ? (road ? 0.2 : 0.9) : dim ? 0.06 : road ? op : op * 0.7, zIndex: on ? 29 : 10 });
    }));
  }, [dayEff, ready, tab, routeSel, rv, pick, paths, dayColor]);

  useEffect(() => {   // 노선 조회 결과에 화면 맞춤
    if (!rv) return;
    if (rv.detail) {
      const st: LL2[] = rv.detail.stops.filter((s) => s.lat != null && s.lng != null).map((s) => [s.lat as number, s.lng as number] as LL2);
      fitCoords(rv.detail.path.length > 1 ? rv.detail.path : st);
    } else fitCoords(rv.days.flatMap((d) => (d.road && d.road.length > 1 ? d.road : d.line)));
  }, [rv]);   // eslint-disable-line react-hooks/exhaustive-deps

  // [P8-b-2j-2] 노선 선 — 대시보드 배송 지도(routeGeom)와 같은 방식. 하루 상세 = 저장 도로 경로 원본 + 진행 방향 오른쪽 3px 띄우기(왕복 = 두 줄) + 화살표
  // 여러 날 = 기존 선 유지, 마우스 올린 날만 화살표. 확대 단계가 바뀌면 이 선만 다시 그림 (다른 마커는 그대로)
  useEffect(() => {
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!ready || !map || !nv || tab !== "routes" || routeSel == null || !rv) return;
    const FX_OFFSET_PX = 3, FX_GAP_PX = 90, FX_ARROWS = 400;
    const out: any[] = [];
    const LL = (la: number, ln: number) => new nv.maps.LatLng(la, ln);
    const toPts = (path: LL2[]): GeoPt[] => path.map(([lat, lng]) => ({ lat, lng }));
    let budget = FX_ARROWS;
    const arrows = (pts: GeoPt[], color: string, mpp: number, z: number) => {
      if (budget <= 0) return;
      for (const a of arrowPoints(pts, FX_GAP_PX * mpp, budget)) {
        budget -= 1;
        out.push(new nv.maps.Marker({ map, position: LL(a.lat, a.lng), clickable: false, zIndex: z,
          icon: { content: `<div style="width:12px;height:12px;line-height:12px;text-align:center;font-size:10px;color:${color};text-shadow:0 0 2px #fff,0 0 2px #fff;transform:rotate(${Math.round(a.deg)}deg)">▲</div>`,
                  anchor: new nv.maps.Point(6, 6) } }));
      }
    };
    if (rv.detail) {
      const d = rv.detail;
      const segs: Array<{ road: boolean; path: LL2[] }> = d.segs && d.segs.length ? d.segs : d.path.length > 1 ? [{ road: true, path: d.path }] : [];
      const mpp = metersPerPixel(zoom, segs.find((g) => g.path.length)?.path[0]?.[0] ?? CENTER.lat);
      for (const g of segs) {
        if (g.path.length < 2) continue;
        if (g.road) {
          const pts = offsetPath(toPts(g.path), FX_OFFSET_PX * mpp);
          out.push(new nv.maps.Polyline({ map, path: pts.map((q) => LL(q.lat, q.lng)), strokeColor: "#b91c1c", strokeWeight: 4, strokeOpacity: 0.9,
            strokeLineCap: "round", strokeLineJoin: "round", clickable: false, zIndex: 5 }));
          arrows(pts, "#7f1d1d", mpp, 6);
        } else {
          out.push(new nv.maps.Polyline({ map, path: g.path.map(([la, ln]) => LL(la, ln)), strokeColor: "#64748b", strokeWeight: 2.5, strokeOpacity: 0.85,
            strokeStyle: "shortdash", clickable: false, zIndex: 4 }));
        }
      }
    } else if (dayEff && paths[dayEff]) {   // [P8-b-2j-3a] 강조한 날 = 오른쪽 3px 띄운 선 + ▲ 진행 방향 + 끝 지점
      const col = dayColor.get(dayEff) ?? "#dc2626";
      const segs = paths[dayEff].segs.filter((g) => g.road && g.path.length > 1);
      const mpp = metersPerPixel(zoom, segs[0]?.path[0]?.[0] ?? CENTER.lat);
      for (const g of segs) {
        const pts = offsetPath(toPts(g.path), FX_OFFSET_PX * mpp);
        out.push(new nv.maps.Polyline({ map, path: pts.map((q) => LL(q.lat, q.lng)), strokeColor: col, strokeWeight: 4, strokeOpacity: 0.95,
          strokeLineCap: "round", strokeLineJoin: "round", clickable: false, zIndex: 30 }));
        arrows(pts, col, mpp, 31);
      }
      const last = segs[segs.length - 1]?.path.slice(-1)[0];
      if (last) out.push(new nv.maps.Marker({ map, position: LL(last[0], last[1]), clickable: false, zIndex: 32,
        icon: { content: `<div style="transform:translate(-50%,-50%);padding:1px 5px;border-radius:8px;background:${col};color:#fff;font-size:10px;font-weight:700;white-space:nowrap;border:1.5px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4)">끝 ${dayEff.slice(5)}</div>`,
                anchor: new nv.maps.Point(0, 0) } }));
    }
    fxRef.current = out;
    return () => { out.forEach((o) => o.setMap(null)); fxRef.current = []; };
  }, [ready, tab, routeSel, rv, paths, dayEff, dayColor, zoom]);

  useEffect(() => {   // 그리기
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!ready || !map || !nv) return;
    overlaysRef.current.forEach((o) => o.setMap(null));
    const out: any[] = [];
    const LL = (la: number, ln: number) => new nv.maps.LatLng(la, ln);
    const tag = (la: number, ln: number, html: string, z: number) => {
      out.push(new nv.maps.Marker({ map, position: LL(la, ln), clickable: false, icon: { content: html, anchor: new nv.maps.Point(0, 0) }, zIndex: z }));
    };
    const poly = (r: number[][], o: any) => { const pg = new nv.maps.Polygon({ map, paths: [r.map(([ln, la]) => LL(la, ln))], ...o }); out.push(pg); return pg; };
    const line = (path: LL2[], o: any) => { const pl = new nv.maps.Polyline({ map, path: path.map(([la, ln]) => LL(la, ln)), ...o }); out.push(pl); return pl; };
    const raise = (rings: number[][][], color: string, onClick: () => void) => {   // [P8-b-2f] 선택 = 부드러운 그림자 + 얇은 진한 테두리
      let bs = 90, bn = -90, bw = 180, be = -180;
      for (const r of rings) for (const [ln, la] of r) { bs = Math.min(bs, la); bn = Math.max(bn, la); bw = Math.min(bw, ln); be = Math.max(be, ln); }
      const k0 = Math.max(0.0003, Math.min(0.0025, Math.max(bn - bs, be - bw) * 0.015));
      SHADOW.forEach(([k, op], idx) => { for (const r of rings) poly(r.map(([ln, la]) => [ln + k0 * k * 0.8, la - k0 * k]), { fillColor: "#0f172a", fillOpacity: op, strokeOpacity: 0, clickable: false, zIndex: 4 + idx }); });
      for (const r of rings) {
        const pg = poly(r, { fillColor: color, fillOpacity: 0.9, strokeColor: "#1e293b", strokeWeight: 1.5, strokeOpacity: 0.85, clickable: true, zIndex: 8 });
        nv.maps.Event.addListener(pg, "click", hit(onClick));
      }
    };
    if (tab === "stat" || tab === "gu") {
      guShapes.forEach((sh, name) => {
        const g = guBy.get(name);
        const f: Fill = !g ? { color: "#e5e7eb", opacity: 0.25 } : tab === "stat" ? { color: scale(statOf(g, stat), statBr, STAT_COLOR), opacity: 0.78 } : guFill(g);
        const on = guSel === name;
        if (on && g) raise(sh.rings, f.color, () => pickGu(g));
        else for (const r of sh.rings) {
          const pg = poly(r, { fillColor: f.color, fillOpacity: guSel ? f.opacity * 0.35 : f.opacity, strokeColor: "#475569", strokeWeight: 1.2, strokeOpacity: 0.7, clickable: !!g, zIndex: 1 });
          if (g) nv.maps.Event.addListener(pg, "click", hit(() => pickGu(g)));
        }
        if (!guSel || on) tag(sh.center[0], sh.center[1], tagHtml(name, g ? (tab === "stat" ? statTxt(stat, statOf(g, stat)) : guValue(g)) : "배송 없음", on), on ? 30 : 20);
      });
    } else if (tab === "grid") {
      guShapes.forEach((sh) => { for (const r of sh.rings) line(r.map(([ln, la]) => [la, ln] as LL2), { strokeColor: "#64748b", strokeWeight: 1, strokeOpacity: 0.5, clickable: false, zIndex: 2 }); });
      for (const c of cells) {
        const [s, w, n, e] = c.bounds;
        const f = cellFill(c);
        const on = cellSel === c.key;
        if (on) { const k0 = Math.max(0.0003, Math.min(0.0025, (n - s) * 0.04)); SHADOW.forEach(([k, op], idx) => out.push(new nv.maps.Rectangle({ map, bounds: new nv.maps.LatLngBounds(LL(s - k0 * k, w + k0 * k * 0.8), LL(n - k0 * k, e + k0 * k * 0.8)), fillColor: "#0f172a", fillOpacity: op, strokeOpacity: 0, clickable: false, zIndex: 4 + idx }))); }
        const rect = new nv.maps.Rectangle({ map, bounds: new nv.maps.LatLngBounds(LL(s, w), LL(n, e)), fillColor: f.color,
          fillOpacity: on ? 0.92 : cellSel ? f.opacity * 0.4 : f.opacity, strokeColor: on ? "#1e293b" : "#475569", strokeWeight: on ? 1.5 : 1, strokeOpacity: on ? 0.85 : 0.55, clickable: true, zIndex: on ? 8 : 3 });
        nv.maps.Event.addListener(rect, "click", hit(() => pickCell(c)));
        out.push(rect);
      }
      if (origin) tag(origin.lat, origin.lng, ORIGIN_HTML, 30);
    } else if (tab === "routes") {
      if (routeSel == null) {
        const amap = new Map((areas?.routes ?? []).map((x) => [x.key, x]));   // [P8-b-2j-8] 경로 기반 영역 + 이름표 (실패 시 배송지 기준)
        const hr = rtHover != null ? routes.find((x) => x.key === rtHover) : undefined;
        for (const r of routes) {
          if (r.kind === "few") continue;
          const sup = r.kind === "support";
          const col = areaColor(r.key);
          const hv = rtHover === r.key, dim = rtHover != null && !hv;
          const ov = dim && !sup && !!hr && ovList(hr).some((x) => x[0] === r.key);
          const ar = amap.get(r.key);
          const rings = ar ? ar.rings : areaErr ? (r.blob ?? []) : [];
          if (rings.length) {
            const pg = new nv.maps.Polygon({ map, paths: rings.map((rg) => rg.map(([la, ln]) => LL(la, ln))), fillColor: col,
              fillOpacity: sup ? (hv ? 0.1 : 0) : hv ? 0.38 : ov ? 0.12 : dim ? 0.03 : 0.16,
              strokeColor: col, strokeWeight: hv ? 3.5 : ov ? 2.5 : sup ? 1.6 : 2.2,
              strokeOpacity: hv ? 1 : ov ? 0.95 : dim ? 0.2 : sup ? 0.75 : 0.9, strokeStyle: sup ? "shortdash" : "solid",
              clickable: true, zIndex: hv ? 5 : ov ? 3 : sup ? 1 : 2 });
            nv.maps.Event.addListener(pg, "click", hit(() => pickRoute(r.key)));
            out.push(pg);
          }
          const lb = ar?.label ?? (rings.length ? r.center : null);
          if (lb && (!dim || ov)) {
            const html = `<div style="transform:translate(-50%,-50%);white-space:nowrap;padding:2px 7px;border-radius:10px;font-size:${hv ? 12 : 11}px;font-weight:700;cursor:pointer;`
              + (sup ? `background:#fff;color:${col};border:1.5px dashed ${col};` : `background:${col};color:#fff;border:1.5px solid #fff;`)
              + `box-shadow:0 1px 4px rgba(0,0,0,.35)">${shortRoute(r.name)}${hv ? ` · ${ar ? ar.km2 : r.blob_km2 ?? "-"}㎢` : ""}</div>`;
            const mk = new nv.maps.Marker({ map, position: LL(lb[0], lb[1]), icon: { content: html, anchor: new nv.maps.Point(0, 0) }, zIndex: hv ? 70 : 45 });
            nv.maps.Event.addListener(mk, "click", hit(() => pickRoute(r.key)));
            out.push(mk);
          }
        }
        hot.forEach((list, rk) => list.forEach((p, i) => {
          if (rtHover !== rk && pt?.address_id !== p.address_id) return;   // [P8-b-2j-8] 핀 = 마우스 올린 노선만
          const rc0 = areaColor(rk); const dim = rtHover != null && rtHover !== rk; const rn = (routes.find((x) => x.key === rk)?.name ?? "").replace(/"/g, "");
          const on = pt?.address_id === p.address_id;
          const html = `<div title="${rn} · ${i + 1}위 · ${(p.name ?? "").replace(/"/g, "")} · 초과 ${num(p.excess)}원" style="transform:translate(-50%,-50%);width:${on ? 26 : rtHover === rk ? 20 : 12}px;height:${on ? 26 : rtHover === rk ? 20 : 12}px;border-radius:50%;background:${rc0};opacity:${dim ? 0.18 : 1};color:#fff;font-size:11px;font-weight:700;`
            + `display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.5);cursor:pointer">${on || rtHover === rk ? i + 1 : ""}</div>`;
          const mk = new nv.maps.Marker({ map, position: LL(p.lat as number, p.lng as number), icon: { content: html, anchor: new nv.maps.Point(0, 0) }, zIndex: on ? 60 : 40 - i });
          nv.maps.Event.addListener(mk, "click", hit(() => setPt(on ? null : p)));
          out.push(mk);
        }));
      } else if (rv) {
        const o = rv.origin;
        if (rv.detail) {
          // [P8-b-2j-2] 하루 상세 선 = 아래 노선 선 효과 (fxRef)
          rv.detail.stops.forEach((s) => {
            if (s.lat == null || s.lng == null) return;
            const html = `<div title="${(s.name ?? "").replace(/"/g, "")}" style="transform:translate(-50%,-50%);min-width:20px;height:20px;padding:0 4px;border-radius:10px;background:${s.rare ? "#f97316" : "#1e3a8a"};`
              + `color:#fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4)">${s.order ?? "·"}</div>`;
            out.push(new nv.maps.Marker({ map, position: LL(s.lat, s.lng), clickable: false, icon: { content: html, anchor: new nv.maps.Point(0, 0) }, zIndex: s.rare ? 30 : 20 }));
          });
        }   // [P8-b-2j-3a] 여러 날 선 = dayLines 효과 (강조 변경은 setOptions만 — 지도 전체를 다시 그리지 않음)
        if (o) tag(o.lat, o.lng, ORIGIN_HTML, 50);
      }
    }
    for (const p of shown) {
      const d0 = p.rev > 0 && maxRev ? Math.round(6 + 16 * Math.sqrt(p.rev / maxRev)) : 7;
      const on = pt?.address_id === p.address_id;
      const d = on ? d0 + 6 : d0;
      const col = tab === "points" && colorBy === "band" ? bandColor(p.band) : typeColor(p.type);
      const html = `<div style="width:${d}px;height:${d}px;border-radius:50%;background:${col};opacity:.92;border:${p.rev > 0 ? "1px solid #fff" : "1px dashed #f9fafb"};box-sizing:border-box;`
        + `${on ? "box-shadow:0 0 0 3px #fff,0 3px 10px rgba(0,0,0,.55);" : ""}cursor:pointer"></div>`;
      const mk = new nv.maps.Marker({ map, position: LL(p.lat as number, p.lng as number), icon: { content: html, anchor: new nv.maps.Point(d / 2, d / 2) },
        zIndex: on ? 100 : 10 + TYPE_ORDER.length - Math.max(0, TYPE_ORDER.indexOf(p.type)) });
      nv.maps.Event.addListener(mk, "click", hit(() => setPt(on ? null : p)));
      out.push(mk);
    }
    overlaysRef.current = out;
  }, [ready, tab, stat, statBr, gst, guShapes, guBy, guMetric, guBr, guMax, guSel, cells, gridMetric, cellBr, cellMax, cellSel, origin, routes, routeSel, rv, rmetric, hot, routeColor, rtHover, shown, colorBy, maxRev, pt, areas, areaErr]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {   // 조회 조건이 바뀔 때만 화면 맞춤
    if (!ready || pts.length === 0) return;
    const k = `${from}|${to}|${meal}|${SEOUL_TABS.includes(tab) && guShapes.size > 0 ? "seoul" : "pts"}`;
    if (fitRef.current === k) return;
    fitRef.current = k;
    fitAll();
  }, [ready, pts, from, to, meal, tab, guShapes]);   // eslint-disable-line react-hooks/exhaustive-deps

  const s = data?.summary;
  const base = data?.base ?? null;
  const bad = data ? ([["전체 물류비", data.checks.total ?? 0], ["비용", data.checks.cost], ["노선 매출", data.checks.route_rev], ["추정", data.checks.est],
    ["구 합계", data.checks.gu ?? 0], ["격자 합계", data.checks.grid ?? 0], ["지도 밖 매출", data.checks.off_map ?? 0], ["식수", data.checks.meals ?? 0]] as Array<[string, number]>).filter(([, v]) => v) : [];
  const sumG = (k: "meals" | "accounts") => Object.values(gst).reduce((a, v) => a + (v?.[k] ?? 0), 0);
  const tot: Record<StatKey, number | null> = { meals: sumG("meals"), addr: s?.points ?? 0, accounts: sumG("accounts"), rev: s?.rev ?? 0, cost: s?.cost ?? 0, ratio: s?.avg_ratio ?? null };
  const statRows = [...gus].sort((a, b) => (statOf(b, stat) ?? -1) - (statOf(a, stat) ?? -1));
  const statMax = Math.max(1, ...gus.map((g) => statOf(g, stat) ?? 0));
  const guRows = [...gus].sort((a, b) => (guMetric === "mul" ? (b.mul ?? -1) - (a.mul ?? -1) : guMetric === "excess" ? b.excess - a.excess : (b.per_day ?? 0) - (a.per_day ?? 0)));
  const topCells = [...cells].sort((a, b) => (gridMetric === "density" ? (b.per_day ?? 0) - (a.per_day ?? 0) : b.excess - a.excess)).slice(0, 20);
  const rtRows = [...routes].sort((a, b) => b.excess - a.excess);
  const selRoute = routes.find((r) => r.key === routeSel) ?? null;
  const day = rv && daySel ? rv.days.find((d) => d.date === daySel) ?? null : null;
  const dayLegend = (   // [P8-b-2j-3b] 여러 날 범례
    <>
      {dcol === "metric" ? <><span style={{ display: "inline-block", width: 90, height: 8, borderRadius: 4, verticalAlign: "middle", marginRight: 4, background: `linear-gradient(90deg, ${SEQ_PAL.join(",")})` }} /><span style={{ marginRight: 10 }}>{RMETRIC_NAME[rmetric]} 낮음 → 높음 (선택한 날 안에서 · 회색 = 순위 제외 날)</span></>
        : dcol === "wd" ? WD_PAL.map((c, i) => <span key={c} style={{ marginRight: 8 }}><span style={{ display: "inline-block", width: 14, height: 3, background: c, verticalAlign: "middle", marginRight: 3 }} />{WDS[i]}</span>)
        : <span style={{ marginRight: 10 }}>날짜마다 다른 색 (오른쪽 목록과 같은 색)</span>}
      <span className="muted">· 겹쳐 진한 길 = 여러 날 다닌 길 · 점선 = 도로 경로 미저장 구간(직선) · 선이나 날짜에 마우스 = 그날만 강조 + ▲ 진행 방향 · 선 클릭 = 그날 상세</span>
    </>
  );
  const seg = <T extends string>(cur: T, set: (v: T) => void, opts: Array<[T, string]>) => (
    <div className="seg">{opts.map(([k, l]) => <button key={k} type="button" className={cur === k ? "on" : undefined} onClick={() => set(k)}>{l}</button>)}</div>
  );
  const scaleLegend = (br: number[], pal: string[], fmt: (v: number) => string, note: string) => (
    <>
      {pal.slice(0, br.length + 1).map((c, i) => (
        <span key={c} style={{ marginRight: 10 }}><span style={{ ...DOT, background: c, borderRadius: 2, border: "1px solid #475569", boxSizing: "border-box" }} />
          {i === 0 ? `${fmt(br[0] ?? 0)} 이하` : i === br.length ? `${fmt(br[i - 1])} 초과` : `${fmt(br[i - 1])}~${fmt(br[i])}`}</span>
      ))}
      <span className="muted">{note}</span>
    </>
  );
  const bandLegend = data ? (
    <>
      {data.band_rows.map((b) => <span key={b.band} style={{ marginRight: 10 }}><span style={{ ...DOT, background: bandColor(b.band) }} />{b.label}</span>)}
      <span><span style={{ ...DOT, background: ZERO_COLOR }} />매출 0원</span>
    </>
  ) : null;
  const excLegend = (
    <>
      <span style={{ marginRight: 10 }}><span style={{ ...DOT, background: "#2563eb", borderRadius: 2 }} />평균보다 적게 듦</span>
      <span style={{ marginRight: 10 }}><span style={{ ...DOT, background: "#dc2626", borderRadius: 2 }} />초과 비용 발생</span>
      <span className="muted">진할수록 금액 큼</span>
    </>
  );
  const toggleType = (k: string) => setTypeOn(typeOn.includes(k) ? typeOn.filter((x) => x !== k) : [...typeOn, k]);
  const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

  const right = () => {
    if (pt) return (
      <>
        <button type="button" style={PILL} onClick={() => setPt(null)}>← 목록으로</button>
        <PointDetail p={pt} base={base} names={typeName} descs={typeDesc} avg={s?.avg_ratio ?? null} />
      </>
    );
    if (tab === "stat") {
      const g = guSel ? guBy.get(guSel) ?? null : null;
      return (
        <>
          <div style={KPI_GRID}>
            {STATS.map(([k, l]) => (
              <div key={k} style={KPI}><div className="small muted">{l} (서울)</div><b>{k === "rev" || k === "cost" ? won(tot[k] ?? 0) : statTxt(k, tot[k])}</b></div>
            ))}
          </div>
          {g && (
            <div style={BOX}>
              <b>{g.gu}</b>
              <DataTable columns={[{ label: "지표" }, { label: "값", num: true }, { label: "서울 대비", num: true }, { label: "순위", num: true }]}>
                {STATS.map(([k, l]) => {
                  const v = statOf(g, k);
                  const rank = [...gus].sort((a, b) => (statOf(b, k) ?? -1) - (statOf(a, k) ?? -1)).findIndex((x) => x.gu === g.gu) + 1;
                  const vs = k === "ratio" ? (tot.ratio != null ? `평균 ${tot.ratio}%` : "-") : v != null && tot[k] ? `${Math.round((v * 1000) / (tot[k] as number)) / 10}%` : "-";
                  return <tr key={k}><td>{l}</td><td className="num">{k === "rev" || k === "cost" ? won(v ?? 0) : statTxt(k, v)}</td><td className="num">{vs}</td><td className="num">{rank}/{gus.length}</td></tr>;
                })}
              </DataTable>
              <p className="small muted">고객사 수는 구별로 셈 — 여러 구에 배송지가 있는 고객사는 각 구에 포함</p>
              <GuLists g={g} list={shown} names={typeName} onPick={pickPt} statAcc={gst[g.gu]?.accounts ?? null} />
            </div>
          )}
          <div className="calc-step">구별 {STATS.find(([k]) => k === stat)?.[1]} (클릭 = 선택 · 다시 클릭 = 해제)</div>
          {statRows.map((x) => {
            const v = statOf(x, stat);
            return (
              <div key={x.gu} style={{ ...CLICK, display: "grid", gridTemplateColumns: "70px 1fr 70px", gap: 6, alignItems: "center", fontSize: 12, padding: "2px 0", fontWeight: guSel === x.gu ? 700 : undefined }} onClick={() => pickGu(x)}>
                <span>{x.gu}</span>
                <div style={{ height: 10, background: "#eef2ff", borderRadius: 4 }}><div style={{ width: `${((v ?? 0) * 100) / statMax}%`, height: 10, borderRadius: 4, background: guSel === x.gu ? "#312e81" : "#6366f1" }} /></div>
                <span className="num">{statTxt(stat, v)}</span>
              </div>
            );
          })}
        </>
      );
    }
    if (tab === "points") return <PtList list={shown} names={typeName} onPick={pickPt} />;
    if (tab === "gu") {
      const g = guSel ? guBy.get(guSel) ?? null : null;
      if (!g) return (
        <>
          <p className="small muted">구를 누르면 확대되고 그 구 배송지 전체가 나옵니다. 다시 누르거나 빈 곳 클릭·Esc로 해제.</p>
          <DataTable columns={[{ label: "구 (배송지)" }, { label: "평균 대비", num: true }, { label: "초과", num: true }, { label: "하루 건", num: true }]}>
            {guRows.map((x) => (
              <tr key={x.gu} style={CLICK} onClick={() => pickGu(x)}>
                <td><span style={{ ...DOT, background: guFill(x).color, borderRadius: 2 }} />{x.gu} ({num(x.addr)})</td>
                <td className="num">{mulTxt(x.mul)}</td><td className="num">{num(x.excess)}</td><td className="num">{x.per_day ?? "-"}</td>
              </tr>
            ))}
          </DataTable>
        </>
      );
      return (
        <>
          <p><b>{g.gu}</b> <span className="muted small">배송지 {num(g.addr)}곳 · 방문 {num(g.n)}회</span></p>
          <Kv items={[["순매출", won(g.rev)], ["물류비 (지도 몫)", won(g.cost)], ["물류비율 · 평균 대비", `${pctTxt(g.ratio)} · ${mulTxt(g.mul)} (평균 ${pctTxt(s?.avg_ratio)})`],
            ["초과 비용", signedWon(g.excess)], ["밀집도", `하루 ${g.per_day ?? "-"}건`], ["건당 이동", kmTxt(g.km_per)]]} />
          <TypeBar types={g.types} names={typeName} />
          <GuLists g={g} list={shown} names={typeName} onPick={pickPt} statAcc={gst[g.gu]?.accounts ?? null} />
        </>
      );
    }
    if (tab === "grid") {
      const c = cellSel ? cells.find((x) => x.key === cellSel) ?? null : null;
      if (!c) return (
        <>
          <p className="small muted">칸을 누르면 그 칸 배송지 전체가 초과 비용 순으로 나옵니다. 다시 누르거나 빈 곳 클릭·Esc로 해제.</p>
          <DataTable columns={[{ label: "칸 (구)" }, { label: "거리", num: true }, { label: "하루 건", num: true }, { label: "평균 대비", num: true }, { label: "초과", num: true }]}>
            {topCells.map((x) => (
              <tr key={x.key} style={CLICK} onClick={() => pickCell(x)}>
                <td><span style={{ ...DOT, background: cellFill(x).color, borderRadius: 2 }} />{x.label}<div className="small muted">{x.gu.join(", ") || "-"} · {num(x.addr)}곳</div></td>
                <td className="num">{x.dist_km}km</td><td className="num">{x.per_day ?? "-"}</td><td className="num">{mulTxt(x.mul)}</td><td className="num">{num(x.excess)}</td>
              </tr>
            ))}
          </DataTable>
        </>
      );
      return (
        <>
          <p><b>칸 {c.label}</b> <span className="muted small">출발지에서 {c.dist_km}km · 한 변 {sizeLabel(size)} · {c.gu.join(", ") || "-"}</span></p>
          <Kv items={[["배송지", `${num(c.addr)}곳`], ["순매출", won(c.rev)], ["물류비 (지도 몫)", won(c.cost)], ["평균 대비", mulTxt(c.mul)],
            ["초과 비용", signedWon(c.excess)], ["밀집도", `하루 ${c.per_day ?? "-"}건`], ["건당 이동", kmTxt(c.km_per)]]} />
          <TypeBar types={c.types} names={typeName} />
          <PtList list={shown} names={typeName} onPick={pickPt} />
        </>
      );
    }
    if (routeSel == null) return (
      <>
        <p className="small" style={BOX}><b>보는 법</b><br />
          · 영역 = 그 노선 차량이 실제로 자주 다닌 길(저장 도로 경로 · 운행일 15% 이상 지난 길)을 따라 그린 범위 — 출발지에서 나가는 구간은 모든 노선이 같아서 제외. 색·이름표 = 노선 (붙어 있는 노선은 다른 색) · 이름표·영역 클릭 = 그 노선 보기<br />
          · 표 행에 마우스 = 그 노선 영역 진하게 + 영역이 겹치는 노선 테두리 강조 · '겹침' = 담당 노선끼리 겹친 비중 (같은 날 운행 없음 = 기간을 나눠 맡은 것)<br />
          · 점선 테두리 = 대신·임시 운행 (방문의 절반 이상이 다른 노선 담당 배송지 — 백업·인수인계 등) · 운행 적음(5일 이하 또는 방문 50회 미만) = 영역 생략<br />
          · 점 = 노선별 초과 비용 상위 3곳 (초과 비용 = 물류비 − 순매출 × 평균 물류비율 {pctTxt(s?.avg_ratio)}). 표 행에 마우스를 올리면 그 노선만 강조되고 점에 노선 안 순위 번호 표시<br />
          · 노선을 누르면 일자별 실제 도로 경로와 비용 순위</p>
        {!areas && !areaErr && <p className="small muted">경로 기반 영역 계산 중… (기간을 바꾼 뒤 처음 한 번은 몇 초 걸림)</p>}
        {areaErr && <p className="small muted">경로 기반 영역을 읽지 못해 배송지 기준 영역으로 표시 — {areaErr}</p>}
        {areas && <p className="small muted">도로 구간 {num(areas.meta.legs)}개 중 출발 이동 {num(areas.meta.dep_legs)}개 제외{areas.meta.origin ? "" : " (출발지 좌표 없음 — 제외 안 함)"} · 식사 구분 없이 전체 경로</p>}
        <DataTable columns={[{ label: "노선" }, { label: "평균 대비", num: true }, { label: "초과", num: true }, { label: "하루 건", num: true }]}>
          {rtRows.map((r) => (
            <tr key={r.key} style={{ ...CLICK, background: rtHover === r.key ? "#f1f5f9" : undefined }} onClick={() => pickRoute(r.key)} onMouseEnter={() => setRtHover(r.key)} onMouseLeave={() => setRtHover(null)}>
              <td><span style={{ ...DOT, background: areaColor(r.key) }} />{r.name}
                <div className="small muted">{(hot.get(r.key) ?? []).map((p, i) => `${i + 1}.${p.name ?? p.address_id}`).join(" · ") || "끌어올리는 배송지 없음"}{(r.blob_outside ?? r.outside) ? ` · 영역 밖 ${r.blob_outside ?? r.outside}곳${r.blob_out_share != null ? ` (방문 ${r.blob_out_share}%)` : ""}` : ""}{r.kind && KIND_TXT[r.kind] ? ` · ${KIND_TXT[r.kind]}${r.kind === "support" && r.other_share != null ? ` (다른 노선 담당 배송지 방문 ${r.other_share}%)` : ""}${r.run_days != null ? ` · 운행 ${r.run_days}일` : ""}` : ""}{ovList(r).length ? ` · ${r.kind === "support" ? "대신 뛰는 구역" : "겹침"} ${ovList(r).slice(0, 2).map((x) => `${routes.find((y) => y.key === x[0])?.name ?? x[0]} ${x[2]}%${x[3] === 0 ? " (같은 날 운행 없음 = 기간 나눔)" : ""}`).join(", ")}` : ""}</div></td>
              <td className="num">{mulTxt(r.mul)}</td><td className="num">{num(r.excess)}</td><td className="num">{r.per_day ?? "-"}</td>
            </tr>
          ))}
          {(s?.unrec_rev ?? 0) > 0 && (
            <tr style={{ outline: "1px dashed #94a3b8" }}><td colSpan={4} className="small">석식 노선 미기록 (2026-11-29 이전) · 매출 {won(s?.unrec_rev ?? 0)} · 비용 기록 없음 [미귀속]</td></tr>
          )}
        </DataTable>
      </>
    );
    return (
      <>
        <button type="button" style={PILL} onClick={() => (daySel ? setDaySel(null) : pickRoute(routeSel))}>{daySel ? "← 일자 순위" : "← 전체 노선"}</button>
        <span className="small muted" style={{ marginLeft: 8 }}>노선 고정 — 지도 빈 곳을 눌러도 풀리지 않음 (해제 = 이 버튼 · 해제 ✕ · Esc)</span>
        <p><b>{rv?.name ?? selRoute?.name ?? `노선 ${routeSel}`}</b> <span className="muted small">{rv ? `${rv.from} ~ ${rv.to} · 운행 ${rv.base.n}일` : ""}</span></p>
        {rvErr && <ErrorBox message={rvErr} />}
        {rvLoading && <Spinner label="노선 계산 중…" />}
        {rv && !daySel && (() => {
          const nm = RMETRIC_NAME[rmetric];
          const ranked = rv.days.filter((d) => d.by[rmetric]?.rank != null).sort((a, b) => (a.by[rmetric].rank ?? 0) - (b.by[rmetric].rank ?? 0));
          const highN = ranked.filter((d) => d.by[rmetric].high).length;
          const ms = Object.keys(rv.months).sort();
          const wv = (w: RouteView["wd"][number]) => (rmetric === "cost" ? w.avg : rmetric === "per_stop" ? w.per_stop : w.ratio);
          const wmax = Math.max(1e-9, ...rv.wd.map((w) => wv(w) ?? 0));
          const bm = rmetric === "cost" ? rv.base.cost : rmetric === "per_stop" ? rv.base.per_stop : rv.base.ratio;
          return (
            <>
              <div style={{ margin: "4px 0" }}>{seg(rmetric, setRmetric, RMETRICS)}</div>
              <p className="small muted">{RMETRIC_DESC[rmetric]} · 비교 기준 = <b>같은 달</b> 이 노선 배송일 (인건비가 월 일할이라 달마다 일 비용 수준이 다름) · 높음 = 같은 달 상위 20%이면서 중앙값의 {rv.min_gap}배 초과</p>
              {rv.flat[rmetric] && <p className="small" style={DASHED}>{nm} 날짜별 차이가 작은 노선입니다 (상위 10% = 중앙값의 {rv.spread[rmetric] ?? "-"}배) — 특별히 비싼 날이 거의 없다는 뜻</p>}
              {rv.rev_basis === "saved" && <p className="small" style={DASHED}>판매 상품 행을 읽지 못해 저장된 배송 건 매출로 계산했습니다 — 기타 상품 등이 빠져 분석·지도 화면과 순매출·물류비율이 다를 수 있음</p>}
              {rv.no_delivery.n > 0 && <p className="small" style={DASHED}>배송 없는 근무일 {rv.no_delivery.n}일 · 비용 {won(rv.no_delivery.cost)} — 순위 제외 (비용 기록은 있으나 이 노선 배송 기록 없음) · {rv.no_delivery.dates.map((x) => x.slice(5)).join(", ")}</p>}
              {rv.no_cost.n > 0 && <p className="small" style={DASHED}>비용 0원 배송일 {rv.no_cost.n}일 — 순위 제외 (그날 비용이 다른 노선 번호에 기록됐을 수 있음) · {rv.no_cost.dates.map((x) => x.slice(5)).join(", ")}</p>}
              {(rv.few?.n ?? 0) > 0 && rv.few && <p className="small" style={DASHED}>소량 배송일 {rv.few.n}일 · 비용 {won(rv.few.cost)} — 같은 달 배송 곳 중앙값의 {Math.round(rv.few.share * 100)}% 이하(최소 {rv.few.min}곳)라 배송 외 근무 비중이 큰 날 · 건당 비용·물류비율 순위와 기준에서 제외 (일 비용 순위에는 포함) · {rv.few.dates.map((x) => x.slice(5)).join(", ")}</p>}
              <div className="calc-step">월별 기준 (배송일 중앙값)</div>
              <DataTable columns={[{ label: "월" }, { label: "배송일/전체", num: true }, { label: "일 비용", num: true }, { label: "인건비", num: true }, { label: "배송", num: true }, { label: "건당", num: true }, { label: "물류비율", num: true }]}>
                {ms.map((mo) => { const b = rv.months[mo]; return (
                  <tr key={mo}><td>{mo}</td><td className="num">{b.n_work}/{b.n}</td><td className="num">{wonN(b.cost)}</td><td className="num">{wonN(b.parts.labor)}</td>
                    <td className="num">{b.stops ?? "-"}</td><td className="num">{wonN(b.per_stop)}</td><td className="num">{pctTxt(b.ratio)}</td></tr>
                ); })}
              </DataTable>
              <div className="calc-step">요일별 평균 {nm} (진한 빨강 = 노선 중앙값의 {rv.min_gap}배 초과)</div>
              {rv.wd.map((w) => { const v = wv(w); return (
                <div key={w.wd} style={{ display: "grid", gridTemplateColumns: "26px 1fr 120px", gap: 6, alignItems: "center", fontSize: 12 }}>
                  <span>{w.label}</span>
                  <div style={{ height: 10, background: "#fee2e2", borderRadius: 4 }}><div style={{ width: `${((v ?? 0) * 100) / wmax}%`, height: 10, borderRadius: 4, background: bm && v != null && v > bm * rv.min_gap ? "#b91c1c" : "#f87171" }} /></div>
                  <span className="num">{mFmt(rmetric, v)} ({w.n}일)</span>
                </div>
              ); })}
              <div className="calc-step">지도에 그릴 날 (최대 {PICK_MAX}일 · 선택 {pick.length}일) · 색 기준</div>
              <div style={{ margin: "4px 0" }}>{seg(dcol, setDcol, DCOLS)}</div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", margin: "4px 0" }}>
                <button type="button" style={PILL} onClick={() => setPick(ranked.slice(0, 5).map((d) => d.date))}>상위 5</button>
                <button type="button" style={PILL} onClick={() => setPick(ranked.filter((d) => d.by[rmetric].high).slice(0, PICK_MAX).map((d) => d.date))}>높음 {Math.min(highN, PICK_MAX)}일</button>
                <button type="button" style={PILL} onClick={() => { const mid = Math.floor(ranked.length / 2); setPick([...ranked.slice(0, 3), ...ranked.slice(Math.max(3, mid - 1), Math.max(3, mid - 1) + 3)].map((d) => d.date)); }}>상위 3 + 중간 3 (비교)</button>
                {ms.map((mo) => { const xs = rv.days.filter((d) => d.month === mo && !d.no_delivery).map((d) => d.date).slice(0, PICK_MAX); return xs.length ? <button key={mo} type="button" style={PILL} onClick={() => setPick(xs)}>{Number(mo.slice(5))}월 전체 {xs.length}일</button> : null; })}
                <button type="button" style={PILL} onClick={() => { setPick([]); setDayFocus(null); }}>지우기</button>
              </div>
              {pick.length > 0 && (() => {   /* [P8-b-2j-3b] 한 날씩 보기 */
                const ds = [...pick].sort();
                const n = ds.length;
                const cur = dayFocus && ds.includes(dayFocus) ? ds.indexOf(dayFocus) : -1;
                const prev = cur < 0 ? n - 1 : (cur - 1 + n) % n, next = cur < 0 ? 0 : (cur + 1) % n;
                const fd = cur >= 0 ? rv.days.find((d) => d.date === ds[cur]) ?? null : null;
                const loaded = ds.filter((x) => paths[x]).length;
                const eff = dayHover ?? (cur >= 0 ? ds[cur] : null);
                return (
                  <>
                    <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", margin: "4px 0" }}>
                      <button type="button" style={PILL} onClick={() => setDayFocus(ds[prev])}>◀ 이전 날</button>
                      <b className="small" style={{ minWidth: 150, textAlign: "center" }}>{fd ? `${fd.date.slice(5)} (${WDS[fd.wd]}) · ${mFmt(rmetric, fd.by[rmetric]?.value ?? null)}` : "한 날씩 보기"}</b>
                      <button type="button" style={PILL} onClick={() => setDayFocus(ds[next])}>다음 날 ▶</button>
                      {fd && <button type="button" style={PILL} onClick={() => setDayFocus(null)}>모두 보기</button>}
                      {fd && <button type="button" style={PILL} onClick={() => setDaySel(fd.date)}>이날 상세</button>}
                    </div>
                    {loaded < n && <p className="small muted">경로 불러오는 중 {loaded}/{n}일…</p>}
                    <div className="small" style={{ display: "flex", flexWrap: "wrap", gap: "2px 10px", maxHeight: 120, overflowY: "auto" }}>
                      {ds.map((x) => { const p = paths[x]; const on = eff === x; return (
                        <span key={x} style={{ cursor: "pointer", fontWeight: on ? 700 : undefined, opacity: eff && !on ? 0.5 : 1 }} onMouseEnter={() => setDayHover(x)} onMouseLeave={() => setDayHover(null)} onClick={() => setDayFocus(dayFocus === x ? null : x)}>
                          <span style={{ display: "inline-block", width: 16, height: 3, background: dayColor.get(x) ?? "#64748b", verticalAlign: "middle", marginRight: 4 }} />{x.slice(5)}{p ? (p.cov.n && p.cov.road < p.cov.n ? ` (도로 ${p.cov.road}/${p.cov.n})` : "") : " …"}
                        </span>); })}
                    </div>
                    <p className="small muted">날짜 클릭 = 그날만 지도에 강조 (▲ 진행 방향 · 끝 지점) · 다시 클릭 = 해제 · 표 행 클릭 = 그날 상세</p>
                  </>
                );
              })()}
              <div className="calc-step">{nm} 순위 · 높음 {highN}일 (체크 = 지도에 표시 · 행 클릭 = 그날 상세 경로·이유)</div>
              <DataTable columns={[{ label: "순위" }, { label: "날짜" }, { label: nm, num: true }, { label: "일 비용", num: true }, { label: "배송", num: true }, { label: "이유 (높음만)" }]}>
                {ranked.map((d) => { const r = d.by[rmetric]; return (
                  <tr key={d.date} style={{ ...CLICK, fontWeight: r.high ? 700 : undefined, background: dayHover === d.date ? "#f1f5f9" : undefined }} onClick={() => setDaySel(d.date)} onMouseEnter={() => setDayHover(d.date)} onMouseLeave={() => setDayHover(null)}>
                    <td title="지도에 표시" onClick={(e) => { e.stopPropagation(); togglePick(d.date); }}><input type="checkbox" readOnly checked={pick.includes(d.date)} style={{ marginRight: 4 }} /><span style={{ ...DOT, background: pick.includes(d.date) ? (dayColor.get(d.date) ?? "#64748b") : RANK_COLOR[r.band ?? 4] }} title={RANK_LABEL[r.band ?? 4]} />{r.rank}</td>
                    <td>{d.date.slice(5)} ({WDS[d.wd]}){r.high && <> <Chip tone="caution">높음</Chip></>}</td>
                    <td className="num">{mFmt(rmetric, r.value)}</td><td className="num">{num(d.cost)}</td><td className="num">{d.stops}</td>
                    <td className="small">{r.reasons.filter((x) => x.key !== rmetric).map((x) => REASON_SHORT[x.key] ?? x.key).join("·")}</td>
                  </tr>
                ); })}
              </DataTable>
            </>
          );
        })()}
        {rv && day && (() => {
          const r = day.by[rmetric];
          const mb: RouteView["base"] | undefined = rv.months[day.month];
          const rankedN = rv.days.filter((d) => d.by[rmetric]?.rank != null).length;
          const pmax = Math.max(1, day.cost, PART_KEYS.reduce((a, k) => a + Math.max(0, mb?.parts[k] ?? 0), 0));
          const bars: Array<[string, (k: PartKey) => number]> = [["이날", (k: PartKey) => day.parts[k]], ["중앙값", (k: PartKey) => mb?.parts[k] ?? 0]];
          const cmp: Array<[string, number | null, number | null | undefined]> = [["일 비용", day.cost, mb?.cost], ["배송 곳", day.stops, mb?.stops], ["건당 비용", day.per_stop, mb?.per_stop], ["순매출", day.rev, mb?.rev]];
          return (
            <>
              <p><b>{day.date} ({WDS[day.wd]})</b> <span className="small">{RMETRIC_NAME[rmetric]} 순위 {r.rank ?? "-"}/{rankedN}</span>{r.high && <> <Chip tone="caution">높음</Chip></>}</p>
              <div style={BOX} className="small">
                <b>이유 (같은 달 {day.month} 중앙값 대비)</b>
                {day.skip === "no_delivery" ? <div>배송 기록 없는 근무일 — 비용 {won(day.cost)}은 근무·대기 등으로 발생</div>
                  : day.skip === "no_cost" ? <div>비용 0원 배송일 — 비용 기록이 다른 노선 번호에 있을 수 있음</div>
                  : day.few && rmetric !== "cost" ? <div>소량 배송일 — 배송 {day.stops}곳 (같은 달 기준 {day.few_limit}곳 이하) · 비용 {won(day.cost)} 대부분이 배송 외 근무라 건당 비교에서 제외. 일 비용 탭에서 순위 확인</div>
                  : r.high ? <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>{r.reasons.map((x) => <li key={x.key}>{x.text}</li>)}</ul>
                  : <div className="muted">같은 달 평소 수준 — 상위 20% 경계 {mFmt(rmetric, mb?.p80?.[rmetric] ?? null)} 이하이거나 중앙값과 차이가 작음</div>}
              </div>
              <div className="calc-step">비용 구성 — 이날 vs 같은 달 중앙값 (항목별 중앙값)</div>
              {bars.map(([lab, f]) => (
                <div key={lab} style={{ display: "grid", gridTemplateColumns: "46px 1fr", gap: 6, alignItems: "center", fontSize: 12, margin: "2px 0" }}>
                  <span>{lab}</span>
                  <div style={{ display: "flex", height: 12, borderRadius: 3, overflow: "hidden", background: "#f1f5f9" }}>
                    {PART_KEYS.map((k) => { const v = Math.max(0, f(k)); return v ? <div key={k} title={`${rv.part_labels[k] ?? k} ${num(Math.round(v))}원`} style={{ width: `${(v * 100) / pmax}%`, background: PART_COLOR[k] }} /> : null; })}
                  </div>
                </div>
              ))}
              <DataTable columns={[{ label: "항목" }, { label: "이날", num: true }, { label: "같은 달 중앙", num: true }, { label: "차이", num: true }]}>
                {PART_KEYS.map((k) => { const a = day.parts[k], b = Math.round(mb?.parts[k] ?? 0); return (
                  <tr key={k}><td><span style={{ ...DOT, background: PART_COLOR[k], borderRadius: 2 }} />{rv.part_labels[k] ?? k}</td><td className="num">{num(a)}</td><td className="num">{num(b)}</td><td className="num">{a - b > 0 ? `+${num(a - b)}` : num(a - b)}</td></tr>
                ); })}
                {cmp.map(([k, a, b]) => (
                  <tr key={k}><td>{k}</td><td className="num">{a == null ? "-" : num(Math.round(a))}</td><td className="num">{b == null ? "-" : num(Math.round(b))}</td>
                    <td className="num">{a != null && b != null ? `${a - b > 0 ? "+" : ""}${num(Math.round(a - b))}` : "-"}</td></tr>
                ))}
                <tr><td>이동 · 건당</td><td className="num">{kmTxt(day.km)} · {kmTxt(day.km_per)}</td><td className="num">{kmTxt(mb?.km)} · {kmTxt(mb?.km_per)}</td><td /></tr>
              </DataTable>
              {rv.detail?.cov && rv.detail.cov.n > 0 && <p className="small muted">도로 경로 {rv.detail.cov.road}/{rv.detail.cov.n}구간{rv.detail.cov.road < rv.detail.cov.n ? " — 나머지는 저장된 도로 경로가 없어 회색 점선(직선)으로 표시" : ""}{sameN(rv.detail.cov) ? ` · 같은 건물 연속 배송 ${sameN(rv.detail.cov)}구간 (이동 0m · 구간 수에서 제외)` : ""}</p>}
              {rv.detail && (
                <DataTable columns={[{ label: "순서" }, { label: `배송지 (주황 = 드문 곳: 기간 ${rv.rare_max}일 이하)` }, { label: "순매출", num: true }]}>
                  {rv.detail.stops.map((x) => (
                    <tr key={x.stop_key} style={CLICK} onClick={() => go(x.lat, x.lng, 16)}>
                      <td>{x.order ?? "-"}</td>
                      <td>{x.rare && <Chip tone="caution">{x.visits ? `드문 곳 · 기간 ${x.visits}일` : "드문 곳"}</Chip>} {x.name ?? x.address_id} <span className="small muted">{x.meal === "dinner" ? "석식" : ""}</span></td>
                      <td className="num">{num(x.rev)}</td>
                    </tr>
                  ))}
                </DataTable>
              )}
            </>
          );
        })()}
      </>
    );
  };

  return (
    <Panel
      title="매출·비용 지도"
      desc="물류비 = 배송 직접비 + 운영 공통비 몫 (고객사 순위 '공통비 포함'과 같은 금액 · 예외 비용·직원식 제외) · 초과 비용 = 물류비 − 순매출 × 이 기간 평균 물류비율"
      right={<div className="row-gap">{seg(tab, changeTab, [["stat", "권역 현황"], ["points", "배송지"], ["gu", "권역 분석"], ["grid", "격자"], ["routes", "노선"]])}</div>}
    >
      {error && <ErrorBox message={error} />}
      {loading && <Spinner label="지도 계산 중…" />}
      {s && data && (
        <>
          <p className="small">
            배송지 <b>{num(s.points)}</b>곳 · 영업일 {num(s.days)}일 · 순매출 {won(s.rev)} · 지도에 놓인 물류비 {won(s.cost)}{s.est ? ` (+추정 ${won(s.est)})` : ""} · 평균 물류비율(지도 기준) <b>{pctTxt(s.avg_ratio)}</b>
            {" · "}노선 미연결 매출 {won(s.off_map_rev)} (아래 데이터 대사) · 매출 0원 배송지 {num(s.zero_rev.n)}곳 (물류비 {won(s.zero_rev.cost)})
          </p>
          {s.whole && s.whole.total != null && (
            <p className="small" style={BOX}>
              <b>전체 물류비 {won(s.whole.total)}</b> (그리드 뷰 물류비 카드와 같음 · 비용률 {pctTxt(s.whole.ratio)}) = 지도에 놓인 몫 {won(s.cost)}
              {` + 예외 비용 ${won(s.whole.exc)} + 직원식 ${won(s.whole.internal)}`}
              {s.whole.ops_unalloc ? ` + 배분 불가 공통비 ${won(s.whole.ops_unalloc)}` : ""}
              {s.whole.off_map ? ` + 원 단위 나머지·좌표 없음 ${won(s.whole.off_map)}` : ""}
              <span className="muted"> — 예외 비용·직원식은 배송지에 귀속하지 않아 점·구·격자에 넣지 않음</span>
            </p>
          )}
          {s.whole && s.whole.total == null && <p className="small muted">식사 탭: 전체 물류비는 '전체' 탭에서 표시</p>}
          {s.unrec_rev > 0 && tab === "routes" && <p className="small" style={DASHED}>담당 미기록 석식 매출 {won(s.unrec_rev)} (2026-11-29 이전) — 석식 운행 기록이 없어 어느 노선에도 넣지 않음</p>}
          {bs && bs.months.length > 0 && (
            <p className="small">{bs.months.map((m) => (
              <span key={m.month} style={{ marginRight: 8 }}>
                <Chip tone={m.state === "fixed" || m.state === "internal" ? "neutral" : "caution"} title={m.failed.length ? `미통과: ${m.failed.join(", ")}` : undefined}>{m.month} 합계 {m.label}</Chip>{" "}
                <Chip tone={m.attr.state === "ok" ? "neutral" : "caution"}>비교 {m.attr.label}</Chip>
              </span>
            ))}</p>
          )}
          {data.meta.notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}
          {bad.length > 0 && <ErrorBox message={`검산 차이: ${bad.map(([k, v]) => `${k} ${num(v)}${k === "식수" ? "식" : "원"}`).join(" · ")} — 지도 금액이 분석 화면과 다릅니다`} />}
          {geoErr && <ErrorBox message={geoErr} />}
          {tab === "stat" && (
            <>
              <div style={{ margin: "6px 0" }}>{seg(stat, setStat, STATS)}</div>
              <p className="small">{scaleLegend(statBr, STAT_COLOR, (v) => statTxt(stat, v), "구간 = 구 분포의 20·40·60·80%")}</p>
              <p className="small muted">구 = 배송지 주소의 구 · 식수 = 배송 기록 식수 (취소·직원식 제외) · 금액 = 지도 기준과 같음</p>
            </>
          )}
          {tab === "points" && (
            <>
              <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", margin: "6px 0" }}>
                <button type="button" style={typeOn.length === 0 ? PILL_ON : PILL} onClick={() => setTypeOn([])}>전체 {num(pts.length)}곳</button>
                <button type="button" style={sameSet(typeOn, HIGH_TYPES) ? PILL_ON : PILL} onClick={() => setTypeOn(sameSet(typeOn, HIGH_TYPES) ? [] : HIGH_TYPES)}>고비용만</button>
                {data.types.map((t) => (
                  <button key={t.key} type="button" title={t.desc} style={typeOn.includes(t.key) ? PILL_ON : PILL} onClick={() => toggleType(t.key)}>
                    <span style={{ ...DOT, background: typeColor(t.key) }} />{t.label} {num(t.n)}곳 · {signedWon(t.excess)}
                  </button>
                ))}
                <span style={{ marginLeft: "auto" }}>{seg(colorBy, setColorBy, [["type", "유형 색"], ["band", "평균 대비 색"]])}</span>
              </div>
              <p className="small muted">유형을 누르면 그 유형만 표시 (여러 개 선택 가능 · 모두 끄면 전체)</p>
              {colorBy === "band" && <p className="small">{bandLegend}</p>}
              {base && <p className="small muted">기준: 건당 매출 평균 {wonN(base.rev_per)} · 건당 물류비 평균 {wonN(base.cost_per)} · 이동 중앙 {kmTxt(base.km_med)}(상위 10% {kmTxt(base.km_q)}) · 처리 중앙 {minTxt(base.dwell_med)} · 고비용 = 평균의 {base.high}배 초과</p>}
            </>
          )}
          {tab === "gu" && (
            <>
              <div style={{ margin: "6px 0" }}>{seg(guMetric, setGuMetric, [["mul", "평균 대비"], ["excess", "초과 비용"], ["density", "밀집도 (하루 건)"]])}</div>
              <p className="small">{guMetric === "mul" ? bandLegend : guMetric === "excess" ? excLegend : scaleLegend(guBr, DENS_COLOR, (v) => `하루 ${v}건`, "구간 = 구 분포의 20·40·60·80%")}</p>
            </>
          )}
          {tab === "grid" && (
            <>
              <div className="row-gap" style={{ margin: "6px 0" }}>
                {seg(size, (v) => { setSize(v); setCellSel(null); setPt(null); }, GRID_SIZES.map((g) => [g, sizeLabel(g)] as [GridSize, string]))}
                {seg(gridMetric, setGridMetric, [["excess", "비효율 (초과 비용)"], ["density", "밀집도 (하루 건)"]])}
              </div>
              <p className="small">{gridMetric === "excess" ? excLegend : scaleLegend(cellBr, DENS_COLOR, (v) => `하루 ${v}건`, "구간 = 칸 분포의 20·40·60·80%")}</p>
              {origin ? (
                <p className="small" style={BOX}>
                  <b>격자 기준</b>: 출발지(물류센터 {origin.lat.toFixed(5)}, {origin.lng.toFixed(5)})를 꼭짓점으로 하는 정북 방향 정사각형 · 한 변 <b>{sizeLabel(size)}</b> · 칸 {num(cells.length)}개 (배송지 없는 칸 생략)
                  <br />칸 이름 '북2·서5' = 출발지에서 북쪽 2번째 · 서쪽 5번째 칸 · 거리 = 출발지 ~ 칸 중심 직선거리
                </p>
              ) : <p className="small muted">출발지 좌표가 없어 격자를 만들 수 없습니다</p>}
            </>
          )}
          {tab === "routes" && (
            <p className="small">
              {routeSel == null ? <span className="muted">색 = 노선 구분 (목록 점과 같은 색) · 영역 = 자주 다닌 도로 경로 기준 (출발 이동 구간 제외) · 이름표 = 노선 · 점선 = 대신·임시 운행 · 번호 핀 = 표에 마우스를 올린 노선의 비용률을 끌어올리는 배송지 1~3위 · 노선을 고르면 그 노선으로 고정 · 번호 핀 = 그 노선 비용률을 끌어올리는 배송지 1~3위 (초과 비용 큰 순 · 마우스 = 노선·금액) · 목록에 마우스를 올리면 그 노선만 강조</span>
                : daySel ? <span className="muted">빨간 선 = 그날 실제 도로 경로 · 회색 점선 = 도로 경로가 저장되지 않은 구간(직선) · 번호 = 배송 순서 · 주황 = 드문 곳</span>
                : dayLegend}
            </p>
          )}
        </>
      )}
      {mapErr && <ErrorBox message={mapErr} />}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 420px", gap: 12, alignItems: "start" }}>
        <div style={{ position: "relative" }}>
          <div ref={boxRef} style={{ width: "100%", height: 680, borderRadius: 8, overflow: "hidden", background: "#f3f4f6" }} />
          <div style={CTRL}>
            <button type="button" style={CTRL_BTN} title="확대" onClick={() => zoomBy(1)}>＋</button>
            <button type="button" style={CTRL_BTN} title="축소" onClick={() => zoomBy(-1)}>－</button>
            <button type="button" style={CTRL_BTN} title={SEOUL_TABS.includes(tab) ? "서울 구 전체" : "배송지 전체 (먼 2.5% 제외)"} onClick={() => fitAll()}>전체</button>
            {origin && <button type="button" style={CTRL_BTN} title="출발지로 이동" onClick={() => go(origin.lat, origin.lng, 13)}>출발지</button>}
            {hasSel && <button type="button" style={{ ...CTRL_BTN, background: "#1e293b", color: "#fff" }} title="선택 해제 (Esc)" onClick={() => clearRef.current()}>해제 ✕</button>}
          </div>
          {(tab === "stat" || tab === "gu" || tab === "grid") && <div style={CREDIT}>경계: 통계청 SGIS · vuski/admdongkor</div>}
        </div>
        <div style={{ maxHeight: 680, overflowY: "auto" }}>{right()}</div>
      </div>
      {data?.recon && s && <Recon r={data.recon} s={s} checks={data.checks} meal={meal} />}
    </Panel>
  );
}
/* [P8-b-2g-2] 데이터 대사 — 원천 배송 건 전체 = 지도 반영 + 제외(사유). 숫자가 빠진 게 아니라 기준이 다름을 화면에서 확인 */
type ReconRow = { n: number; meals: number; net: number };
type ReconData = { map: ReconRow; unlinked: ReconRow; internal: ReconRow; cancelled: ReconRow; no_addr: ReconRow; visits: number };
const RECON_ROWS: Array<["map" | "unlinked" | "internal" | "cancelled" | "no_addr", string, string, string]> = [
  ["map", "지도 반영 (고객 배송)", "순매출", "점·권역·격자·노선에 표시"],
  ["unlinked", "노선 미연결 주문", "순매출", "배송 기록 없이 등록된 주문(관리자 직접 등록 등) — 배송지·노선을 몰라 지도 밖 · 분석 화면 순매출에는 포함 · 식수 0 (배송 기록 없음)"],
  ["internal", "직원식", "직원식 매출", "고객 아님 — 지도 식수·매출 제외 (물류비는 위 전체 물류비의 직원식 줄)"],
  ["cancelled", "배송 취소", "취소 손실", "매출 0 — 비용 배분에는 0원 줄로 남음"],
  ["no_addr", "주소 없음", "순매출", "배송지를 알 수 없어 지도에 놓지 못함"],
];
function Recon({ r, s, checks, meal }: { r: ReconData; s: { rev: number; rev_total: number; unlinked_rev?: number }; checks: { off_map?: number; meals?: number }; meal: string }) {
  const ml = meal === "lunch" ? "중식 " : meal === "dinner" ? "석식 " : "";
  const sumN = RECON_ROWS.reduce((a, [k]) => a + r[k].n, 0);
  const sumM = RECON_ROWS.reduce((a, [k]) => a + r[k].meals, 0);
  const merged = r.map.n - r.visits;
  const diffs: string[] = [];
  if (checks.off_map) diffs.push(`순매출 ${num(checks.off_map)}원`);
  if (checks.meals) diffs.push(`식수 ${num(checks.meals)}식`);
  if (merged < 0) diffs.push(`방문 ${num(merged)}회`);
  return (
    <details className="small" style={{ marginTop: 10, border: "1px solid #e2e8f0", borderRadius: 8, padding: "6px 10px" }}>
      <summary style={{ cursor: "pointer" }}>
        <b>데이터 대사</b> — 배송 기록 {num(sumN)}건 · {ml}식수 {num(sumM)}식 = 지도 반영 {num(r.map.n)}건 · {num(r.map.meals)}식 + 제외 {num(sumN - r.map.n)}건 · {num(sumM - r.map.meals)}식{" "}
        {diffs.length ? <Chip tone="caution">차이: {diffs.join(" · ")}</Chip> : <Chip tone="neutral">원천과 일치</Chip>}
      </summary>
      <DataTable columns={[{ label: "구분" }, { label: "배송 건", num: true }, { label: `${ml}식수`, num: true }, { label: "금액", num: true }, { label: "지도에서" }]}>
        {RECON_ROWS.map(([k, lab, money, how]) => (k !== "map" && r[k].n === 0 ? null : (
          <tr key={k}><td>{lab}</td><td className="num">{num(r[k].n)}</td><td className="num">{num(r[k].meals)}</td>
            <td className="num">{num(r[k].net)}<div className="small muted">{money}</div></td><td className="small">{how}</td></tr>
        )))}
        <tr style={{ fontWeight: 700 }}><td>배송 기록 합계</td><td className="num">{num(sumN)}</td><td className="num">{num(sumM)}</td><td /><td className="small muted">금액은 종류가 달라 합치지 않음</td></tr>
      </DataTable>
      <p>방문 수: 지도 반영 배송 건 {num(r.map.n)}건 − 같은 날·노선·식사 부속 배송지 합침 {num(merged)}건 = 지도 방문 {num(r.visits)}회 (묶음 설정)</p>
      <p>순매출: 분석 화면 {won(s.rev_total)} = 지도 점 {won(s.rev)} + 노선 미연결 {won(s.unlinked_rev ?? 0)}{checks.off_map ? ` + 설명 안 된 차이 ${won(checks.off_map)}` : ""}</p>
      <p className="muted">권역 현황 식수 합 = 지도 반영 식수 · 직원식·취소·노선 미연결은 원래 분석 기준 밖이라 빠진 것 (데이터 누락 아님)</p>
    </details>
  );
}
/* [P8-b-2i] 노선 일자별 경로 — 선택 일자만 날짜별 색 (구분 잘 되는 8색) */
const PICK_MAX = 31;   // [P8-b-2j-3a] 한 달
const PICK_PAL = ["#dc2626", "#2563eb", "#16a34a", "#9333ea", "#ea580c", "#0891b2", "#ca8a04", "#db2777"];
type DayPathI = { segs: Array<{ road: boolean; path: LL2[] }>; cov: { n: number; road: number } };
/* [P8-b-2j-3a] 여러 날 색 기준 — 지표 값(선택한 날 안 낮음→높음) · 요일 · 날짜 */
type DayColorBy = "metric" | "wd" | "date";
const DCOLS: Array<[DayColorBy, string]> = [["metric", "지표 값"], ["wd", "요일"], ["date", "날짜"]];
const SEQ_PAL = ["#2563eb", "#06b6d4", "#65a30d", "#f59e0b", "#dc2626"];
const WD_PAL = ["#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626", "#0891b2", "#ca8a04"];
const PATHS_CHUNK = 10;   // 서버 analysis_route_calc.PATHS_MAX와 같게
function seqColor(t: number): string {
  const x = Math.max(0, Math.min(1, t)) * (SEQ_PAL.length - 1);
  const i = Math.min(SEQ_PAL.length - 2, Math.floor(x));
  const f = x - i;
  const a = SEQ_PAL[i], b = SEQ_PAL[i + 1];
  const ch = (h: string, k: number) => parseInt(h.slice(1 + k * 2, 3 + k * 2), 16);
  return "#" + [0, 1, 2].map((k) => Math.round(ch(a, k) + (ch(b, k) - ch(a, k)) * f).toString(16).padStart(2, "0")).join("");
}
/* [P8-b-2j-5] 이동 없는 구간 수 (같은 건물 연속 배송) */
const sameN = (cov: unknown): number => Number((cov as { same?: number } | null)?.same ?? 0);
/* [P8-b-2j-7] 노선 성격 */
const KIND_TXT: Record<string, string> = { support: "대신·임시 운행", few: "운행 적음 (영역 생략)" };
/* [P8-b-2j-8] 노선 영역 색 (서버 color 번호 — 붙은 노선끼리 다름) · 이름표 짧게 */
type AreaV = Awaited<ReturnType<typeof api.getRouteAreas>>;
const AREA_PAL = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#0fa3b1", "#f032e6", "#9a6324", "#469990", "#800000", "#000075", "#808000"];
const shortRoute = (n: string | null | undefined): string => (n ?? "").replace(/^배송매니저\((.+)\)$/, "$1");
// END AnalysisMap.tsx
