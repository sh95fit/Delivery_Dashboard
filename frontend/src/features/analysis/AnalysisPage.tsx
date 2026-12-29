import PeriodPicker, { periodOf as ppOf, type Period as PPeriod } from "@/components/ui/PeriodPicker";   // [P8-b-2a]
import { Fragment, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import DataTable, { type Col } from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import { useCan } from "@/layouts/perm";
import * as api from "@/api/analysis";
import type { AnalysisCards, BasisMonth, BasisView, DayPoint, EstView, ExplainData, Meal, Overview, RankRow, Special, SpecialCell } from "@/api/analysis";
import { daysIncl, errText } from "@/lib/form";
import { num, todayKst, won } from "@/lib/format";
import AccountDetail from "./AccountDetail";
import PlaceTree from "./PlaceTree";
import TrendPanel from "./TrendChart";
import TermsPanel, { ANALYSIS_FROM_LABEL, KIND_INFO } from "./terms";
import AnalysisExplain, { PeriodNotice } from "./AnalysisExplain";   // [P8-a-20b]
import AnalysisMap from "./AnalysisMap";   // [P8-b-2]
import AccountMix from "./AccountMix";   // [P8-b-3] 고객사 4분면·고래 곡선

/* [P8-a-2 · P8-a-4] 매출·비용 분석 — /analysis/overview·breakdown. 용어 = terms.tsx */
type Dir = "desc" | "asc";
type Basis = "all" | "normal" | "direct";   // [P8-a-5] 전체=총 단가 · 예외 제외=정상 단가 · 직접비만=배송 단가
type Row = Pick<RankRow, "net_revenue" | "stops" | "direct" | "ops" | "exc" | "dist_km" | "drive_min" | "fuel" | "charge" | "unit_n" | "raw_stops" | "merged" | "shared" | "meals" | "est" | "dadd">;
type SortKey = "net_revenue" | "cost" | "cost_rate" | "contribution" | "stops" | "unit" | "dist_km" | "oil" | "charge" | "per_meal";

const MAX_DAYS = 366;
const TOP_N = 30;
const FIRST_MONTH = "2026-09";
const ANALYSIS_START = `${FIRST_MONTH}-01`;   // [P8-b-2a] 비용 신뢰 시작일
const COST_LAG_DAYS = 1; // [P8-b-2a-1] 오늘만 제외 · 어제 배분 저장 전이면 서버가 그 전날까지로 자르고 안내
const WD = ["월", "화", "수", "목", "금", "토", "일"];
const MEALS: Array<[Meal, string]> = [["all", "전체"], ["lunch", "중식"], ["dinner", "석식"]];
const SORTS: Array<[SortKey, string]> = [
  ["net_revenue", "순매출"], ["cost", "비용(기준)"], ["cost_rate", "비용률"], ["contribution", "공헌이익"],
  ["stops", "배송 건"], ["unit", "단가(기준)"], ["per_meal", "1식당(기준)"], ["dist_km", "이동 km"], ["oil", "유류비(주유)"], ["charge", "충전비(전기차)"],
];
const BASIS: Record<Basis, { cost: string; unit: string; desc: string }> = {
  all: { cost: "물류비(전체)", unit: "총 단가", desc: "직접비 + 운영 공통비 + 예외 비용" },
  normal: { cost: "물류비(예외 제외)", unit: "정상 단가", desc: "직접비 + 운영 공통비" },
  direct: { cost: "직접비", unit: "배송 단가", desc: "배송 직접비만" },
};

const pct = (v: number | null | undefined) => (v == null ? "-" : `${v}%`);
const wonOr = (v: number | null | undefined) => (v == null ? "-" : won(v));
const numOr = (v: number | null | undefined) => (v == null ? "-" : num(v));
const signed = (v: number) => (v < 0 ? <span className="neg">{num(v)}</span> : num(v));
const rate = (c: number, r: number) => (r ? Math.round((c / r) * 1000) / 10 : null);
const hours = (min: number) => `${(min / 60).toFixed(1)}시간`;

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/* [P8-a-10 · 12] 단가 분모 = 실제 방문 횟수(통합 배송 건). 공유 주소는 비용만 식수 비중 · 합계 줄은 equiv_n(중복 없는 방문 수) */
const unitN = (r: Row) => r.unit_n ?? r.stops;

function costOf(r: Row, b: Basis): number {
  return r.direct + (b === "direct" ? 0 : r.ops + (r.est ?? 0) + (r.dadd ?? 0)) + (b === "all" ? r.exc : 0);   // [P8-b-1e-4a] dadd = 석식 귀속 추정 (합 0)   // [P8-a-22] 추정·예상 = 직접비만 기준 제외
}

function metric(r: Row, k: SortKey, b: Basis): number | null {
  const c = costOf(r, b);
  switch (k) {
    case "cost": return c;
    case "cost_rate": return rate(c, r.net_revenue);
    case "contribution": return r.net_revenue - c;
    case "unit": { const n = unitN(r); return n ? Math.round(c / n) : null; }
    case "per_meal": { const m = r.meals ?? 0; return m ? Math.round(c / m) : null; }
    case "oil": return r.fuel - r.charge;
    default: return r[k];
  }
}

function sumRows(rows: RankRow[]): Row {
  const s = rows.reduce((a, r) => ({
    net_revenue: a.net_revenue + r.net_revenue, stops: a.stops + r.stops, direct: a.direct + r.direct, ops: a.ops + r.ops,
    exc: a.exc + r.exc, dist_m: a.dist_m + r.dist_m, drive_ms: a.drive_ms + r.drive_ms, fuel: a.fuel + r.fuel,
    charge: a.charge + r.charge, est: a.est + (r.est ?? 0), dadd: a.dadd + (r.dadd ?? 0),
    unit_n: a.unit_n + (r.equiv_n ?? unitN(r)), meals: a.meals + (r.meals ?? 0), raw_stops: a.raw_stops + (r.raw_stops ?? r.stops),
  }), { net_revenue: 0, stops: 0, direct: 0, ops: 0, exc: 0, dist_m: 0, drive_ms: 0, fuel: 0, charge: 0, unit_n: 0, raw_stops: 0, meals: 0, est: 0, dadd: 0 });
  return { net_revenue: s.net_revenue, stops: s.stops, direct: s.direct, ops: s.ops, exc: s.exc, fuel: s.fuel, charge: s.charge, unit_n: Math.round(s.unit_n * 1000) / 1000, raw_stops: s.raw_stops, meals: s.meals, est: s.est, dadd: s.dadd,
    dist_km: Math.round(s.dist_m / 100) / 10, drive_min: Math.round(s.drive_ms / 60000) };
}

/* [P8-a-6] 정렬 기준 열 = col-sort 강조 */
function Cells({ r, exc, basis, sort }: { r: Row; exc: boolean; basis: Basis; sort: SortKey }) {
  const k = (key: SortKey, base = "num") => (key === sort ? `${base} col-sort` : base);
  return (
    <>
      <td className={k("net_revenue")}>{num(r.net_revenue)}</td>
      <td className={k("stops")}>{num(r.stops)}{r.shared ? <span className="pt-tag pt-tag-share" title={`다른 고객사와 같은 주소 ${num(r.shared)}건: 비용은 식수 비중으로 나눈 이 고객사 몫 · 단가는 실제 방문 횟수로 나눔`}>공유</span> : null}{r.merged ? <span className="pt-tag pt-tag-merge" title={`같은 주소 묶음 ${num(r.merged)}건`}>통합</span> : null}{r.raw_stops != null && r.raw_stops !== r.stops ? <div className="pt-raw">통합 전 {num(r.raw_stops)}</div> : null}</td>
      <td className={k("dist_km")}>{r.dist_km.toFixed(1)}</td>
      <td className="num">{hours(r.drive_min)}</td>
      <td className={k("oil")}>{num(r.fuel - r.charge)}</td>
      <td className={k("charge")}>{num(r.charge)}</td>
      <td className="num">{num(r.direct)}</td>
      <td className={basis === "direct" ? "num col-off" : "num"}>{num(r.ops)}</td>
      {exc && <td className={basis === "all" ? "num" : "num col-off"}>{num(r.exc)}</td>}
      <td className={k("cost", "num col-key")}><b>{num(costOf(r, basis))}</b>{(r.est ?? 0) > 0 && basis !== "direct" ? <span className="pt-tag" title="유류비 추정·예상 포함분">+추정 {num(r.est ?? 0)}</span> : null}{r.dadd && basis !== "direct" ? <span className="pt-tag" title="2026-11-29 이전 석식 운행 추정 직접비 (합계 안 이동 · 조정 줄과 합 0)">{r.dadd > 0 ? "+" : ""}석식 추정 {num(r.dadd)}</span> : null}</td>
      <td className={k("cost_rate")}>{pct(metric(r, "cost_rate", basis))}</td>
      <td className={k("contribution")}>{signed(metric(r, "contribution", basis) ?? 0)}</td>
      <td className={k("unit", "num col-key")}><b>{numOr(metric(r, "unit", basis))}</b></td>
      <td className={k("per_meal")} title={r.meals ? `${BASIS[basis].cost} ${num(costOf(r, basis))} ÷ 식수 ${num(r.meals)}식 (취소 제외)` : "식수 없음"}>{numOr(metric(r, "per_meal", basis))}</td>
    </>
  );
}

/* [P8-b-1e-3] 11-29 이전 석식 미귀속 · 판정 표시 (backend analysis_basis) */
const PIN_STYLE: CSSProperties = { background: "repeating-linear-gradient(135deg, rgba(148,163,184,.14) 0 6px, transparent 6px 12px)" };
const HOLD_STYLE: CSSProperties = { background: "repeating-linear-gradient(135deg,#fde68a 0 4px,#fef3c7 4px 8px)", color: "#92400e" };
const JUDGE_STYLE: Record<string, CSSProperties> = { hold: HOLD_STYLE, note: { border: "1px dashed #94a3b8", background: "transparent" }, ok: {} };
const MONTH_STYLE: Record<string, CSSProperties> = {
  hold: HOLD_STYLE, provisional: { background: "#fef3c7", color: "#92400e" },
  internal: { background: "#dbeafe", color: "#1e40af" }, fixed: { background: "#dcfce7", color: "#166534" },
};
const BLANK_ROW: RankRow = {
  key: -3, name: null, net_revenue: 0, stops: 0, direct: 0, ops: 0, exc: 0, internal_cost: 0, dist_m: 0, drive_ms: 0, fuel: 0, charge: 0,
  kinds: [], cost: 0, contribution: 0, cost_rate: null, contribution_direct: 0, cost_rate_direct: null, unit_total: null, unit_direct: null, dist_km: 0, drive_min: 0,
};
const UNREC_WHY = "2026-11-29까지는 배송 기록이 고객사별 하루 1건(중식)뿐이라, 석식을 따로 배송했어도 누가 운행했는지 기록이 없습니다. 석식 상품 매출은 정확하므로 금액은 보여주되 담당 노선은 추측하지 않고 이 줄에 둡니다.";

function RowTags({ r }: { r: RankRow }) {
  return (
    <>
      {r.moved_net ? <span className="pt-tag" title={`2026-11-29 이전 석식 상품 매출 ${r.moved_net < 0 ? "을 이 노선 중식 배송 기록에서 뺌 (이 노선이 운행하지 않은 석식)" : "을 석식 운행 기록이 있는 이 노선으로 옮김"} · 보정 전 순매출 ${won(r.orig_net ?? 0)} · 비용률(전체 기준) ${pct(r.orig_rate)} → ${pct(r.cost_rate)}`}>석식 이동 {r.moved_net > 0 ? "+" : ""}{num(r.moved_net)}</span> : null}
      {r.judge ? <span className="pt-tag" style={JUDGE_STYLE[r.judge.state]} title={`${r.judge.reason ?? ""} · 추정 ${won(r.dinner_est ?? 0)} = 비용(추정 포함)의 ${pct(r.judge.ratio)} · 순위의 '석식 귀속 추정 반영'에서 더해 봄`}>{r.judge.label}</span> : null}
    </>
  );
}

function BasisPanel({ bs }: { bs: BasisView | null }) {   // [P8-b-1e-4a] 월 합계 판정 · 비교 판정 분리
  if (!bs || bs.months.length === 0) return null;
  const amt = (m: BasisMonth) => {
    const l = m.ledger_est;
    const xs: Array<[string, number]> = [["예상 인건비", l.labor_est], ["예상 연장", l.ot_expected], ["유류 추정", l.fuel_est], ["유류 미추적", l.fuel_proxy]];
    return xs.filter(([, v]) => v).map(([k, v]) => `${k} ${num(v)}`).join(" · ") || "-";
  };
  const attr = (m: BasisMonth) => [m.dinner_est ? `석식 귀속 추정 ${num(m.dinner_est)} (${pct(m.attr.cost.ratio)})` : "",
    m.unrec_net ? `담당 미기록 매출 ${num(m.unrec_net)} (${pct(m.attr.rev.ratio)})` : ""].filter(Boolean).join(" · ") || "-";
  return (
    <Panel title="월 판정 상태" desc={`월 합계 판정 = 물류비 합계를 믿을 수 있나 (필수 점검 + 금액 추정: 예상 인건비·유류 추정 등). 비교 판정 = 노선·고객사 비교를 믿을 수 있나 (귀속 추정: 합계는 그대로이고 누구 몫인지만 불확실). 둘 다 ${bs.judge_ratio}% 미만 = 판정 가능 · 넘어도 ${won(bs.judge_amount)} 미만 = 참고 · 둘 다 넘음 = 판정 보류. 외부 대사(세금계산서·급여·카드 대조) 전 최고 단계는 '내부 확정'.`}>
      <DataTable columns={[{ label: "월" }, { label: "월 합계 판정" }, { label: "물류비", num: true }, { label: "금액 추정", num: true }, { label: "비중", num: true }, { label: "금액 추정 내역" }, { label: "미통과 점검" }, { label: "비교 판정" }, { label: "귀속 추정 내역" }]}>
        {bs.months.map((m) => (
          <tr key={m.month}>
            <td>{m.month}</td>
            <td><span className="pt-tag" style={MONTH_STYLE[m.state]}>{m.label}</span></td>
            <td className="num">{num(m.cost)}</td>
            <td className="num">{num(m.uncertain)}</td>
            <td className="num">{pct(m.judge.ratio)}</td>
            <td className="small">{amt(m)}</td>
            <td className="small">{m.failed.length ? m.failed.join(" · ") : "-"}</td>
            <td><span className="pt-tag" style={JUDGE_STYLE[m.attr.state]}>{m.attr.label}</span></td>
            <td className="small">{attr(m)}</td>
          </tr>
        ))}
      </DataTable>
    </Panel>
  );
}

function UnrecDetail({ bs, names }: { bs: BasisView | null; names: Record<number, string> }) {
  if (!bs) return null;
  const how = (k: string) => (k === "A" ? "석식 기록 있음 · 이동 없음" : k === "B" ? "석식 운행 노선으로 이동" : "이 줄로 (담당 미기록)");
  return (
    <div className="calc-box">
      <div className="calc-title">석식 노선 미기록: 왜 따로 두나요?</div>
      <p>{UNREC_WHY}</p>
      <p>운행비는 실제 운행한 노선의 물류비 안에 이미 들어 있습니다(새 비용 아님). 그래서 이 줄의 비용 칸은 비어 있고 노선 합계·물류비는 보정 전과 같습니다. 2026-11-30부터는 석식이 따로 기록되어 이 줄이 생기지 않습니다.</p>
      <table className="calc-tbl"><tbody>
        {bs.kinds.map((k) => <tr key={k.kind}><th>{k.kind} {k.label}</th><td>{num(k.n)}건 · 고객사 {k.accounts}곳 · {how(k.kind)}</td><td className="num">{won(k.net)}</td></tr>)}
      </tbody></table>
      <div className="calc-step">고객사별 석식 운행 추정 직접비 (참고 · 11-30 이후 그 고객사 석식 1회 직접비 중앙값 × 석식일)</div>
      <table className="calc-tbl"><tbody>
        {bs.est.map((e) => <tr key={e.account_id}><th>{names[e.account_id] || `고객사 ${e.account_id}`}</th><td>{num(e.days)}일 × {won(e.unit)}{e.sampled ? "" : " (표본 없음 · 전체 중앙값)"}</td><td className="num">{won(e.amount)}</td></tr>)}
        <tr className="sum"><th>합계</th><td /><td className="num">{won(bs.est_total)}</td></tr>
      </tbody></table>
    </div>
  );
}

function DinnerAdjDetail() {
  return (
    <div className="calc-box">
      <div className="calc-title">석식 운행비 조정 (노선 미상)</div>
      <p>위 고객사들에 더한 '석식 추정'과 같은 금액을 여기서 뺍니다. 그 운행비는 이미 물류비 안(석식을 실제 운행한 노선의 공통비 등)에 있지만 어느 노선·어느 고객사 몫으로 잡혔는지 기록이 없어 다른 고객사 숫자는 건드리지 않습니다. 고객사 합계·검산은 포함 전과 같습니다.</p>
    </div>
  );
}

function DinnerNote({ r, days }: { r: RankRow; days: number }) {   // [P8-b-1e-4a] 고객사 상세 — 석식 운행 기록 없는 날
  return (
    <div className="calc-box">
      <div className="calc-title">2026-11-29 이전 석식 운행 기록 없음 ({num(days)}일)</div>
      <p>이 고객사는 석식 상품이 있는 날 석식을 따로 배송했지만 배송 기록은 중식 1건뿐이라, 아래 배송 건 목록에 석식 방문이 없습니다. 추정 직접비 {won(r.dinner_est ?? 0)} = {num(days)}일 × 11-30 이후 이 고객사 석식 1회 직접비 중앙값. 판정 {r.judge?.label ?? "-"} ({pct(r.judge?.ratio)}). 순위의 '석식 귀속 추정 반영'을 켜면 비용·방문 수에 더해 봅니다 (고객사 합계 불변).</p>
    </div>
  );
}

function MgrDetail({ r }: { r: RankRow }) {
  const un = unitN(r);
  const u = (v: number) => (un ? won(Math.round(v / un)) : "-");
  const list = (g: "ops" | "exc") => r.kinds.filter((k) => k.group === g).map((k) => `${k.label} ${won(k.cost)}`).join(" · ");
  return (
    <div className="calc-box">
      <div className="calc-title">{r.name} 산출 내역 (배송 {num(r.stops)}건{r.raw_stops != null && r.raw_stops !== r.stops ? ` · 통합 전 ${num(r.raw_stops)}건` : ""}{un !== r.stops ? ` · 단가 환산 ${(Math.round(un * 10) / 10).toFixed(1)}건` : ""})</div>
      <table className="calc-tbl"><tbody>
        <tr><th>총 단가</th><td>(직접비 {won(r.direct)} + 운영 공통비 {won(r.ops)} + 예외 비용 {won(r.exc)}) ÷ {num(un)}건</td><td className="num"><b>{u(r.cost)}</b></td></tr>
        <tr><th>정상 단가</th><td>(직접비 + 운영 공통비) {won(r.direct + r.ops)} ÷ {num(un)}건</td><td className="num"><b>{u(r.direct + r.ops)}</b></td></tr>
        <tr><th>배송 단가</th><td>직접비 {won(r.direct)} ÷ {num(un)}건</td><td className="num"><b>{u(r.direct)}</b></td></tr>
        <tr><th>km당 물류비</th><td>물류비(전체) {won(r.cost)} ÷ {r.dist_km.toFixed(1)}km</td><td className="num">{r.dist_km ? won(Math.round(r.cost / r.dist_km)) : "-"}</td></tr>
        <tr><th>1식당 물류비</th><td>물류비(전체) {won(r.cost)} ÷ 식수 {num(r.meals ?? 0)}식</td><td className="num">{r.meals ? won(Math.round(r.cost / r.meals)) : "-"}</td></tr>
      </tbody></table>
      {list("ops") && <p><b>운영 공통비</b>: {list("ops")}</p>}
      {list("exc") && <p><b>예외 비용</b>: {list("exc")}</p>}
      {r.moved_net ? <p><b>순매출 석식 보정</b>: 배송 기록 기준 {won(r.orig_net ?? 0)} → {won(r.net_revenue)} (석식 이동 {r.moved_net > 0 ? "+" : ""}{num(r.moved_net)}) · 비용률 {pct(r.orig_rate)} → {pct(r.cost_rate)} · 비용은 그대로 (2026-11-29 이전 석식 매출이 중식 배송 기록에 붙어 있던 것을 바로잡음)</p> : null}   {/* [P8-b-1e-4a] */}
      {r.internal_cost > 0 && <p className="muted">직원식 배송 부담 {won(r.internal_cost)}이 직접비·공통비 안에 포함돼 있습니다.</p>}
    </div>
  );
}

function RankPanel({ title, desc, nameLabel, rows, exc, modes, detail, check, warn }: {
  title: string; desc: string; nameLabel: string; rows: RankRow[]; exc: boolean; modes: Array<[Basis, string]>;
  detail: (r: RankRow) => ReactNode; check: (s: Row) => ReactNode; warn?: ReactNode;   // [P8-b-1e-3]
}) {
  const [sort, setSort] = useState<SortKey>("net_revenue");
  const [dir, setDir] = useState<Dir>("desc");
  const [basis, setBasis] = useState<Basis>(modes[0][0]);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const pinned = useMemo(() => rows.filter((r) => r.unrec || r.pin), [rows]);   // [P8-b-1e-3] 고정 줄 = 정렬·순위 밖
  const sorted = useMemo(() => rows.filter((r) => !(r.unrec || r.pin)).sort((a, b) => {
    const x = metric(a, sort, basis), y = metric(b, sort, basis);
    if (x == null || y == null) return x == null && y == null ? a.key - b.key : x == null ? 1 : -1;
    return (dir === "desc" ? y - x : x - y) || a.key - b.key;
  }), [rows, sort, dir, basis]);
  const shown = all ? sorted : sorted.slice(0, TOP_N);
  const sum = useMemo(() => sumRows(rows), [rows]);
  const L = BASIS[basis];
  const arrow = dir === "desc" ? " ↓" : " ↑";
  const h = (label: string, key?: SortKey) => (key === sort ? { label: label + arrow, num: true, cls: "col-sort" } : { label, num: true });
  const cols: Col[] = [
    { label: nameLabel }, h("순매출", "net_revenue"), h("배송 건", "stops"), h("이동 km", "dist_km"),
    h("운전"), h("유류비", "oil"), h("충전비", "charge"), h("직접비"),
    h(exc ? "운영 공통비" : "공통비 몫"), ...(exc ? [h("예외 비용")] : []),
    h(L.cost, "cost"), h("비용률", "cost_rate"), h("공헌이익", "contribution"), h(L.unit, "unit"), h("1식당 단가", "per_meal"),
  ];
  return (
    <Panel
      title={`${title} (${num(rows.length)})`}
      desc={desc}
      right={
        <div className="row-gap">
          <div className="seg">
            {modes.map(([m, l]) => <button key={m} type="button" className={basis === m ? "on" : undefined} onClick={() => setBasis(m)}>{l}</button>)}
          </div>
          <select className="input input-sm" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <Button size="sm" onClick={() => setDir(dir === "desc" ? "asc" : "desc")}>{dir === "desc" ? "높은 순 ↓" : "낮은 순 ↑"}</Button>
          {rows.length > TOP_N && (
            <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />전체 보기</label>
          )}
        </div>
      }
    >
      <p className="small basis-note">현재 기준: <b>{L.cost}</b> = {L.desc} · <b>{L.unit}</b> = {L.cost} ÷ 배송 건(같은 주소 통합 = 실제 방문 횟수 · 공유 주소는 비용만 식수 비중으로 나눔) · 1식당 단가 = {L.cost} ÷ 식수(취소 제외, 식수 규모가 다른 곳끼리 비교) · 비용률·공헌이익도 이 기준. 회색 열은 이 기준에 들어가지 않는 참고값 · <span className="col-sort-tag">노란 열</span> = 정렬 기준.</p>
      {warn}
      {rows.length === 0 ? <p className="muted">이 기간에 데이터가 없습니다.</p> : (
        <>
          <DataTable columns={cols}>
            {shown.map((r) => (
              <Fragment key={r.key}>
                <tr className={open === r.key ? "click open" : "click"} onClick={() => setOpen(open === r.key ? null : r.key)}>
                  <td>{open === r.key ? "▾ " : "▸ "}{r.name ?? "-"}{r.stops > 0 && r.stops < 3 ? <span className="pt-tag" title="방문 3회 미만: 단가·1식당 단가가 크게 튈 수 있음">표본 적음</span> : null}{r.cost === 0 && (r.meals ?? 0) > 0 ? <span className="pt-tag" title="식수는 있는데 비용 0원 (예: 인건비가 반영되지 않은 직원식 담당) → 1식당 0원">비용 0</span> : null}<RowTags r={r} /></td>
                  <Cells r={r} exc={exc} basis={basis} sort={sort} />
                </tr>
                {open === r.key && <tr className="detail-row"><td colSpan={cols.length}>{detail(r)}</td></tr>}
              </Fragment>
            ))}
            {pinned.map((r) => (
              <Fragment key={`pin${r.key}`}>
                <tr className={open === r.key ? "click open" : "click"} style={PIN_STYLE} onClick={() => setOpen(open === r.key ? null : r.key)}>
                  <td>{open === r.key ? "▾ " : "▸ "}{r.name ?? "-"} <span className="pt-tag" title={r.unrec ? UNREC_WHY : "고객사에 더한 석식 추정과 같은 금액을 빼는 줄 (합계 불변)"}>{r.unrec ? "미귀속" : "조정"}</span></td>
                  {r.unrec
                    ? <><td className="num">{num(r.net_revenue)}</td><td colSpan={cols.length - 2} className="small muted">비용 기록 없음: 석식 운행비는 실제 운행한 노선 물류비 안에 이미 포함 (새 비용 아님) · 펼치면 고객사별 내역</td></>
                    : <Cells r={r} exc={exc} basis={basis} sort={sort} />}
                </tr>
                {open === r.key && <tr className="detail-row"><td colSpan={cols.length}>{detail(r)}</td></tr>}
              </Fragment>
            ))}
            <tr className="sum">
              <td>합계{!all && rows.length > TOP_N ? ` (전체 ${num(rows.length)})` : ""}</td>
              <Cells r={sum} exc={exc} basis={basis} sort={sort} />
            </tr>
          </DataTable>
          <p className="small muted mt">{check(sum)}</p>
        </>
      )}
    </Panel>
  );
}

function CostPanel({ ov }: { ov: Overview }) {
  const c = ov.cards;
  const base = c.direct + c.ops + c.exc;
  const share = (v: number) => pct(rate(v, base));
  const kindRows = (g: "ops" | "exc") => ov.kinds.filter((k) => k.group === g).map((k) => (
    <tr key={k.kind} className="sub-row">
      <td>{k.label}</td>
      <td className="num">{k.n ? num(k.n) : "-"}</td>
      <td className="num">{k.ms ? hours(k.ms / 60000) : "-"}</td>
      <td className="num">{num(k.cost)}</td>
      <td className="num">{share(k.cost)}</td>
      <td className="small">{KIND_INFO[k.kind]?.span ?? ""}</td>
    </tr>
  ));
  return (
    <Panel title="비용 구성" desc="물류비 = 배송 직접비 + 운영 공통비 + 예외 비용. 측정 구간은 '용어·산정 기준'과 같습니다.">
      <DataTable columns={[{ label: "구분" }, { label: "건수", num: true }, { label: "시간", num: true }, { label: "비용", num: true },
        { label: "비중", num: true }, { label: "측정 구간" }]}>
        <tr className="group-row"><td>배송 직접비</td><td className="num">{num(c.stops)}</td><td className="num">-</td>
          <td className="num">{num(c.direct)}</td><td className="num">{share(c.direct)}</td><td className="small">배송 건별 운전 + 처리 + 추가 소요(30분까지) + 노선 진입 몫 (직원식 포함)</td></tr>
        <tr className="group-row"><td>운영 공통비</td><td className="num">-</td><td className="num">-</td>
          <td className="num">{num(c.ops)}</td><td className="num">{share(c.ops)}</td><td className="small">배송은 아니지만 매일 생기는 근무·운행 시간</td></tr>
        {kindRows("ops")}
        <tr className="group-row"><td>예외 비용</td><td className="num">-</td><td className="num">-</td>
          <td className="num">{num(c.exc)}</td><td className="num">{share(c.exc)}</td><td className="small">평소와 다른 특이 케이스, 고객사 단가에서 제외</td></tr>
        {kindRows("exc")}
        <tr className="sum"><td>합계</td><td className="num">-</td><td className="num">-</td><td className="num">{num(base)}</td>
          <td className="num">{base ? "100%" : "-"}</td><td /></tr>
      </DataTable>
      {c.no_meal ? <p className="small muted mt">식사를 가를 수 없는 비용 {won(c.no_meal)}은 식사 탭에 없고 전체 탭에만 포함됩니다.</p> : null}
      {c.ops_unalloc ? <p className="small muted">배송 건이 없는 노선의 운영 공통비 {won(c.ops_unalloc)}은 고객사에 나눌 수 없어 노선 합계에만 있습니다.</p> : null}
    </Panel>
  );
}

/* [P8-a-7] 비교 기간 — 한 달 전체 = 전월, 월 중간까지 = 전월 같은 날까지, 그 외 = 직전 같은 일수 */
function monthEnd(iso: string): string {
  const d = new Date(`${iso.slice(0, 7)}-01T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + 1);
  d.setUTCDate(0);
  return d.toISOString().slice(0, 10);
}

/* [P8-a-22b] 1일 시작 = 같은 개월 수만큼 앞으로 (1개월 = 전월, 여러 달 = 직전 N개월) */
function shiftMonth(iso: string, k: number): string {
  const d = new Date(`${iso.slice(0, 7)}-01T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + k);
  return d.toISOString().slice(0, 10);
}

function prevRange(from: string, to: string): [string, string, string] {
  if (from.endsWith("-01")) {
    const span = (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12 + Number(to.slice(5, 7)) - Number(from.slice(5, 7)) + 1;
    const pf = shiftMonth(from, -span);
    const pe = monthEnd(shiftMonth(to, -span));
    const name = span === 1 ? "전월" : `직전 ${span}개월`;
    if (to === monthEnd(to)) return [pf, pe, name];
    const cand = `${pe.slice(0, 8)}${to.slice(8)}`;
    return [pf, cand < pe ? cand : pe, `${name} 같은 기간`];
  }
  const n = daysIncl(from, to);
  return [addDays(from, -n), addDays(from, -1), "직전 같은 일수"];
}

type CmpFmt = "won" | "pct" | "num" | "km";
const CMP_ROWS: Array<[string, (c: AnalysisCards) => number | null, CmpFmt]> = [
  ["순매출", (c) => c.net_revenue, "won"], ["물류비", (c) => c.cost, "won"], ["물류비율", (c) => c.cost_rate, "pct"],
  ["공헌이익", (c) => c.contribution, "won"], ["배송 건", (c) => c.stops, "num"],
  ["총 단가", (c) => c.unit_total, "won"], ["정상 단가", (c) => c.unit_normal, "won"], ["배송 단가", (c) => c.unit_direct, "won"],
  ["이동 거리", (c) => c.dist_km, "km"], ["유류비(주유)", (c) => c.oil, "won"], ["충전비(전기차)", (c) => c.charge, "won"],
];
const fmtV = (v: number | null, f: CmpFmt) =>
  v == null ? "-" : f === "pct" ? `${v}%` : f === "km" ? `${v.toFixed(1)}km` : f === "won" ? won(v) : num(v);

/* [P8-a-22b] 두 기간 일수가 다르면 합계 항목은 하루 평균으로 비교 (비율·단가는 그대로) */
const SUM_ROWS = new Set(["순매출", "물류비", "공헌이익", "배송 건", "이동 거리", "유류비(주유)", "충전비(전기차)"]);
const perDayV = (v: number | null, d: number, f: CmpFmt) =>
  v == null || !d ? null : f === "km" ? Math.round((v / d) * 10) / 10 : Math.round(v / d);

function fmtD(a: number | null, b: number | null, f: CmpFmt): string {
  if (a == null || b == null) return "-";
  const d = f === "km" || f === "pct" ? Math.round((a - b) * 10) / 10 : a - b;
  const s = d > 0 ? "+" : "";
  return f === "pct" ? `${s}${d}%p` : f === "km" ? `${s}${d.toFixed(1)}km` : `${s}${num(d)}`;
}

function fmtR(a: number | null, b: number | null, f: CmpFmt): string {
  if (a == null || b == null || !b || f === "pct") return "-";
  const r = Math.round(((a - b) / Math.abs(b)) * 1000) / 10;
  return `${r > 0 ? "+" : ""}${r}%`;
}

function ComparePanel({ cur, from, to, meal }: { cur: Overview; from: string; to: string; meal: Meal }) {
  const [pf, pt, label] = useMemo(() => prevRange(from, to), [from, to]);
  const [prev, setPrev] = useState<Overview | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let alive = true;
    setPrev(null);
    setErr("");
    api.getOverview(pf, pt, meal)
      .then((o) => { if (alive) setPrev(o); })
      .catch((e) => { if (alive) setErr(errText(e)); });
    return () => { alive = false; };
  }, [pf, pt, meal]);
  const curDays = daysIncl(cur.meta.from, cur.meta.to);
  const prevDays = prev ? daysIncl(prev.meta.from, prev.meta.to) : 0;
  const clipped = !!prev && prev.meta.from > pf;
  const perDay = !!prev && curDays !== prevDays;
  const desc = prev
    ? `${label} ${prev.meta.from} ~ ${prev.meta.to}(${prevDays}일)과 비교 · 이번 ${cur.meta.from} ~ ${cur.meta.to}(${curDays}일) · 같은 식사 탭 기준${perDay ? " · 일수가 달라 합계 항목은 하루 평균으로 비교" : ""}`
    : `${label} ${pf} ~ ${pt}과 비교`;
  return (
    <Panel title="비교 기간" desc={desc}>
      {err ? <p className="muted">비교 불가: {err}</p> : !prev ? <p className="muted">비교 기간 계산 중…</p> : (
        <>
          <DataTable columns={[{ label: "지표" }, { label: "이번 기간", num: true }, { label: "비교 기간", num: true },
            { label: "증감", num: true }, { label: "증감률", num: true }]}>
            {CMP_ROWS.map(([name, get, f]) => {
              const sum = perDay && SUM_ROWS.has(name);
              const a = sum ? perDayV(get(cur.cards), curDays, f) : get(cur.cards);
              const b = sum ? perDayV(get(prev.cards), prevDays, f) : get(prev.cards);
              return (
                <tr key={name}><td>{name}{sum ? <span className="muted small"> (하루 평균)</span> : null}</td><td className="num">{fmtV(a, f)}</td><td className="num">{fmtV(b, f)}</td>
                  <td className="num">{fmtD(a, b, f)}</td><td className="num">{fmtR(a, b, f)}</td></tr>
              );
            })}
          </DataTable>
          {clipped && <p className="small mt"><Chip tone="caution">확인</Chip> 비교 기간 {pf} ~ {addDays(prev.meta.from, -1)}은 비용 신뢰 시작일({prev.meta.analysis_from}) 이전이라 빠졌습니다 — {prev.meta.from}부터 {prevDays}일만 비교합니다.</p>}
          {prev.meta.notes.length > 0 && <p className="small muted mt">비교 기간 확인 사항: {prev.meta.notes.join(" · ")}</p>}
        </>
      )}
    </Panel>
  );
}

