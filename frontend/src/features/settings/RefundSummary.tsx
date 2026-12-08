/** [P7-1e] 환불 사유 → 메모 정리 위 '환불 현황' — 집계 카드 + 기간별 누적 막대 + 구성(가로 막대).
 *  숫자는 새로 계산하지 않음: 백엔드 groups().cells(배송일·메모 묶음·분류별 합계)를 묶기만 한다.
 *  범위 = 메모 정리 필터와 같음. 미분류·복수사유 = '정리 필요'(주황), 항상 맨 아래에 쌓아 눈에 띄게. */
import { useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import type { RefundCell } from "@/api/refundReasons";
import { num, won } from "@/lib/format";

export type SummaryDim = "major" | "cat";
type Metric = "n" | "amount";
type Bucket = "day" | "week" | "month";
type Series = { key: string; label: string; color: string; total: number };

const LEFT = "__left";
const ETC = "__etc";
const TOP = 7;
const PALETTE = ["#2563eb", "#0d9488", "#7c3aed", "#db2777", "#65a30d", "#0891b2", "#475569"];
const LEFT_COLOR = "#f59e0b";
const ETC_COLOR = "#cbd5e1";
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
const BUCKET_LABEL: Record<Bucket, string> = { day: "일별", week: "주별(월요일 시작)", month: "월별" };
const tickLabel = (k: string, b: Bucket) =>
  b === "month" ? `${k.slice(2, 4)}.${k.slice(5, 7)}` : `${Number(k.slice(5, 7))}/${Number(k.slice(8, 10))}`;
const fullLabel = (k: string, b: Bucket) => (b === "week" ? `${k} 주` : k);
function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const m = v / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}
const fmtVal = (v: number, m: Metric) => (m === "n" ? `${num(v)}건` : won(v));
const fmtAxis = (v: number, m: Metric) =>
  m === "amount" && v >= 10000 ? `${num(Math.round(v / 1000) / 10)}만` : num(Math.round(v));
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
  const bucket = bucketFor(spanDays(range.from, range.to));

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
    const val = (c: RefundCell) => (metric === "n" ? c.n : c.amount_vat);
    const keyOf = (c: RefundCell) => (isLeftKind(c.kind) ? LEFT : dim === "major" ? c.major || "-" : c.category);
    const tot = new Map<string, number>();
    for (const c of cells) tot.set(keyOf(c), (tot.get(keyOf(c)) ?? 0) + val(c));
    const leftTotal = tot.get(LEFT) ?? 0;
    const ranked = Array.from(tot.entries()).filter(([k]) => k !== LEFT).sort((a, b) => b[1] - a[1]);
    const keep = new Set(ranked.slice(0, TOP).map(([k]) => k));
    const series: Series[] = [
      ...(leftTotal ? [{ key: LEFT, label: "정리 필요", color: LEFT_COLOR, total: leftTotal }] : []),
      ...ranked.slice(0, TOP).map(([k, v], i) => ({ key: k, label: k, color: PALETTE[i % PALETTE.length] ?? ETC_COLOR, total: v })),
      ...(ranked.length > TOP
        ? [{ key: ETC, label: `기타 ${ranked.length - TOP}개`, color: ETC_COLOR, total: ranked.slice(TOP).reduce((s, [, v]) => s + v, 0) }]
        : []),
    ];
    const xs = axisOf(range.from, range.to, bucket);
    const idx = new Map(xs.map((x, i) => [x, i] as [string, number]));
    const grid = xs.map(() => new Map<string, number>());
    for (const c of cells) {
      const i = idx.get(bucketOf(c.date, bucket));
      const g = i === undefined ? undefined : grid[i];
      if (!g) continue;
      const k0 = keyOf(c);
      const k = k0 === LEFT || keep.has(k0) ? k0 : ETC;
      g.set(k, (g.get(k) ?? 0) + val(c));
    }
    const sums = grid.map((m) => Array.from(m.values()).reduce((s, v) => s + v, 0));
    const total = Array.from(tot.values()).reduce((s, v) => s + v, 0);
    return { series, xs, grid, sums, max: niceMax(sums.reduce((m, v) => Math.max(m, v), 0)), ranked, leftTotal, total };
  }, [cells, dim, metric, range.from, range.to, bucket]);

  const comp = useMemo(() => {
    const color = new Map(chart.series.map((s) => [s.key, s.color] as [string, string]));
    const rows = [
      ...(chart.leftTotal ? [{ key: LEFT, label: "정리 필요", v: chart.leftTotal }] : []),
      ...chart.ranked.map(([k, v]) => ({ key: k, label: k, v })),
    ];
    return rows.map((r) => ({ ...r, color: color.get(r.key) ?? ETC_COLOR, share: chart.total > 0 ? r.v / chart.total : 0 }));
  }, [chart]);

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

  const W = 760, H = 220, PL = 48, PR = 8, PT = 8, PB = 24;
  const pw = W - PL - PR, ph = H - PT - PB;
  const { xs, grid, sums, series, max } = chart;
  const slot = pw / Math.max(xs.length, 1);
  const bw = Math.max(2, Math.min(28, slot * 0.7));
  const every = Math.max(1, Math.ceil(xs.length / 12));
  const y = (v: number) => PT + ph - (v / max) * ph;
  const hk = hover === null ? undefined : xs[hover];
  const hg = hover === null ? undefined : grid[hover];

  return (
    <Panel
      title={`환불 현황${filtered ? " · 필터 적용" : ""}`}
      desc={`${BUCKET_LABEL[bucket]}(기간 길이에 따라 자동) · 주황 = 정리 필요(미분류·복수사유) · 범례·구성 항목을 누르면 아래 메모 정리가 그 조건으로 걸러집니다`}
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
          <div>
            <svg className="rr-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="기간별 환불 누적 막대"
              onMouseLeave={() => setHover(null)}>
              {[0, 0.5, 1].map((t) => (
                <g key={t}>
                  <line className="rr-grid" x1={PL} x2={W - PR} y1={y(max * t)} y2={y(max * t)} />
                  <text className="rr-tick" x={PL - 6} y={y(max * t) + 4} textAnchor="end">{fmtAxis(max * t, metric)}</text>
                </g>
              ))}
              {xs.map((x, i) => {
                const cx = PL + slot * i + slot / 2;
                let acc = 0;
                return (
                  <g key={x} onMouseEnter={() => setHover(i)} onClick={() => setHover(i)}>
                    <rect className={hover === i ? "rr-hit on" : "rr-hit"} x={PL + slot * i} y={PT} width={slot} height={ph} />
                    {series.map((s) => {
                      const v = grid[i]?.get(s.key) ?? 0;
                      if (!v) return null;
                      const y0 = y(acc);
                      acc += v;
                      const y1 = y(acc);
                      return <rect key={s.key} x={cx - bw / 2} y={y1} width={bw} height={Math.max(0.5, y0 - y1)} fill={s.color} />;
                    })}
                    {i % every === 0 && <text className="rr-tick" x={cx} y={H - 6} textAnchor="middle">{tickLabel(x, bucket)}</text>}
                  </g>
                );
              })}
            </svg>
            <div className="rr-hover small">
              {hk === undefined || !hg ? (
                <span className="muted">막대에 마우스를 올리면 그 구간의 구성이 보입니다</span>
              ) : (
                <>
                  <b>{fullLabel(hk, bucket)}</b>
                  <span>합계 {fmtVal(sums[hover ?? 0] ?? 0, metric)}</span>
                  {series.map((s) => {
                    const v = hg.get(s.key) ?? 0;
                    return v ? <span key={s.key} className="rr-lg"><i style={{ background: s.color }} />{s.label} {fmtVal(v, metric)}</span> : null;
                  })}
                </>
              )}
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
            <div className="muted small">{dim === "major" ? "대분류" : "카테고리"}별 구성 ({metric === "n" ? "건수" : "금액"})</div>
            {comp.slice(0, 10).map((r) => (
              <button key={r.key} type="button" className="rr-bar-row" onClick={() => pick(r.key)}>
                <span className="rr-bar-name" title={r.label}>{r.label}</span>
                <span className="rr-bar-track"><i style={{ width: `${r.share * 100}%`, background: r.color }} /></span>
                <span className="rr-bar-val">{fmtVal(r.v, metric)}<small>{pct(r.v, chart.total)}</small></span>
              </button>
            ))}
            {comp.length > 10 && <div className="muted small">외 {comp.length - 10}개</div>}
          </div>
        </div>
      )}
    </Panel>
  );
}
