import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import { useCan } from "@/layouts/perm";
import * as api from "@/api/logistics";
import type { CostKey, CostRow, CostView } from "@/api/logistics";
import CostMixPanel from "./CostMix";   // [P8-a-18] 물류비 구성 추이·비중
import { daysIncl, errText } from "@/lib/form";
import { monthRange, num, todayKst, won } from "@/lib/format";

/* S3-P2a 물류비 — 매출(부가세 제외) 대비 인건비·인센티브·차량비·유류비. 지급 금액 아님 */
type Mode = "month" | "range";
const WD = ["일", "월", "화", "수", "목", "금", "토"];
const MAX_DAYS = 366;

const COLUMNS = [
  { label: "순매출", num: true },
  { label: "취소 손실", num: true },  
  ...api.COST_COLS.map(([, label]) => ({ label, num: true })),
  { label: "유류비 예상 추가", num: true },
  { label: "유류비 추정", num: true },
  { label: "물류비 합계", num: true },
  { label: "이익", num: true },
  { label: "비용률", num: true },
  { label: "주행 km", num: true },
  { label: "주행 시간", num: true },  
  { label: "NCP 예상 유류비", num: true },
  { label: "오피넷 기준", num: true },
];

const ratio = (r: CostRow) => (r.cost_ratio == null ? "-" : `${r.cost_ratio}%`);
const hm = (min?: number) => (min ? `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}` : "-");   // 분 → 시:분

function Cells({ r }: { r: CostRow }) {
  return (
    <>
      <td className="num">{num(r.net_revenue)}</td>
      <td className="num">{r.cancel_loss ? <span className="neg">−{num(r.cancel_loss)}</span> : "-"}</td>
      {api.COST_COLS.map(([k]) => <td key={k} className="num">{num(r[k])}</td>)}
      <td className="num muted">{r.fuel_plan ? num(r.fuel_plan) : "-"}</td>
      <td className="num muted">{r.fuel_proxy ? num(r.fuel_proxy) : "-"}</td>
      <td className="num"><b>{num(r.cost_total)}</b></td>
      <td className="num">{num(r.profit)}</td>
      <td className="num">{ratio(r)}</td>
      <td className="num muted">{r.route_km ? r.route_km.toLocaleString("ko-KR") : "-"}</td>
      <td className="num muted">{hm(r.route_min)}</td>      
      <td className="num muted">{r.ncp_fuel ? num(r.ncp_fuel) : "-"}</td>
      <td className="num muted">{r.calc_fuel ? num(r.calc_fuel) : "-"}</td>
    </>
  );
}

/* [P8-0b-6] 기록 기준 ↔ 예상·추정 포함 (화면 계산만 · 저장값·분석 숫자 그대로)
 * 기록 기준 = 오늘까지 입력된 기록 (근무 기록 없는 지난 날 인건비 예상·미마감 주유 기록 포함), 오늘 이후 날짜 몫 제외
 * 예상·추정 포함 = 오늘 이후 날짜 몫 + 유류비 예상 추가(마감 전) + 유류비 추정(마감 후 추적 안 됨)
 *                 순매출 = 남은 영업일을 지금까지 영업일당 순매출로 채운 예상 (이익·비용률도 그 기준) */
type EstMode = "rec" | "all";
type PlanInfo = { k: number; pastOpen: number; futOpen: number; rev: number; revPlan: number };
type Pair = { rec: CostView; all: CostView; plan: PlanInfo };
const pctOf = (c: number, r: number) => (r > 0 ? Math.round((c * 1000) / r) / 10 : null);

function adjRow<T extends CostRow>(r: T, mode: EstMode, k: number, futureDay: boolean): T {
  const base: CostRow = r;
  const patch: Partial<Record<CostKey, number>> = {};
  let cost = base.cost_total;
  let rev = base.net_revenue;
  if (mode === "rec") {
    for (const [key] of api.COST_COLS) {
      const v = futureDay ? base[key] : (base.future?.[key] ?? 0);
      if (v) { patch[key] = base[key] - v; cost -= v; }
    }
  } else {
    cost += (base.fuel_plan || 0) + (base.fuel_proxy || 0);
    rev = Math.round(rev * k);
  }
  return { ...r, ...patch, net_revenue: rev, cost_total: cost, profit: rev - cost, cost_ratio: pctOf(cost, rev) };
}

