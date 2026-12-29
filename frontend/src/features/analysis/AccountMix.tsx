import { useMemo, useState, type CSSProperties } from "react";
import Panel from "@/components/ui/Panel";
import DataTable from "@/components/ui/DataTable";
import Chip from "@/components/ui/Chip";
import type { RankRow } from "@/api/analysis";
import { num, won } from "@/lib/format";

/* [P8-b-3] 고객사 4분면(순매출 × 물류비율) · 고래 곡선(공헌이익 누적) — 고객사 순위 행 그대로 (서버·저장값 변경 없음)
 * 물류비 = 고객사 순위 규칙: 공통비 포함 = 직접비 + 운영 공통비 몫 (+ 추정·예상 · 석식 귀속 추정 = 위 토글 그대로, 조정 줄 제외) / 직접비만
 * 기준선 = 순매출 중앙값(매출 있는 고객사) · 평균 물류비율(물류비 합 ÷ 순매출 합). 매출 0원 이하 = 비율 없음 → 따로 표
 * 측정 P8-b-3-0 (9~11월 공통비 포함): 723곳 · 평균 8.09% · 공헌 최고점 651번째 1,738,396,531 → 최종 1,737,749,695 · 음수 71곳 −646,836 */
type Mode = "normal" | "direct";
type Q = "fix" | "review" | "core" | "grow";
type Pt = { key: number; name: string; rev: number; cost: number; rate: number | null; contrib: number; excess: number; q: Q | null };

