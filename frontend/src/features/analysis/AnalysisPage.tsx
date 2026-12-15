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

/* [P8-a-2] 매출·비용 분석 — 원천 /analysis/overview·breakdown (P8-a-1). 비용은 그저께까지 확정분만
 * [P8-a-3] 용어 직접비/간접비 · 정렬 방향 · 고객사 행 펼치기(비용 근거) */
type Mode = "month" | "range";
type Dir = "desc" | "asc";
type SortKey = "net_revenue" | "cost" | "cost_rate" | "contribution" | "stops" | "cost_per_stop";
type Cellish = Pick<RankRow, "net_revenue" | "stops" | "stop_cost" | "extra_cost" | "cost" | "contribution" | "cost_rate" | "cost_per_stop">;

const MAX_DAYS = 366;
const TOP_N = 30;
const FIRST_MONTH = "2026-09";                        // analysis_calc.ANALYSIS_FROM
const COST_LAG_DAYS = 2;                              // analysis_calc.COST_LAG_DAYS
const WD = ["월", "화", "수", "목", "금", "토", "일"];   // 서버 weekday: 월=0
const MEALS: Array<[Meal, string]> = [["all", "전체"], ["lunch", "중식"], ["dinner", "석식"]];
const SORTS: Array<[SortKey, string]> = [
  ["net_revenue", "순매출"], ["cost", "물류비"], ["cost_rate", "물류비율"], ["contribution", "공헌이익"],
  ["stops", "배송 건"], ["cost_per_stop", "건당 직접비"],
];
const TERMS = "직접비 = 배송지에 귀속되는 운전·처리·정차 비용. 간접비 = 특정 배송지에 귀속할 수 없는 운영 시간 비용(출발 전 준비·복귀·대기·배송 외 근무 등).";

const pct = (v: number | null | undefined) => (v == null ? "-" : `${v}%`);
const wonOr = (v: number | null | undefined) => (v == null ? "-" : won(v));
const numOr = (v: number | null | undefined) => (v == null ? "-" : num(v));
const signed = (v: number) => (v < 0 ? <span className="neg">{num(v)}</span> : num(v));
const rate = (c: number, r: number) => (r ? Math.round((c / r) * 1000) / 10 : null);

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function sumRows(rows: RankRow[]): Cellish {
  const s = rows.reduce((a, r) => ({
    net_revenue: a.net_revenue + r.net_revenue, stops: a.stops + r.stops, stop_cost: a.stop_cost + r.stop_cost,
    extra_cost: a.extra_cost + r.extra_cost, cost: a.cost + r.cost,
  }), { net_revenue: 0, stops: 0, stop_cost: 0, extra_cost: 0, cost: 0 });
  return { ...s, contribution: s.net_revenue - s.cost, cost_rate: rate(s.cost, s.net_revenue),
    cost_per_stop: s.stops ? Math.round(s.stop_cost / s.stops) : null };
}

function notesOf(ov: Overview): string[] {
  const out = [...ov.meta.notes];
  const p = ov.meta.pending;
  if (typeof p === "number" && p > 0) out.push(`매출 스냅샷 ${p}일 채우는 중: 잠시 후 다시 조회하세요`);
  const f = ov.meta.failed;
  if (Array.isArray(f) && f.length) out.push(`매출 스냅샷 저장 실패 ${f.length}일`);
  return out;
}

function RankCells({ r, extras }: { r: Cellish; extras: boolean }) {
  return (
    <>
      <td className="num">{num(r.net_revenue)}</td>
      <td className="num">{num(r.stops)}</td>
      <td className="num">{num(r.stop_cost)}</td>
      {extras && <td className="num">{num(r.extra_cost)}</td>}
      {extras && <td className="num"><b>{num(r.cost)}</b></td>}
      <td className="num">{signed(r.contribution)}</td>
      <td className="num">{pct(r.cost_rate)}</td>
      <td className="num">{numOr(r.cost_per_stop)}</td>
    </>
  );
}