/* [P8-a-7] 영업 유형별 — 식사 탭과 무관하게 전체 기준 */
function SpecialCells({ c }: { c: SpecialCell }) {
  return (
    <>
      <td className="num">{num(c.n)}</td><td className="num">{num(c.net)}</td><td className="num">{numOr(c.avg_net)}</td>
      <td className="num">{num(c.cost)}</td><td className="num">{numOr(c.avg_cost)}</td>
      <td className="num">{signed(c.contribution)}</td><td className="num">{pct(c.rate)}</td>
    </>
  );
}

function SpecialPanel({ sp }: { sp?: Special }) {
  if (!sp || sp.rows.length === 0) return null;
  return (
    <Panel title="영업 유형별" desc="평일·토요일·대체공휴일·지정 영업일·휴무일 × 그날 배송된 식사 조합. 휴무일 = 일요일·공휴일·지정 휴무 중 매출이나 비용이 있는 날. 식사 탭과 관계없이 전체 기준(순매출·물류비 모두). 일평균 = 그 유형 날짜 수로 나눔.">
      <DataTable columns={[{ label: "구분" }, { label: "일수", num: true }, { label: "순매출", num: true }, { label: "일평균 순매출", num: true },
        { label: "물류비", num: true }, { label: "일평균 물류비", num: true }, { label: "공헌이익", num: true }, { label: "물류비율", num: true }]}>
        {sp.rows.map((r) => (
          <Fragment key={r.kind}>
            <tr className="group-row"><td>{r.label}</td><SpecialCells c={r.total} /></tr>
            {r.cells.map((c) => <tr key={c.col} className="sub-row"><td>{c.label}</td><SpecialCells c={c} /></tr>)}
          </Fragment>
        ))}
        <tr className="sum"><td>합계</td><SpecialCells c={sp.total} /></tr>
      </DataTable>
    </Panel>
  );
}

