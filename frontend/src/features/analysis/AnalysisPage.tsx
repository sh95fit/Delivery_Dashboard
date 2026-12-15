import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import { useCan } from "@/layouts/perm";
import * as api from "@/api/analysis";
import type { DayPoint, Meal, Overview, RankRow } from "@/api/analysis";
import { daysIncl, errText } from "@/lib/form";
import { monthRange, num, todayKst, won } from "@/lib/format";
import AccountDetail from "./AccountDetail";
import TermsPanel, { ANALYSIS_FROM_LABEL } from "./terms";

/* [P8-a-2 · P8-a-4] 매출·비용 분석 — /analysis/overview·breakdown. 용어 = terms.tsx */
type Mode = "month" | "range";
type Dir = "desc" | "asc";
type Basis = "full" | "direct";
type SortKey = "net_revenue" | "cost" | "cost_rate" | "contribution" | "stops" | "unit_total" | "unit_direct" | "dist_km" | "fuel";

const MAX_DAYS = 366;
const TOP_N = 30;
const FIRST_MONTH = "2026-09";
const COST_LAG_DAYS = 2;
const WD = ["월", "화", "수", "목", "금", "토", "일"];
const MEALS: Array<[Meal, string]> = [["all", "전체"], ["lunch", "중식"], ["dinner", "석식"]];
const SORTS: Array<[SortKey, string]> = [
  ["net_revenue", "순매출"], ["cost", "비용"], ["cost_rate", "비용률"], ["contribution", "공헌이익"],
  ["stops", "배송 건"], ["unit_total", "총 단가"], ["unit_direct", "배송 단가"], ["dist_km", "이동 km"], ["fuel", "유류비"],
];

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

function val(r: RankRow, k: SortKey, b: Basis): number | null {
  switch (k) {
    case "cost": return b === "full" ? r.cost : r.direct;
    case "cost_rate": return b === "full" ? r.cost_rate : r.cost_rate_direct;
    case "contribution": return b === "full" ? r.contribution : r.contribution_direct;
    default: return r[k];
  }
}

function sumRows(rows: RankRow[]) {
  const s = rows.reduce((a, r) => ({
    net_revenue: a.net_revenue + r.net_revenue, stops: a.stops + r.stops, direct: a.direct + r.direct,
    ops: a.ops + r.ops, exc: a.exc + r.exc, dist_m: a.dist_m + r.dist_m, drive_ms: a.drive_ms + r.drive_ms, fuel: a.fuel + r.fuel,
  }), { net_revenue: 0, stops: 0, direct: 0, ops: 0, exc: 0, dist_m: 0, drive_ms: 0, fuel: 0 });
  const cost = s.direct + s.ops + s.exc;
  return { ...s, cost, contribution: s.net_revenue - cost, cost_rate: rate(cost, s.net_revenue),
    contribution_direct: s.net_revenue - s.direct, cost_rate_direct: rate(s.direct, s.net_revenue),
    unit_total: s.stops ? Math.round(cost / s.stops) : null, unit_direct: s.stops ? Math.round(s.direct / s.stops) : null,
    dist_km: Math.round(s.dist_m / 100) / 10, drive_min: Math.round(s.drive_ms / 60000) };
}
type Sum = ReturnType<typeof sumRows>;

function Cells({ r, exc, basis }: { r: RankRow | Sum; exc: boolean; basis: Basis }) {
  const full = basis === "full";
  return (
    <>
      <td className="num">{num(r.net_revenue)}</td>
      <td className="num">{num(r.stops)}</td>
      <td className="num">{r.dist_km.toFixed(1)}</td>
      <td className="num">{hours(r.drive_min)}</td>
      <td className="num">{num(r.fuel)}</td>
      <td className="num">{num(r.direct)}</td>
      <td className="num">{num(r.ops)}</td>
      {exc && <td className="num">{num(r.exc)}</td>}
      <td className="num"><b>{num(full ? r.cost : r.direct)}</b></td>
      <td className="num">{pct(full ? r.cost_rate : r.cost_rate_direct)}</td>
      <td className="num">{signed(full ? r.contribution : r.contribution_direct)}</td>
      <td className="num">{numOr(r.unit_total)}</td>
      <td className="num">{numOr(r.unit_direct)}</td>
    </>
  );
}