function RankPanel({ title, desc, nameLabel, rows, extras, detail }: {
  title: string; desc: string; nameLabel: string; rows: RankRow[]; extras: boolean;
  detail?: (r: RankRow) => ReactNode;
}) {
  const [sort, setSort] = useState<SortKey>("net_revenue");
  const [dir, setDir] = useState<Dir>("desc");
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const sorted = useMemo(() => [...rows].sort((a, b) => {
    const x = a[sort], y = b[sort];
    if (x == null || y == null) return x == null && y == null ? a.key - b.key : x == null ? 1 : -1;  // 값 없음 = 항상 아래
    return (dir === "desc" ? y - x : x - y) || a.key - b.key;
  }), [rows, sort, dir]);
  const shown = all ? sorted : sorted.slice(0, TOP_N);
  const sum = useMemo(() => sumRows(rows), [rows]);
  const cols = [
    { label: nameLabel }, { label: "순매출", num: true }, { label: "배송 건", num: true }, { label: "직접비", num: true },
    ...(extras ? [{ label: "간접비", num: true }, { label: "물류비", num: true }] : []),
    { label: "공헌이익", num: true }, { label: extras ? "물류비율" : "비용률", num: true }, { label: "건당 직접비", num: true },
  ];
  return (
    <Panel
      title={`${title} (${num(rows.length)})`}
      desc={desc}
      right={
        <div className="row-gap">
          <select className="input input-sm" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <Button size="sm" onClick={() => setDir(dir === "desc" ? "asc" : "desc")}>
            {dir === "desc" ? "높은 순 ↓" : "낮은 순 ↑"}
          </Button>
          {rows.length > TOP_N && (
            <label className="check">
              <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
              전체 보기
            </label>
          )}
        </div>
      }
    >
      {rows.length === 0 ? (
        <p className="muted">이 기간에 데이터가 없습니다.</p>
      ) : (
        <DataTable columns={cols}>
          {shown.map((r) => (
            <Fragment key={r.key}>
              <tr
                onClick={detail ? () => setOpen(open === r.key ? null : r.key) : undefined}
                style={detail ? { cursor: "pointer" } : undefined}
              >
                <td>{detail ? (open === r.key ? "▾ " : "▸ ") : ""}{r.name ?? "-"}</td>
                <RankCells r={r} extras={extras} />
              </tr>
              {detail && open === r.key && (
                <tr>
                  <td colSpan={cols.length}>{detail(r)}</td>
                </tr>
              )}
            </Fragment>
          ))}
          <tr className="sum">
            <td>합계{!all && rows.length > TOP_N ? ` (전체 ${num(rows.length)})` : ""}</td>
            <RankCells r={sum} extras={extras} />
          </tr>
        </DataTable>
      )}
    </Panel>
  );
}

function CostPanel({ ov }: { ov: Overview }) {
  const c = ov.cards;
  const base = c.stop_cost + c.extra_cost;
  const share = (v: number) => pct(rate(v, base));
  return (
    <Panel
      title="비용 구성"
      desc={`${TERMS} 간접비는 노선 순위에만 반영하고 고객사 순위에는 넣지 않습니다.`}
    >
      <DataTable columns={[{ label: "구분" }, { label: "건수", num: true }, { label: "비용", num: true }, { label: "비중", num: true }]}>
        <tr>
          <td><b>직접비</b> (배송 건, 직원식 포함)</td>
          <td className="num">{num(c.stops)}</td>
          <td className="num">{num(c.stop_cost)}</td>
          <td className="num">{share(c.stop_cost)}</td>
        </tr>
        <tr>
          <td><b>간접비</b> 합계</td>
          <td className="num">-</td>
          <td className="num">{num(c.extra_cost)}</td>
          <td className="num">{share(c.extra_cost)}</td>
        </tr>
        {ov.extras.map((e) => (
          <tr key={e.kind}>
            <td>　└ {e.label}</td>
            <td className="num">{num(e.n)}</td>
            <td className="num">{num(e.cost)}</td>
            <td className="num">{share(e.cost)}</td>
          </tr>
        ))}
        <tr className="sum">
          <td>합계</td>
          <td className="num">-</td>
          <td className="num">{num(base)}</td>
          <td className="num">{base ? "100%" : "-"}</td>
        </tr>
      </DataTable>
      {c.extra_no_meal ? (
        <p className="small muted mt">식사 미지정 간접비 {won(c.extra_no_meal)}은 식사 탭에 넣지 않습니다 (전체 탭에만 포함).</p>
      ) : null}
    </Panel>
  );
}

