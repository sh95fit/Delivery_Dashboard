import { useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import DataTable from "@/components/ui/DataTable";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, TipRow } from "@/components/ui/BarChart";
import type { CostDay, CostKey, CostRow, CostView } from "@/api/logistics";
import { num, won } from "@/lib/format";

/* [P8-a-18 · P8-0b-5d] 물류비 구성 — 막대 = 물류비(항목 묶음 누적, 옅은 색 = 예상) · 선 = 비용률(오늘까지, 오른쪽 축)
 * 예상 = 근무 기록 없는 인건비·연장 예상·마감 전 유류비 + 오늘 이후 날짜의 모든 금액
 * 원천 = cost_view by_day (위 카드·표와 같은 숫자, 새 계산 없음) */
type Gran = "day" | "week" | "month";
type Group = { key: string; label: string; color: string; keys: CostKey[]; est: CostKey[] };
type Agg = { g: Record<string, number>; e: Record<string, number> };
type Pt = Agg & { key: string; start: string; end: string; days: number; open: number; fut: number;
  r: number; c: number; rPast: number; cPast: number; km: number };

const GROUPS: Group[] = [
  { key: "labor", label: "인건비", color: "#3b82f6", keys: ["labor", "labor_est", "ot_expected"], est: ["labor_est", "ot_expected"] },
  { key: "inc", label: "인센티브·수당", color: "#22c55e", keys: ["incentive", "extras"], est: [] },
  { key: "vat", label: "부가세", color: "#a78bfa", keys: ["vat"], est: [] },
  { key: "veh", label: "차량비", color: "#64748b", keys: ["vehicle"], est: [] },
  { key: "fuel", label: "유류비", color: "#fb923c", keys: ["fuel", "fuel_est", "fuel_proxy"], est: ["fuel_est", "fuel_proxy"] },
];
const RATE = "#b91c1c";
const FADE = "66";   // 예상 = 같은 색 40% 불투명
const GRANS: Array<[Gran, string]> = [["day", "일"], ["week", "주"], ["month", "월"]];
const WD = ["일", "월", "화", "수", "목", "금", "토"];
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const pctAxis = (v: number) => `${Number(v.toFixed(1))}%`;
const pct = (a: number, b: number) => (b > 0 ? `${((a / b) * 100).toFixed(1)}%` : "-");
const sumKeys = (r: CostRow, ks: CostKey[]) => ks.reduce((s, k) => s + (r[k] || 0), 0);
const autoGran = (n: number): Gran => (n <= 45 ? "day" : n <= 200 ? "week" : "month");
const zero = () => Object.fromEntries(GROUPS.map((x) => [x.key, 0])) as Record<string, number>;
const estOf = (a: Agg) => GROUPS.reduce((s, x) => s + a.e[x.key], 0);

function addDay(a: Agg, d: CostDay, future: boolean) {
  for (const x of GROUPS) {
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

function group(days: CostDay[], g: Gran, today: string): Pt[] {
  const m = new Map<string, Pt>();
  for (const d of days) {
    const off = d.open === false;
    const fut = d.date > today;
    if (g === "day" && off && d.net_revenue === 0 && d.cost_total === 0) continue;   // 매출·비용 없는 휴무일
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
    addDay(p, d, fut);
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

export default function CostMixPanel({ view }: { view: CostView }) {
  const pkey = `${view.from}|${view.to}`;
  const today = view.today;
  const [sel, setSel] = useState<{ for: string; g: Gran } | null>(null);
  const g = sel && sel.for === pkey ? sel.g : autoGran(view.by_day.length);
  const pts = useMemo(() => group(view.by_day, g, today), [view.by_day, g, today]);
  const items: BarItem[] = useMemo(() => pts.map((p) => {
    const est = estOf(p);
    const rows: TipRow[] = [
      ...GROUPS.filter((x) => p.g[x.key] !== 0).map((x) => ({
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
      segs: GROUPS.flatMap((x) => [
        { key: x.key, color: x.color, value: p.g[x.key] - p.e[x.key] },
        { key: `${x.key}-e`, color: `${x.color}${FADE}`, value: p.e[x.key] },
      ]),
      tip: <ChartTip title={titleOf(p, g)} total={won(p.c)} totalSub="물류비" rows={rows} />,
    };
  }), [pts, g]);
  const rates = useMemo(() => pts.map((p) => (p.rPast > 0 ? (p.cPast / p.rPast) * 100 : null)), [pts]);

  const tot = useMemo(() => {
    const a: Agg = { g: zero(), e: zero() };
    for (const d of view.by_day) addDay(a, d, d.date > today);
    return a;
  }, [view.by_day, today]);
  const t = view.totals;
  const mix = GROUPS.reduce((s, x) => s + tot.g[x.key], 0);
  const estSum = estOf(tot);
  const open = Math.max(view.open_days, 1);
  const km = t.route_km || 0;
  const fuel = t.fuel + t.fuel_est + (t.fuel_proxy || 0);
  const futDays = view.by_day.filter((d) => d.date > today).length;

  return (
    <Panel
      title="물류비 구성"
      desc="막대 = 물류비 (항목별 누적) · 옅은 색 = 예상 (근무 기록 없는 인건비·연장 예상·마감 전 유류비·유류비 추정(기록 없는 회사 차량), 오늘 이후 날짜는 전부) · 빨간 선 = 비용률 = 물류비 ÷ 순매출 (오늘까지, 오른쪽 축) · 일별은 매출·비용 없는 휴무일 제외. 배송지당·1식당 비용은 매출·비용 분석 화면 카드에서 봅니다."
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
        : <BarChart items={items} fmtAxis={moneyAxis} line={{ values: rates, color: RATE, fmtAxis: pctAxis, connect: true }} />}
      {items.length > 0 && (
        <div className="rr-legend">
          {GROUPS.map((x) => <span key={x.key} className="rr-lg"><i style={{ background: x.color }} />{x.label}</span>)}
          <span className="rr-lg"><i style={{ background: `#64748b${FADE}` }} />옅은 색 = 예상</span>
          <span className="rr-lg"><i className="rc-lg-line" style={{ background: RATE }} />비용률</span>
        </div>
      )}

      <DataTable columns={[{ label: "항목" }, { label: "금액", num: true }, { label: "비중", num: true }, { label: "이 중 예상", num: true }, { label: "영업일당", num: true }]}>
        {GROUPS.map((x) => (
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
