import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Panel from "@/components/ui/Panel";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/analysis";
import type { BasisView, MapCell, MapPoint, MapRoute, MapView, Meal } from "@/api/analysis";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";
import { loadNaverMaps } from "@/features/map/MapSection";

/* [P8-b-2] 매출·비용 지도 — 배송 밀집도 · 매출 · 비효율 지역. 금액 = /analysis/map (고객사 순위 '공통비 포함' 기준)
 * 색 = 물류비율 ÷ 기간 평균 (구간 ½ · 0.8 · 1.25 · 2배) · 크기 = 순매출 · 초과 비용 = 물류비 − 순매출 × 평균 비율. 저장값·합계 불변 */
type Layer = "points" | "grid" | "routes";
type Metric = "density" | "excess";
type Sel = { kind: "point"; p: MapPoint } | { kind: "cell"; c: MapCell } | { kind: "route"; r: MapRoute } | null;

const BAND_COLOR = ["#1d4ed8", "#60a5fa", "#a3a3a3", "#f59e0b", "#dc2626"];
const ZERO_COLOR = "#374151";
const DENSITY = [0.5, 1, 2, 5, 10];
const DENSITY_COLOR = ["#e0f2fe", "#bae6fd", "#7dd3fc", "#38bdf8", "#0284c7", "#075985"];
const TOP = 15;
const CENTER = { lat: 37.5172, lng: 127.0473 };
const DOT: CSSProperties = { display: "inline-block", width: 10, height: 10, borderRadius: "50%", marginRight: 4, verticalAlign: "middle" };
const CLICK: CSSProperties = { cursor: "pointer" };
const DASHED: CSSProperties = { border: "1px dashed #94a3b8", borderRadius: 6, padding: "4px 8px" };

const bandColor = (b: number | null) => (b == null ? ZERO_COLOR : BAND_COLOR[b] ?? ZERO_COLOR);
const densColor = (v: number | null) => {
  const i = DENSITY.findIndex((t) => (v ?? 0) <= t);
  return DENSITY_COLOR[i < 0 ? DENSITY.length : i];
};
const mulTxt = (m: number | null) => (m == null ? "-" : `×${m}`);
const pctTxt = (v: number | null | undefined) => (v == null ? "-" : `${v}%`);
const kmTxt = (v: number | null) => (v == null ? "-" : `${v}km`);
const signedWon = (v: number) => (v > 0 ? `+${won(v)}` : won(v));

function Kv({ items }: { items: Array<[string, string]> }) {
  return (
    <table className="small" style={{ width: "100%" }}>
      <tbody>{items.map(([k, v]) => <tr key={k}><td className="muted">{k}</td><td className="num">{v}</td></tr>)}</tbody>
    </table>
  );
}

