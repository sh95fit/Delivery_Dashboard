/** [P7-2a] 재무 → 매출 관리 — 핵심 지표 · 추이 · 기준별 영향도. 환불 분석 탭은 P7-2b.
 *  원천 = /sales API (스냅샷 합산, 오늘·어제 실시간). 금액 = 부가세 제외, 배송일 기준. 기간 기본 = 이번 달 1일~오늘
 *  추이 → 기준별 순서로 조회 (두 API 모두 저장 안 된 날짜를 채우므로 동시에 부르지 않음) */
import { useEffect, useMemo, useRef, useState } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import type { Col } from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, TipRow } from "@/components/ui/BarChart";
import PeriodPicker, { daysOf, thisMonth } from "@/components/ui/PeriodPicker";
import type { Period } from "@/components/ui/PeriodPicker";
import SalesImpact from "./SalesImpact";      // [P7-2b-4]
import SalesRefunds from "./SalesRefunds";    // [P7-2b-6]
import * as api from "@/api/sales";
import type { Breakdown, DimRow, Overview, SalesBucket, SalesDim, SalesGran, SalesMeal, SalesTotals } from "@/api/sales";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

type Metric = "net" | "meals" | "refund";
type Cmp = "none" | "prev" | "yoy";

const C = { net: "#3b82f6", lunch: "#60a5fa", dinner: "#6366f1", refund: "#f87171" };
const WD = ["일", "월", "화", "수", "목", "금", "토"];
const MEALS: Array<[SalesMeal, string]> = [["all", "전체"], ["lunch", "중식"], ["dinner", "석식"]];
const GRANS: Array<[SalesGran, string]> = [["day", "일"], ["week", "주"], ["month", "월"], ["year", "연"]];   // [P7-2b-5] 연 단위
const METRICS: Array<[Metric, string]> = [["net", "순매출"], ["meals", "식수"], ["refund", "환불"]];
const DIMS: Array<[SalesDim, string]> = [["weekday", "요일"], ["lineup", "라인업"], ["manager", "노선"], ["region", "권역"], ["account", "고객사"]];
const DIM_COL: Record<SalesDim, string> = { weekday: "요일", lineup: "라인업", manager: "노선(매니저)", region: "권역", account: "고객사" };
const CMPS: Array<[Cmp, string]> = [["prev", "이전 기간"], ["yoy", "전년 동기"], ["none", "비교 안 함"]];
const PAGE_ROWS = 20;
type View = "impact" | "refunds";
const VIEWS: Array<[View, string]> = [["impact", "매출 영향 · 상품별"], ["refunds", "환불 분석"]];   // [P7-2b-6]
// [P7-2a-1] 기준 안내 (마우스 오버)
// [P7-2c] 비교 기간은 서버 규칙 (sales_period)
const CMP_HELP = "비교 기간 (영업일 수가 다르면 영업일 평균으로 비교 권장)\n"
  + "이전 기간 — 일: 직전 같은 요일 영업일(휴무·판매 0원이면 그 전 같은 요일, 최대 4주) · 주: 지난주 같은 요일 범위 · 월: 진행 중이면 전월 1일~같은 날짜, 끝난 달이면 전월 전체 · 연·직접 기간: 없음\n"
  + "전년 동기 — 일·주: 364일 전(같은 요일) · 월: 1년 전 같은 월(같은 규칙) · 연: 1년 전 1/1~같은 날짜(끝난 해는 전체) · 직접 기간: 1년 전 같은 날짜";
const EST_HELP = "배송 기록(delivery)이 아직 없는 영업일 — 주문 기준 수치 (마감 전이면 앱 미전환 선택 포함).\n"
  + "지난 날짜에 표시되면 그날 배송 기록 누락 확인 필요";

const pct = (a: number, b: number) => (b ? `${(Math.round((a / b) * 1000) / 10).toFixed(1)}%` : "-");
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const wdOf = (d: string) => WD[new Date(`${d}T00:00:00Z`).getUTCDay()] ?? "";
const normQ = (s: string) => s.toLowerCase().replace(/[^0-9a-z가-힣]/g, "");
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const autoGran = (n: number): SalesGran => (n <= 45 ? "day" : n <= 200 ? "week" : "month");