function adjustView(v: CostView): Pair {
  let pastOpen = 0, futOpen = 0, rev = 0;
  for (const d of v.by_day) {
    const open = d.open !== false;
    if (d.date > v.today) { if (open) futOpen += 1; } else { rev += d.net_revenue; if (open) pastOpen += 1; }
  }
  const revPlan = pastOpen > 0 ? rev + Math.round((rev / pastOpen) * futOpen) : rev;
  const plan = { k: rev > 0 ? revPlan / rev : 1, pastOpen, futOpen, rev, revPlan };
  const make = (mode: EstMode): CostView => ({
    ...v,
    accounts: v.accounts.map((a) => adjRow(a, mode, plan.k, false)),
    by_day: v.by_day.map((d) => adjRow(d, mode, 1, d.date > v.today)),
    totals: adjRow(v.totals, mode, plan.k, false),
  });
  return { rec: make("rec"), all: make("all"), plan };
}

function EstBasis({ pair, mode }: { pair: Pair; mode: EstMode }) {
  const r = pair.rec.totals;
  const a = pair.all.totals;
  const p = pair.plan;
  const fut = api.COST_COLS.reduce((s, [k]) => s + (a.future?.[k] ?? 0), 0);
  const rows: Array<[string, string, number, boolean]> = [
    ["인건비 예상 (근무 기록 없는 지난 날)", "근무 기록이 없는 날 = 월급 영업일 몫·시급 계약 시간 (연장 예상 포함)", r.labor_est + r.ot_expected, true],
    ["유류비 미마감 기록", "마감 전 달에 지금까지 입력한 주유 기록 (마감하면 확정)", r.fuel_est, true],
    ["오늘 이후 날짜 몫", "월급 영업일 몫·계약 시간 기준 (오늘 이후, 매출 없음)", fut, false],
    ["유류비 예상 추가 (마감 전 달)", "차량별 한 달 예상 − 입력한 주유 기록 (0 미만 = 0) · 한 달 예상 = 지금까지 운행일 NAVER 유류비 + 남은 영업일 × 지금까지 운행 비율 × 운행일 하루 평균 (전기차 = 거리 ÷ 전비 × 충전 단가)", a.fuel_plan || 0, false],
    ["유류비 추정 (마감 후 추적 안 됨)", "마감된 달에 주유 기록이 없는 회사 차량의 운행일 경로 × NAVER 유류비 (전기차 = 회사 충전 시설 이용으로 보고 충전 단가) · 경로 없는 운행일 = 그 차 하루 평균", a.fuel_proxy || 0, false],
    ["순매출 예상", `남은 영업일 ${p.futOpen}일 × 지금까지 영업일당 순매출 (영업일 ${p.pastOpen}일 평균) · 이익·비용률 예상에만`, p.revPlan - p.rev, false],
  ];
  return (
    <Panel title="예상·추정 기준" desc={mode === "rec" ? "지금 보기 = 기록 기준 · 아래 '제외' 항목이 빠져 있음" : "지금 보기 = 예상·추정 포함 · 물류비 합계·분석 화면 숫자는 기록 기준 그대로"}>
      <DataTable columns={[{ label: "항목" }, { label: "기준" }, { label: "금액", num: true }, { label: "기록 기준" }, { label: "예상·추정 포함" }]}>
        {rows.map(([nm, basis, amt, inRec]) => (
          <tr key={nm}>
            <td>{nm}</td>
            <td className="small muted">{basis}</td>
            <td className="num">{amt ? num(amt) : "-"}</td>
            <td>{inRec ? <Chip tone="neutral">포함</Chip> : <Chip tone="caution">제외</Chip>}</td>
            <td><Chip tone="neutral">포함</Chip></td>
          </tr>
        ))}
      </DataTable>
      <p className="small muted">
        물류비 {won(r.cost_total)} → {won(a.cost_total)} · 비용률 {r.cost_ratio ?? "-"}% → {a.cost_ratio ?? "-"}% (예상 순매출 기준)
        · 차량별 근거 = 확인 사항의 '유류비 예상/추정' 줄 · 계정 칩 = 회사 충전 추정·주유 기록 없음 추정·유류비 예상·자차·차량 미판정
      </p>
    </Panel>
  );
}