const W = 640;
const H = 360;
const H2 = 220;
const PL = 56;
const PR = 14;
const PT = 14;
const PB = 34;
const Y_MAX = 40;
const TOP_N = 15;
const AX = "#94a3b8";
const Q_ORDER: Q[] = ["fix", "review", "core", "grow"];
const Q_INFO: Record<Q, { label: string; desc: string; color: string }> = {
  fix: { label: "노선 개선", desc: "매출 큼 · 물류비율 평균 초과 — 배송 순서·노선 배치로 줄일 여지", color: "#ea580c" },
  review: { label: "재검토", desc: "매출 작음 · 물류비율 평균 초과 — 최소 주문·배송 조건 점검", color: "#dc2626" },
  core: { label: "핵심", desc: "매출 큼 · 물류비율 평균 이하", color: "#2563eb" },
  grow: { label: "성장 여지", desc: "매출 작음 · 물류비율 평균 이하 — 주문이 늘면 이익이 큼", color: "#16a34a" },
};
const BOX: CSSProperties = { background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: "6px 10px", margin: "6px 0" };
const pct1 = (v: number | null) => (v == null ? "-" : `${Math.round(v * 10) / 10}%`);
const moneyTick = (v: number) => (v >= 1e8 ? `${num(Math.round(v / 1e7) / 10)}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : `${num(Math.round(v))}원`);

export default function AccountMix({ rows }: { rows: RankRow[] }) {
  const [mode, setMode] = useState<Mode>("normal");
  const [qSel, setQSel] = useState<Q>("fix");
  const [sel, setSel] = useState<number | null>(null);

  const v = useMemo(() => {
    const raw = rows.filter((r) => !r.pin && !r.unrec).map((r) => ({
      key: r.key, name: r.name ?? `고객사 ${r.key}`, rev: r.net_revenue,
      cost: r.direct + (mode === "direct" ? 0 : r.ops + (r.est ?? 0) + (r.dadd ?? 0)),
    }));
    const revSum = raw.reduce((a, x) => a + x.rev, 0);
    const costSum = raw.reduce((a, x) => a + x.cost, 0);
    const avg = revSum > 0 ? (costSum * 100) / revSum : null;
    const xs = raw.filter((x) => x.rev > 0).map((x) => x.rev).sort((a, b) => a - b);
    const h = Math.floor(xs.length / 2);
    const med = xs.length === 0 ? 0 : xs.length % 2 ? xs[h] ?? 0 : ((xs[h - 1] ?? 0) + (xs[h] ?? 0)) / 2;
    const pts: Pt[] = raw.map((x) => {
      const rate = x.rev > 0 ? (x.cost * 100) / x.rev : null;
      const over = rate != null && avg != null && rate > avg;
      const q: Q | null = rate == null ? null : x.rev >= med ? (over ? "fix" : "core") : over ? "review" : "grow";
      return { ...x, rate, contrib: x.rev - x.cost, excess: Math.round(x.cost - (x.rev * (avg ?? 0)) / 100), q };
    });
    const order = [...pts].sort((a, b) => b.contrib - a.contrib || b.rev - a.rev || a.key - b.key);
    let c = 0;
    let peak = 0;
    let peakI = 0;
    let minC = 0;
    const cum = order.map((p, i) => {
      c += p.contrib;
      if (c > peak) { peak = c; peakI = i + 1; }
      if (c < minC) minC = c;
      return c;
    });
    const neg = order.filter((p) => p.contrib < 0);
    return { pts, revSum, costSum, avg, med, order, cum, peak, peakI, minC, negN: neg.length, negSum: neg.reduce((a, p) => a + p.contrib, 0) };
  }, [rows, mode]);

  const qs = Q_ORDER.map((q) => {
    const l = v.pts.filter((p) => p.q === q);
    const rev = l.reduce((a, p) => a + p.rev, 0);
    const cost = l.reduce((a, p) => a + p.cost, 0);
    return { q, n: l.length, rev, cost, rate: rev > 0 ? (cost * 100) / rev : null };
  });
  const zero = v.pts.filter((p) => p.q == null);
  const zeroRev = zero.reduce((a, p) => a + p.rev, 0);
  const zeroCost = zero.reduce((a, p) => a + p.cost, 0);
  const list = v.pts.filter((p) => p.q === qSel)
    .sort((a, b) => (qSel === "fix" || qSel === "review" ? b.excess - a.excess : b.rev - a.rev)).slice(0, TOP_N);
  const selPt = sel != null ? v.pts.find((p) => p.key === sel) ?? null : null;

  // 4분면 눈금
  const plot = v.pts.filter((p) => p.q != null);
  const lo = plot.length ? Math.log10(Math.min(...plot.map((p) => p.rev))) : 0;
  const hi0 = plot.length ? Math.log10(Math.max(...plot.map((p) => p.rev))) : 1;
  const hi = hi0 > lo ? hi0 : lo + 1;
  const sx = (rev: number) => PL + ((Math.log10(rev) - lo) / (hi - lo)) * (W - PL - PR);
  const sy = (r: number) => PT + (1 - Math.min(Math.max(r, 0), Y_MAX) / Y_MAX) * (H - PT - PB);
  const xt: number[] = [];
  for (let k = Math.ceil(lo); k <= Math.floor(hi); k += 1) xt.push(10 ** k);
  const mx = v.med > 0 && plot.length ? sx(v.med) : null;
  const ay = v.avg != null ? sy(v.avg) : null;
  const overN = plot.filter((p) => (p.rate ?? 0) > Y_MAX).length;
  const drawn = [...plot].sort((a, b) => (a.key === sel ? 1 : b.key === sel ? -1 : (a.q === qSel ? 1 : 0) - (b.q === qSel ? 1 : 0)));

  // 고래 곡선 눈금
  const n = v.order.length;
  const last = v.cum.length ? v.cum[v.cum.length - 1] ?? 0 : 0;
  const top = Math.max(v.peak, 1);
  const bot = Math.min(0, v.minC);
  const xw = (i: number) => PL + (n ? i / n : 0) * (W - PL - PR);
  const yw = (c: number) => PT + ((top - c) / (top - bot)) * (H2 - PT - PB);
  const line = [`${xw(0)},${yw(0)}`, ...v.cum.map((c, i) => `${xw(i + 1).toFixed(1)},${yw(c).toFixed(1)}`)].join(" ");
  const ok = last === v.revSum - v.costSum;

  return (
    <Panel
      title="고객사 4분면 · 고래 곡선"
      desc="고객사 순위 행 그대로 그립니다 (같은 물류비 규칙 · 추정·예상 / 석식 귀속 추정은 위 토글 그대로 · 석식 조정 줄 제외). 가로 = 순매출(로그 눈금), 세로 = 물류비율. 기준선 = 매출 있는 고객사 순매출 중앙값 · 평균 물류비율(물류비 합 ÷ 순매출 합). 초과 비용 = 물류비 − 순매출 × 평균 비율 (지도와 같은 정의)."
      right={(
        <div className="seg">
          <button type="button" className={mode === "normal" ? "on" : undefined} onClick={() => setMode("normal")}>공통비 포함</button>
          <button type="button" className={mode === "direct" ? "on" : undefined} onClick={() => setMode("direct")}>직접비만</button>
        </div>
      )}
    >
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
        <div style={{ flex: "1 1 520px", minWidth: 0 }}>
          <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", display: "block" }} role="img" aria-label="고객사 4분면">
            {mx != null && ay != null && (
              <>
                <rect x={mx} y={PT} width={W - PR - mx} height={ay - PT} fill={Q_INFO.fix.color} opacity={0.07} />
                <rect x={PL} y={PT} width={mx - PL} height={ay - PT} fill={Q_INFO.review.color} opacity={0.07} />
                <rect x={mx} y={ay} width={W - PR - mx} height={H - PB - ay} fill={Q_INFO.core.color} opacity={0.07} />
                <rect x={PL} y={ay} width={mx - PL} height={H - PB - ay} fill={Q_INFO.grow.color} opacity={0.07} />
              </>
            )}
            {[0, 10, 20, 30, 40].map((t) => (
              <g key={`y${t}`}>
                <line x1={PL} x2={W - PR} y1={sy(t)} y2={sy(t)} stroke="#e2e8f0" />
                <text x={PL - 6} y={sy(t) + 3} fontSize={10} fill="#64748b" textAnchor="end">{t}%{t === Y_MAX ? "+" : ""}</text>
              </g>
            ))}
            {xt.map((t) => (
              <g key={`x${t}`}>
                <line x1={sx(t)} x2={sx(t)} y1={PT} y2={H - PB} stroke="#e2e8f0" />
                <text x={sx(t)} y={H - PB + 14} fontSize={10} fill="#64748b" textAnchor="middle">{moneyTick(t)}</text>
              </g>
            ))}
            <line x1={PL} x2={W - PR} y1={H - PB} y2={H - PB} stroke={AX} />
            <line x1={PL} x2={PL} y1={PT} y2={H - PB} stroke={AX} />
            {mx != null && <line x1={mx} x2={mx} y1={PT} y2={H - PB} stroke="#475569" strokeDasharray="4 3" />}
            {ay != null && <line x1={PL} x2={W - PR} y1={ay} y2={ay} stroke="#475569" strokeDasharray="4 3" />}
            {mx != null && <text x={mx + 4} y={H - PB - 4} fontSize={10} fill="#334155">중앙값 {moneyTick(v.med)}</text>}
            {ay != null && <text x={W - PR - 4} y={ay - 4} fontSize={10} fill="#334155" textAnchor="end">평균 {pct1(v.avg)}</text>}
            <text x={W - PR - 4} y={PT + 12} fontSize={11} fontWeight={700} fill={Q_INFO.fix.color} textAnchor="end">{Q_INFO.fix.label}</text>
            <text x={PL + 4} y={PT + 12} fontSize={11} fontWeight={700} fill={Q_INFO.review.color}>{Q_INFO.review.label}</text>
            <text x={W - PR - 4} y={H - PB - 16} fontSize={11} fontWeight={700} fill={Q_INFO.core.color} textAnchor="end">{Q_INFO.core.label}</text>
            <text x={PL + 4} y={H - PB - 16} fontSize={11} fontWeight={700} fill={Q_INFO.grow.color}>{Q_INFO.grow.label}</text>
            <text x={(PL + W - PR) / 2} y={H - 4} fontSize={10} fill="#64748b" textAnchor="middle">순매출 (로그 눈금)</text>
            {drawn.map((p) => {
              const on = p.key === sel;
              const q = p.q as Q;
              return (
                <circle key={p.key} cx={sx(p.rev)} cy={sy(p.rate ?? 0)} r={on ? 6 : 3.2} fill={Q_INFO[q].color}
                  opacity={on ? 1 : q === qSel ? 0.8 : 0.3} stroke={on ? "#111827" : (p.rate ?? 0) > Y_MAX ? "#7f1d1d" : "none"} strokeWidth={on ? 2 : 1}
                  style={{ cursor: "pointer" }} onClick={() => { setSel(on ? null : p.key); setQSel(q); }}>
                  <title>{`${p.name} · 순매출 ${num(p.rev)} · 물류비율 ${pct1(p.rate)} · 초과 ${num(p.excess)}`}</title>
                </circle>
              );
            })}
          </svg>
          <p className="small muted">점 = 고객사 {num(plot.length)}곳 · 진한 점 = 고른 칸 · 물류비율 {Y_MAX}% 초과 {num(overN)}곳은 맨 위(테두리 진하게) · 점 클릭 = 강조</p>
          {selPt && (
            <div style={BOX} className="small">
              <b>{selPt.name}</b> {selPt.q && <Chip tone={selPt.q === "fix" || selPt.q === "review" ? "caution" : "neutral"}>{Q_INFO[selPt.q].label}</Chip>}
              <div>순매출 {won(selPt.rev)} · 물류비 {won(selPt.cost)} · 물류비율 {pct1(selPt.rate)} · 공헌 {won(selPt.contrib)} · 초과 비용 {won(selPt.excess)}</div>
              <div className="muted">배송 건별 근거 = 위 고객사 순위에서 이 고객사 행을 누르세요</div>
            </div>
          )}
        </div>
        <div style={{ flex: "1 1 420px", minWidth: 0 }}>
          <DataTable columns={[{ label: "구분 (클릭 = 아래 목록)" }, { label: "고객사", num: true }, { label: "순매출", num: true }, { label: "물류비", num: true }, { label: "물류비율", num: true }]}>
            {qs.map((r) => (
              <tr key={r.q} style={{ cursor: "pointer", fontWeight: r.q === qSel ? 700 : undefined }} onClick={() => setQSel(r.q)} title={Q_INFO[r.q].desc}>
                <td><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: "50%", background: Q_INFO[r.q].color, marginRight: 4 }} />{Q_INFO[r.q].label}</td>
                <td className="num">{num(r.n)}</td><td className="num">{num(r.rev)}</td><td className="num">{num(r.cost)}</td><td className="num">{pct1(r.rate)}</td>
              </tr>
            ))}
            <tr title="순매출 0원 이하 — 물류비율을 계산할 수 없어 그림에서 뺌">
              <td>매출 0원 이하</td><td className="num">{num(zero.length)}</td><td className="num">{num(zeroRev)}</td><td className="num">{num(zeroCost)}</td><td className="num">-</td>
            </tr>
            <tr className="sum"><td>합계</td><td className="num">{num(v.pts.length)}</td><td className="num">{num(v.revSum)}</td><td className="num">{num(v.costSum)}</td><td className="num">{pct1(v.avg)}</td></tr>
          </DataTable>
          <p className="small"><b>{Q_INFO[qSel].label}</b> <span className="muted">{Q_INFO[qSel].desc} · 상위 {TOP_N}곳 ({qSel === "fix" || qSel === "review" ? "초과 비용 순" : "순매출 순"})</span></p>
          <DataTable columns={[{ label: "고객사" }, { label: "순매출", num: true }, { label: "물류비율", num: true }, { label: "초과 비용", num: true }, { label: "공헌", num: true }]}>
            {list.map((p) => (
              <tr key={p.key} style={{ cursor: "pointer", background: p.key === sel ? "#eef2ff" : undefined }} onClick={() => setSel(p.key === sel ? null : p.key)}>
                <td>{p.name}</td><td className="num">{num(p.rev)}</td><td className="num">{pct1(p.rate)}</td><td className="num">{num(p.excess)}</td><td className="num">{num(p.contrib)}</td>
              </tr>
            ))}
          </DataTable>
        </div>
      </div>
      <div className="calc-step">고래 곡선 — 공헌이익 큰 고객사부터 누적</div>
      <svg viewBox={`0 0 ${W} ${H2}`} style={{ width: "100%", maxWidth: W, height: "auto", display: "block" }} role="img" aria-label="고래 곡선">
        {[0, 25, 50, 75, 100].map((t) => (
          <g key={`w${t}`}>
            <line x1={xw((n * t) / 100)} x2={xw((n * t) / 100)} y1={PT} y2={H2 - PB} stroke="#e2e8f0" />
            <text x={xw((n * t) / 100)} y={H2 - PB + 14} fontSize={10} fill="#64748b" textAnchor="middle">{t}%</text>
          </g>
        ))}
        <line x1={PL} x2={W - PR} y1={yw(0)} y2={yw(0)} stroke={AX} />
        <line x1={PL} x2={PL} y1={PT} y2={H2 - PB} stroke={AX} />
        <line x1={PL} x2={W - PR} y1={yw(last)} y2={yw(last)} stroke="#475569" strokeDasharray="4 3" />
        <text x={PL - 6} y={yw(0) + 3} fontSize={10} fill="#64748b" textAnchor="end">0</text>
        <text x={PL - 6} y={yw(v.peak) + 3} fontSize={10} fill="#64748b" textAnchor="end">{moneyTick(v.peak)}</text>
        <polyline points={line} fill="none" stroke="#2563eb" strokeWidth={2} />
        {v.peakI > 0 && <circle cx={xw(v.peakI)} cy={yw(v.peak)} r={4} fill="#dc2626" />}
        <text x={(PL + W - PR) / 2} y={H2 - 4} fontSize={10} fill="#64748b" textAnchor="middle">고객사 수 (공헌 큰 순)</text>
      </svg>
      <p className="small">
        공헌 상위 <b>{num(v.peakI)}곳</b>({n ? Math.round((v.peakI * 1000) / n) / 10 : 0}%)까지 누적 <b>{won(v.peak)}</b>(빨간 점) → 나머지 {num(n - v.peakI)}곳이 {won(v.peak - last)}를 깎아 최종 <b>{won(last)}</b>(점선).
        공헌 음수 {num(v.negN)}곳 합계 {won(v.negSum)}.
      </p>
      <p className="small">
        {ok ? <Chip tone="neutral">검산 일치</Chip> : <Chip tone="caution">검산 차이</Chip>} 공헌 합 {won(last)} = 순매출 {won(v.revSum)} − 물류비 {won(v.costSum)}
        <span className="muted"> · 고객사 물류비 합은 예외 비용·직원식·배분 불가 공통비를 빼서 카드 물류비보다 작음 (고객사 순위 검산 줄 참고)</span>
      </p>
    </Panel>
  );
}
