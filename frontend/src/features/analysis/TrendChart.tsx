import { useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import type { DayPoint } from "@/api/analysis";
import { num } from "@/lib/format";

/* [P8-a-15] 추이 차트 — overview.series(일자별)를 일·주(월요일 시작)·월로 묶음. 외부 라이브러리 없이 SVG.
 * 막대 = 선택 지표(왼쪽 축) · 선 = 물류비율(오른쪽 축). 물류비 = 식사 탭 기준 (일자별 표와 같은 숫자) */
type Gran = "day" | "week" | "month";
type Bar = "cost" | "net_revenue" | "contribution";
type Pt = { key: string; label: string; r: number; c: number; days: number; open: number };

const GRANS: Array<[Gran, string]> = [["day", "일"], ["week", "주"], ["month", "월"]];
const BARS: Array<[Bar, string]> = [["cost", "물류비"], ["net_revenue", "순매출"], ["contribution", "공헌이익"]];
const W = 900, H = 260, L = 64, R = 48, T = 16, B = 40;

function monday(iso: string, wd: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - wd);
  return d.toISOString().slice(0, 10);
}

function group(series: DayPoint[], g: Gran): Pt[] {
  const m = new Map<string, Pt>();
  for (const d of series) {
    const key = g === "day" ? d.date : g === "week" ? monday(d.date, d.weekday) : d.date.slice(0, 7);
    const label = g === "day" ? d.date.slice(5) : g === "week" ? `${key.slice(5)}~` : key;
    const p = m.get(key) ?? { key, label, r: 0, c: 0, days: 0, open: 0 };
    p.r += d.net_revenue;
    p.c += d.cost;
    p.days += 1;
    p.open += d.open ? 1 : 0;
    m.set(key, p);
  }
  return [...m.values()].sort((a, b) => a.key.localeCompare(b.key));
}

const val = (p: Pt, b: Bar) => (b === "cost" ? p.c : b === "net_revenue" ? p.r : p.r - p.c);
const rateOf = (p: Pt) => (p.r ? (p.c / p.r) * 100 : null);
const short = (v: number) =>
  Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(1)}억` : Math.abs(v) >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(Math.round(v));
const FILL: Record<Bar, string> = { cost: "#f59e0b", net_revenue: "#3b82f6", contribution: "#10b981" };

export default function TrendPanel({ series }: { series: DayPoint[] }) {
  const [g, setG] = useState<Gran>(series.length > 62 ? "week" : "day");
  const [bar, setBar] = useState<Bar>("cost");
  const pts = useMemo(() => group(series, g), [series, g]);
  if (pts.length === 0) return null;

  const vals = pts.map((p) => val(p, bar));
  const vmax = Math.max(0, ...vals);
  const vmin = Math.min(0, ...vals);
  const span = vmax - vmin || 1;
  const rates = pts.map(rateOf).filter((v): v is number => v != null);
  const rmax = Math.max(1, ...rates) * 1.1;
  const iw = W - L - R, ih = H - T - B;
  const bw = iw / pts.length;
  const y = (v: number) => T + ((vmax - v) / span) * ih;
  const yr = (v: number) => T + (1 - v / rmax) * ih;
  const x = (i: number) => L + bw * i + bw / 2;
  const line = pts
    .map((p, i) => { const r = rateOf(p); return r == null ? null : `${x(i).toFixed(1)},${yr(r).toFixed(1)}`; })
    .filter(Boolean).join(" ");
  const step = Math.ceil(pts.length / 16);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => vmin + span * t);
  const seg = <T extends string>(items: Array<[T, string]>, cur: T, set: (v: T) => void) => (
    <div className="seg">
      {items.map(([k, l]) => <button key={k} type="button" className={cur === k ? "on" : undefined} onClick={() => set(k)}>{l}</button>)}
    </div>
  );

  return (
    <Panel
      title="추이"
      desc="막대 = 선택 지표(왼쪽 축) · 주황 선 = 물류비율(오른쪽 축). 회색 막대 = 휴무일만 있는 구간. 막대에 마우스를 올리면 수치를 봅니다. 첫·마지막 주/월은 조회 기간에 들어간 날만 합산합니다."
      right={<div className="row-gap">{seg(BARS, bar, setBar)}{seg(GRANS, g, setG)}</div>}
    >
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="매출·물류비 추이" style={{ fontSize: 11 }}>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="#e5e7eb" />
            <text x={L - 6} y={y(t) + 4} textAnchor="end" fill="currentColor">{short(t)}</text>
            <text x={W - R + 6} y={yr((rmax * i) / 4) + 4} fill="#d97706">{((rmax * i) / 4).toFixed(1)}%</text>
          </g>
        ))}
        {pts.map((p, i) => {
          const v = val(p, bar);
          const top = y(Math.max(v, 0)), bot = y(Math.min(v, 0));
          const rt = rateOf(p);
          return (
            <g key={p.key}>
              <rect x={x(i) - bw * 0.35} width={bw * 0.7} y={top} height={Math.max(bot - top, 1)}
                fill={p.open === 0 ? "#cbd5e1" : v < 0 ? "#ef4444" : FILL[bar]} opacity={0.85}>
                <title>{`${p.label} (${p.days}일 · 영업 ${p.open}일)\n순매출 ${num(p.r)}\n물류비 ${num(p.c)}\n공헌이익 ${num(p.r - p.c)}\n물류비율 ${rt == null ? "-" : `${rt.toFixed(1)}%`}`}</title>
              </rect>
              {i % step === 0 && <text x={x(i)} y={H - B + 16} textAnchor="middle" fill="currentColor">{p.label}</text>}
            </g>
          );
        })}
        {line && <polyline points={line} fill="none" stroke="#d97706" strokeWidth={2} />}
        {pts.map((p, i) => { const r = rateOf(p); return r == null ? null : <circle key={p.key} cx={x(i)} cy={yr(r)} r={2.5} fill="#d97706" />; })}
      </svg>
    </Panel>
  );
}
// END TrendChart.tsx
