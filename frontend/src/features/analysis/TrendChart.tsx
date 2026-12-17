import { useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, TipRow } from "@/components/ui/BarChart";
import type { DayPoint } from "@/api/analysis";
import { num, won } from "@/lib/format";

/* [P8-a-15 · 17] 매출·물류비 추이 — 공통 BarChart(rc-*, 매출 관리·환불 사유와 같은 모양) 혼합형
 * 막대 = 순매출 (아래 물류비 + 위 공헌이익 누적 → 막대 전체 = 순매출) · 선 = 물류비율(오른쪽 축)
 * 공헌이익 음수(물류비 > 순매출)면 막대 = 물류비만, 툴팁에 손실. 원천 = overview.series (카드와 같은 식사 탭) */
type Gran = "day" | "week" | "month";
type Pt = { key: string; start: string; end: string; wd: number; r: number; c: number; days: number; open: number };

const GRANS: Array<[Gran, string]> = [["day", "일"], ["week", "주"], ["month", "월"]];
const C = { cost: "#fb923c", profit: "#3b82f6", rate: "#b91c1c" };
const WD = ["월", "화", "수", "목", "금", "토", "일"];   // Python weekday (월=0)
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const pctAxis = (v: number) => `${Number(v.toFixed(1))}%`;
const rateOf = (c: number, r: number) => (r > 0 ? (c / r) * 100 : null);
const autoGran = (n: number): Gran => (n <= 45 ? "day" : n <= 200 ? "week" : "month");

function monday(iso: string, wd: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - wd);
  return d.toISOString().slice(0, 10);
}

function group(series: DayPoint[], g: Gran): Pt[] {
  const m = new Map<string, Pt>();
  for (const d of series) {
    if (g === "day" && !d.open && d.net_revenue === 0 && d.cost === 0) continue;   // 매출·비용 없는 휴무일
    const key = g === "day" ? d.date : g === "week" ? monday(d.date, d.weekday) : d.date.slice(0, 7);
    const p = m.get(key) ?? { key, start: d.date, end: d.date, wd: d.weekday, r: 0, c: 0, days: 0, open: 0 };
    if (d.date < p.start) p.start = d.date;
    if (d.date > p.end) p.end = d.date;
    p.r += d.net_revenue;
    p.c += d.cost;
    p.days += 1;
    p.open += d.open ? 1 : 0;
    m.set(key, p);
  }
  return [...m.values()].sort((a, b) => a.key.localeCompare(b.key));
}

const tickOf = (p: Pt, g: Gran) => (g === "month" ? `${p.key.slice(2, 4)}.${p.key.slice(5, 7)}` : md(p.start));
function titleOf(p: Pt, g: Gran): string {
  if (g === "day") return `${Number(p.key.slice(5, 7))}월 ${Number(p.key.slice(8, 10))}일 (${WD[p.wd]})`;
  if (g === "week") return `${md(p.start)} ~ ${md(p.end)} 주`;
  return `${p.key.slice(0, 4)}년 ${Number(p.key.slice(5, 7))}월`;
}

export default function TrendPanel({ series, net, cost }: { series: DayPoint[]; net: number; cost: number }) {
  const pkey = series.length ? `${series[0].date}|${series[series.length - 1].date}` : "";
  const [sel, setSel] = useState<{ for: string; g: Gran } | null>(null);
  const g = sel && sel.for === pkey ? sel.g : autoGran(series.length);
  const pts = useMemo(() => group(series, g), [series, g]);
  const items: BarItem[] = useMemo(() => pts.map((p) => {
    const profit = p.r - p.c;
    const rt = rateOf(p.c, p.r);
    const rows: TipRow[] = [
      { key: "c", color: C.cost, label: "물류비", value: won(p.c), sub: rt == null ? "물류비율 — (매출 없음)" : `물류비율 ${rt.toFixed(1)}%`, em: true },
      { key: "p", color: C.profit, label: "공헌이익", value: profit < 0 ? `−${won(-profit)}` : won(profit),
        sub: p.r > 0 ? `이익률 ${((profit / p.r) * 100).toFixed(1)}%` : "" },
      ...(g === "day"
        ? (p.open ? [] : [{ key: "o", label: "영업", value: "휴무일" }])
        : [{ key: "d", label: "영업일", value: `${p.open}일`, sub: `기간 ${p.days}일` }]),
      ...(profit < 0 ? [{ key: "l", label: "손실", value: "물류비 > 순매출" }] : []),
    ];
    return {
      key: p.key, tick: tickOf(p, g), label: `${titleOf(p, g)} 순매출 ${won(p.r)} 물류비 ${won(p.c)}`,
      segs: [{ key: "c", color: C.cost, value: p.c }, { key: "p", color: C.profit, value: Math.max(0, profit) }],
      tip: <ChartTip title={titleOf(p, g)} total={won(p.r)} totalSub="순매출" rows={rows} />,
    };
  }), [pts, g]);
  const rates = useMemo(() => pts.map((p) => rateOf(p.c, p.r)), [pts]);
  const sumR = series.reduce((a, d) => a + d.net_revenue, 0);
  const sumC = series.reduce((a, d) => a + d.cost, 0);
  const ok = sumR === net && sumC === cost;

  return (
    <Panel
      title="매출·물류비 추이"
      desc="막대 = 순매출 (아래 주황 = 물류비, 위 파랑 = 공헌이익) · 빨간 선 = 물류비율 (오른쪽 축) · 막대에 마우스를 올리면 상세가 보입니다 · 일별은 매출·비용 없는 휴무일 제외 (매출 없는 날은 물류비율 점 없이 선을 이어 그림)"
      right={(
        <div className="seg seg-r" role="group" aria-label="단위">
          {GRANS.map(([k, l]) => (
            <button key={k} type="button" className={g === k ? "on" : undefined} onClick={() => setSel({ for: pkey, g: k })}>{l}</button>
          ))}
        </div>
      )}
    >
      {items.length === 0
        ? <div className="muted small">이 기간에 매출·물류비가 없습니다.</div>
        : <BarChart items={items} fmtAxis={moneyAxis} line={{ values: rates, color: C.rate, fmtAxis: pctAxis, connect: true }} />}
      {items.length > 0 && (
        <div className="rr-legend">
          <span className="rr-lg"><i style={{ background: C.cost }} />물류비</span>
          <span className="rr-lg"><i style={{ background: C.profit }} />공헌이익</span>
          <span className="rr-lg"><i className="rc-lg-line" style={{ background: C.rate }} />물류비율</span>
        </div>
      )}
      <p className="small muted">
        기간 합계 순매출 {won(sumR)} · 물류비 {won(sumC)} {ok ? "= 위 카드 (일치)" : `≠ 위 카드 (순매출 ${won(net)} · 물류비 ${won(cost)})`}
      </p>
    </Panel>
  );
}
// END TrendChart.tsx
