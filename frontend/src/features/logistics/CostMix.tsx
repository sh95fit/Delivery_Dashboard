import { useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import DataTable from "@/components/ui/DataTable";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, TipRow } from "@/components/ui/BarChart";
import type { CostDay, CostKey, CostRow, CostView } from "@/api/logistics";
import CostDetailPanel from "./CostDetail";
import { num, won } from "@/lib/format";

/* [P8-a-18 · P8-0b-5d] 물류비 구성 — 막대 = 물류비(항목 묶음 누적, 옅은 색 = 예상) · 선 = 비용률(오늘까지, 오른쪽 축)
 * 예상 = 근무 기록 없는 인건비·연장 예상·마감 전 유류비 + 오늘 이후 날짜의 모든 금액
 * 원천 = cost_view by_day (위 카드·표와 같은 숫자, 새 계산 없음) */
type Gran = "day" | "week" | "month";
type MixKey = CostKey | "fuel_plan" | "fuel_proxy";
type Group = { key: string; label: string; color: string; keys: MixKey[]; est: MixKey[] };
type Agg = { g: Record<string, number>; e: Record<string, number> };
type Pt = Agg & { key: string; start: string; end: string; days: number; open: number; fut: number;
  r: number; c: number; rPast: number; cPast: number; km: number };

const GROUPS: Group[] = [
  { key: "labor", label: "인건비", color: "#3b82f6", keys: ["labor", "labor_est", "ot_expected"], est: ["labor_est", "ot_expected"] },
  { key: "inc", label: "인센티브·수당", color: "#22c55e", keys: ["incentive", "extras"], est: [] },
  { key: "vat", label: "부가세", color: "#a78bfa", keys: ["vat"], est: [] },
  { key: "veh", label: "차량비", color: "#64748b", keys: ["vehicle"], est: [] },
  { key: "fuel", label: "유류비", color: "#fb923c", keys: ["fuel", "fuel_est"], est: ["fuel_est"] },
];
/* [P8-0b-6] '예상·추정 포함'일 때만 따로 쌓음 (기록 기준에서는 0) */
const EXTRA: Group[] = [
  { key: "plan", label: "유류비 예상 추가", color: "#fdba74", keys: ["fuel_plan"], est: ["fuel_plan"] },
  { key: "proxy", label: "유류비 추정(미추적)", color: "#eab308", keys: ["fuel_proxy"], est: ["fuel_proxy"] },
];
const ALL: Group[] = [...GROUPS, ...EXTRA];
const RATE = "#b91c1c";
const FADE = "66";   // 예상 = 같은 색 40% 불투명
const GRANS: Array<[Gran, string]> = [["day", "일"], ["week", "주"], ["month", "월"]];
const WD = ["일", "월", "화", "수", "목", "금", "토"];
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const pctAxis = (v: number) => `${Number(v.toFixed(1))}%`;
const pct = (a: number, b: number) => (b > 0 ? `${((a / b) * 100).toFixed(1)}%` : "-");
const sumKeys = (r: CostRow, ks: MixKey[]) => ks.reduce((s, k) => s + (r[k] || 0), 0);
const autoGran = (n: number): Gran => (n <= 45 ? "day" : n <= 200 ? "week" : "month");
const zero = () => Object.fromEntries(ALL.map((x) => [x.key, 0])) as Record<string, number>;
const estOf = (a: Agg) => ALL.reduce((s, x) => s + a.e[x.key], 0);

function addDay(a: Agg, d: CostDay, future: boolean, G: Group[]) {
  for (const x of G) {
    const v = sumKeys(d, x.keys);
    a.g[x.key] += v;
    a.e[x.key] += future ? v : sumKeys(d, x.est);
  }
}

function monday(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}

function group(days: CostDay[], g: Gran, today: string, G: Group[]): Pt[] {
  const m = new Map<string, Pt>();
  for (const d of days) {
    const off = d.open === false;
    const fut = d.date > today;
    if (g === "day" && (off || fut) && d.net_revenue === 0 && d.cost_total === 0) continue;   // [P8-0b-7] 기록 보기의 빈 미래 날짜도 숨김   // 매출·비용 없는 휴무일
    const key = g === "day" ? d.date : g === "week" ? monday(d.date) : d.date.slice(0, 7);
    const p = m.get(key) ?? { key, start: d.date, end: d.date, days: 0, open: 0, fut: 0, r: 0, c: 0, rPast: 0, cPast: 0, km: 0, g: zero(), e: zero() };
    if (d.date < p.start) p.start = d.date;
    if (d.date > p.end) p.end = d.date;
    p.days += 1;
    p.open += off ? 0 : 1;
    p.fut += fut ? 1 : 0;
    p.r += d.net_revenue;
    p.c += d.cost_total;
    if (!fut) { p.rPast += d.net_revenue; p.cPast += d.cost_total; }
    p.km += d.route_km || 0;
    addDay(p, d, fut, G);
    m.set(key, p);
  }
  return [...m.values()].sort((a, b) => a.key.localeCompare(b.key));
}

