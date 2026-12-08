/** [P7-1e] 환불 사유 → 메모 정리 위 '환불 현황' — 집계 카드 + 기간별 누적 막대 + 구성.
 *  [P7-1f] 차트 = HTML 막대(높이 고정·style.css 변수) + hover 툴팁. 막대 높이·색만 데이터 값이라 인라인 style
 *  숫자는 새로 계산하지 않음: 백엔드 groups().cells(배송일·메모 묶음·분류별 합계)를 묶기만 한다. */
import { useEffect, useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import type { RefundCell } from "@/api/refundReasons";
import { num, won } from "@/lib/format";

export type SummaryDim = "major" | "cat";
type Metric = "n" | "amount";
type Bucket = "day" | "week" | "month";
type Val = { n: number; amt: number };
type Series = { key: string; label: string; color: string };

const LEFT = "__left";
const ETC = "__etc";
const TOP = 6;
const PAGE = 7; // [P7-1g] 구성 목록 한 페이지 줄 수 (차트 높이 안에 맞춤)
const PALETTE = ["#3b82f6", "#14b8a6", "#8b5cf6", "#ec4899", "#84cc16", "#06b6d4"];
const LEFT_COLOR = "#f59e0b";
const ETC_COLOR = "#cbd5e1";
const WD = ["일", "월", "화", "수", "목", "금", "토"];
const isLeftKind = (k: string) => k === "none" || k === "multi";

const utc = (d: string) => new Date(`${d}T00:00:00Z`);
const iso = (t: Date) => t.toISOString().slice(0, 10);
function bucketOf(d: string, b: Bucket): string {
  if (b === "day") return d;
  if (b === "month") return d.slice(0, 7);
  const t = utc(d);
  t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7)); // 월요일 시작
  return iso(t);
}
function axisOf(from: string, to: string, b: Bucket): string[] {
  const out: string[] = [];
  const end = utc(to).getTime();
  for (const t = utc(from); t.getTime() <= end; t.setUTCDate(t.getUTCDate() + 1)) {
    const k = bucketOf(iso(t), b);
    if (out[out.length - 1] !== k) out.push(k);
  }
  return out;
}
const spanDays = (from: string, to: string) => Math.round((utc(to).getTime() - utc(from).getTime()) / 86400000) + 1;
const bucketFor = (n: number): Bucket => (n <= 45 ? "day" : n <= 200 ? "week" : "month");
const BUCKET_LABEL: Record<Bucket, string> = { day: "일별", week: "주별", month: "월별" };
const md = (k: string) => `${Number(k.slice(5, 7))}/${Number(k.slice(8, 10))}`;
const tick = (k: string, b: Bucket) => (b === "month" ? `${k.slice(2, 4)}.${k.slice(5, 7)}` : md(k));
function tipTitle(k: string, b: Bucket): string {
  if (b === "month") return `${k.slice(0, 4)}년 ${Number(k.slice(5, 7))}월`;
  const t = utc(k);
  if (b === "week") {
    const e = utc(k);
    e.setUTCDate(e.getUTCDate() + 6);
    return `${md(k)} ~ ${md(iso(e))} 주`;
  }
  return `${Number(k.slice(5, 7))}월 ${Number(k.slice(8, 10))}일 (${WD[t.getUTCDay()] ?? ""})`;
}
function scaleOf(maxV: number, metric: Metric): { max: number; ticks: number[] } {
  if (maxV <= 0) return { max: 1, ticks: [0] };
  const raw = maxV / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  let step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  if (metric === "n") step = Math.max(1, Math.ceil(step)); // 건수는 정수 눈금만
  const max = Math.ceil(maxV / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= max + 1e-9; v += step) ticks.push(v);
  return { max, ticks };
}
const fmtVal = (v: number, m: Metric) => (m === "n" ? `${num(v)}건` : won(v));
const fmtAxis = (v: number, m: Metric) =>
  m === "amount" && v >= 10000 ? `${Number((v / 10000).toFixed(1))}만` : num(Math.round(v));
const pct = (a: number, b: number) => (b > 0 ? `${Math.round((a / b) * 1000) / 10}%` : "-");