// [P7-2c] 비교 기준 표시 — 예: "비교 11/23(월) · 11/30 휴무 건너뜀" / "전년 12/1(월) · 휴무" / "10/1~10/31 · 영업일 25 vs 26"
const CMP_WD = ["일", "월", "화", "수", "목", "금", "토"];
const cmpMd = (d: string, withYear = false) =>
  `${withYear ? `'${d.slice(2, 4)} ` : ""}${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const cmpMdw = (d: string) => `${cmpMd(d)}(${CMP_WD[new Date(`${d}T00:00:00Z`).getUTCDay()]})`;
const offWord = (why: string) => (why === "판매 0원" ? "판매 0원" : "휴무");
const NO_PREV = new Set(["year", "range"]);

function cmpText(ov: Overview): string {
  const b = ov.cmp_basis;
  const c = ov.compare;
  if (!b) return c ? `비교 ${c.from} ~ ${c.to}` : "";
  const skip = b.skipped.length ? ` · ${b.skipped.map((x) => `${cmpMd(x.date)} ${offWord(x.why)}`).join(", ")} 건너뜀` : "";
  if (!b.found || !c) return `${b.label} 없음 — 4주 안에 영업일 없음${skip}`;
  if (b.unit === "day") return `${b.label} ${cmpMdw(c.from)}${b.closed ? ` · ${offWord(b.closed)}` : ""}${skip}`;
  const y = c.from.slice(0, 4) !== ov.meta.from.slice(0, 4);
  return `${cmpMd(c.from, y)}~${cmpMd(c.to, y)} · 영업일 ${ov.totals.open_days} vs ${c.totals.open_days}`;
}

function cmpWhy(ov: Overview): string {
  const b = ov.cmp_basis;
  if (!b) return "";
  const r = b.skipped.map((x) => `${x.date} ${x.why}`);
  if (b.closed && ov.compare) r.push(`${ov.compare.from} ${b.closed}`);
  return r.length ? `\n\n${r.join("\n")}` : "";
}

function tickOf(b: SalesBucket, g: SalesGran): string {
  if (g === "month") return `${b.key.slice(2, 4)}.${b.key.slice(5, 7)}`;
  if (g === "year") return b.key;
  return md(b.start);
}
function titleOf(b: SalesBucket, g: SalesGran): string {
  if (g === "day") return `${Number(b.key.slice(5, 7))}월 ${Number(b.key.slice(8, 10))}일 (${wdOf(b.key)})`;
  if (g === "week") return `${md(b.start)} ~ ${md(b.end)} 주`;
  if (g === "month") return `${b.key.slice(0, 4)}년 ${Number(b.key.slice(5, 7))}월`;
  return `${b.key}년`;
}

function Delta({ cur, prev, inverse }: { cur?: number | null; prev?: number | null; inverse?: boolean }) {
  if (cur == null || prev == null || prev === 0) return <span className="sv-delta">-</span>;
  const r = (cur - prev) / Math.abs(prev);
  if (Math.abs(r) < 0.0005) return <span className="sv-delta">0.0%</span>;
  const up = r > 0;
  return <span className={`sv-delta ${up !== Boolean(inverse) ? "good" : "bad"}`}>{up ? "▲" : "▼"} {Math.abs(r * 100).toFixed(1)}%</span>;
}

function Kpi({ title, value, sub, extra, cur, prev, prevText, inverse }: {
  title: string; value: string; sub: string; extra?: string; cur?: number | null; prev?: number | null; prevText?: string; inverse?: boolean;
}) {
  return (
    <div className="stat">
      <div className="stat-title">{title}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-sub">{sub}</div>
      {extra && <div className="stat-sub">{extra}</div>}
      {prevText !== undefined && (
        <div className="sl-cmp"><Delta cur={cur} prev={prev} inverse={inverse} /><span>비교 {prevText}</span></div>
      )}
    </div>
  );
}