function DayPanels({ series }: { series: DayPoint[] }) {
  const [open, setOpen] = useState(false);
  const byWd = useMemo(() => WD.map((label, i) => {
    const ds = series.filter((d) => d.weekday === i && d.open);
    const r = ds.reduce((a, d) => a + d.net_revenue, 0);
    const c = ds.reduce((a, d) => a + d.cost, 0);
    return { label, n: ds.length, r: ds.length ? Math.round(r / ds.length) : 0, c: ds.length ? Math.round(c / ds.length) : 0, rate: rate(c, r) };
  }).filter((w) => w.n > 0), [series]);
  const tot = useMemo(() => {
    const r = series.reduce((a, d) => a + d.net_revenue, 0);
    const c = series.reduce((a, d) => a + d.cost, 0);
    return { r, c, rate: rate(c, r) };
  }, [series]);
  const COLS = [{ label: "순매출", num: true }, { label: "물류비", num: true }, { label: "공헌이익", num: true }, { label: "물류비율", num: true }];
  return (
    <>
      <Panel title="요일별" desc="영업일 하루 평균 (휴무일 제외). 물류비 = 공통비·예외 포함 전체.">
        <DataTable columns={[{ label: "요일" }, { label: "영업일", num: true }, ...COLS]}>
          {byWd.map((w) => (
            <tr key={w.label}><td>{w.label}</td><td className="num">{w.n}</td><td className="num">{num(w.r)}</td>
              <td className="num">{num(w.c)}</td><td className="num">{signed(w.r - w.c)}</td><td className="num">{pct(w.rate)}</td></tr>
          ))}
        </DataTable>
      </Panel>
      <Panel title="일자별" right={
        <label className="check"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} />펼치기</label>
      }>
        {open ? (
          <DataTable columns={[{ label: "일자" }, ...COLS]}>
            {series.map((d) => (
              <tr key={d.date} className={d.open ? undefined : "off"}>
                <td>{d.date.slice(5)} ({WD[d.weekday]}){d.open ? "" : " 휴무"}</td>
                <td className="num">{num(d.net_revenue)}</td><td className="num">{num(d.cost)}</td>
                <td className="num">{signed(d.contribution)}</td><td className="num">{pct(d.cost_rate)}</td>
              </tr>
            ))}
            <tr className="sum"><td>합계</td><td className="num">{num(tot.r)}</td><td className="num">{num(tot.c)}</td>
              <td className="num">{signed(tot.r - tot.c)}</td><td className="num">{pct(tot.rate)}</td></tr>
          </DataTable>
        ) : <p className="muted small">펼치기를 누르면 날짜별 매출·물류비를 봅니다 ({series.length}일).</p>}
      </Panel>
    </>
  );
}