function MgrDetail({ r }: { r: RankRow }) {
  return (
    <div className="small" style={{ padding: "6px 8px" }}>
      <p><b>산출</b>: 물류비 {won(r.cost)} = 직접비 {won(r.direct)} + 운영 공통비 {won(r.ops)} + 예외 비용 {won(r.exc)}</p>
      <p>총 단가 {won(r.cost)} ÷ {num(r.stops)}건 = {wonOr(r.unit_total)} · 배송 단가 {won(r.direct)} ÷ {num(r.stops)}건 = {wonOr(r.unit_direct)}
        {r.dist_km ? ` · km당 물류비 ${won(Math.round(r.cost / r.dist_km))}` : ""}</p>
      {r.internal_cost > 0 && <p>직원식 배송 부담 {won(r.internal_cost)} 포함</p>}
      {r.kinds.length > 0 && (
        <p className="mt">{r.kinds.map((k) => `${k.label}(${k.group === "ops" ? "공통" : "예외"}) ${won(k.cost)}`).join(" · ")}</p>
      )}
    </div>
  );
}

function RankPanel({ title, desc, nameLabel, rows, exc, detail, check }: {
  title: string; desc: string; nameLabel: string; rows: RankRow[]; exc: boolean;
  detail: (r: RankRow) => ReactNode; check: (s: Sum) => ReactNode;
}) {
  const [sort, setSort] = useState<SortKey>("net_revenue");
  const [dir, setDir] = useState<Dir>("desc");
  const [basis, setBasis] = useState<Basis>("full");
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const sorted = useMemo(() => [...rows].sort((a, b) => {
    const x = val(a, sort, basis), y = val(b, sort, basis);
    if (x == null || y == null) return x == null && y == null ? a.key - b.key : x == null ? 1 : -1;
    return (dir === "desc" ? y - x : x - y) || a.key - b.key;
  }), [rows, sort, dir, basis]);
  const shown = all ? sorted : sorted.slice(0, TOP_N);
  const sum = useMemo(() => sumRows(rows), [rows]);
  const full = basis === "full";
  const cols = [
    { label: nameLabel }, { label: "순매출", num: true }, { label: "배송 건", num: true }, { label: "이동 km", num: true },
    { label: "운전", num: true }, { label: "유류비", num: true }, { label: "직접비", num: true }, { label: "공통비", num: true },
    ...(exc ? [{ label: "예외 비용", num: true }] : []),
    { label: full ? "비용(포함)" : "비용(직접비)", num: true }, { label: "비용률", num: true }, { label: "공헌이익", num: true },
    { label: "총 단가", num: true }, { label: "배송 단가", num: true },
  ];
  return (
    <Panel
      title={`${title} (${num(rows.length)})`}
      desc={desc}
      right={
        <div className="row-gap">
          <div className="seg">
            <button type="button" className={full ? "on" : undefined} onClick={() => setBasis("full")}>공통비 포함</button>
            <button type="button" className={!full ? "on" : undefined} onClick={() => setBasis("direct")}>직접비만</button>
          </div>
          <select className="input input-sm" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <Button size="sm" onClick={() => setDir(dir === "desc" ? "asc" : "desc")}>{dir === "desc" ? "높은 순 ↓" : "낮은 순 ↑"}</Button>
          {rows.length > TOP_N && (
            <label className="check">
              <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
              전체 보기
            </label>
          )}
        </div>
      }
    >
      {rows.length === 0 ? <p className="muted">이 기간에 데이터가 없습니다.</p> : (
        <>
          <DataTable columns={cols}>
            {shown.map((r) => (
              <Fragment key={r.key}>
                <tr onClick={() => setOpen(open === r.key ? null : r.key)} style={{ cursor: "pointer" }}>
                  <td>{open === r.key ? "▾ " : "▸ "}{r.name ?? "-"}</td>
                  <Cells r={r} exc={exc} basis={basis} />
                </tr>
                {open === r.key && <tr><td colSpan={cols.length}>{detail(r)}</td></tr>}
              </Fragment>
            ))}
            <tr className="sum">
              <td>합계{!all && rows.length > TOP_N ? ` (전체 ${num(rows.length)})` : ""}</td>
              <Cells r={sum} exc={exc} basis={basis} />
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
  const group = (g: "ops" | "exc") => ov.kinds.filter((k) => k.group === g);
  const KIND_DESC: Record<string, string> = {
    prep: "출근 ~ 첫 출발(역산)", return: "마지막 배송지 → 출발지 복귀 운전", after_return: "복귀 도착 ~ 퇴근",
    wait: "중식·석식 회차 사이", off_route: "월급제 하루 8시간 중 운행으로 설명 안 되는 시간", ride_along: "동승자 인건비",
    after_off: "현장 퇴근 후 기록 (비용 0)", long_gap: "배송 사이 추가 소요 30분 초과분", no_delivery: "배송 건 없는 날의 비용",
    unassigned: "계정이 지정되지 않은 비용",
  };
  const kindRows = (g: "ops" | "exc") => group(g).map((k) => (
    <tr key={k.kind}>
      <td>　└ {k.label}</td>
      <td className="num">{k.n ? num(k.n) : "-"}</td>
      <td className="num">{k.ms ? hours(k.ms / 60000) : "-"}</td>
      <td className="num">{num(k.cost)}</td>
      <td className="num">{share(k.cost)}</td>
      <td className="small">{KIND_DESC[k.kind] ?? ""}</td>
    </tr>
  ));
  return (
    <Panel title="비용 구성" desc="물류비 = 배송 직접비 + 운영 공통비 + 예외 비용. 식사 탭의 공통비는 그 식사 배송 건에 나눈 몫.">
      <DataTable columns={[{ label: "구분" }, { label: "건수", num: true }, { label: "시간", num: true }, { label: "비용", num: true },
        { label: "비중", num: true }, { label: "설명" }]}>
        <tr><td><b>배송 직접비</b></td><td className="num">{num(c.stops)}</td><td className="num">{hours(c.drive_min)} 운전</td>
          <td className="num">{num(c.direct)}</td><td className="num">{share(c.direct)}</td><td className="small">배송 건별 운전·처리·추가 소요·진입 (직원식 포함)</td></tr>
        <tr><td><b>운영 공통비</b></td><td className="num">-</td><td className="num">-</td><td className="num">{num(c.ops)}</td>
          <td className="num">{share(c.ops)}</td><td className="small">고객사 단가 '공통비 포함'에 직접비 비중대로 반영</td></tr>
        {kindRows("ops")}
        <tr><td><b>예외 비용</b></td><td className="num">-</td><td className="num">-</td><td className="num">{num(c.exc)}</td>
          <td className="num">{share(c.exc)}</td><td className="small">특이 케이스, 고객사 단가에서 제외</td></tr>
        {kindRows("exc")}
        <tr className="sum"><td>합계</td><td className="num">-</td><td className="num">-</td><td className="num">{num(base)}</td>
          <td className="num">{base ? "100%" : "-"}</td><td /></tr>
      </DataTable>
      {c.no_meal ? <p className="small muted mt">식사를 구분할 수 없는 비용 {won(c.no_meal)}은 식사 탭에 없고 전체 탭에만 포함됩니다.</p> : null}
      {c.ops_unalloc ? <p className="small muted">배송 건이 없는 노선의 공통비 {won(c.ops_unalloc)}은 고객사에 나눌 수 없어 노선 합계에만 있습니다.</p> : null}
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

type Data = { ov: Overview; mgr: RankRow[]; acc: RankRow[] };

function Body({ d, meal }: { d: Data; meal: Meal }) {
  const c = d.ov.cards;
  const { from, to, analysis_from } = d.ov.meta;
  const notes = [...d.ov.meta.notes];
  if (typeof d.ov.meta.pending === "number" && d.ov.meta.pending > 0) notes.push(`매출 스냅샷 ${d.ov.meta.pending}일 채우는 중: 잠시 후 다시 조회하세요`);
  const gap = meal === "all" ? (c.alloc_gap === 0 ? "배분 일치" : `배분 차이 ${wonOr(c.alloc_gap)}`) : "식사 몫";
  return (
    <>
      <TermsPanel from={analysis_from} />
      <section className="stat-grid mt">
        <Card title="순매출" sub="부가세 제외 · 매출 관리와 같은 기준">{won(c.net_revenue)}</Card>
        <Card title="물류비" sub={`직접비 ${won(c.direct)} + 공통비 ${won(c.ops)} + 예외 ${won(c.exc)} · ${gap}`}>{won(c.cost)}</Card>
        <Card title="물류비율" sub={`직접비만 ${pct(c.direct_rate)}`}>{pct(c.cost_rate)}</Card>
        <Card title="공헌이익" sub={`순매출 − 물류비 · 직접비만 기준 ${won(c.contribution_direct)}`}>{won(c.contribution)}</Card>
        <Card title="배송 건당 비용 (총 단가)" sub={`정상 ${wonOr(c.unit_normal)} (예외 제외) · 배송 ${wonOr(c.unit_direct)} (직접비만) · ${num(c.stops)}건 · 1식 ${wonOr(c.cost_per_meal)}`}>{wonOr(c.unit_total)}</Card>
        <Card title="이동·유류" sub={`운전 ${hours(c.drive_min)} · 유류비 ${won(c.fuel)} · km당 물류비 ${wonOr(c.cost_per_km)}`}>{`${num(Math.round(c.dist_km))}km`}</Card>
        <Card title="직원식 비용" sub={`${num(c.internal_n)}건 · 공통비 몫 포함 · 고객사 순위 제외`}>{won(c.internal_cost)}</Card>
        <Card title="기간" sub={ANALYSIS_FROM_LABEL(analysis_from)}>{`${from} ~ ${to}`}</Card>
      </section>
      {notes.length > 0 && (
        <Panel title="확인 사항">{notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}</Panel>
      )}
      <CostPanel ov={d.ov} />
      <RankPanel
        title="노선 순위" nameLabel="노선(계정)" rows={d.mgr} exc
        desc="비용(포함) = 직접비 + 공통비 + 예외 비용. 행을 누르면 산출식과 공통비·예외 항목을 봅니다."
        detail={(r) => <MgrDetail r={r} />}
        check={(s) => `검산: 노선 합계 ${won(s.cost)} ${meal === "all" ? (s.cost === c.cost ? "= 물류비 카드 (일치)" : `≠ 물류비 카드 ${won(c.cost)}`) : "(식사 탭)"}`}
      />
      <RankPanel
        title="고객사 순위" nameLabel="고객사" rows={d.acc} exc={false}
        desc="비용(포함) = 직접비 + 운영 공통비 몫, 예외 비용·직원식 제외. 행을 누르면 배송 건별 산출 근거, 배송 건을 누르면 기준 단가와 산출식."
        detail={(r) => <AccountDetail accountId={r.key} from={from} to={to} meal={meal} />}
        check={(s) => `검산: 고객사 ${won(s.cost)} + 직원식 ${won(c.internal_cost)} + 예외 ${won(c.exc)} + 배분 불가 공통비 ${won(c.ops_unalloc)}${c.no_meal ? ` + 식사 구분 불가 ${won(c.no_meal)}` : ""} = ${won(s.cost + c.internal_cost + c.exc + c.ops_unalloc)} (물류비 ${won(c.cost)})`}
      />
      <DayPanels series={d.ov.series} />
    </>
  );
}

export default function AnalysisPage() {
  const canView = useCan("analysis", "R");
  const last = addDays(todayKst(), -COST_LAG_DAYS);
  const lastMonth = last.slice(0, 7);
  const [mode, setMode] = useState<Mode>("month");
  const [month, setMonth] = useState(lastMonth);
  const [meal, setMeal] = useState<Meal>("all");
  const [from, setFrom] = useState(monthRange(lastMonth)[0]);
  const [to, setTo] = useState(last);
  const [range, setRange] = useState<[string, string]>(() => [monthRange(lastMonth)[0], last]);
  const [tick, setTick] = useState(0);
  const [data, setData] = useState<Data | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [qf, qt] = mode === "month" ? monthRange(month) : range;

  useEffect(() => {
    if (!canView) return;
    let alive = true;
    setLoading(true);
    setError("");
    (async () => {
      try {
        const ov = await api.getOverview(qf, qt, meal);
        const [mg, ac] = await Promise.all([api.getBreakdown("manager", qf, qt, meal), api.getBreakdown("account", qf, qt, meal)]);
        if (alive) setData({ ov, mgr: mg.rows, acc: ac.rows });
      } catch (e) {
        if (alive) { setData(null); setError(errText(e)); }
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [qf, qt, meal, tick, canView]);

  function applyRange() {
    if (!from || !to || to < from) return setError("종료일이 시작일보다 빠릅니다");
    if (daysIncl(from, to) > MAX_DAYS) return setError(`조회 기간은 ${MAX_DAYS}일 이내로 지정하세요`);
    setRange([from, to]);
    setTick((n) => n + 1);
  }
  const segBtn = (m: Mode, label: string) => (
    <button type="button" className={mode === m ? "on" : undefined} onClick={() => setMode(m)}>{label}</button>
  );

  return (
    <PageLayout
      title="매출·비용 분석"
      right={canView && (
        <div className="row-gap">
          <div className="seg">
            {MEALS.map(([m, l]) => <button key={m} type="button" className={meal === m ? "on" : undefined} onClick={() => setMeal(m)}>{l}</button>)}
          </div>
          <div className="seg">{segBtn("month", "월")}{segBtn("range", "기간")}</div>
          {mode === "month" ? (
            <input type="month" className="input input-sm" value={month} min={FIRST_MONTH} max={lastMonth}
              onChange={(e) => e.target.value && setMonth(e.target.value)} />
          ) : (
            <>
              <input type="date" className="input input-sm" value={from} onChange={(e) => setFrom(e.target.value)} />
              <span className="muted">~</span>
              <input type="date" className="input input-sm" value={to} max={last} onChange={(e) => setTo(e.target.value)} />
              <Button size="sm" onClick={applyRange}>조회</Button>
            </>
          )}
        </div>
      )}
    >
      {!canView ? (
        <Panel><p className="muted">매출·비용 분석을 볼 권한이 없습니다. 필요하면 시스템 관리자에게 요청하세요.</p></Panel>
      ) : (
        <>
          {error && <div className="mt"><ErrorBox message={error} /></div>}
          {loading && <Spinner label="분석 계산 중…" />}
          {!loading && data && <Body d={data} meal={meal} />}
        </>
      )}
    </PageLayout>
  );
}