const tickOf = (p: Pt, g: Gran) => (g === "month" ? `${p.key.slice(2, 4)}.${p.key.slice(5, 7)}` : md(p.start));
function titleOf(p: Pt, g: Gran): string {
  const base = g === "day" ? `${Number(p.key.slice(5, 7))}월 ${Number(p.key.slice(8, 10))}일 (${WD[new Date(`${p.key}T00:00:00`).getDay()]})`
    : g === "week" ? `${md(p.start)} ~ ${md(p.end)} 주` : `${p.key.slice(0, 4)}년 ${Number(p.key.slice(5, 7))}월`;
  if (!p.fut) return base;
  return g === "day" ? `${base} · 예상` : `${base} · 오늘 이후 ${p.fut}일 예상 포함`;
}

export default function CostMixPanel({ view, withEst = false, est = "rec" }: { view: CostView; withEst?: boolean; est?: "rec" | "proxy" | "plan" }) {
  const G = withEst ? ALL : GROUPS;
  const pkey = `${view.from}|${view.to}`;
  const today = view.today;
  const [sel, setSel] = useState<{ for: string; g: Gran } | null>(null);
  const g = sel && sel.for === pkey ? sel.g : autoGran(view.by_day.length);
  const pts = useMemo(() => group(view.by_day, g, today, G), [view.by_day, g, today, G]);
  const [pick, setPick] = useState<string | null>(null);   // [P8-0b-5e] 막대 클릭 = 계정별 상세
  const pickKey = (k: string) => `${pkey}|${g}|${k}`;
  const selIdx = pts.findIndex((p) => pick === pickKey(p.key));
  const selPt = selIdx >= 0 ? pts[selIdx] : null;
  const items: BarItem[] = useMemo(() => pts.map((p) => {
    const est = estOf(p);
    const rows: TipRow[] = [
      ...G.filter((x) => p.g[x.key] !== 0).map((x) => ({
        key: x.key, color: x.color, label: x.label, value: won(p.g[x.key]),
        sub: p.e[x.key] ? `예상 ${won(p.e[x.key])}` : pct(p.g[x.key], p.c) })),
      ...(est ? [{ key: "est", label: "이 중 예상", value: won(est), sub: p.fut ? "오늘 이후 포함" : undefined }] : []),
      { key: "rate", color: RATE, label: "비용률", value: p.rPast > 0 ? pct(p.cPast, p.rPast) : "— (매출 없음)", sub: p.fut && p.rPast > 0 ? "오늘까지" : undefined, em: true },
      ...(p.km > 0 ? [{ key: "km", label: "km당 물류비", value: won(Math.round(p.c / p.km)), sub: `${num(Math.round(p.km))}km` }] : []),
      ...(g === "day"
        ? (p.open ? [] : [{ key: "o", label: "영업", value: "휴무일" }])
        : [{ key: "d", label: "영업일", value: `${p.open}일`, sub: `기간 ${p.days}일` }]),
    ];
    return {
      key: p.key, tick: tickOf(p, g), label: `${titleOf(p, g)} 물류비 ${won(p.c)}`,
      segs: G.flatMap((x) => [
        { key: x.key, color: x.color, value: p.g[x.key] - p.e[x.key] },
        { key: `${x.key}-e`, color: `${x.color}${FADE}`, value: p.e[x.key] },
      ]),
      tip: <ChartTip title={titleOf(p, g)} total={won(p.c)} totalSub="물류비" rows={rows} />,
    };
  }), [pts, g, G]);
  const rates = useMemo(() => pts.map((p) => (p.rPast > 0 ? (p.cPast / p.rPast) * 100 : null)), [pts]);

  const tot = useMemo(() => {
    const a: Agg = { g: zero(), e: zero() };
    for (const d of view.by_day) addDay(a, d, d.date > today, G);
    return a;
  }, [view.by_day, today, G]);
  const t = view.totals;
  const mix = G.reduce((s, x) => s + tot.g[x.key], 0);
  const estSum = estOf(tot);
  const open = Math.max(view.open_days, 1);
  const km = t.route_km || 0;
  const fuel = t.fuel + t.fuel_est + (withEst ? (t.fuel_plan || 0) + (t.fuel_proxy || 0) : 0);
  const futDays = view.by_day.filter((d) => d.date > today).length;

  return (
    <Panel
      title="물류비 구성"
      desc="막대 = 물류비 (항목별 누적) · 옅은 색 = 예상 (근무 기록 없는 인건비·연장 예상·마감 전 유류비, 오늘 이후 날짜는 전부 · '추정 포함' = 유류비 추정(마감 후 추적 안 됨), '예상 포함' = 유류비 예상 추가(마감 전)를 따로 쌓음 · 막대를 누르면 아래에 계정별 상세) · 빨간 선 = 비용률 = 물류비 ÷ 순매출 (오늘까지, 오른쪽 축) · 일별은 매출·비용 없는 휴무일 제외. 배송지당·1식당 비용은 매출·비용 분석 화면 카드에서 봅니다."
      right={(
        <div className="seg seg-r" role="group" aria-label="단위">
          {GRANS.map(([k, l]) => (
            <button key={k} type="button" className={g === k ? "on" : undefined} onClick={() => setSel({ for: pkey, g: k })}>{l}</button>
          ))}
        </div>
      )}
    >
      {items.length === 0
        ? <div className="muted small">이 기간에 물류비가 없습니다.</div>
        : <BarChart items={items} fmtAxis={moneyAxis} line={{ values: rates, color: RATE, fmtAxis: pctAxis, connect: true }}
            selected={selIdx >= 0 ? selIdx : null}
            onSelect={(i) => { const k = pickKey(pts[i].key); setPick(pick === k ? null : k); }} />}
      {items.length > 0 && (
        <div className="rr-legend">
          {G.filter((x) => !EXTRA.includes(x) || tot.g[x.key] > 0).map((x) => <span key={x.key} className="rr-lg"><i style={{ background: x.color }} />{x.label}</span>)}
          <span className="rr-lg"><i style={{ background: `#64748b${FADE}` }} />옅은 색 = 예상</span>
          <span className="rr-lg"><i className="rc-lg-line" style={{ background: RATE }} />비용률</span>
        </div>
      )}
      {selPt && (
        <CostDetailPanel from={view.from} to={view.to} d1={selPt.start} d2={selPt.end}
          title={titleOf(selPt, g)} est={est} barTotal={selPt.c} onClose={() => setPick(null)} />
      )}

      <DataTable columns={[{ label: "항목" }, { label: "금액", num: true }, { label: "비중", num: true }, { label: "이 중 예상", num: true }, { label: "영업일당", num: true }]}>
        {G.map((x) => (
          <tr key={x.key}>
            <td><i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, marginRight: 6, background: x.color }} />{x.label}</td>
            <td className="num">{num(tot.g[x.key])}</td>
            <td className="num">{pct(tot.g[x.key], mix)}</td>
            <td className="num muted">{tot.e[x.key] ? num(tot.e[x.key]) : "-"}</td>
            <td className="num muted">{num(Math.round(tot.g[x.key] / open))}</td>
          </tr>
        ))}
        <tr className="sum">
          <td>합계</td>
          <td className="num"><b>{num(mix)}</b></td>
          <td className="num">100%</td>
          <td className="num muted">{estSum ? num(estSum) : "-"}</td>
          <td className="num muted">{num(Math.round(mix / open))}</td>
        </tr>
      </DataTable>
      <p className="small muted">
        항목 합계 {won(mix)} {mix === t.cost_total ? "= 물류비 합계 (일치)" : `≠ 물류비 합계 ${won(t.cost_total)}`}
        {futDays ? ` · 오늘 이후 ${futDays}일은 예상 (월급 몫·계약 시간 기준, 매출 없음)` : ""}
        {km > 0
          ? ` · 참고: km당 물류비 ${won(Math.round(t.cost_total / km))} · km당 유류비 ${won(Math.round(fuel / km))} (경로 기록 ${num(Math.round(km))}km 기준)`
          : " · 경로 기록이 없어 km당 비용 계산 안 함"}
        {tot.g.veh === 0 ? " · 차량비 0원 = 차량 기간 비용·지출 미입력 (차량 관리에서 입력)" : ""}
      </p>
    </Panel>
  );
}
// END CostMix.tsx