/* [P8-a-22] 유류비 추정·예상 — 저장된 물류비와 따로 관리, 토글로 더해 봄 */
function withEstCards(c: AnalysisCards, t: number): AnalysisCards {
  const cost = c.cost + t;
  const k = c.cost ? cost / c.cost : 1;
  const sc = (v: number | null) => (v == null ? null : Math.round(v * k));
  return { ...c, cost, cost_rate: rate(cost, c.net_revenue), contribution: c.contribution - t,
    unit_total: sc(c.unit_total), cost_per_meal: sc(c.cost_per_meal), cost_per_km: sc(c.cost_per_km) };
}

function addEstDay(p: DayPoint, e: number): DayPoint {
  return e ? { ...p, cost: p.cost + e, contribution: p.contribution - e, cost_rate: rate(p.cost + e, p.net_revenue) } : p;
}

function EstPanel({ est, on, meal, net, cost }: { est?: EstView | null; on: boolean; meal: Meal; net: number; cost: number }) {
  if (!est || est.total === 0) return null;
  const y = cost + est.total;
  return (
    <Panel title={`유류비 추정·예상 ${won(est.total)} ${on ? "(포함해 보는 중)" : "(미포함)"}`}
      desc="주유·충전 기록으로 추적되지 않은 유류비 참고 금액입니다. 저장된 물류비·배분은 그대로이고, 오른쪽 위 '추정·예상 포함'을 누르면 카드·추이·요일/일자별·노선/고객사 순위에 더해 봅니다 (전체 식사 탭 · 직접비만 기준·권역 순위·비교 기간은 기록 기준).">
      <DataTable columns={[{ label: "구분" }, { label: "금액", num: true }, { label: "산출 기준" }]}>
        <tr><td>기록 물류비</td><td className="num">{num(cost)}</td><td className="small">근무 기록·주유 기록·차량비 등 저장된 금액 · 비용률 {pct(rate(cost, net))}</td></tr>
        {est.proxy > 0 && <tr><td><Chip tone="neutral">추정</Chip> 마감 후 미추적</td><td className="num">{num(est.proxy)}</td><td className="small">유류비는 마감됐는데 그 달 주유·충전 기록이 없는 회사 차량 (회사 충전 시설 이용 전기차 등). 전기차 = 경로 거리 ÷ 전비(차량 연비 칸, 없으면 2.5km/kWh) × 업로드한 충전 단가 · 그 외 = 경로 거리 × NCP 유가 ÷ 연비</td></tr>}
        {est.plan > 0 && <tr><td><Chip tone="neutral">예상</Chip> 마감 전</td><td className="num">{num(est.plan)}</td><td className="small">유류비 마감 전 달 — 같은 산식의 한 달 예상 중 이 기간 날짜 몫 (입력된 주유 기록은 뺌)</td></tr>}
        <tr className="sum"><td>포함 시 물류비</td><td className="num">{num(y)}</td><td className="small">비용률 {pct(rate(cost, net))} → {pct(rate(y, net))} · 공헌이익 {won(net - cost)} → {won(net - y)}</td></tr>
      </DataTable>
      <div className="calc-step">노선별 근거 (날짜×노선 저장값 합)</div>
      <DataTable columns={[{ label: "노선(계정)" }, { label: "날짜 수", num: true }, { label: "추정", num: true }, { label: "예상", num: true }, { label: "경로 km", num: true }, { label: "원/km (참고)", num: true }]}>
        {est.basis.map((b) => (
          <tr key={b.key}><td>{b.name ?? `계정 ${b.key}`}</td><td className="num">{num(b.days)}</td><td className="num">{num(b.proxy)}</td>
            <td className="num">{num(b.plan)}</td><td className="num">{b.km.toFixed(1)}</td><td className="num">{numOr(b.per_km)}</td></tr>
        ))}
      </DataTable>
      <p className="small muted mt">나누는 방식: 노선 순위 = 날짜×노선 금액 그대로 · 고객사 순위 = 그날 그 노선 배송 건 이동 거리 비중 (유류비 배분과 같은 m당 방식). 복귀 등 배송 건이 아닌 구간 몫 {won(est.common)} · 직원식 몫 {won(est.internal)}은 고객사 순위 밖입니다. 차량별 전비·단가·운행일은 물류비 › 산출 상세의 유류비 차량별 표에서 봅니다. 경로 km는 배송 구간 기준이라 복귀·출퇴근 거리가 빠져 실제보다 낮을 수 있습니다.</p>
      {meal !== "all" && <p className="small muted">식사 탭에서는 포함 보기를 쓰지 않습니다 (유류비를 식사별로 나누지 않음).</p>}
    </Panel>
  );
}

