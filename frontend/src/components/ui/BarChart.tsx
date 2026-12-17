/** [P7-2a] 공통 막대(누적) 차트 + hover 툴팁 — 모양은 styles.css rc-* (P7-1f 환불 현황과 같음).
 *  막대 높이·색만 데이터 값이라 인라인 style. 툴팁 내용은 호출하는 쪽이 ChartTip으로 만든다.
 *  [P8-a-17] line(선택) = 오른쪽 축 꺾은선 (막대 + 선 혼합). 오른쪽 눈금 수는 왼쪽 축과 같게 맞춤. line 없으면 기존과 동일 */
import { useState } from "react";
import type { ReactNode } from "react";

export type BarSeg = { key: string; color: string; value: number };
export type BarItem = { key: string; tick: string; label: string; segs: BarSeg[]; tip: ReactNode };
export type TipRow = { key: string; label: string; value: string; sub?: string; color?: string; em?: boolean };
export type LineSpec = { values: Array<number | null>; color: string; fmtAxis: (v: number) => string; connect?: boolean };   // [P8-0b-5b] connect = 빈 값 건너뛰고 이어 그림

export function scaleOf(maxV: number, integer = false): { max: number; ticks: number[] } {
  if (maxV <= 0) return { max: 1, ticks: [0] };
  const raw = maxV / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  let step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  if (integer) step = Math.max(1, Math.ceil(step));
  const max = Math.ceil(maxV / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= max + 1e-9; v += step) ticks.push(v);
  return { max, ticks };
}

function niceStep(raw: number): number {
  if (raw <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}

export function ChartTip({ title, total, totalSub, rows }: {
  title: string; total?: string; totalSub?: string; rows: TipRow[];
}) {
  return (
    <>
      <div className="rc-tip-h">{title}</div>
      {total !== undefined && (
        <div className="rc-tip-total"><b>{total}</b>{totalSub && <span>{totalSub}</span>}</div>
      )}
      <ul className="rc-tip-list">
        {rows.map((r) => (
          <li key={r.key} className={r.em ? "em" : undefined}>
            <i style={r.color ? { background: r.color } : undefined} />
            <span className="nm">{r.label}</span>
            <span className="vn">{r.value}</span>
            <span className="va">{r.sub ?? ""}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function BarChart({ items, fmtAxis, integer = false, line, onSelect, selected = null }: {
  items: BarItem[]; fmtAxis: (v: number) => string; integer?: boolean; line?: LineSpec;
  onSelect?: (i: number) => void; selected?: number | null;   // [P8-0b-5e] 막대 클릭
}) {
  const [hover, setHover] = useState<number | null>(null);
  const sums = items.map((it) => it.segs.reduce((s, g) => s + Math.max(0, g.value), 0));
  const sc = scaleOf(sums.reduce((m, v) => Math.max(m, v), 0), integer);
  const every = Math.max(1, Math.ceil(items.length / 12));
  const hv = hover === null ? undefined : items[hover];
  const pos = hover === null ? 0 : (hover + 0.5) / Math.max(items.length, 1);
  const side = pos > 0.7 ? " r" : pos < 0.3 ? " l" : "";

  // [P8-a-17] 오른쪽 축 선
  const k = Math.max(1, sc.ticks.length - 1);
  const lv = line ? line.values.filter((v): v is number => v != null) : [];
  const rmax = line ? niceStep(Math.max(0, ...lv) / k) * k : 1;
  const n = Math.max(items.length, 1);
  const lx = (i: number) => ((i + 0.5) / n) * 100;
  const ly = (v: number) => Math.min(100, Math.max(0, (v / rmax) * 100));
  const paths: string[] = [];
  if (line) {
    let cur: string[] = [];
    line.values.forEach((v, i) => {
      if (v == null) { if (!line.connect && cur.length) { paths.push(cur.join(" ")); cur = []; } }
      else cur.push(`${lx(i).toFixed(2)},${(100 - ly(v)).toFixed(2)}`);
    });
    if (cur.length) paths.push(cur.join(" "));
  }

  return (
    <div className={line ? "rc has-r" : "rc"}>
      <div className="rc-plot" onMouseLeave={() => setHover(null)}>
        {sc.ticks.map((t) => (
          <div key={t} className={t === 0 ? "rc-grid base" : "rc-grid"} style={{ bottom: `${(t / sc.max) * 100}%` }}>
            <span>{fmtAxis(t)}</span>
            {line && <span className="rc-r">{line.fmtAxis((t / sc.max) * rmax)}</span>}
          </div>
        ))}
        <div className={hover === null ? "rc-cols" : "rc-cols hovering"}>
          {items.map((it, i) => {
            const h = ((sums[i] ?? 0) / sc.max) * 100;
            return (
              <div key={it.key} className={hover === i || selected === i ? "rc-col on" : "rc-col"} tabIndex={0} aria-label={it.label}
                style={onSelect ? { cursor: "pointer" } : undefined} onClick={onSelect ? () => onSelect(i) : undefined}
                onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
                {h > 0 && (
                  <div className="rc-stack" style={{ height: `${h}%` }}>
                    {it.segs.map((g) => (g.value > 0
                      ? <i key={g.key} style={{ flexGrow: g.value, background: g.color }} /> : null))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {line && (
          <svg className="rc-line" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {paths.map((p, i) => (
              <polyline key={i} points={p} fill="none" stroke={line.color} strokeWidth={2}
                strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
          </svg>
        )}
        {line && line.values.map((v, i) => (v == null ? null : (
          <i key={i} className={hover === i ? "rc-dot on" : "rc-dot"}
            style={{ left: `${lx(i)}%`, bottom: `${ly(v)}%`, background: line.color }} />
        )))}
        {hv && (
          <div className={`rc-tip${side}`} style={{ left: `${pos * 100}%` }} role="tooltip">{hv.tip}</div>
        )}
      </div>
      <div className="rc-x">
        {items.map((it, i) => (
          <span key={it.key} className={hover === i ? "on" : undefined}>{i % every === 0 || hover === i ? it.tick : ""}</span>
        ))}
      </div>
    </div>
  );
}
// END BarChart.tsx