function DeltaCell({ r }: { r: DimRow }) {
  const d = r.delta ?? 0;
  if (!d) return <span className="muted">-</span>;
  const rate = r.delta_rate == null ? "신규" : `${d > 0 ? "▲" : "▼"}${Math.abs(r.delta_rate * 100).toFixed(1)}%`;
  return <span className={`sv-delta ${d > 0 ? "good" : "bad"}`}>{d > 0 ? "+" : "−"}{num(Math.abs(d))} ({rate})</span>;
}

// [P7-2c-5] 배송 카드 보조 줄 — 직원식(수에 포함, 영향 확인용) · 노선 미연결(수에서 제외, 금액은 순매출 포함)
function deliveryExtra(t: SalesTotals): string | undefined {
  const parts: string[] = [];
  if (t.internal_stops) parts.push(`직원식 ${num(t.internal_stops)}건 · ${num(t.internal_meals ?? 0)}식 (매출 제외 ${won(t.internal_net)})`);
  if (t.unlinked_stops) parts.push(`노선 미연결 ${num(t.unlinked_stops)}건 (${won(t.unlinked_net ?? 0)})`);
  return parts.length ? parts.join(" · ") : undefined;
}

export default function SalesPage() {
  const [period, setPeriod] = useState<Period>(thisMonth);
  const [meal, setMeal] = useState<SalesMeal>("all");
  const [cmp, setCmp] = useState<Cmp>("prev");
  const [granSel, setGranSel] = useState<{ for: string; g: SalesGran } | null>(null);
  const [metric, setMetric] = useState<Metric>("net");
  const [dim, setDim] = useState<SalesDim>("weekday");
  const [ov, setOv] = useState<Overview | null>(null);
  const [bd, setBd] = useState<Breakdown | null>(null);
  const [busy, setBusy] = useState(false);
  const [bdBusy, setBdBusy] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);
  const [view, setView] = useState<View>("impact");

  const pkey = `${period.from}|${period.to}`;
  const gran = granSel && granSel.for === pkey ? granSel.g : autoGran(daysOf(period));
  const cmpEff: Cmp = NO_PREV.has(period.gran) && cmp === "prev" ? "yoy" : cmp;   // [P7-2c] 연·직접 기간 = 전년 동기만
  const unit = cmpEff === "none" ? undefined : period.gran;
  const base = useMemo(() => ({
    from: period.from, to: period.to, meal, unit, cmp: cmpEff === "none" ? undefined : cmpEff,
  }), [period.from, period.to, meal, unit, cmpEff]);
  const keyOf = (d: SalesDim) => `${base.from}|${base.to}|${base.meal}|${base.unit ?? ""}|${base.cmp ?? ""}|${d}`;
  const bdKey = useRef("");
  const dimRef = useRef(dim);
  dimRef.current = dim;

  // 추이 → (필요하면) 기준별 — 순서대로
  useEffect(() => {
    let alive = true;
    setBusy(true);
    setError("");
    (async () => {
      try {
        const o = await api.getOverview({ ...base, gran });
        if (!alive) return;
        setOv(o);
        const d = dimRef.current;
        if (bdKey.current !== keyOf(d)) {
          const b = await api.getBreakdown({ ...base, dim: d });
          if (!alive) return;
          bdKey.current = keyOf(d);
          setBd(b);
        }
      } catch (e) {
        if (alive) setError(errText(e));
      } finally {
        if (alive) setBusy(false);
      }
    })();
    return () => { alive = false; };
  }, [base, gran, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  // 기준만 바뀜 → 표만 (추이 조회 중이면 그쪽이 이어서 불러옴)
  useEffect(() => {
    if (!ov || busy || bdKey.current === keyOf(dim)) return;
    let alive = true;
    setBdBusy(true);
    api.getBreakdown({ ...base, dim })
      .then((b) => { if (alive) { bdKey.current = keyOf(dim); setBd(b); } })
      .catch((e) => { if (alive) setError(errText(e)); })
      .finally(() => { if (alive) setBdBusy(false); });
    return () => { alive = false; };
  }, [dim]); // eslint-disable-line react-hooks/exhaustive-deps

  const again = () => { bdKey.current = ""; setReload((n) => n + 1); };

  const items: BarItem[] = useMemo(() => {
    if (!ov) return [];
    const g = ov.gran;
    return ov.series
      .filter((b) => !(g === "day" && b.open_days === 0 && b.stops === 0 && !b.unlinked_stops))   // 일별: 휴무일 제외
      .map((b) => {
        const segs = metric === "net" ? [{ key: "n", color: C.net, value: b.net_revenue }]
          : metric === "meals" ? [{ key: "l", color: C.lunch, value: b.lunch_meals }, { key: "d", color: C.dinner, value: b.dinner_meals }]
          : [{ key: "r", color: C.refund, value: b.refund_amount }];
        const rows: TipRow[] = [
          { key: "g", label: "총매출", value: won(b.gross_revenue) },
          { key: "r", color: C.refund, label: "환불", value: won(b.refund_amount), sub: pct(b.refund_amount, b.gross_revenue), em: metric === "refund" },
          { key: "m", label: "식수", value: `${num(b.meals)}식`, sub: `중 ${num(b.lunch_meals)} · 석 ${num(b.dinner_meals)}`, em: metric === "meals" },
          { key: "s", label: "배송 건", value: `${num(b.stops)}건`, sub: `배송지 ${num(b.addresses ?? 0)}곳 · 고객사 ${num(b.accounts)}` },  // [P7-2c-4]
          ...(g !== "day" ? [{ key: "a", label: "영업일 평균", value: b.avg_net == null ? "-" : won(b.avg_net), sub: `${b.open_days}일` }] : []),
        ];
        return {
          key: b.key, tick: tickOf(b, g), label: `${titleOf(b, g)} 순매출 ${won(b.net_revenue)}`, segs,
          tip: <ChartTip title={titleOf(b, g)} total={won(b.net_revenue)} totalSub="순매출" rows={rows} />,
        };
      });
  }, [ov, metric]);

  const rows = useMemo(() => {
    if (!bd) return [];
    const k = normQ(q);
    return k ? bd.rows.filter((r) => normQ(r.label ?? r.key).includes(k)) : bd.rows;
  }, [bd, q]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_ROWS));
  const pg = Math.min(page, pages - 1);
  const shown = rows.slice(pg * PAGE_ROWS, pg * PAGE_ROWS + PAGE_ROWS);
  const maxShare = rows.reduce((m, r) => Math.max(m, r.share), 0);

  const t = ov?.totals;
  const pv = (ov?.compare?.pending?.length ?? 0) > 0 ? undefined : ov?.compare?.totals;   // [P7-2c] 준비 중이면 증감 숨김
  const hasCmp = Boolean(bd?.compare);
  const isLu = bd?.dim === "lineup";
  const cmpCols: Col[] = hasCmp ? [{ label: "비교 기간", num: true }, { label: "증감", num: true }] : [];
  const cols: Col[] = isLu
    ? ["라인업", "구분", { label: "판매 수량", num: true }, { label: "직원식", num: true }, { label: "순매출", num: true }, { label: "비중", num: true }, ...cmpCols]
    : [DIM_COL[bd?.dim ?? "weekday"], { label: "순매출", num: true }, { label: "비중", num: true },
       { label: bd?.dim === "weekday" ? "영업일 평균" : "배송일 평균", num: true },
       { label: "식수", num: true }, { label: "배송 건", num: true }, { label: "환불", num: true }, ...cmpCols];
  const labelOf = (r: DimRow) => (bd?.dim === "weekday" ? `${r.label ?? r.key}요일` : r.label ?? r.key);
  const share = (r: DimRow) => (
    <td className="num">
      <span className="sl-share"><i style={{ width: `${maxShare ? (r.share / maxShare) * 100 : 0}%` }} /></span>
      {pct(r.share, 1)}
    </td>
  );
  const cmpTds = (r: DimRow) => (hasCmp ? (
    <><td className="num">{won(r.cmp_net_revenue)}</td><td className="num"><DeltaCell r={r} /></td></>
  ) : null);

  return (
    <PageLayout title="매출 관리">
      <Panel>
        <div className="sl-filters">
          <PeriodPicker value={period} onChange={(p) => { setPeriod(p); setPage(0); }} />
          <div className="seg seg-r" role="group" aria-label="식사">
            {MEALS.map(([k, l]) => (
              <button key={k} type="button" className={meal === k ? "on" : undefined} onClick={() => { setMeal(k); setPage(0); }}>{l}</button>
            ))}
          </div>
          <label className="sl-lbl" title={CMP_HELP}>비교
            <select className="input" value={cmpEff} onChange={(e) => setCmp(e.target.value as Cmp)}>
              {CMPS.filter(([k]) => !(NO_PREV.has(period.gran) && k === "prev")).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
        </div>
        {ov && (
          <div className="sl-meta">
            <span>금액 부가세 제외 · 배송일 기준</span>
            {(ov.cmp_basis || ov.compare) && <span title={`${CMP_HELP}${cmpWhy(ov)}`}>{cmpText(ov)}</span>}
            {(ov.compare?.pending?.length ?? 0) > 0 && (
              <>
                <Chip tone="caution" title={(ov.compare?.pending ?? []).join(", ")}>
                  비교 데이터 준비 중 — 저장 안 된 {ov.compare?.pending?.length}일 (채운 뒤 증감 표시)
                </Chip>
                {ov.meta.pending.length === 0 && <Button size="sm" onClick={again} disabled={busy}>이어서 채우기</Button>}
              </>
            )}
            {(ov.compare?.failed?.length ?? 0) > 0 && (
              <Chip tone="danger" title={(ov.compare?.failed ?? []).map((f) => `${f.date ?? "-"}: ${f.error}`).join("\n")}>
                비교 기간 집계 실패 {ov.compare?.failed?.length}건
              </Chip>
            )}
            {ov.meta.live.length > 0 && <span>실시간 {ov.meta.live.map(md).join("·")}</span>}
            {ov.meta.estimated.length > 0 && (
              <Chip tone="warn" title={EST_HELP}>예상치 {ov.meta.estimated.map(md).join(", ")}</Chip>
            )}
            {ov.meta.pending.length > 0 && (
              <>
                <Chip tone="caution" title={ov.meta.pending.join(", ")}>저장 안 된 {ov.meta.pending.length}일 제외됨</Chip>
                <Button size="sm" onClick={again} disabled={busy}>이어서 채우기</Button>
              </>
            )}
            {ov.meta.failed.length > 0 && (
              <Chip tone="danger" title={ov.meta.failed.map((f) => `${f.date ?? "-"}: ${f.error}`).join("\n")}>집계 실패 {ov.meta.failed.length}건</Chip>
            )}
            {ov.dinner_note && <Chip tone="neutral" title={ov.dinner_note}>석식 상품 매출 일부 중식 기록 포함 (마우스 올려 확인)</Chip>}
            {busy && <span>갱신 중…</span>}
          </div>
        )}
      </Panel>

      {error && <div className="mt"><ErrorBox message={error} /></div>}
      {!ov && busy && <Spinner />}

      {t && (
        <>
          <div className="stat-grid mt">
            <Kpi title="순매출" value={won(t.net_revenue)} sub={`총매출 ${won(t.gross_revenue)} · 환불 ${won(t.refund_amount)}`}
              cur={t.net_revenue} prev={pv?.net_revenue} prevText={pv ? won(pv.net_revenue) : undefined} />
            <Kpi title="영업일 평균 순매출" value={t.avg_net == null ? "-" : won(t.avg_net)}
              sub={`영업일 ${t.open_days}일 · 일평균 ${t.avg_meals ?? "-"}식`}
              cur={t.avg_net} prev={pv?.avg_net} prevText={pv ? (pv.avg_net == null ? "-" : won(pv.avg_net)) : undefined} />
            {/* [P7-2c-3] 총 식수 = 주력 라인업 + 기타 상품 (같은 규칙: 판매 수량 그대로) */}
            <Kpi title="총 식수" value={`${num(t.total_meals ?? t.meals)}식`}
              sub={`주력 ${num(t.meals)} · 기타 ${num(t.other_qty ?? 0)}`}
              cur={t.total_meals ?? t.meals} prev={pv ? (pv.total_meals ?? pv.meals) : undefined}
              prevText={pv ? `${num(pv.total_meals ?? pv.meals)}식` : undefined} />
            <Kpi title="식수 (주력 라인업)" value={`${num(t.meals)}식`} sub={`중식 ${num(t.lunch_meals)} · 석식 ${num(t.dinner_meals)}`}
              cur={t.meals} prev={pv?.meals} prevText={pv ? `${num(pv.meals)}식` : undefined} />
            <Kpi title="환불" value={won(t.refund_amount)} sub={`총매출의 ${pct(t.refund_amount, t.gross_revenue)}`} inverse
              cur={t.refund_amount} prev={pv?.refund_amount} prevText={pv ? won(pv.refund_amount) : undefined} />
            {/* [P7-2c-5] 배송 건(중복 포함) 메인 · 배송지·고객사(중복 제외)·취소 보조 · 직원식·노선 미연결 따로 */}
            <Kpi title="배송 건" value={`${num(t.stops)}건`}
              sub={`배송지 ${num(t.addresses ?? 0)}곳 · 고객사 ${num(t.accounts)} · 취소 ${num(t.cancel_stops)}건${t.cancel_loss ? ` (손실 ${won(t.cancel_loss)})` : ""}`}
              extra={deliveryExtra(t)}
              cur={t.stops} prev={pv?.stops} prevText={pv ? `${num(pv.stops)}건` : undefined} />
          </div>

          <Panel
            title="추이"
            desc="막대에 마우스를 올리면 상세가 보입니다 · 일별은 휴무일(일요일·공휴일) 제외"
            right={(
              <>
                <div className="seg seg-r" role="group" aria-label="값">
                  {METRICS.map(([k, l]) => (
                    <button key={k} type="button" className={metric === k ? "on" : undefined} onClick={() => setMetric(k)}>{l}</button>
                  ))}
                </div>
                <div className="seg seg-r" role="group" aria-label="단위">
                  {GRANS.map(([k, l]) => (
                    <button key={k} type="button" className={gran === k ? "on" : undefined}
                      onClick={() => setGranSel({ for: pkey, g: k })}>{l}</button>
                  ))}
                </div>
              </>
            )}
          >
            {items.length === 0 || t.stops === 0
              ? <div className="muted small">이 기간에 배송 매출이 없습니다.</div>
              : <BarChart items={items} fmtAxis={metric === "meals" ? num : moneyAxis} integer={metric === "meals"} />}
            {metric === "meals" && items.length > 0 && (
              <div className="rr-legend">
                <span className="rr-lg"><i style={{ background: C.lunch }} />중식</span>
                <span className="rr-lg"><i style={{ background: C.dinner }} />석식</span>
              </div>
            )}
          </Panel>

          <Panel
            title="기준별 영향도"
            desc={isLu ? "라인업 = 상품 기준 (혼합 배송의 석식 상품은 석식) · 판매 수량은 직원식 포함, 순매출은 직원식·취소 제외"
              : "배송 건 기준 · 비중 = 이 기간 순매출 중 차지하는 몫" + (hasCmp ? " · 증감 = 비교 기간 대비 순매출" : "")}
            right={(
              <div className="seg seg-r" role="group" aria-label="기준">
                {DIMS.map(([k, l]) => (
                  <button key={k} type="button" className={dim === k ? "on" : undefined}
                    onClick={() => { setDim(k); setQ(""); setPage(0); }}>{l}</button>
                ))}
              </div>
            )}
          >
            {(bd?.rows.length ?? 0) > PAGE_ROWS && (
              <div className="sl-tools">
                <input className="input" placeholder={`${DIM_COL[dim]} 검색`} value={q}
                  onChange={(e) => { setQ(e.target.value); setPage(0); }} />
                <span className="muted small">{num(rows.length)}개</span>
              </div>
            )}
            {bd?.dinner_note && <p className="small muted">{bd.dinner_note}</p>}
            {!bd || bdBusy ? <Spinner /> : rows.length === 0 ? (
              <div className="muted small">{q ? "검색 결과가 없습니다." : "데이터가 없습니다."}</div>
            ) : (
              <DataTable columns={cols}>
                {shown.map((r) => (isLu ? (
                  <tr key={r.key}>
                    <td>{labelOf(r)}{r.only_prev && <> <Chip title="이번 기간 판매 없음">비교 기간에만</Chip></>}</td>
                    <td>{r.meal === "mix" ? "중식·석식" : r.meal === "dinner" ? "석식" : r.meal === "lunch" ? "중식" : "-"}</td>
                    <td className="num">{num(r.qty)}</td>
                    <td className="num">{num(r.internal_qty)}</td>
                    <td className="num">{won(r.net_revenue)}</td>
                    {share(r)}
                    {cmpTds(r)}
                  </tr>
                ) : (
                  <tr key={r.key}>
                    <td>{labelOf(r)}{r.only_prev && <> <Chip title="이번 기간 매출 없음">비교 기간에만</Chip></>}{r.dinner_in ? <> <Chip tone="neutral" title="[P8-b-1e-4b] 석식 상품 매출 중 중식 배송 기록에 붙은 금액 (순매출에 포함 · 노선·식사 귀속만 다름)">석식 포함 {won(r.dinner_in)}</Chip></> : null}</td>
                    <td className="num">{won(r.net_revenue)}</td>
                    {share(r)}
                    <td className="num">
                      {(bd.dim === "weekday" ? r.avg_net : r.net_per_day) == null ? "-" : won(bd.dim === "weekday" ? r.avg_net : r.net_per_day)}
                      {bd.dim === "weekday" && r.open_days ? <small className="muted"> · {r.open_days}일</small> : null}
                    </td>
                    <td className="num">{num(r.meals)}</td>
                    <td className="num">{r.key === "unlinked"
                      ? <span className="muted" title="노선 미연결 — 배송 건 수에서 제외 (금액은 순매출 포함)">{num(r.unlinked_stops ?? 0)}건 제외</span>
                      : num(r.stops)}</td>
                    <td className="num">{won(r.refund_amount)}</td>
                    {cmpTds(r)}
                  </tr>
                )))}
              </DataTable>
            )}
            {pages > 1 && (
              <div className="rr-pager">
                <button type="button" className="rr-pg" disabled={pg === 0} onClick={() => setPage(pg - 1)} aria-label="이전 페이지">‹</button>
                <span>{pg + 1} / {pages}</span>
                <button type="button" className="rr-pg" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)} aria-label="다음 페이지">›</button>
              </div>
            )}
          </Panel>

          {/* [P7-2b-6] 상세 — 보이는 탭만 불러옴 (추이·기준별 조회가 끝난 뒤, API 동시 호출 없음) */}
          <div className="sl-view">
            <span className="sl-view-t">상세 분석</span>
            <div className="seg seg-r" role="group" aria-label="상세 분석">
              {VIEWS.map(([k, l]) => (
                <button key={k} type="button" className={view === k ? "on" : undefined} onClick={() => setView(k)}>{l}</button>
              ))}
            </div>
          </div>
          {view === "impact"
            ? <SalesImpact from={period.from} to={period.to} meal={meal} gran={gran} ready={!busy && !bdBusy && Boolean(ov)} />
            : <SalesRefunds from={period.from} to={period.to} gran={gran} ready={!busy && !bdBusy && Boolean(ov)} />}
        </>
      )}
    </PageLayout>
  );
}