type Props = {
  cells: RefundCell[];
  range: { from: string; to: string };
  filtered: boolean;
  onPick: (dim: SummaryDim, name: string) => void;
  onShowLeft: () => void;
};

export default function RefundSummary({ cells, range, filtered, onPick, onShowLeft }: Props) {
  const [dim, setDim] = useState<SummaryDim>("major");
  const [metric, setMetric] = useState<Metric>("n");
  const [hover, setHover] = useState<number | null>(null);
  const [page, setPage] = useState(0);
  const bucket = bucketFor(spanDays(range.from, range.to));
  const mv = (v?: Val) => (v ? (metric === "n" ? v.n : v.amt) : 0);

  const stat = useMemo(() => {
    let n = 0, qty = 0, amt = 0, none = 0, multi = 0, leftAmt = 0, manual = 0;
    const byCat = new Map<string, { major: string; amt: number }>();
    for (const c of cells) {
      n += c.n; qty += c.qty; amt += c.amount_vat;
      if (c.kind === "none") { none += c.n; leftAmt += c.amount_vat; continue; }
      if (c.kind === "multi") { multi += c.n; leftAmt += c.amount_vat; continue; }
      if (c.kind === "memo" || c.kind === "row") manual += c.n;
      const b = byCat.get(c.category) ?? { major: c.major ?? "", amt: 0 };
      b.amt += c.amount_vat;
      byCat.set(c.category, b);
    }
    const top = Array.from(byCat.entries()).sort((a, b) => b[1].amt - a[1].amt)[0];
    return { n, qty, amt, none, multi, left: none + multi, leftAmt, manual, top };
  }, [cells]);

  const chart = useMemo(() => {
    const val = (v?: Val) => (v ? (metric === "n" ? v.n : v.amt) : 0);
    const keyOf = (c: RefundCell) => (isLeftKind(c.kind) ? LEFT : dim === "major" ? c.major || "-" : c.category);
    const add = (m: Map<string, Val>, k: string, c: RefundCell) => {
      const v = m.get(k) ?? { n: 0, amt: 0 };
      v.n += c.n; v.amt += c.amount_vat;
      m.set(k, v);
    };
    const tot = new Map<string, Val>();
    for (const c of cells) add(tot, keyOf(c), c);
    const ranked = Array.from(tot.entries()).filter(([k]) => k !== LEFT).sort((a, b) => val(b[1]) - val(a[1]));
    const keep = new Set(ranked.slice(0, TOP).map(([k]) => k));
    const series: Series[] = [
      ...(tot.has(LEFT) ? [{ key: LEFT, label: "정리 필요", color: LEFT_COLOR }] : []),
      ...ranked.slice(0, TOP).map(([k], i) => ({ key: k, label: k, color: PALETTE[i] ?? ETC_COLOR })),
      ...(ranked.length > TOP ? [{ key: ETC, label: `기타 ${ranked.length - TOP}개`, color: ETC_COLOR }] : []),
    ];
    const xs = axisOf(range.from, range.to, bucket);
    const idx = new Map(xs.map((x, i) => [x, i] as [string, number]));
    const grid = xs.map(() => new Map<string, Val>());
    const sums: Val[] = xs.map(() => ({ n: 0, amt: 0 }));
    for (const c of cells) {
      const i = idx.get(bucketOf(c.date, bucket));
      if (i === undefined) continue;
      const g = grid[i];
      const s = sums[i];
      if (!g || !s) continue;
      const k0 = keyOf(c);
      add(g, k0 === LEFT || keep.has(k0) ? k0 : ETC, c);
      s.n += c.n; s.amt += c.amount_vat;
    }
    const color = new Map(series.map((s) => [s.key, s.color] as [string, string]));
    const leftV = tot.get(LEFT);
    const comp = [...(leftV ? [[LEFT, leftV] as [string, Val]] : []), ...ranked].map(([k, v]) => ({
      key: k, label: k === LEFT ? "정리 필요" : k, v, color: color.get(k) ?? ETC_COLOR,
    }));
    const total = Array.from(tot.values()).reduce((s, v) => s + val(v), 0);
    return { series, xs, grid, sums, comp, total };
  }, [cells, dim, metric, range.from, range.to, bucket]);

  const pick = (key: string) => {
    if (key === LEFT) onShowLeft();
    else if (key !== ETC) onPick(dim, key);
  };

  const right = (
    <>
      <div className="seg seg-r" role="group" aria-label="묶는 기준">
        {([["major", "대분류"], ["cat", "카테고리"]] as Array<[SummaryDim, string]>).map(([k, l]) => (
          <button key={k} type="button" className={dim === k ? "on" : undefined} onClick={() => setDim(k)}>{l}</button>
        ))}
      </div>
      <div className="seg seg-r" role="group" aria-label="값">
        {([["n", "건수"], ["amount", "금액"]] as Array<[Metric, string]>).map(([k, l]) => (
          <button key={k} type="button" className={metric === k ? "on" : undefined} onClick={() => setMetric(k)}>{l}</button>
        ))}
      </div>
    </>
  );

  const { xs, grid, sums, series, comp } = chart;
  const pages = Math.max(1, Math.ceil(comp.length / PAGE));
  const pg = Math.min(page, pages - 1);
  const rows = comp.slice(pg * PAGE, pg * PAGE + PAGE);
  useEffect(() => { setPage(0); }, [dim, metric, cells]); // 기준·값·필터·기간이 바뀌면 1페이지로
  const sc = scaleOf(sums.reduce((m, s) => Math.max(m, mv(s)), 0), metric);
  const every = Math.max(1, Math.ceil(xs.length / 12));
  const hk = hover === null ? undefined : xs[hover];
  const hg = hover === null ? undefined : grid[hover];
  const hs = hover === null ? undefined : sums[hover];
  const pos = hover === null ? 0 : (hover + 0.5) / Math.max(xs.length, 1);
  const side = pos > 0.7 ? " r" : pos < 0.3 ? " l" : "";

  return (
    <Panel
      title={`환불 현황${filtered ? " · 필터 적용" : ""}`}
      desc={`배송일 기준 ${BUCKET_LABEL[bucket]} (기간 길이에 따라 일·주·월 자동) · 범례·구성 항목을 누르면 아래 메모 정리가 그 조건으로 걸러집니다`}
      right={right}
    >
      <div className="stat-grid rr-stats">
        <div className="stat">
          <div className="stat-title">환불</div>
          <div className="stat-value">{num(stat.n)}건</div>
          <div className="stat-sub">{won(stat.amt)} · {num(stat.qty)}개</div>
        </div>
        <button type="button" className={`stat rr-stat-btn ${stat.left ? "rr-stat-left" : "rr-stat-ok"}`}
          disabled={!stat.left} onClick={onShowLeft} title={stat.left ? "정리 필요 목록으로 이동" : undefined}>
          <span className="stat-title">정리 필요 (미지정)</span>
          <span className="stat-value">{stat.left ? `${num(stat.left)}건` : "없음"}</span>
          <span className="stat-sub">
            {stat.left ? `미분류 ${num(stat.none)} · 복수사유 ${num(stat.multi)} · ${won(stat.leftAmt)}` : "모두 분류됨"}
          </span>
        </button>
        <div className="stat">
          <div className="stat-title">분류율</div>
          <div className="stat-value">{pct(stat.n - stat.left, stat.n)}</div>
          <div className="stat-sub">자동 {num(stat.n - stat.left - stat.manual)} · 직접 지정 {num(stat.manual)}</div>
        </div>
        <div className="stat">
          <div className="stat-title">가장 큰 사유 (금액)</div>
          <div className="stat-value">{stat.top ? stat.top[0] : "-"}</div>
          <div className="stat-sub">
            {stat.top ? `${stat.top[1].major} · ${won(stat.top[1].amt)} (${pct(stat.top[1].amt, stat.amt)})` : "분류된 환불 없음"}
          </div>
        </div>
      </div>

      {cells.length === 0 ? (
        <div className="muted small">{filtered ? "조건에 맞는 환불이 없습니다." : "이 기간에 환불이 없습니다."}</div>
      ) : (
        <div className="rr-viz">
          <div className="rc">
            <div className="rc-plot" onMouseLeave={() => setHover(null)}>
              {sc.ticks.map((t) => (
                <div key={t} className={t === 0 ? "rc-grid base" : "rc-grid"} style={{ bottom: `${(t / sc.max) * 100}%` }}>
                  <span>{fmtAxis(t, metric)}</span>
                </div>
              ))}
              <div className={hover === null ? "rc-cols" : "rc-cols hovering"}>
                {xs.map((x, i) => {
                  const h = (mv(sums[i]) / sc.max) * 100;
                  const g = grid[i];
                  return (
                    <div key={x} className={hover === i ? "rc-col on" : "rc-col"} tabIndex={0}
                      aria-label={`${tipTitle(x, bucket)} ${fmtVal(mv(sums[i]), metric)}`}
                      onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
                      {h > 0 && (
                        <div className="rc-stack" style={{ height: `${h}%` }}>
                          {series.map((s) => {
                            const v = mv(g?.get(s.key));
                            return v ? <i key={s.key} style={{ flexGrow: v, background: s.color }} /> : null;
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
              {hk !== undefined && hg && hs && (
                <div className={`rc-tip${side}`} style={{ left: `${pos * 100}%` }} role="tooltip">
                  <div className="rc-tip-h">{tipTitle(hk, bucket)}</div>
                  {hs.n === 0 ? (
                    <div className="rc-tip-empty">환불 없음</div>
                  ) : (
                    <>
                      <div className="rc-tip-total"><b>{num(hs.n)}건</b><span>{won(hs.amt)}</span></div>
                      <ul className="rc-tip-list">
                        {series.map((s) => {
                          const v = hg.get(s.key);
                          if (!v) return null;
                          return (
                            <li key={s.key} className={s.key === LEFT ? "left" : undefined}>
                              <i style={{ background: s.color }} />
                              <span className="nm">{s.label}</span>
                              <span className="vn">{num(v.n)}건</span>
                              <span className="va">{won(v.amt)}</span>
                            </li>
                          );
                        })}
                      </ul>
                    </>
                  )}
                </div>
              )}
            </div>
            <div className="rc-x">
              {xs.map((x, i) => (
                <span key={x} className={hover === i ? "on" : undefined}>{i % every === 0 || hover === i ? tick(x, bucket) : ""}</span>
              ))}
            </div>
            <div className="rr-legend">
              {series.map((s) => (
                <button key={s.key} type="button" className="rr-lg" disabled={s.key === ETC} onClick={() => pick(s.key)}
                  title={s.key === LEFT ? "정리 필요 목록으로 이동" : s.key === ETC ? undefined : "이 조건으로 메모 정리 필터"}>
                  <i style={{ background: s.color }} />{s.label}
                </button>
              ))}
            </div>
          </div>
          <div className="rr-comp">
            <div className="rr-comp-h">{dim === "major" ? "대분류" : "카테고리"}별 구성 · {metric === "n" ? "건수" : "금액"}</div>
            {rows.map((r) => {
              const share = chart.total > 0 ? mv(r.v) / chart.total : 0;
              return (
                <button key={r.key} type="button" className={r.key === LEFT ? "rr-bar-row left" : "rr-bar-row"} onClick={() => pick(r.key)}>
                  <span className="rr-bar-name" title={r.label}>{r.label}</span>
                  <span className="rr-bar-track"><i style={{ width: `${share * 100}%`, background: r.color }} /></span>
                  <span className="rr-bar-val">{fmtVal(mv(r.v), metric)}<small>{pct(mv(r.v), chart.total)}</small></span>
                </button>
              );
            })}
            {pages > 1 && Array.from({ length: PAGE - rows.length }, (_, i) => (
              <div key={`ph${i}`} className="rr-bar-row rr-ph" aria-hidden="true"><span>&nbsp;</span></div>
            ))}
            {pages > 1 && (
              <div className="rr-pager">
                <button type="button" className="rr-pg" disabled={pg === 0} onClick={() => setPage(pg - 1)} aria-label="이전 페이지">‹</button>
                <span>{pg + 1} / {pages}</span>
                <button type="button" className="rr-pg" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)} aria-label="다음 페이지">›</button>
              </div>
            )}
          </div>
        </div>
      )}
    </Panel>
  );
}