/* [S3-P2e · P8-0b-6] 유류비 카드 = 기록(마감 + 미마감) · 포함 보기면 예상·추정 따로 */
function fuelCard(view: CostView, all: boolean) {
  const t = view.totals;
  const rec = t.fuel + t.fuel_est;
  const plus = all ? (t.fuel_plan || 0) + (t.fuel_proxy || 0) : 0;
  const parts = [t.fuel ? `마감 ${won(t.fuel)}` : "", t.fuel_est ? `미마감 기록 ${won(t.fuel_est)}` : "",
    all && t.fuel_plan ? `예상 추가 ${won(t.fuel_plan)}` : "", all && t.fuel_proxy ? `추정 ${won(t.fuel_proxy)}` : ""].filter(Boolean).join(" · ");
  return { title: all ? "유류비 (예상·추정 포함)" : "유류비 (기록)", value: rec + plus,
    sub: `${parts || "기록 없음"} · 참고 NCP ${won(t.ncp_fuel)}` };
}

function Body({ pair, mode, showDays, onShowDays }: { pair: Pair; mode: EstMode; showDays: boolean; onShowDays: (v: boolean) => void }) {
  const view = pair[mode];
  const t = view.totals;
  const all = mode === "all";
  const est = t.labor_est + t.ot_expected + t.fuel_est;
  const fc = fuelCard(view, all);
  return (
    <>
      <section className="stat-grid mt">
        <Card title={all ? "순매출 (예상)" : "순매출"} sub={all ? `남은 영업일 ${pair.plan.futOpen}일 예상 포함` : t.cancel_loss ? `부가세 제외 · 배송 취소 −${won(t.cancel_loss)} 반영` : "부가세 제외"}>{won(t.net_revenue)}</Card>
        <Card title={all ? "물류비 (예상·추정 포함)" : "물류비 (기록 기준)"} sub={all ? `기록 기준 ${won(pair.rec.totals.cost_total)}` : est ? `기록 없는 날 인건비 예상·미마감 유류비 ${won(est)} 포함` : "확정"}>{won(t.cost_total)}</Card>
        <Card title={all ? "이익 (예상)" : "이익"} sub="순매출 − 물류비">{won(t.profit)}</Card>
        <Card title={all ? "비용률 (예상)" : "비용률"} sub="물류비 ÷ 순매출">{ratio(t)}</Card>
        <Card title={fc.title} sub={fc.sub}>{won(fc.value)}</Card>
        <Card title="기간" sub={`${view.from} ~ ${view.to}`}>{`${view.days}일 · 영업 ${view.open_days}일`}</Card>
      </section>

      <CostMixPanel view={view} withEst={mode === "all"} />
      <EstBasis pair={pair} mode={mode} />

      {view.issues.length > 0 && (
        <Panel title="확인 사항">
          {view.issues.map((i, n) => (
            <p key={n} className="small">
              <Chip tone={i.level === "warn" ? "caution" : "neutral"}>{i.level === "warn" ? "확인" : "안내"}</Chip> {i.msg}
              {i.link && <Link to={i.link.to} className="issue-link">{i.link.label} →</Link>}              
            </p>
          ))}
        </Panel>
      )}

      <Panel
        title="계정별"
        desc="단위 원. 매출은 부가세 제외, 비용은 실제 부담액(부가세 공제 차량만 공급가액). 정규직 월급은 영업일(일요일·공휴일 제외)로 나눕니다. 유류비는 차량별 한 달 금액을 그 차가 실제 운행한 날(경로 또는 배송이 있는 날, 요일·공휴일 무관)의 주행거리 비중으로 나누고, 경로 기록이 없는 운행일은 그 차의 평소 하루 거리(중앙값)로 계산합니다. 차량 기간 비용은 영업일로 나눈 뒤 운행하지 않은 날의 몫을 같은 달 그 차의 운행일로 옮깁니다. 하루 금액은 그날 그 차로 실제 운행한 계정이 똑같이 나눕니다. '예상' 칸은 근무 기록이 없거나 유류비 마감 전인 금액입니다. '유류비 예상 추가'(마감 전 달)·'유류비 추정'(마감 후 주유 기록 없는 회사 차량)은 물류비 합계와 따로 관리하는 참고 칸이며, 위 '예상·추정 포함'에서만 더해집니다 (기준은 '예상·추정 기준' 표). 자차는 유류비가 인건비에 포함돼 추정하지 않습니다. 부가세 칸은 계약에 부가세 적용인 인력의 인건비+인센티브+특수 수당 × 10%로, 근무표 총지급액과 같은 기준입니다(연장 예상 제외). 맨 오른쪽 4칸(주행 km·주행 시간·NCP 예상 유류비·오피넷 기준)은 지도에 저장된 실제 경로 기준 참고값으로 물류비 합계에 넣지 않습니다. 주행 시간은 NAVER 예상 운전 시간(정차 시간 제외). NCP 예상 유류비는 차량 연비(없으면 NAVER 기본 14km/L), 오피넷 기준은 주행거리 ÷ 차량 연비 × 그날 오피넷 단가이며, 둘 다 연비를 넣거나 바꾸면 지난 날짜도 새 연비로 다시 계산됩니다."
      >
        {view.accounts.length === 0 ? (
          <p className="muted">이 기간에 매출·비용이 없습니다.</p>
        ) : (
          <DataTable columns={[{ label: "계정" }, ...COLUMNS]}>
            {view.accounts.map((a) => (
              <tr key={a.manager_id ?? "none"}>
                <td>{a.manager_name}{(a.fuel_tags || []).map((x) => <span key={x}> <Chip tone={x.includes("없음") || x.includes("미판정") ? "caution" : "neutral"}>{x}</Chip></span>)}</td>
                <Cells r={a} />
              </tr>
            ))}
            <tr className="sum">
              <td>합계</td>
              <Cells r={t} />
            </tr>
          </DataTable>
        )}
      </Panel>

      <Panel
        title="일자별"
        desc="회색 = 휴무일(일요일·공휴일·지정 휴무). 휴무일에 매출이나 비용이 있으면 ‘휴무 운행’으로 표시합니다 (특수 배송 등). 유류비·차량비는 요일과 관계없이 실제 운행(경로·배송)한 날에 들어갑니다. 예상 표시 = 오늘 이후 날짜 (월급 몫·계약 시간 기준 예상 금액, 매출 없음)."
        right={
          <label className="check">
            <input type="checkbox" checked={showDays} onChange={(e) => onShowDays(e.target.checked)} />
            펼치기
          </label>
        }
      >
        {showDays ? (
          <DataTable columns={[{ label: "일자" }, ...COLUMNS]}>
            {view.by_day.map((d) => {
              const w = WD[new Date(`${d.date}T00:00:00`).getDay()];
              const off = d.open === undefined ? w === "일" : !d.open;   // [P8-0b-5a] 공휴일·지정 휴무도 회색
              const ran = off && (d.net_revenue > 0 || d.cost_total > 0);
              return (
                <tr key={d.date} className={off ? "off" : undefined}>
                  <td>
                    {d.date.slice(5)} ({w})
                    {d.day_note && <span className="muted small"> {d.day_note}{off ? "" : " · 영업"}</span>}
                    {ran && <> <Chip tone="caution">휴무 운행</Chip></>}
                    {d.date > view.today && <> <Chip tone="neutral">예상</Chip></>}
                  </td>
                  <Cells r={d} />
                </tr>
              );
            })}
            <tr className="sum">
              <td>합계</td>
              <Cells r={t} />
            </tr>
          </DataTable>
        ) : (
          <p className="muted small">펼치기를 누르면 날짜별 매출·비용을 봅니다 ({view.days}일).</p>
        )}
      </Panel>
    </>
  );
}

