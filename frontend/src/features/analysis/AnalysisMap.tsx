import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Panel from "@/components/ui/Panel";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/analysis";
import type { BasisView, MapBase, MapCellM, MapGu, MapPoint, MapRoute, MapView, Meal } from "@/api/analysis";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";
import { loadNaverMaps } from "@/features/map/MapSection";

/* [P8-b-2c] 매출·비용 지도 — 탭 [배송지 | 권역(구) | 격자 | 노선]. 금액 = /analysis/map 그대로 (고객사 순위 '공통비 포함' 기준 · 합계·저장값 불변)
 * 배송지 = 유형(왜 비싼지) 필터 + 기준 대비 상세 · 권역 = 구 경계 색칠 · 격자 = 출발지 기준 정사각형 7종 · 노선 = 담당 면적 (일자별 경로는 P8-b-2d) */
type Tab = "points" | "gu" | "grid" | "routes";
type GuMetric = "mul" | "excess" | "density";
type GridMetric = "excess" | "density";
type Sel = { kind: "point"; p: MapPoint } | { kind: "gu"; g: MapGu } | { kind: "cell"; c: MapCellM } | { kind: "route"; r: MapRoute } | null;
type GeoFeature = { properties: { gu: string }; geometry: { type: string; coordinates: any } };
type Shape = { rings: number[][][]; bounds: [number, number, number, number]; center: [number, number] };
type Fill = { color: string; opacity: number };

const BAND_COLOR = ["#1d4ed8", "#60a5fa", "#a3a3a3", "#f59e0b", "#dc2626"];
const ZERO_COLOR = "#374151";
const TYPE_ORDER = ["zero", "far", "dwell", "rare", "small", "high", "normal", "good"];
const TYPE_COLOR: Record<string, string> = {
  zero: "#111827", far: "#dc2626", dwell: "#ea580c", rare: "#9333ea", small: "#d97706", high: "#be123c", normal: "#9ca3af", good: "#2563eb",
};
const DENS_COLOR = ["#e0f2fe", "#7dd3fc", "#38bdf8", "#0284c7", "#075985"];
const GRID_SIZES = ["500", "1000", "3000", "5000", "10000", "15000", "20000"] as const;
type GridSize = (typeof GRID_SIZES)[number];
const GEO_URL = `${import.meta.env.BASE_URL}geo/seoul_gu_20261001.json`;
const NO_GU = "구 미확인";
const TOP = 15;
const CENTER = { lat: 37.5172, lng: 127.0473 };
const M_PER_DEG = (Math.PI * 6_371_008.8) / 180;   // backend analysis_map_insight와 같은 식
const DOT: CSSProperties = { display: "inline-block", width: 10, height: 10, borderRadius: "50%", marginRight: 4, verticalAlign: "middle" };
const CLICK: CSSProperties = { cursor: "pointer" };
const DASHED: CSSProperties = { border: "1px dashed #94a3b8", borderRadius: 6, padding: "4px 8px" };
const BOX: CSSProperties = { background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: "6px 10px", margin: "6px 0" };
const CTRL: CSSProperties = { position: "absolute", top: 10, right: 10, zIndex: 100, display: "flex", flexDirection: "column", gap: 4 };
const CTRL_BTN: CSSProperties = { minWidth: 52, height: 30, background: "#fff", border: "1px solid #cbd5e1", borderRadius: 6, cursor: "pointer", fontSize: 13, boxShadow: "0 1px 2px rgba(0,0,0,.15)" };
const CREDIT: CSSProperties = { position: "absolute", left: 8, bottom: 8, zIndex: 100, fontSize: 10, background: "rgba(255,255,255,.85)", padding: "1px 6px", borderRadius: 4 };
const PILL: CSSProperties = { border: "1px solid #cbd5e1", borderRadius: 14, padding: "2px 9px", background: "#fff", fontSize: 12, cursor: "pointer", margin: "0 4px 4px 0" };
const ORIGIN_HTML = `<div style="transform:translate(-50%,-50%);background:#111827;color:#fff;font-size:11px;padding:2px 6px;border-radius:4px;white-space:nowrap">출발지</div>`;

const bandColor = (b: number | null | undefined) => (b == null ? ZERO_COLOR : BAND_COLOR[b] ?? ZERO_COLOR);
const typeColor = (t: string | null | undefined) => TYPE_COLOR[t ?? ""] ?? ZERO_COLOR;
const mulTxt = (m: number | null | undefined) => (m == null ? "-" : `×${m}`);
const pctTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}%`);
const kmTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}km`);
const minTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}분`);
const wonN = (v: number | null | undefined) => (v == null ? "-" : won(v));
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
const densColor = (v: number | null, br: number[]) => {
  if (!br.length) return DENS_COLOR[0];
  const i = br.findIndex((t) => (v ?? 0) <= t);
  return DENS_COLOR[i < 0 ? br.length : i];
};
const excFill = (v: number, max: number): Fill => ({ color: v >= 0 ? "#dc2626" : "#2563eb", opacity: 0.12 + 0.6 * (max ? Math.min(1, Math.abs(v) / max) : 0) });
const tagHtml = (title: string, sub: string, strong: boolean) =>
  `<div style="transform:translate(-50%,-50%);white-space:nowrap;text-align:center;font-size:11px;line-height:1.25;color:#111827;`
  + `text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff;font-weight:${strong ? 700 : 500};pointer-events:none">${title}<br/><span style="font-size:10px">${sub}</span></div>`;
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