function DayPanels({ series }: { series: DayPoint[] }) {
  const [open, setOpen] = useState(false);
  const byWd = useMemo(() => WD.map((label, i) => {
    const ds = series.filter((d) => d.weekday === i && d.open);
    const r = ds.reduce((a, d) => a + d.net_revenue, 0);
    const c = ds.reduce((a, d) => a + d.cost, 0);
    return { label, n: ds.length, r: ds.length ? Math.round(r / ds.length) : 0,
      c: ds.length ? Math.round(c / ds.length) : 0, rate: rate(c, r) };
  }).filter((w) => w.n > 0), [series]);
  const tot = useMemo(() => {
    const r = series.reduce((a, d) => a + d.net_revenue, 0);
    const c = series.reduce((a, d) => a + d.cost, 0);
    return { r, c, rate: rate(c, r) };
  }, [series]);
  const COLS = [{ label: "순매출", num: true }, { label: "물류비", num: true }, { label: "공헌이익", num: true }, { label: "물류비율", num: true }];
  return (
    <>
      <Panel title="요일별" desc="영업일 하루 평균 (휴무일 제외).">
        <DataTable columns={[{ label: "요일" }, { label: "영업일", num: true }, ...COLS]}>
          {byWd.map((w) => (
            <tr key={w.label}>
              <td>{w.label}</td>
              <td className="num">{w.n}</td>
              <td className="num">{num(w.r)}</td>
              <td className="num">{num(w.c)}</td>
              <td className="num">{signed(w.r - w.c)}</td>
              <td className="num">{pct(w.rate)}</td>
            </tr>
          ))}
        </DataTable>
      </Panel>
      <Panel
        title="일자별"
        right={
          <label className="check">
            <input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} />
            펼치기
          </label>
        }
      >
        {open ? (
          <DataTable columns={[{ label: "일자" }, ...COLS]}>
            {series.map((d) => (
              <tr key={d.date} className={d.open ? undefined : "off"}>
                <td>{d.date.slice(5)} ({WD[d.weekday]}){d.open ? "" : " 휴무"}</td>
                <td className="num">{num(d.net_revenue)}</td>
                <td className="num">{num(d.cost)}</td>
                <td className="num">{signed(d.contribution)}</td>
                <td className="num">{pct(d.cost_rate)}</td>
              </tr>
            ))}
            <tr className="sum">
              <td>합계</td>
              <td className="num">{num(tot.r)}</td>
              <td className="num">{num(tot.c)}</td>
              <td className="num">{signed(tot.r - tot.c)}</td>
              <td className="num">{pct(tot.rate)}</td>
            </tr>
          </DataTable>
        ) : (
          <p className="muted small">펼치기를 누르면 날짜별 매출·물류비를 봅니다 ({series.length}일).</p>
        )}
      </Panel>
    </>
  );
}

type Data = { ov: Overview; mgr: RankRow[]; acc: RankRow[] };

function Body({ d, meal }: { d: Data; meal: Meal }) {
  const c = d.ov.cards;
  const mealLabel = MEALS.find(([m]) => m === meal)?.[1] ?? "";
  const costSub = meal === "all"
    ? (c.alloc_gap === 0 ? "물류비 화면과 같은 합계 · 배분 일치" : `배분 차이 ${wonOr(c.alloc_gap)}: 비용 배분 재저장 필요`)
    : `직접비 + ${mealLabel} 간접비${c.extra_no_meal ? ` · 식사 미지정 ${won(c.extra_no_meal)} 제외` : ""}`;
  const notes = notesOf(d.ov);
  const { from, to } = d.ov.meta;
  return (
    <>
      <section className="stat-grid mt">
        <Card title="순매출" sub="부가세 제외 · 매출 관리와 같은 기준">{won(c.net_revenue)}</Card>
        <Card title="물류비" sub={costSub}>{won(c.cost)}</Card>
        <Card title="물류비율" sub="물류비 ÷ 순매출">{pct(c.cost_rate)}</Card>
        <Card title="공헌이익" sub="순매출 − 물류비">{won(c.contribution)}</Card>
        <Card title="배송 건당 비용" sub={`배송 ${num(c.stops)}건 · 1식당 ${wonOr(c.cost_per_meal)}`}>{wonOr(c.cost_per_stop)}</Card>
        <Card title="직원식 비용" sub={`${num(c.internal_n)}건 · 고객사 순위에서 제외`}>{won(c.internal_cost)}</Card>
        <Card title="기간" sub={`비용 확정 ${d.ov.meta.analysis_from} 이후`}>{`${from} ~ ${to}`}</Card>
      </section>

      {notes.length > 0 && (
        <Panel title="확인 사항">
          {notes.map((n, i) => <p key={i} className="small"><Chip tone="neutral">안내</Chip> {n}</p>)}
        </Panel>
      )}

      <CostPanel ov={d.ov} />
      <RankPanel
        title="노선 순위" nameLabel="노선(계정)" rows={d.mgr} extras
        desc="물류비 = 직접비 + 간접비. 건당 직접비 = 직접비 ÷ 배송 건."
      />
      <RankPanel
        title="고객사 순위" nameLabel="고객사" rows={d.acc} extras={false}
        desc="비용 = 직접비만 (간접비·직원식 제외). 행을 누르면 산정 근거(시간 구성·표시·배송 건별)를 펼칩니다."
        detail={(r) => <AccountDetail accountId={r.key} from={from} to={to} meal={meal} />}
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
        const ov = await api.getOverview(qf, qt, meal);   // 매출 스냅샷 채우기를 1회로, 순위는 그 뒤
        const [mg, ac] = await Promise.all([
          api.getBreakdown("manager", qf, qt, meal), api.getBreakdown("account", qf, qt, meal),
        ]);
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
      right={
        canView && (
          <div className="row-gap">
            <div className="seg">
              {MEALS.map(([m, l]) => (
                <button key={m} type="button" className={meal === m ? "on" : undefined} onClick={() => setMeal(m)}>{l}</button>
              ))}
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
        )
      }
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