function Detail({ sel, unrec }: { sel: Sel; unrec: number }) {
  if (!sel) return <p className="small muted">지도에서 점 · 칸 · 노선을 누르거나 아래 목록을 누르면 상세가 나옵니다.</p>;
  if (sel.kind === "point") {
    const p = sel.p;
    return (
      <>
        <p><span style={{ ...DOT, background: bandColor(p.band) }} /><b>{p.name ?? `배송지 ${p.address_id}`}</b> <span className="muted small">{p.gu ?? ""} · {p.route_name ?? "노선 -"}</span></p>
        <Kv items={[
          ["순매출", won(p.rev)], ["물류비", `${won(p.cost)} (직접 ${num(p.direct)} + 공통 ${num(p.common)}${p.est ? ` + 추정 ${num(p.est)}` : ""})`],
          ["물류비율 · 평균 대비", `${pctTxt(p.ratio)} · ${mulTxt(p.mul)}`], ["초과 비용", signedWon(p.excess)],
          ["방문", `${num(p.n)}회 (하루 ${p.per_day ?? "-"}건)`], ["건당 이동", kmTxt(p.km_per)],
        ]} />
        {p.accounts.length > 0 && (
          <DataTable columns={[{ label: "고객사" }, { label: "순매출", num: true }, { label: "물류비", num: true }, { label: "방문", num: true }]}>
            {p.accounts.map((a) => <tr key={a.key}><td>{a.name}</td><td className="num">{num(a.rev)}</td><td className="num">{num(a.cost)}</td><td className="num">{num(a.n)}</td></tr>)}
          </DataTable>
        )}
      </>
    );
  }
  if (sel.kind === "cell") {
    const c = sel.c;
    return (
      <>
        <p><span style={{ ...DOT, background: bandColor(c.band) }} /><b>{c.gu ?? "격자"}</b> <span className="muted small">배송지 {num(c.addr)}곳</span></p>
        <Kv items={[
          ["순매출", won(c.rev)], ["물류비", won(c.cost)], ["평균 대비", mulTxt(c.mul)], ["초과 비용", signedWon(c.excess)],
          ["방문", `${num(c.n)}회 (하루 ${c.per_day ?? "-"}건)`], ["건당 이동", kmTxt(c.km_per)],
        ]} />
      </>
    );
  }
  const r = sel.r;
  return (
    <>
      <p><span style={{ ...DOT, background: bandColor(r.band) }} /><b>{r.name}</b> <span className="muted small">배송지 {num(r.addr)}곳</span></p>
      <Kv items={[
        ["순매출", won(r.rev)], ["물류비 (고객사 몫)", won(r.cost)], ["평균 대비", mulTxt(r.mul)], ["초과 비용", signedWon(r.excess)],
        ["방문", `${num(r.n)}회 (하루 ${r.per_day ?? "-"}건)`], ["건당 이동", kmTxt(r.km_per)],
      ]} />
      <p className="small muted">노선 물류비 = 배송 직접비 + 운영 공통비 몫 (예외 비용·직원식 제외 · 분석 노선 순위 '전체'와 다름).
        {unrec ? ` 순매출은 2026-11-29 이전 석식을 석식 운행 노선으로 옮긴 값 (미기록 ${won(unrec)}은 별도).` : ""}</p>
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
  const [layer, setLayer] = useState<Layer>("points");
  const [size, setSize] = useState<"500" | "1000">("500");
  const [metric, setMetric] = useState<Metric>("excess");
  const [zeroOnly, setZeroOnly] = useState(false);
  const [sel, setSel] = useState<Sel>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    setSel(null);
    api.getMap(from, to, meal, est)
      .then((v) => { if (alive) setData(v); })
      .catch((e) => { if (alive) { setData(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [from, to, meal, est]);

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
  const cells = useMemo(() => data?.grid[size] ?? [], [data, size]);
  const routes = useMemo(() => data?.routes ?? [], [data]);
  const maxRev = useMemo(() => pts.reduce((m, p) => Math.max(m, p.rev), 0), [pts]);
  const maxExc = useMemo(() => cells.reduce((m, c) => Math.max(m, Math.abs(c.excess)), 0), [cells]);
  const selRoute = sel?.kind === "route" ? sel.r.key : null;

  useEffect(() => {   // 레이어 그리기
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!ready || !map || !nv) return;
    overlaysRef.current.forEach((o) => o.setMap(null));
    const out: any[] = [];
    if (layer === "grid") {
      for (const c of cells) {
        const [s, w, n, e] = c.bounds;
        const rect = new nv.maps.Rectangle({
          map, bounds: new nv.maps.LatLngBounds(new nv.maps.LatLng(s, w), new nv.maps.LatLng(n, e)),
          fillColor: metric === "density" ? densColor(c.per_day) : bandColor(c.band),
          fillOpacity: metric === "density" ? 0.6 : 0.15 + 0.5 * (maxExc ? Math.min(1, Math.abs(c.excess) / maxExc) : 0),
          strokeColor: "#ffffff", strokeWeight: 1, strokeOpacity: 0.8, clickable: true,
        });
        nv.maps.Event.addListener(rect, "click", () => setSel({ kind: "cell", c }));
        out.push(rect);
      }
    } else {
      if (layer === "routes") {
        for (const r of routes) {
          if (r.hull.length < 3) continue;
          const on = selRoute == null || selRoute === r.key;
          const pg = new nv.maps.Polygon({
            map, paths: [r.hull.map(([la, ln]) => new nv.maps.LatLng(la, ln))],
            fillColor: bandColor(r.band), fillOpacity: on ? (selRoute == null ? 0.1 : 0.25) : 0.02,
            strokeColor: bandColor(r.band), strokeWeight: selRoute === r.key ? 3 : 1, strokeOpacity: on ? 0.9 : 0.15, clickable: true,
          });
          nv.maps.Event.addListener(pg, "click", () => setSel({ kind: "route", r }));
          out.push(pg);
        }
      }
      for (const p of pts) {
        if (layer === "points" && zeroOnly && p.rev > 0) continue;
        if (layer === "routes" && selRoute != null && !p.routes.some(([k]) => k === selRoute)) continue;
        const d = p.rev > 0 && maxRev ? Math.round(6 + 16 * Math.sqrt(p.rev / maxRev)) : 7;
        const faint = layer === "routes" && selRoute == null;
        const html = `<div style="width:${d}px;height:${d}px;border-radius:50%;background:${bandColor(p.band)};opacity:${faint ? 0.4 : 0.85};`
          + `border:${p.rev > 0 ? "1px solid #fff" : "1px dashed #f9fafb"};cursor:pointer"></div>`;
        const mk = new nv.maps.Marker({ map, position: new nv.maps.LatLng(p.lat, p.lng), icon: { content: html, anchor: new nv.maps.Point(d / 2, d / 2) }, zIndex: 10 + (p.band ?? 0) });
        nv.maps.Event.addListener(mk, "click", () => setSel({ kind: "point", p }));
        out.push(mk);
      }
    }
    overlaysRef.current = out;
  }, [ready, layer, cells, metric, maxExc, routes, pts, maxRev, zeroOnly, selRoute]);

  useEffect(() => {   // 조회 조건이 바뀔 때만 화면 맞춤 (중앙 95% 범위 · 먼 1~2곳 때문에 너무 멀어지지 않게)
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!ready || !map || !nv || pts.length === 0) return;
    const k = `${from}|${to}|${meal}`;
    if (fitRef.current === k) return;
    fitRef.current = k;
    const q = (xs: number[], f: number) => xs[Math.min(xs.length - 1, Math.max(0, Math.floor(xs.length * f)))];
    const la = pts.map((p) => p.lat as number).sort((a, b) => a - b);
    const ln = pts.map((p) => p.lng as number).sort((a, b) => a - b);
    map.fitBounds(new nv.maps.LatLngBounds(new nv.maps.LatLng(q(la, 0.025), q(ln, 0.025)), new nv.maps.LatLng(q(la, 0.975), q(ln, 0.975))),
      { top: 30, right: 30, bottom: 30, left: 30 });
  }, [ready, pts, from, to, meal]);

  const go = (lat: number | null, lng: number | null, zoom = 15) => {
    const map = mapRef.current;
    const nv = (window as any).naver;
    if (!map || !nv || lat == null || lng == null) return;
    map.setCenter(new nv.maps.LatLng(lat, lng));
    map.setZoom(zoom);
  };

  const s = data?.summary;
  const bad = data ? [["전체 물류비", data.checks.total ?? 0], ["비용", data.checks.cost], ["노선 매출", data.checks.route_rev], ["추정", data.checks.est]].filter(([, v]) => v) : [];
  const topPts = [...pts].filter((p) => (zeroOnly ? p.rev <= 0 : true)).sort((a, b) => (zeroOnly ? b.cost - a.cost : b.excess - a.excess)).slice(0, TOP);
  const topCells = [...cells].sort((a, b) => (metric === "density" ? (b.per_day ?? 0) - (a.per_day ?? 0) : b.excess - a.excess)).slice(0, TOP);
  const rtRows = [...routes].sort((a, b) => b.excess - a.excess);
  const seg = <T extends string>(cur: T, set: (v: T) => void, opts: Array<[T, string]>) => (
    <div className="seg">{opts.map(([k, l]) => <button key={k} type="button" className={cur === k ? "on" : undefined} onClick={() => set(k)}>{l}</button>)}</div>
  );

  return (
    <>
      <Panel
        title="매출·비용 지도"
        desc="색 = 물류비율 ÷ 이 기간 평균 (파랑 = 평균보다 효율적 · 빨강 = 평균의 2배 초과) · 점 크기 = 순매출 · 물류비 = 배송 직접비 + 운영 공통비 몫 (고객사 순위 '공통비 포함'과 같은 금액, 예외 비용·직원식 제외) · 초과 비용 = 물류비 − 순매출 × 평균 비율"
        right={(
          <div className="row-gap">
            {seg(layer, (v) => { setLayer(v); setSel(null); }, [["points", "배송지"], ["grid", "격자"], ["routes", "노선"]])}
            {layer === "grid" && seg(size, setSize, [["500", "500m"], ["1000", "1km"]])}
            {layer === "grid" && seg(metric, setMetric, [["excess", "비효율"], ["density", "밀집도"]])}
            {layer === "points" && <label className="check small"><input type="checkbox" checked={zeroOnly} onChange={(e) => setZeroOnly(e.target.checked)} />매출 0원만</label>}
          </div>
        )}
      >
        {error && <ErrorBox message={error} />}
        {loading && <Spinner label="지도 계산 중…" />}
        {s && (
          <>
            <p className="small">
              배송지 <b>{num(s.points)}</b>곳 · 영업일 {num(s.days)}일 · 순매출 {won(s.rev)} · 지도에 놓인 물류비 {won(s.cost)}{s.est ? ` (+추정 ${won(s.est)})` : ""} · 평균 물류비율(지도 기준 · 점 색 기준) <b>{pctTxt(s.avg_ratio)}</b>
              {" · "}지도 밖 매출 {won(s.off_map_rev)} · 매출 0원 배송지 {num(s.zero_rev.n)}곳 (물류비 {won(s.zero_rev.cost)})
            </p>
            {/* [P8-b-2a-1] 전체 물류비 = 그리드 뷰 물류비 카드 */}
            {s.whole && s.whole.total != null && (
              <p className="small" style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: "6px 10px" }}>
                <b>전체 물류비 {won(s.whole.total)}</b> (그리드 뷰 물류비 카드와 같음 · 비용률 {pctTxt(s.whole.ratio)})
                {" = 지도에 놓인 몫 "}{won(s.cost)}
                {` + 예외 비용 ${won(s.whole.exc)} + 직원식 ${won(s.whole.internal)}`}
                {s.whole.ops_unalloc ? ` + 배분 불가 공통비 ${won(s.whole.ops_unalloc)}` : ""}
                {s.whole.off_map ? ` + 원 단위 나머지·좌표 없음 ${won(s.whole.off_map)}` : ""}
                <span className="muted"> — 예외 비용·직원식은 고객사 배송지에 귀속하지 않아 점·격자에 넣지 않음</span>
              </p>
            )}
            {s.whole && s.whole.total == null && <p className="small muted">식사 탭: 전체 물류비는 '전체' 탭에서 표시 (식사를 가를 수 없는 비용이 있어 지도 몫만 표시)</p>}
            {s.unrec_rev > 0 && <p className="small" style={DASHED}>노선 보기: 담당 미기록 석식 매출 {won(s.unrec_rev)} (2026-11-29 이전) — 석식 운행 기록이 없어 어느 노선에도 넣지 않음. 배송지 점·격자 금액은 그대로.</p>}
            {bs && bs.months.length > 0 && (
              <p className="small">{bs.months.map((m) => (
                <span key={m.month} style={{ marginRight: 8 }}>
                  <Chip tone={m.state === "fixed" || m.state === "internal" ? "neutral" : "caution"} title={m.failed.length ? `미통과: ${m.failed.join(", ")}` : undefined}>{m.month} 합계 {m.label}</Chip>{" "}
                  <Chip tone={m.attr.state === "ok" ? "neutral" : "caution"}>비교 {m.attr.label}</Chip>
                </span>
              ))}</p>
            )}
            {data.meta.notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}
            {bad.length > 0 && <ErrorBox message={`검산 차이: ${bad.map(([k, v]) => `${k} ${num(Number(v))}원`).join(" · ")} — 지도 금액이 분석 화면과 다릅니다`} />}
            <p className="small">
              {layer === "grid" && metric === "density"
                ? DENSITY_COLOR.map((c, i) => <span key={c} style={{ marginRight: 10 }}><span style={{ ...DOT, background: c, borderRadius: 2 }} />{i === 0 ? `하루 ${DENSITY[0]}건 이하` : i === DENSITY.length ? `${DENSITY[i - 1]}건 초과` : `${DENSITY[i - 1]}~${DENSITY[i]}건`}</span>)
                : (
                  <>
                    {data.band_rows.map((b) => (
                      <span key={b.band} style={{ marginRight: 10 }} title={`매출 ${won(b.rev)} · 초과 비용 ${signedWon(b.excess)}`}>
                        <span style={{ ...DOT, background: bandColor(b.band) }} />{b.label} {num(b.n)}곳 · 매출 {s.rev ? Math.round((b.rev / s.rev) * 1000) / 10 : 0}% · {signedWon(b.excess)}
                      </span>
                    ))}
                    <span><span style={{ ...DOT, background: ZERO_COLOR }} />매출 0원</span>
                  </>
                )}
            </p>
          </>
        )}
        {mapErr && <ErrorBox message={mapErr} />}
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 380px", gap: 12, alignItems: "start" }}>
          <div ref={boxRef} style={{ width: "100%", height: 640, borderRadius: 8, overflow: "hidden", background: "#f3f4f6" }} />
          <div style={{ maxHeight: 640, overflowY: "auto" }}>
            <Detail sel={sel} unrec={s?.unrec_rev ?? 0} />
            <div className="calc-step">
              {layer === "points" ? (zeroOnly ? `매출 0원 배송지 (물류비 순 ${TOP})` : `초과 비용 상위 ${TOP} 배송지`)
                : layer === "grid" ? (metric === "density" ? `밀집 상위 ${TOP} 칸 (하루 건)` : `초과 비용 상위 ${TOP} 칸`) : "노선 (초과 비용 순)"}
            </div>
            {layer === "points" && (
              <DataTable columns={[{ label: "배송지" }, { label: "평균 대비", num: true }, { label: zeroOnly ? "물류비" : "초과", num: true }]}>
                {topPts.map((p) => (
                  <tr key={p.address_id} style={CLICK} onClick={() => { setSel({ kind: "point", p }); go(p.lat, p.lng); }}>
                    <td><span style={{ ...DOT, background: bandColor(p.band) }} />{p.name ?? p.address_id}<div className="small muted">{p.gu ?? ""} · 하루 {p.per_day ?? "-"}건 · {kmTxt(p.km_per)}/건</div></td>
                    <td className="num">{mulTxt(p.mul)}</td>
                    <td className="num">{num(zeroOnly ? p.cost : p.excess)}</td>
                  </tr>
                ))}
              </DataTable>
            )}
            {layer === "grid" && (
              <DataTable columns={[{ label: "구 (배송지)" }, { label: "하루 건", num: true }, { label: "평균 대비", num: true }, { label: "초과", num: true }]}>
                {topCells.map((c) => (
                  <tr key={c.key} style={CLICK} onClick={() => { setSel({ kind: "cell", c }); go((c.bounds[0] + c.bounds[2]) / 2, (c.bounds[1] + c.bounds[3]) / 2, size === "500" ? 15 : 14); }}>
                    <td><span style={{ ...DOT, background: metric === "density" ? densColor(c.per_day) : bandColor(c.band), borderRadius: 2 }} />{c.gu ?? "-"} ({num(c.addr)})</td>
                    <td className="num">{c.per_day ?? "-"}</td>
                    <td className="num">{mulTxt(c.mul)}</td>
                    <td className="num">{num(c.excess)}</td>
                  </tr>
                ))}
              </DataTable>
            )}
            {layer === "routes" && (
              <DataTable columns={[{ label: "노선" }, { label: "평균 대비", num: true }, { label: "초과", num: true }, { label: "하루 건", num: true }]}>
                {rtRows.map((r) => (
                  <tr key={r.key} style={{ ...CLICK, fontWeight: selRoute === r.key ? 700 : undefined }} onClick={() => setSel(selRoute === r.key ? null : { kind: "route", r })}>
                    <td><span style={{ ...DOT, background: bandColor(r.band) }} />{r.name}<div className="small muted">배송지 {num(r.addr)} · {kmTxt(r.km_per)}/건</div></td>
                    <td className="num">{mulTxt(r.mul)}</td>
                    <td className="num">{num(r.excess)}</td>
                    <td className="num">{r.per_day ?? "-"}</td>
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