function PointDetail({ p, base, names, descs, avg }: { p: MapPoint; base: MapBase | null; names: Record<string, string>; descs: Record<string, string>; avg: number | null }) {
  const w = p.why;
  const expect = p.cost - p.excess;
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
        <div>평균 물류비율 {pctTxt(avg)}이면 적정 물류비 <b>{won(expect)}</b> → 실제 <b>{won(p.cost)}</b> · 초과 <b>{signedWon(p.excess)}</b> ({mulTxt(p.mul)})</div>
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
  const [ready, setReady] = useState(false);
  const [mapErr, setMapErr] = useState("");
  const [data, setData] = useState<MapView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("points");
  const [typeOff, setTypeOff] = useState<string[]>([]);
  const [colorBy, setColorBy] = useState<"type" | "band">("type");
  const [guMetric, setGuMetric] = useState<GuMetric>("mul");
  const [size, setSize] = useState<GridSize>("1000");
  const [gridMetric, setGridMetric] = useState<GridMetric>("excess");
  const [sel, setSel] = useState<Sel>(null);
  const [guSel, setGuSel] = useState<string | null>(null);
  const [cellSel, setCellSel] = useState<string | null>(null);
  const [routeSel, setRouteSel] = useState<number | null>(null);
  const [geo, setGeo] = useState<GeoFeature[] | null>(null);
  const [geoErr, setGeoErr] = useState("");

  const resetSel = () => { setSel(null); setGuSel(null); setCellSel(null); setRouteSel(null); };

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    resetSel();
    api.getMap(from, to, meal, est)
      .then((v) => { if (alive) setData(v); })
      .catch((e) => { if (alive) { setData(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [from, to, meal, est]);

  useEffect(() => {
    let alive = true;
    fetch(GEO_URL)
      .then((r) => { if (!r.ok) throw new Error(`구 경계 파일을 읽지 못했습니다 (${r.status})`); return r.json(); })
      .then((j) => { if (alive) setGeo((j?.features ?? []) as GeoFeature[]); })
      .catch((e) => { if (alive) setGeoErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    loadNaverMaps().then(() => {
      if (!alive || !boxRef.current || mapRef.current) return;
      const nv = (window as any).naver;
      mapRef.current = new nv.maps.Map(boxRef.current, { center: new nv.maps.LatLng(CENTER.lat, CENTER.lng), zoom: 12, scaleControl: true, mapDataControl: false });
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
  const guBy = useMemo(() => new Map(gus.map((g) => [g.gu, g])), [gus]);
  const cells = useMemo(() => data?.grid_m?.[size] ?? [], [data, size]);
  const routes = useMemo(() => data?.routes ?? [], [data]);
  const origin = data?.origin ?? null;
  const maxRev = useMemo(() => pts.reduce((m, p) => Math.max(m, p.rev), 0), [pts]);
  const guBr = useMemo(() => breaks(gus.map((g) => g.per_day)), [gus]);
  const guMax = useMemo(() => gus.reduce((m, g) => Math.max(m, Math.abs(g.excess)), 0), [gus]);
  const cellBr = useMemo(() => breaks(cells.map((c) => c.per_day)), [cells]);
  const cellMax = useMemo(() => cells.reduce((m, c) => Math.max(m, Math.abs(c.excess)), 0), [cells]);
  const selPid = sel?.kind === "point" ? sel.p.address_id : null;

  const guShapes = useMemo(() => {
    const m = new Map<string, Shape>();
    for (const f of geo ?? []) {
      const rings = ringsOf(f);
      if (!rings.length || !f.properties?.gu) continue;
      let s = 90, w = 180, n = -90, e = -180;
      for (const r of rings) for (const [ln, la] of r) { s = Math.min(s, la); n = Math.max(n, la); w = Math.min(w, ln); e = Math.max(e, ln); }
      const big = rings.reduce((a, r) => (r.length > a.length ? r : a), rings[0]);
      const center: [number, number] = [big.reduce((t, c) => t + c[1], 0) / big.length, big.reduce((t, c) => t + c[0], 0) / big.length];
      m.set(f.properties.gu, { rings, bounds: [s, w, n, e], center });
    }
    return m;
  }, [geo]);

  const shown = useMemo(() => {
    if (tab === "points") return pts.filter((p) => !typeOff.includes(p.type));
    if (tab === "gu") return guSel ? pts.filter((p) => (p.gu ?? NO_GU) === guSel) : [];
    if (tab === "grid") return cellSel && origin ? pts.filter((p) => cellKey(p.lat as number, p.lng as number, Number(size), origin) === cellSel) : [];
    return routeSel == null ? pts : pts.filter((p) => p.routes.some(([k]) => k === routeSel));
  }, [tab, pts, typeOff, guSel, cellSel, origin, size, routeSel]);

  const guFill = (g: MapGu): Fill => (guMetric === "mul" ? { color: bandColor(g.band), opacity: 0.55 }
    : guMetric === "excess" ? excFill(g.excess, guMax) : { color: densColor(g.per_day, guBr), opacity: 0.7 });
  const guValue = (g: MapGu) => (guMetric === "mul" ? mulTxt(g.mul) : guMetric === "excess" ? manWon(g.excess) : `하루 ${g.per_day ?? "-"}건`);
  const cellFill = (c: MapCellM): Fill => (gridMetric === "excess" ? excFill(c.excess, cellMax) : { color: densColor(c.per_day, cellBr), opacity: 0.65 });

  const fitBox = (s: number, w: number, n: number, e: number, pad = 40) => {
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!map || !nv) return;
    map.fitBounds(new nv.maps.LatLngBounds(new nv.maps.LatLng(s, w), new nv.maps.LatLng(n, e)), { top: pad, right: pad, bottom: pad, left: pad });
  };
  const fitAll = () => {   // 중앙 95% 범위 (먼 1~2곳 때문에 너무 멀어지지 않게)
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
    setGuSel(g.gu); setSel({ kind: "gu", g });
    const sh = guShapes.get(g.gu);
    if (sh) fitBox(...sh.bounds);
  };
  const pickCell = (c: MapCellM) => { setCellSel(c.key); setSel({ kind: "cell", c }); fitBox(...c.bounds, 80); };
  const pickRoute = (r: MapRoute) => {
    if (routeSel === r.key) { setRouteSel(null); setSel(null); } else { setRouteSel(r.key); setSel({ kind: "route", r }); }
  };
  const openPoint = (id: number) => {
    const p = pts.find((q) => q.address_id === id);
    if (p) { setSel({ kind: "point", p }); go(p.lat, p.lng); }
  };
  const focusSel = () => {
    if (!sel) return;
    if (sel.kind === "point") go(sel.p.lat, sel.p.lng);
    else if (sel.kind === "gu") { const sh = guShapes.get(sel.g.gu); if (sh) fitBox(...sh.bounds); }
    else if (sel.kind === "cell") fitBox(...sel.c.bounds, 80);
    else if (sel.r.hull.length) {
      const la = sel.r.hull.map(([a]) => a), ln = sel.r.hull.map(([, b]) => b);
      fitBox(Math.min(...la), Math.min(...ln), Math.max(...la), Math.max(...ln));
    }
  };
  const backUp = () => {
    if (tab === "gu" && guSel) { const g = guBy.get(guSel); if (g) setSel({ kind: "gu", g }); }
    if (tab === "grid" && cellSel) { const c = cells.find((x) => x.key === cellSel); if (c) setSel({ kind: "cell", c }); }
  };
  const changeTab = (t: Tab) => { setTab(t); resetSel(); };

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
    const outline = (rings: number[][][], color: string, weight: number, opacity: number) => {
      for (const r of rings) out.push(new nv.maps.Polyline({ map, path: r.map(([ln, la]) => LL(la, ln)), strokeColor: color, strokeWeight: weight, strokeOpacity: opacity, clickable: false, zIndex: 2 }));
    };
    if (tab === "gu") {
      guShapes.forEach((sh, name) => {
        const g = guBy.get(name);
        const on = guSel == null || guSel === name;
        const f = g ? guFill(g) : { color: "#e5e7eb", opacity: 0.25 };
        for (const r of sh.rings) {
          const pg = new nv.maps.Polygon({ map, paths: [r.map(([ln, la]) => LL(la, ln))], fillColor: f.color, fillOpacity: on ? f.opacity : f.opacity * 0.3,
            strokeColor: "#ffffff", strokeWeight: 1.5, strokeOpacity: 1, clickable: !!g, zIndex: 1 });
          if (g) nv.maps.Event.addListener(pg, "click", () => pickGu(g));
          out.push(pg);
        }
        if (guSel === name) outline(sh.rings, "#111827", 3, 1);
        if (on) tag(sh.center[0], sh.center[1], tagHtml(name, g ? guValue(g) : "배송 없음", guSel === name), 20);
      });
    } else if (tab === "grid") {
      guShapes.forEach((sh) => outline(sh.rings, "#64748b", 1, 0.5));
      for (const c of cells) {
        const [s, w, n, e] = c.bounds;
        const f = cellFill(c);
        const on = cellSel === c.key;
        const rect = new nv.maps.Rectangle({ map, bounds: new nv.maps.LatLngBounds(LL(s, w), LL(n, e)), fillColor: f.color,
          fillOpacity: cellSel == null || on ? f.opacity : f.opacity * 0.4, strokeColor: on ? "#111827" : "#ffffff",
          strokeWeight: on ? 3 : 1, strokeOpacity: 0.9, clickable: true, zIndex: on ? 4 : 3 });
        nv.maps.Event.addListener(rect, "click", () => pickCell(c));
        out.push(rect);
      }
      if (origin) tag(origin.lat, origin.lng, ORIGIN_HTML, 30);
    } else if (tab === "routes") {
      for (const r of routes) {
        if (r.hull.length < 3) continue;
        const on = routeSel == null || routeSel === r.key;
        const pg = new nv.maps.Polygon({ map, paths: [r.hull.map(([la, ln]) => LL(la, ln))], fillColor: bandColor(r.band),
          fillOpacity: on ? (routeSel == null ? 0.1 : 0.25) : 0.02, strokeColor: bandColor(r.band), strokeWeight: routeSel === r.key ? 3 : 1,
          strokeOpacity: on ? 0.9 : 0.15, clickable: true });
        nv.maps.Event.addListener(pg, "click", () => pickRoute(r));
        out.push(pg);
      }
    }
    for (const p of shown) {
      const d = p.rev > 0 && maxRev ? Math.round(6 + 16 * Math.sqrt(p.rev / maxRev)) : 7;
      const col = tab === "routes" || (tab === "points" && colorBy === "band") ? bandColor(p.band) : typeColor(p.type);
      const faint = tab === "routes" && routeSel == null;
      const on = selPid === p.address_id;
      const html = `<div style="width:${d}px;height:${d}px;border-radius:50%;background:${col};opacity:${faint ? 0.4 : 0.9};`
        + `border:${on ? "3px solid #111827" : p.rev > 0 ? "1px solid #fff" : "1px dashed #f9fafb"};box-sizing:border-box;cursor:pointer"></div>`;
      const mk = new nv.maps.Marker({ map, position: LL(p.lat as number, p.lng as number), icon: { content: html, anchor: new nv.maps.Point(d / 2, d / 2) },
        zIndex: on ? 100 : 10 + TYPE_ORDER.length - Math.max(0, TYPE_ORDER.indexOf(p.type)) });
      nv.maps.Event.addListener(mk, "click", () => setSel({ kind: "point", p }));
      out.push(mk);
    }
    overlaysRef.current = out;
  }, [ready, tab, guShapes, guBy, guMetric, guBr, guMax, guSel, cells, gridMetric, cellBr, cellMax, cellSel, origin, routes, routeSel, shown, colorBy, maxRev, selPid]);

  useEffect(() => {   // 조회 조건이 바뀔 때만 화면 맞춤
    if (!ready || pts.length === 0) return;
    const k = `${from}|${to}|${meal}`;
    if (fitRef.current === k) return;
    fitRef.current = k;
    fitAll();
  }, [ready, pts, from, to, meal]);   // eslint-disable-line react-hooks/exhaustive-deps

  const s = data?.summary;
  const base = data?.base ?? null;
  const bad = data ? ([["전체 물류비", data.checks.total ?? 0], ["비용", data.checks.cost], ["노선 매출", data.checks.route_rev], ["추정", data.checks.est],
    ["구 합계", data.checks.gu ?? 0], ["격자 합계", data.checks.grid ?? 0]] as Array<[string, number]>).filter(([, v]) => v) : [];
  const onlyZero = shown.length > 0 && shown.every((p) => p.type === "zero");
  const topPts = [...shown].sort((a, b) => (onlyZero ? b.cost - a.cost : b.excess - a.excess)).slice(0, TOP);
  const guRows = [...gus].sort((a, b) => (guMetric === "mul" ? (b.mul ?? -1) - (a.mul ?? -1) : guMetric === "excess" ? b.excess - a.excess : (b.per_day ?? 0) - (a.per_day ?? 0)));
  const topCells = [...cells].sort((a, b) => (gridMetric === "density" ? (b.per_day ?? 0) - (a.per_day ?? 0) : b.excess - a.excess)).slice(0, TOP);
  const rtRows = [...routes].sort((a, b) => b.excess - a.excess);
  const seg = <T extends string>(cur: T, set: (v: T) => void, opts: Array<[T, string]>) => (
    <div className="seg">{opts.map(([k, l]) => <button key={k} type="button" className={cur === k ? "on" : undefined} onClick={() => set(k)}>{l}</button>)}</div>
  );
  const bandLegend = data ? (
    <>
      {data.band_rows.map((b) => (
        <span key={b.band} style={{ marginRight: 10 }} title={`매출 ${won(b.rev)} · 초과 비용 ${signedWon(b.excess)}`}>
          <span style={{ ...DOT, background: bandColor(b.band) }} />{b.label}
        </span>
      ))}
      <span><span style={{ ...DOT, background: ZERO_COLOR }} />매출 0원</span>
    </>
  ) : null;
  const metricLegend = (m: "mul" | "excess" | "density", br: number[]) => (m === "mul" ? bandLegend
    : m === "excess" ? (
      <>
        <span style={{ marginRight: 10 }}><span style={{ ...DOT, background: "#2563eb", borderRadius: 2 }} />평균보다 적게 듦</span>
        <span style={{ marginRight: 10 }}><span style={{ ...DOT, background: "#dc2626", borderRadius: 2 }} />초과 비용 발생</span>
        <span className="muted">진할수록 금액 큼</span>
      </>
    ) : (
      <>
        {DENS_COLOR.slice(0, br.length + 1).map((c, i) => (
          <span key={c} style={{ marginRight: 10 }}><span style={{ ...DOT, background: c, borderRadius: 2 }} />
            {i === 0 ? `하루 ${br[0] ?? 0}건 이하` : i === br.length ? `${br[i - 1]}건 초과` : `${br[i - 1]}~${br[i]}건`}</span>
        ))}
        <span className="muted">구간 = 지금 보이는 분포의 20·40·60·80%</span>
      </>
    ));
  const hint: Record<Tab, string> = {
    points: "점을 누르면 왜 비싼지(비용 요인 · 매출 요인)와 기준 대비 값이 나옵니다. 위 유형 버튼으로 보고 싶은 경우만 켜세요.",
    gu: "구를 누르면 확대되고 그 구 배송지가 유형 색으로 나옵니다.",
    grid: "칸을 누르면 그 칸 배송지만 표시되고 상세가 나옵니다.",
    routes: "노선을 누르면 그 노선 배송지만 표시됩니다.",
  };

  const detail = () => {
    if (!sel) return <p className="small muted">{hint[tab]}</p>;
    if (sel.kind === "point") {
      const back = (tab === "gu" && guSel) || (tab === "grid" && cellSel);
      return (
        <>
          {back && <button type="button" style={PILL} onClick={backUp}>← {tab === "gu" ? guSel : "칸"} 요약으로</button>}
          <PointDetail p={sel.p} base={base} names={typeName} descs={typeDesc} avg={s?.avg_ratio ?? null} />
        </>
      );
    }
    if (sel.kind === "gu") {
      const g = sel.g;
      return (
        <>
          <p><b>{g.gu}</b> <span className="muted small">배송지 {num(g.addr)}곳 · 방문 {num(g.n)}회</span></p>
          <Kv items={[["순매출", won(g.rev)], ["물류비 (지도 몫)", won(g.cost)],
            ["물류비율 · 평균 대비", `${pctTxt(g.ratio)} · ${mulTxt(g.mul)} (평균 ${pctTxt(s?.avg_ratio)})`], ["초과 비용", signedWon(g.excess)],
            ["밀집도", `하루 ${g.per_day ?? "-"}건`], ["건당 이동", kmTxt(g.km_per)]]} />
          <TypeBar types={g.types} names={typeName} />
          <div className="calc-step">초과 비용 상위 배송지</div>
          <DataTable columns={[{ label: "배송지" }, { label: "평균 대비", num: true }, { label: "초과", num: true }]}>
            {g.top.map((t) => (
              <tr key={t.address_id} style={CLICK} onClick={() => openPoint(t.address_id)}>
                <td><span style={{ ...DOT, background: typeColor(t.type) }} />{t.name ?? t.address_id}<div className="small muted">{typeName[t.type ?? ""] ?? "-"}</div></td>
                <td className="num">{mulTxt(t.mul)}</td><td className="num">{num(t.excess)}</td>
              </tr>
            ))}
          </DataTable>
          <div className="calc-step">담당 노선 (이 구 방문 점유)</div>
          <DataTable columns={[{ label: "노선" }, { label: "방문", num: true }, { label: "점유", num: true }]}>
            {g.mgrs.map((m) => <tr key={m.key}><td>{m.name}</td><td className="num">{num(m.n)}</td><td className="num">{pctTxt(m.share)}</td></tr>)}
          </DataTable>
        </>
      );
    }
    if (sel.kind === "cell") {
      const c = sel.c;
      const t = c.top;
      return (
        <>
          <p><b>칸 {c.label}</b> <span className="muted small">출발지에서 {c.dist_km}km · 한 변 {sizeLabel(size)} · {c.gu.join(", ") || "-"}</span></p>
          <Kv items={[["배송지", `${num(c.addr)}곳`], ["순매출", won(c.rev)], ["물류비 (지도 몫)", won(c.cost)], ["평균 대비", mulTxt(c.mul)],
            ["초과 비용", signedWon(c.excess)], ["밀집도", `하루 ${c.per_day ?? "-"}건`], ["건당 이동", kmTxt(c.km_per)]]} />
          <TypeBar types={c.types} names={typeName} />
          {t && <p className="small">초과 비용 최대 배송지: <button type="button" style={PILL} onClick={() => openPoint(t.address_id)}>{t.name ?? t.address_id}</button> {signedWon(t.excess)}</p>}
          <p className="small muted">지도에 이 칸 배송지만 표시 · 점을 누르면 배송지 상세</p>
        </>
      );
    }
    const r = sel.r;
    return (
      <>
        <p><span style={{ ...DOT, background: bandColor(r.band) }} /><b>{r.name}</b> <span className="muted small">배송지 {num(r.addr)}곳</span></p>
        <Kv items={[["순매출", won(r.rev)], ["물류비 (고객사 몫)", won(r.cost)], ["평균 대비", mulTxt(r.mul)], ["초과 비용", signedWon(r.excess)],
          ["방문", `${num(r.n)}회 (하루 ${r.per_day ?? "-"}건)`], ["건당 이동", kmTxt(r.km_per)]]} />
        <p className="small muted">노선 물류비 = 배송 직접비 + 운영 공통비 몫 (예외 비용·직원식 제외 · 분석 노선 순위 '전체'와 다름).
          {s?.unrec_rev ? ` 순매출은 2026-11-29 이전 석식을 석식 운행 노선으로 옮긴 값 (미기록 ${won(s.unrec_rev)}은 별도).` : ""}</p>
      </>
    );
  };

  return (
    <>
      <Panel
        title="매출·비용 지도"
        desc="물류비 = 배송 직접비 + 운영 공통비 몫 (고객사 순위 '공통비 포함'과 같은 금액 · 예외 비용·직원식 제외) · 초과 비용 = 물류비 − 순매출 × 이 기간 평균 물류비율 · 점 크기 = 순매출"
        right={<div className="row-gap">{seg(tab, changeTab, [["points", "배송지"], ["gu", "권역(구)"], ["grid", "격자"], ["routes", "노선"]])}</div>}
      >
        {error && <ErrorBox message={error} />}
        {loading && <Spinner label="지도 계산 중…" />}
        {s && data && (
          <>
            <p className="small">
              배송지 <b>{num(s.points)}</b>곳 · 영업일 {num(s.days)}일 · 순매출 {won(s.rev)} · 지도에 놓인 물류비 {won(s.cost)}{s.est ? ` (+추정 ${won(s.est)})` : ""} · 평균 물류비율(지도 기준) <b>{pctTxt(s.avg_ratio)}</b>
              {" · "}지도 밖 매출 {won(s.off_map_rev)} · 매출 0원 배송지 {num(s.zero_rev.n)}곳 (물류비 {won(s.zero_rev.cost)})
            </p>
            {s.whole && s.whole.total != null && (
              <p className="small" style={BOX}>
                <b>전체 물류비 {won(s.whole.total)}</b> (그리드 뷰 물류비 카드와 같음 · 비용률 {pctTxt(s.whole.ratio)})
                {" = 지도에 놓인 몫 "}{won(s.cost)}
                {` + 예외 비용 ${won(s.whole.exc)} + 직원식 ${won(s.whole.internal)}`}
                {s.whole.ops_unalloc ? ` + 배분 불가 공통비 ${won(s.whole.ops_unalloc)}` : ""}
                {s.whole.off_map ? ` + 원 단위 나머지·좌표 없음 ${won(s.whole.off_map)}` : ""}
                <span className="muted"> — 예외 비용·직원식은 고객사 배송지에 귀속하지 않아 점·구·격자에 넣지 않음</span>
              </p>
            )}
            {s.whole && s.whole.total == null && <p className="small muted">식사 탭: 전체 물류비는 '전체' 탭에서 표시 (식사를 가를 수 없는 비용이 있어 지도 몫만 표시)</p>}
            {s.unrec_rev > 0 && <p className="small" style={DASHED}>노선 보기: 담당 미기록 석식 매출 {won(s.unrec_rev)} (2026-11-29 이전) — 석식 운행 기록이 없어 어느 노선에도 넣지 않음. 배송지 점·구·격자 금액은 그대로.</p>}
            {bs && bs.months.length > 0 && (
              <p className="small">{bs.months.map((m) => (
                <span key={m.month} style={{ marginRight: 8 }}>
                  <Chip tone={m.state === "fixed" || m.state === "internal" ? "neutral" : "caution"} title={m.failed.length ? `미통과: ${m.failed.join(", ")}` : undefined}>{m.month} 합계 {m.label}</Chip>{" "}
                  <Chip tone={m.attr.state === "ok" ? "neutral" : "caution"}>비교 {m.attr.label}</Chip>
                </span>
              ))}</p>
            )}
            {data.meta.notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}
            {bad.length > 0 && <ErrorBox message={`검산 차이: ${bad.map(([k, v]) => `${k} ${num(v)}원`).join(" · ")} — 지도 금액이 분석 화면과 다릅니다`} />}

            {tab === "points" && (
              <>
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", margin: "6px 0" }}>
                  <button type="button" style={PILL} onClick={() => setTypeOff([])}>전체</button>
                  <button type="button" style={PILL} onClick={() => setTypeOff(["normal", "good"])}>고비용만</button>
                  {data.types.map((t) => {
                    const off = typeOff.includes(t.key);
                    return (
                      <button key={t.key} type="button" title={t.desc} style={{ ...PILL, opacity: off ? 0.35 : 1 }}
                        onClick={() => setTypeOff(off ? typeOff.filter((k) => k !== t.key) : [...typeOff, t.key])}>
                        <span style={{ ...DOT, background: typeColor(t.key) }} />{t.label} {num(t.n)}곳 · {signedWon(t.excess)}
                      </button>
                    );
                  })}
                  <span style={{ marginLeft: "auto" }}>{seg(colorBy, setColorBy, [["type", "유형 색"], ["band", "평균 대비 색"]])}</span>
                </div>
                {colorBy === "band" && <p className="small">{bandLegend}</p>}
                {base && (
                  <p className="small muted">
                    기준 (이 기간 매출 있는 배송지 분포): 건당 매출 평균 {wonN(base.rev_per)} · 건당 물류비 평균 {wonN(base.cost_per)} · 이동 중앙 {kmTxt(base.km_med)}(상위 10% {kmTxt(base.km_q)})
                    {" · "}처리 중앙 {minTxt(base.dwell_med)}(상위 10% {minTxt(base.dwell_q)}) · 고비용 = 평균의 {base.high}배 초과 · 저빈도 = 방문일 &lt; 영업일 {Math.round(base.rare * 100)}%
                  </p>
                )}
              </>
            )}
            {tab === "gu" && (
              <>
                <div style={{ margin: "6px 0" }}>{seg(guMetric, setGuMetric, [["mul", "평균 대비"], ["excess", "초과 비용"], ["density", "밀집도 (하루 건)"]])}</div>
                <p className="small">{metricLegend(guMetric, guBr)}</p>
                <p className="small muted">구 = 배송지 주소의 구 (경계 2026-10-01 기준) · 구 금액 = 그 구 배송지 점 합계 · 회색 = 이 기간 배송 없음</p>
                {geoErr && <ErrorBox message={geoErr} />}
              </>
            )}
            {tab === "grid" && (
              <>
                <div className="row-gap" style={{ margin: "6px 0" }}>
                  {seg(size, (v) => { setSize(v); setCellSel(null); setSel(null); }, GRID_SIZES.map((g) => [g, sizeLabel(g)] as [GridSize, string]))}
                  {seg(gridMetric, setGridMetric, [["excess", "비효율 (초과 비용)"], ["density", "밀집도 (하루 건)"]])}
                </div>
                <p className="small">{metricLegend(gridMetric, cellBr)}</p>
                {origin ? (
                  <p className="small" style={BOX}>
                    <b>격자 기준</b>: 출발지(물류센터 {origin.lat.toFixed(5)}, {origin.lng.toFixed(5)})를 꼭짓점으로 하는 정북 방향 정사각형 · 한 변 <b>{sizeLabel(size)}</b> · 칸 {num(cells.length)}개 (배송지 없는 칸은 그리지 않음)
                    <br />칸 이름 '북2·서5' = 출발지에서 북쪽 2번째 · 서쪽 5번째 칸 · 거리 = 출발지 ~ 칸 중심 직선거리 · 칸 금액 = 칸 안 배송지 점 합계
                  </p>
                ) : <p className="small muted">출발지 좌표가 없어 격자를 만들 수 없습니다 (안내 문구 참고)</p>}
              </>
            )}
            {tab === "routes" && (
              <>
                <p className="small">{bandLegend}</p>
                <p className="small muted">노선 면적 = 담당 배송지를 감싼 영역 · 일자별 경로·비용 순위는 다음 단계에서 추가</p>
              </>
            )}
          </>
        )}
        {mapErr && <ErrorBox message={mapErr} />}
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 400px", gap: 12, alignItems: "start" }}>
          <div style={{ position: "relative" }}>
            <div ref={boxRef} style={{ width: "100%", height: 660, borderRadius: 8, overflow: "hidden", background: "#f3f4f6" }} />
            <div style={CTRL}>
              <button type="button" style={CTRL_BTN} title="확대" onClick={() => zoomBy(1)}>＋</button>
              <button type="button" style={CTRL_BTN} title="축소" onClick={() => zoomBy(-1)}>－</button>
              <button type="button" style={CTRL_BTN} title="배송지 전체 (먼 2.5% 제외)" onClick={fitAll}>전체</button>
              {origin && <button type="button" style={CTRL_BTN} title="출발지로 이동" onClick={() => go(origin.lat, origin.lng, 13)}>출발지</button>}
              {sel && <button type="button" style={CTRL_BTN} title="선택한 대상으로" onClick={focusSel}>선택</button>}
            </div>
            {(tab === "gu" || tab === "grid") && <div style={CREDIT}>경계: 통계청 SGIS · vuski/admdongkor</div>}
          </div>
          <div style={{ maxHeight: 660, overflowY: "auto" }}>
            {detail()}
            {tab === "points" && (
              <>
                <div className="calc-step">{onlyZero ? `매출 0원 배송지 (물류비 순 ${TOP})` : `초과 비용 상위 ${TOP} (표시 중 ${num(shown.length)}곳)`}</div>
                <DataTable columns={[{ label: "배송지" }, { label: "평균 대비", num: true }, { label: onlyZero ? "물류비" : "초과", num: true }]}>
                  {topPts.map((p) => (
                    <tr key={p.address_id} style={CLICK} onClick={() => { setSel({ kind: "point", p }); go(p.lat, p.lng); }}>
                      <td><span style={{ ...DOT, background: typeColor(p.type) }} />{p.name ?? p.address_id}
                        <div className="small muted">{typeName[p.type] ?? "-"} · {p.gu ?? ""} · 하루 {p.per_day ?? "-"}건 · {kmTxt(p.km_per)}/건</div></td>
                      <td className="num">{mulTxt(p.mul)}</td>
                      <td className="num">{num(onlyZero ? p.cost : p.excess)}</td>
                    </tr>
                  ))}
                </DataTable>
              </>
            )}
            {tab === "gu" && (
              <>
                <div className="calc-step">구 ({guMetric === "mul" ? "평균 대비" : guMetric === "excess" ? "초과 비용" : "밀집도"} 순)</div>
                <DataTable columns={[{ label: "구 (배송지)" }, { label: "평균 대비", num: true }, { label: "초과", num: true }, { label: "하루 건", num: true }]}>
                  {guRows.map((g) => (
                    <tr key={g.gu} style={{ ...CLICK, fontWeight: guSel === g.gu ? 700 : undefined }} onClick={() => pickGu(g)}>
                      <td><span style={{ ...DOT, background: guFill(g).color, borderRadius: 2 }} />{g.gu} ({num(g.addr)})</td>
                      <td className="num">{mulTxt(g.mul)}</td><td className="num">{num(g.excess)}</td><td className="num">{g.per_day ?? "-"}</td>
                    </tr>
                  ))}
                </DataTable>
              </>
            )}
            {tab === "grid" && (
              <>
                <div className="calc-step">{gridMetric === "density" ? `밀집 상위 ${TOP} 칸` : `초과 비용 상위 ${TOP} 칸`} · 한 변 {sizeLabel(size)}</div>
                <DataTable columns={[{ label: "칸 (구)" }, { label: "거리", num: true }, { label: "하루 건", num: true }, { label: "평균 대비", num: true }, { label: "초과", num: true }]}>
                  {topCells.map((c) => (
                    <tr key={c.key} style={{ ...CLICK, fontWeight: cellSel === c.key ? 700 : undefined }} onClick={() => pickCell(c)}>
                      <td><span style={{ ...DOT, background: cellFill(c).color, borderRadius: 2 }} />{c.label}<div className="small muted">{c.gu.join(", ") || "-"} · {num(c.addr)}곳</div></td>
                      <td className="num">{c.dist_km}km</td><td className="num">{c.per_day ?? "-"}</td><td className="num">{mulTxt(c.mul)}</td><td className="num">{num(c.excess)}</td>
                    </tr>
                  ))}
                </DataTable>
              </>
            )}
            {tab === "routes" && (
              <DataTable columns={[{ label: "노선" }, { label: "평균 대비", num: true }, { label: "초과", num: true }, { label: "하루 건", num: true }]}>
                {rtRows.map((r) => (
                  <tr key={r.key} style={{ ...CLICK, fontWeight: routeSel === r.key ? 700 : undefined }} onClick={() => pickRoute(r)}>
                    <td><span style={{ ...DOT, background: bandColor(r.band) }} />{r.name}<div className="small muted">배송지 {num(r.addr)} · {kmTxt(r.km_per)}/건</div></td>
                    <td className="num">{mulTxt(r.mul)}</td><td className="num">{num(r.excess)}</td><td className="num">{r.per_day ?? "-"}</td>
                  </tr>
                ))}
                {(s?.unrec_rev ?? 0) > 0 && (
                  <tr style={{ outline: "1px dashed #94a3b8" }}>
                    <td colSpan={4} className="small">석식 노선 미기록 (2026-11-29 이전) · 매출 {won(s?.unrec_rev ?? 0)} · 비용 기록 없음 [미귀속]</td>
                  </tr>
                )}
              </DataTable>
            )}
          </div>
        </div>
      </Panel>
    </>
  );
}
// END AnalysisMap.tsx