export default function LogisticsPage() {
  const canView = useCan("logistics", "R");     // 조회 = GET /logistics (R)
  const canExport = useCan("logistics", "C");   // 엑셀 내보내기 = GET /logistics/export (C)
  const thisMonth = todayKst().slice(0, 7);
  const [mode, setMode] = useState<Mode>("month");
  const [month, setMonth] = useState(thisMonth);
  const [from, setFrom] = useState(monthRange(thisMonth)[0]);
  const [to, setTo] = useState(todayKst());
  const [range, setRange] = useState<[string, string]>(() => monthRange(thisMonth));
  const [tick, setTick] = useState(0);
  const [view, setView] = useState<CostView | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showDays, setShowDays] = useState(false);
  const [estMode, setEstMode] = useState<EstMode>("rec");   // [P8-0b-6] 기록 기준 ↔ 예상·추정 포함
  const pair = useMemo(() => (view ? adjustView(view) : null), [view]);

  const [qf, qt] = mode === "month" ? monthRange(month) : range;

  useEffect(() => {
    if (!canView) return;
    let alive = true;
    setLoading(true);
    setError("");
    api.getCostView(qf, qt)
      .then((v) => { if (alive) setView(v); })
      .catch((e) => { if (alive) { setView(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [qf, qt, tick, canView]);

  function applyRange() {
    if (!from || !to || to < from) return setError("종료일이 시작일보다 빠릅니다");
    if (daysIncl(from, to) > MAX_DAYS) return setError(`조회 기간은 ${MAX_DAYS}일 이내로 지정하세요`);
    setRange([from, to]);
    setTick((n) => n + 1);
  }

  async function exportXlsx() {
    setBusy(true);
    setError("");
    try { await api.exportCostView(qf, qt); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  const segBtn = (m: Mode, label: string) => (
    <button type="button" className={mode === m ? "on" : undefined} onClick={() => setMode(m)}>{label}</button>
  );

  return (
    <PageLayout
      title="물류비"
      right={
        canView && (
          <div className="row-gap">
            <div className="seg">{segBtn("month", "월")}{segBtn("range", "기간")}</div>
            <div className="seg" role="group" aria-label="보기">
              <button type="button" className={estMode === "rec" ? "on" : undefined} onClick={() => setEstMode("rec")}>기록 기준</button>
              <button type="button" className={estMode === "all" ? "on" : undefined} onClick={() => setEstMode("all")}>예상·추정 포함</button>
            </div>
            {mode === "month" ? (
              <input type="month" className="input input-sm" value={month}
                onChange={(e) => e.target.value && setMonth(e.target.value)} />
            ) : (
              <>
                <input type="date" className="input input-sm" value={from} onChange={(e) => setFrom(e.target.value)} />
                <span className="muted">~</span>
                <input type="date" className="input input-sm" value={to} onChange={(e) => setTo(e.target.value)} />
                <Button size="sm" onClick={applyRange}>조회</Button>
              </>
            )}
            {canExport && <Button size="sm" disabled={!view || busy || loading} onClick={exportXlsx}>엑셀 내보내기</Button>}
          </div>
        )
      }
    >
      {!canView ? (
        <Panel><p className="muted">물류비를 볼 권한이 없습니다. 필요하면 시스템 관리자에게 요청하세요.</p></Panel>
      ) : (
        <>
          {error && <div className="mt"><ErrorBox message={error} /></div>}
          {loading && <Spinner label="물류비 계산 중… (1년 조회는 처음 20초 정도 걸립니다)" />}
          {!loading && pair && <Body pair={pair} mode={estMode} showDays={showDays} onShowDays={setShowDays} />}
        </>
      )}
    </PageLayout>
  );
}