type Data = { ov: Overview; mgr: RankRow[]; acc: RankRow[]; reg: RankRow[]; ex: ExplainData | null };

function Lines({ items }: { items: Array<[string, ReactNode]> }) {
  return <div className="stat-lines">{items.map(([k, v]) => <div key={k}><span>{k}</span><span>{v}</span></div>)}</div>;
}

function Body({ d, meal, withEst }: { d: Data; meal: Meal; withEst: boolean }) {
  const est = withEst && meal === "all" ? d.ov.est ?? null : null;   // [P8-a-22]
  const c0 = d.ov.cards;
  const c = est ? withEstCards(c0, est.total) : c0;
  const strip = (rows: RankRow[]) => (est ? rows : rows.map((r) => ({ ...r, est: 0 })));
  const bs = d.ov.basis ?? null;   // [P8-b-1e-3]
  const accNames: Record<number, string> = Object.fromEntries(d.acc.map((r) => [r.key, r.name ?? ""]));
  const [dinnerOn, setDinnerOn] = useState(false);   // [P8-b-1e-4a] 석식 귀속 추정 = 합계 안 이동 (추정·예상 토글과 별개)
  const estDays: Record<number, number> = Object.fromEntries((bs?.est ?? []).map((e) => [e.account_id, e.days]));
  const dinnerAvail = meal === "all" && (bs?.est_total ?? 0) > 0;
  const accRows = ((): RankRow[] => {
    const base = strip(d.acc);
    if (!(dinnerOn && dinnerAvail)) return base;
    const dsum = base.reduce((s, r) => s + (r.dinner_est ?? 0), 0);
    if (!dsum) return base;
    return [...base.map((r): RankRow => {
      if (!r.dinner_est) return r;
      const n = estDays[r.key] ?? 0;
      return { ...r, dadd: r.dinner_est, unit_n: unitN(r) + n, equiv_n: r.equiv_n != null ? r.equiv_n + n : undefined };
    }), { ...BLANK_ROW, name: "석식 운행비 조정 (노선 미상)", pin: "dinner_adj", dadd: -dsum }];
  })();
  const accWarn = dinnerAvail ? (
    <p className="small">
      <label className="check"><input type="checkbox" checked={dinnerOn} onChange={(e) => setDinnerOn(e.target.checked)} />석식 귀속 추정 반영 (2026-11-29 이전)</label>
      {" "}<span className="muted">켜면 석식 운행 기록이 없는 고객사에 추정 직접비 {won(bs?.est_total ?? 0)}와 석식 방문 수를 더하고, 같은 금액을 '조정' 줄에서 뺍니다. 고객사 합계·물류비 불변 · '공통비 포함' 기준에만 반영 · 유류비 '추정·예상 포함'과 별개.</span>
    </p>
  ) : null;
  const unrec = meal === "all" ? bs?.unrec_net ?? 0 : 0;
  const mgrNet = d.mgr.reduce((s, r) => s + r.net_revenue, 0);
  const mgrWarn = unrec > 0 ? <p className="small" style={{ ...HOLD_STYLE, padding: "6px 10px", borderRadius: 6 }}>⚠ 이 기간 노선 매출 중 {pct(rate(unrec, mgrNet))}({won(unrec)})는 담당 노선 미기록입니다 (2026-11-29 이전 석식). 노선 간 비용률 비교는 참고용이며, 매출이 빠지거나 옮겨진 노선은 '석식 이동' 태그로 표시됩니다.</p> : null;
  const series = est ? d.ov.series.map((p) => addEstDay(p, est.by_day[p.date] ?? 0)) : d.ov.series;
  const { from, to, analysis_from } = d.ov.meta;
  const mealLabel = MEALS.find(([m]) => m === meal)?.[1] ?? "";
  const notes = [...d.ov.meta.notes];
  if (typeof d.ov.meta.pending === "number" && d.ov.meta.pending > 0) notes.push(`매출 스냅샷 ${d.ov.meta.pending}일 채우는 중: 잠시 후 다시 조회하세요`);
  const normal = c.cost - c.exc;
  const gap = meal === "all" ? (c.alloc_gap === 0 ? "일치" : `차이 ${wonOr(c.alloc_gap)}`) : "식사 탭";
  return (
    <>
      <TermsPanel from={analysis_from} />
      {notes.length > 0 && (
        <Panel title="확인 사항">{notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}</Panel>
      )}
      <BasisPanel bs={bs} />
      <h3 className="group-title">매출·이익{meal !== "all" ? ` (${mealLabel})` : ""}</h3>
      <section className="stat-grid stat-grid-wide">
        <Card title="순매출" sub={<Lines items={[["배송 건", c.stops_raw ? `${num(c.stops)}건 (통합 전 ${num(c.stops_raw)})` : `${num(c.stops)}건`], ["식수", c.meals_cancelled ? `${num(c.meals)}식 (취소 ${num(c.meals_cancelled)}식 제외)` : `${num(c.meals)}식`], ["기준", "부가세 제외 · 환불 차감"]]} />}>{won(c.net_revenue)}</Card>
        <Card title={est ? "물류비 (추정·예상 포함)" : "물류비"} sub={<Lines items={[["배송 직접비", won(c.direct)], ["운영 공통비", won(c.ops)], ["예외 비용", won(c.exc)], ...(est ? ([["추정·예상", `+${won(est.total)}`]] as Array<[string, ReactNode]>) : []), ["배분 검산", gap]]} />}>{won(c.cost)}</Card>
        <Card title="물류비율" sub={<Lines items={[["전체", pct(c.cost_rate)], ["예외 제외", pct(rate(normal, c.net_revenue))], ["직접비만", pct(c.direct_rate)]]} />}>{pct(c.cost_rate)}</Card>
        <Card title="공헌이익" sub={<Lines items={[["전체 기준", won(c.contribution)], ["예외 제외 기준", won(c.net_revenue - normal)], ["직접비만 기준", won(c.contribution_direct)]]} />}>{won(c.contribution)}</Card>
      </section>
      <EstPanel est={d.ov.est} on={!!est} meal={meal} net={c0.net_revenue} cost={c0.cost} />
      <TrendPanel series={series} net={c.net_revenue} cost={c.cost} />
      <h3 className="group-title">단가·운행</h3>
      <section className="stat-grid stat-grid-wide">
        <Card title="배송 건당 단가" sub={<Lines items={[["총 단가 (전체)", wonOr(c.unit_total)], ["정상 단가 (예외 제외)", wonOr(c.unit_normal)], ["배송 단가 (직접비만)", wonOr(c.unit_direct)], ["1식당 물류비", wonOr(c.cost_per_meal)]]} />}>{wonOr(c.unit_total)}</Card>
        <Card title="이동 거리" sub={<Lines items={[["운전 시간", hours(c.drive_min)], ["km당 물류비", wonOr(c.cost_per_km)], ["포함 구간", "배송·노선 진입·복귀"]]} />}>{`${num(Math.round(c.dist_km))}km`}</Card>
        <Card title="유류비·충전비" sub={<Lines items={[["유류비 (주유)", won(c.oil)], ["충전비 (전기차)", won(c.charge)], ["물류비 중 비중", pct(rate(c.fuel, c.cost))], ["km당 (합계)", c.dist_km ? won(Math.round(c.fuel / c.dist_km)) : "-"]]} />}>{won(c.fuel)}</Card>
        <Card title="직원식 비용" sub={<Lines items={[["배송 건", `${num(c.internal_n)}건`], ["포함", "직접비 + 공통비 몫"], ["고객사 순위", "제외"]]} />}>{won(c.internal_cost)}</Card>
        <Card title="조회 기간" sub={<Lines items={[["물류비 적용", ANALYSIS_FROM_LABEL(analysis_from)]]} />}>{`${from} ~ ${to}`}</Card>
      </section>
      <ComparePanel cur={d.ov} from={from} to={to} meal={meal} />
      <CostPanel ov={d.ov} />
      <RankPanel
        title="노선 순위" nameLabel="노선(계정)" rows={strip(d.mgr)} exc warn={mgrWarn}
        modes={[["all", "전체"], ["normal", "예외 제외"], ["direct", "직접비만"]]}
        desc="노선별 물류비와 단가. 행을 누르면 단가 3종 산출식과 운영 공통비·예외 비용 내역을 봅니다."
        detail={(r) => (r.unrec ? <UnrecDetail bs={bs} names={accNames} /> : <MgrDetail r={r} />)}
        check={(s) => `검산: 노선 합계(전체 기준) ${won(costOf(s, "all"))} ${meal === "all" ? (costOf(s, "all") === c.cost ? "= 물류비 카드 (일치)" : `≠ 물류비 카드 ${won(c.cost)}`) : "(식사 탭)"}`}
      />
      <RankPanel
        title="고객사 순위" nameLabel="고객사" rows={accRows} exc={false} warn={accWarn}
        modes={[["normal", "공통비 포함"], ["direct", "직접비만"]]}
        desc="고객사에는 예외 비용을 나누지 않습니다(직원식도 제외). 행을 누르면 배송지(주소) 트리와 배송 건별 근거, 배송 건을 누르면 그날 기준 단가와 산출식을 봅니다."
        detail={(r) => r.pin ? <DinnerAdjDetail /> : <>{r.dinner_est ? <DinnerNote r={r} days={estDays[r.key] ?? 0} /> : null}<PlaceTree r={r} /><div className="calc-step">배송 건별 산출 (통합 전 · 층별 배송지 1줄씩)</div><AccountDetail accountId={r.key} from={from} to={to} meal={meal} /></>}
        check={(s) => `검산: 고객사 ${won(costOf(s, "normal"))} + 직원식 ${won(c.internal_cost)} + 예외 비용 ${won(c.exc)} + 배분 불가 공통비 ${won(c.ops_unalloc)}${est ? ` + 추정·예상(직원식·노선 공통) ${won(est.internal + est.common)}` : ""} = ${won(costOf(s, "normal") + c.internal_cost + c.exc + c.ops_unalloc + (est ? est.internal + est.common : 0))} (물류비 ${won(c.cost)}) · 배송 건 합계는 공유 주소 건이 고객사마다 표시돼 카드보다 많을 수 있음`}
      />
      {/* [P8-b-3] 고객사 4분면·고래 곡선 = 고객사 순위 행 그대로 */}
      <AccountMix rows={accRows} />
      <RankPanel
        title="권역 순위" nameLabel="권역(시·구)" rows={d.reg} exc={false}
        modes={[["normal", "공통비 포함"], ["direct", "직접비만"]]}
        desc="배송지 주소의 시·구 기준. 고객사 순위와 같은 규칙(예외 비용·직원식 제외). 행을 누르면 단가 산출식과 배송지(주소) 트리를 봅니다."
        detail={(r) => <><MgrDetail r={r} /><PlaceTree r={r} region /></>}
        check={(s) => {
          const a = costOf(sumRows(d.acc.map((r) => ({ ...r, est: 0 }))), "normal");
          const g = costOf(s, "normal");
          return `검산: 권역 합계(공통비 포함) ${won(g)} ${g === a ? "= 고객사 합계 (일치)" : `· 고객사 합계 ${won(a)}와 ${won(g - a)} 차이 (원 단위 나머지 배분)`}`;
        }}
      />
      <SpecialPanel sp={d.ov.special} />
      <DayPanels series={series} />
    </>
  );
}

export default function AnalysisPage() {
  const canView = useCan("analysis", "R");
  const last = addDays(todayKst(), -COST_LAG_DAYS);
  const [period, setPeriod] = useState<PPeriod>(() => ppOf("month", last));   // [P8-b-2a] 일·주·월·연·기간 (매출 관리와 같은 선택기)
  const [meal, setMeal] = useState<Meal>("all");
  const [view, setView] = useState<"grid" | "map">("grid");   // [P8-b-2a] 그리드 뷰 ↔ 지도 뷰 (맨 오른쪽)
  const [data, setData] = useState<Data | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState<"sum" | "explain">("sum");   // [P8-a-20b] 그리드 뷰 안 하위 탭
  const [withEst, setWithEst] = useState(false);   // [P8-a-22]
  // [P8-b-2a] 분석 가능 범위로 자름: 비용 신뢰 시작일 ~ 비용 배분 저장된 마지막 날(오늘 − COST_LAG_DAYS)
  const qf = period.from < ANALYSIS_START ? ANALYSIS_START : period.from;
  const qt = period.to > last ? last : period.to;
  const empty = qf > qt;

  useEffect(() => {
    if (!canView || empty) return;
    let alive = true;
    setLoading(true);
    setError("");
    (async () => {
      try {
        // [P8-b-2j-1] 5개 동시 요청 — 서버는 같은 원천 계산(_load)을 한 번만 하고 나눠 씀 (전 = 2단계 대기)
        const [ov, ex, mg, ac, rg] = await Promise.all([api.getOverview(qf, qt, meal), api.getExplain(qf, qt).catch(() => null),
          api.getBreakdown("manager", qf, qt, meal), api.getBreakdown("account", qf, qt, meal), api.getBreakdown("region", qf, qt, meal)]);
        if (alive) setData({ ov, mgr: mg.rows, acc: ac.rows, reg: rg.rows, ex });
      } catch (e) {
        if (alive) { setData(null); setError(errText(e)); }
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [qf, qt, meal, empty, canView]);


  return (
    <PageLayout
      title="매출·비용 분석"
      right={canView && (
        <div className="row-gap">
          {view === "grid" && (
            <div className="seg" role="group" aria-label="화면">
              <button type="button" className={page === "sum" ? "on" : undefined} onClick={() => setPage("sum")}>요약</button>
              <button type="button" className={page === "explain" ? "on" : undefined} onClick={() => setPage("explain")}>산출 상세</button>
            </div>
          )}
          <div className="seg">
            {MEALS.map(([m, l]) => <button key={m} type="button" className={meal === m ? "on" : undefined} onClick={() => setMeal(m)}>{l}</button>)}
          </div>
          <div className="seg" title="유류비 추정(마감 후 미추적)·예상(마감 전) — 전체 식사 탭">
            <button type="button" className={!withEst ? "on" : undefined} onClick={() => setWithEst(false)}>기록 기준</button>
            <button type="button" className={withEst ? "on" : undefined} disabled={meal !== "all"} onClick={() => setWithEst(true)}>추정·예상 포함</button>
          </div>
          <PeriodPicker value={period} onChange={setPeriod} maxDays={MAX_DAYS} />
          {/* [P8-b-2a] 보기 전환 = 맨 오른쪽 */}
          <div className="seg seg-r" role="group" aria-label="보기">
            <button type="button" className={view === "grid" ? "on" : undefined} onClick={() => setView("grid")}>그리드 뷰</button>
            <button type="button" className={view === "map" ? "on" : undefined} onClick={() => setView("map")}>지도 뷰</button>
          </div>
        </div>
      )}
    >
      {!canView ? (
        <Panel><p className="muted">매출·비용 분석을 볼 권한이 없습니다. 필요하면 시스템 관리자에게 요청하세요.</p></Panel>
      ) : (
        <>
          {error && <div className="mt"><ErrorBox message={error} /></div>}
          {loading && <Spinner label="분석 계산 중…" />}
          {empty && <Panel><p className="muted">선택한 기간({period.from} ~ {period.to})은 분석 범위 밖입니다. 분석은 {ANALYSIS_START} ~ {last}(어제까지 · 비용 배분은 매일 새벽 2시 저장)까지 볼 수 있습니다.</p></Panel>}
          {!empty && (qf !== period.from || qt !== period.to) && <p className="small muted mt">분석 범위로 자름: {qf} ~ {qt} (선택 {period.from} ~ {period.to})</p>}
          {!loading && data && !empty && <PeriodNotice ex={data.ex} from={qf} to={qt} />}
          {!loading && data && !empty && view === "map" && <AnalysisMap from={qf} to={qt} meal={meal} est={withEst && meal === "all"} bs={data.ov.basis ?? null} />}
          {!loading && data && !empty && view === "grid" && (page === "sum" ? <Body d={data} meal={meal} withEst={withEst} />
            : data.ex ? <AnalysisExplain ex={data.ex} /> : <ErrorBox message="산출 상세를 불러오지 못했습니다. 다시 조회해 주세요." />)}
        </>
      )}
    </PageLayout>
  );
}
