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
import CostExplainView from "./CostExplain";   // [P8-0b-10] 산출 상세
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

/* [P8-0b-7] 보기 3가지 — 화면 계산만 (물류비 합계·저장값·매출-비용 분석 숫자는 기록 기준 그대로)
 * 기록 기준 = 오늘까지 입력된 금액 · 순매출 = 오늘까지 실제 (오늘 이후 날짜 몫·접수 주문 제외)
 * 추정 포함 = 기록 기준 + 마감된 달의 추적 안 된 유류비(fuel_proxy) · 순매출은 실제 그대로
 * 예상 포함 = 진행 중인 달을 월말까지: 오늘 이후 비용 몫 + 유류비 예상 추가(fuel_plan) + 순매출 예상(요일별 최근 실적) */
type EstMode = "rec" | "proxy" | "plan";
type RevPlan = NonNullable<CostView["rev_plan"]>;
type Pair = Record<EstMode, CostView> & { raw: CostView; rp: RevPlan; revRec: number; revPlan: number;
  hasProxy: boolean; hasPlan: boolean; closed: string[]; open: string[] };
const EMPTY_PLAN: RevPlan = { by_day: {}, total: 0, basis: [], samples: 0, window: null };
const pctOf = (c: number, r: number) => (r > 0 ? Math.round((c * 1000) / r) / 10 : null);
const futOf = (r: CostRow) => api.COST_COLS.reduce((s, [k]) => s + (r.future?.[k] ?? 0), 0);
const VIEW_INFO: Record<EstMode, string> = {
  rec: "지금 보기: 기록 기준 — 오늘까지 실제로 입력된 매출·비용입니다. 오늘 이후 날짜와 접수만 된 주문은 넣지 않습니다.",
  proxy: "지금 보기: 추정 포함 — 마감된 달에 주유 기록이 없는 회사 차량(회사 충전 시설을 쓰는 전기차 등)의 유류비를 경로 기준으로 더했습니다. 매출은 실제 금액 그대로입니다.",
  plan: "지금 보기: 추정·예상 포함 — 마감된 달은 추적 안 된 유류비(회사 충전 시설을 쓰는 전기차 등) 추정을 더하고, 진행 중인 달은 이대로 월말까지 운영했을 때의 예상(오늘 이후 비용 + 유류비 예상 + 남은 영업일 순매출 예상)을 더합니다. [P8-a-22b]",
};

function adjRow<T extends CostRow>(r: T, mode: EstMode, futureDay: boolean, rev: number): T {
  const patch: Partial<Record<CostKey, number>> = {};
  let cost = r.cost_total;
  if (mode !== "plan") {
    for (const [key] of api.COST_COLS) {
      const v = futureDay ? r[key] : (r.future?.[key] ?? 0);
      if (v) { patch[key] = r[key] - v; cost -= v; }
    }
  }
  const proxy = mode !== "rec" ? r.fuel_proxy || 0 : 0;   // [P8-a-22b] 추정·예상 포함 = 추정도 함께
  const plan = mode === "plan" ? r.fuel_plan || 0 : 0;
  cost += proxy + plan;
  return { ...r, ...patch, fuel_proxy: proxy, fuel_plan: plan, net_revenue: rev, cost_total: cost, profit: rev - cost, cost_ratio: pctOf(cost, rev) };
}

function adjustView(v: CostView): Pair {
  const rp = v.rev_plan ?? EMPTY_PLAN;
  const revRec = v.totals.net_revenue;          // 백엔드: 오늘 이후 = 0 (접수 주문은 rev_order)
  const revPlan = revRec + rp.total;
  const k = revRec > 0 ? revPlan / revRec : 1;
  const planRev = v.accounts.map((a) => Math.round(a.net_revenue * k));
  if (planRev.length && revRec > 0) {
    let top = 0;
    v.accounts.forEach((a, i) => { if (a.net_revenue > v.accounts[top].net_revenue) top = i; });
    planRev[top] += revPlan - planRev.reduce((s, x) => s + x, 0);   // 반올림 차이 = 가장 큰 계정 (계정 합 = 예상 순매출)
  }
  const make = (mode: EstMode): CostView => ({
    ...v,
    accounts: v.accounts.map((a, i) => adjRow(a, mode, false, mode === "plan" ? planRev[i] : a.net_revenue)),
    by_day: v.by_day.map((d) => {
      const fut = d.date > v.today;
      return adjRow(d, mode, fut, mode === "plan" && fut ? (rp.by_day[d.date] ?? 0) : d.net_revenue);
    }),
    totals: adjRow(v.totals, mode, false, mode === "plan" ? revPlan : revRec),
  });
  const months = v.fuel_months ?? [];
  const open = months.filter((m) => !m.closed).map((m) => m.month);
  return { rec: make("rec"), proxy: make("proxy"), plan: make("plan"), raw: v, rp, revRec, revPlan,
    hasProxy: (v.totals.fuel_proxy || 0) > 0,
    hasPlan: months.length ? open.length > 0 : v.to > v.today,
    closed: months.filter((m) => m.closed).map((m) => m.month), open };
}

function EstBasis({ pair, mode }: { pair: Pair; mode: EstMode }) {
  const r = pair.rec.totals;
  const raw = pair.raw.totals;
  const rp = pair.rp;
  const rpTxt = rp.basis.length ? rp.basis.map((b) => `${b.wd} ${b.days}일 × ${won(b.avg)} (${b.how})`).join(" · ") : "남은 영업일 없음";
  const ALL: EstMode[] = ["rec", "plan"];
  const rows: Array<[string, string, number, EstMode[]]> = [
    ["근무 기록 미입력 인건비", "오늘까지 근무 기록이 없는 날 = 계약 조건(월급 영업일 몫·시급 계약 시간, 연장 예상 포함)으로 계산 — 근무 기록을 넣으면 실제 금액으로 바뀜", r.labor_est + r.ot_expected, ALL],
    ["유류비 마감 전 입력분", "진행 중인 달에 지금까지 입력한 주유 기록 — 월 마감하면 확정 유류비", r.fuel_est, ALL],
    ["유류비 추정 (마감된 달)", "마감됐는데 주유 기록이 없는 회사 차량의 운행일 경로 × NAVER 유류비 (전기차 = 회사 충전 시설 이용으로 보고 거리 ÷ 전비 × 충전 단가) = 추적 안 된 비용", raw.fuel_proxy || 0, ["proxy", "plan"]],
    ["오늘 이후 비용 몫", "오늘 이후 날짜에 배정된 월급 영업일 몫·시급 계약 시간·차량 기간 비용", futOf(raw), ["plan"]],
    ["유류비 예상 추가 (진행 중인 달)", "차량별 월말 예상 − 지금까지 입력한 주유 기록 (0 미만 = 0) · 월말 예상 = 지금까지 운행일 NAVER 유류비 + 남은 영업일 × 운행 비율 × 하루 평균", raw.fuel_plan || 0, ["plan"]],
    ["순매출 예상 (남은 영업일)", `요일별 최근 실적 평균 — ${rpTxt}`, rp.total, ["plan"]],
  ];
  const head = (m: EstMode, l: string) => ({ label: mode === m ? `${l} ◀ 지금` : l });
  return (
    <Panel title="보기 기준 — 무엇이 들어가나요?" desc="물류비 합계·매출-비용 분석의 숫자는 항상 '기록 기준'입니다. 추정·예상은 따로 관리하고 이 화면에서만 더해 봅니다.">
      <DataTable columns={[{ label: "항목" }, { label: "산출 기준" }, { label: "금액", num: true }, head("rec", "기록 기준"), head("plan", "추정·예상 포함")]}>
        {rows.map(([nm, basis, amt, inc]) => (
          <tr key={nm}>
            <td>{nm}</td>
            <td className="small muted">{basis}</td>
            <td className="num">{amt ? num(amt) : "-"}</td>
            {ALL.map((m) => <td key={m}>{inc.includes(m) ? <Chip tone="neutral">포함</Chip> : <span className="muted">-</span>}</td>)}
          </tr>
        ))}
      </DataTable>
      <p className="small muted">
        유류비 마감 {pair.closed.join(", ") || "없음"} · 마감 전 {pair.open.join(", ") || "없음"}
        {" · "}물류비 기록 {won(r.cost_total)}
        {pair.hasProxy || pair.hasPlan ? ` → 추정·예상 포함 ${won(pair.plan.totals.cost_total)}` : ""}
        {(raw.rev_order || 0) > 0 ? ` · 참고: 오늘 이후 이미 접수된 주문 ${won(raw.rev_order || 0)} (예상과 비교용, 순매출 아님)` : ""}
      </p>
    </Panel>
  );
}

/* [S3-P2e · P8-0b-7] 유류비 카드 = 기록(마감 + 마감 전 입력) + 보기별 추정/예상 */
function fuelCard(t: CostRow, mode: EstMode) {
  const rec = t.fuel + t.fuel_est;
  const px = mode === "rec" ? 0 : t.fuel_proxy || 0;
  const pl = mode === "rec" ? 0 : t.fuel_plan || 0;
  const extra = px + pl;
  const parts = [t.fuel ? `마감 ${won(t.fuel)}` : "", t.fuel_est ? `마감 전 입력 ${won(t.fuel_est)}` : "",
    px ? `추정 ${won(px)}` : "", pl ? `예상 추가 ${won(pl)}` : ""].filter(Boolean).join(" + ");
  return { title: mode === "rec" ? "유류비 (기록)" : "유류비 (추정·예상 포함)",
    value: rec + extra, sub: `${parts || "기록 없음"} · 참고 NCP ${won(t.ncp_fuel)}` };
}

function Body({ pair, mode, showDays, onShowDays }: { pair: Pair; mode: EstMode; showDays: boolean; onShowDays: (v: boolean) => void }) {
  const view = pair[mode];
  const t = view.totals;
  const rec = pair.rec.totals;
  const pend = rec.labor_est + rec.ot_expected + rec.fuel_est;
  const fc = fuelCard(t, mode);
  const futDays = pair.rp.basis.reduce((s, b) => s + b.days, 0);
  const upto = view.today < view.to ? `${view.today}까지 실제 · ` : "";
  const revCard = mode === "plan" && pair.rp.total > 0
    ? { title: "순매출 (월말 예상)", sub: `오늘까지 실제 ${won(pair.revRec)} + 남은 영업일 ${futDays}일 예상 ${won(pair.rp.total)}` }
    : { title: "순매출 (실제)", sub: mode === "proxy" ? `${upto}추정은 비용에만 — 매출은 실제 금액` : `${upto}부가세 제외${t.cancel_loss ? ` · 배송 취소 −${won(t.cancel_loss)} 반영` : ""}` };
  const costCard = mode === "rec"
    ? { title: "물류비 (기록 기준)", sub: pend ? `확정 ${won(t.cost_total - pend)} + 기록 대기 ${won(pend)} (근무 기록 미입력 인건비·마감 전 주유)` : "모두 확정된 기록" }
    : mode === "proxy"
      ? { title: "물류비 (추정 포함)", sub: `기록 ${won(rec.cost_total)} + 추적 안 된 유류비 ${won(t.fuel_proxy || 0)}` }
      : { title: "물류비 (추정·예상 포함)", sub: [`기록 ${won(rec.cost_total)}`, t.fuel_proxy ? `추정 ${won(t.fuel_proxy)}` : "",
          futOf(pair.raw.totals) ? `오늘 이후 ${won(futOf(pair.raw.totals))}` : "", t.fuel_plan ? `유류비 예상 ${won(t.fuel_plan)}` : ""].filter(Boolean).join(" + ") };
  const tag = mode === "rec" ? "" : " (추정·예상 포함)";
  return (
    <>
      <p className="small muted mt">{VIEW_INFO[mode]}</p>
      <section className="stat-grid mt">
        <Card title={revCard.title} sub={revCard.sub}>{won(t.net_revenue)}</Card>
        <Card title={costCard.title} sub={costCard.sub}>{won(t.cost_total)}</Card>
        <Card title={`이익${tag}`} sub="순매출 − 물류비">{won(t.profit)}</Card>
        <Card title={`비용률${tag}`} sub="물류비 ÷ 순매출 (낮을수록 좋음)">{ratio(t)}</Card>
        <Card title={fc.title} sub={fc.sub}>{won(fc.value)}</Card>
        <Card title="기간" sub={`${view.from} ~ ${view.to}`}>{`${view.days}일 · 영업 ${view.open_days}일`}</Card>
      </section>

      <CostMixPanel view={view} withEst={mode !== "rec"} est={mode} />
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
        desc="단위 원. 매출은 부가세 제외, 비용은 실제 부담액(부가세 공제 차량만 공급가액). 정규직 월급은 영업일(일요일·공휴일 제외)로 나눕니다. 유류비는 차량별 한 달 금액을 그 차가 실제 운행한 날(경로 또는 배송이 있는 날, 요일·공휴일 무관)의 주행거리 비중으로 나누고, 경로 기록이 없는 운행일은 그 차의 평소 하루 거리(중앙값)로 계산합니다. 차량 기간 비용은 영업일로 나눈 뒤 운행하지 않은 날의 몫을 같은 달 그 차의 운행일로 옮깁니다. 하루 금액은 그날 그 차로 실제 운행한 계정이 똑같이 나눕니다. '예상' 칸은 근무 기록이 없거나 유류비 마감 전인 금액입니다. '유류비 예상 추가'(마감 전 달)·'유류비 추정'(마감 후 주유 기록 없는 회사 차량)은 물류비 합계와 따로 관리하는 참고 칸이며, 위 보기 탭의 '추정·예상 포함'에서만 더해집니다 (마감된 달 = 추정 · 진행 중인 달 = 예상) (기준은 '보기 기준' 표). 자차는 유류비가 인건비에 포함돼 추정하지 않습니다. 부가세 칸은 계약에 부가세 적용인 인력의 인건비+인센티브+특수 수당 × 10%로, 근무표 총지급액과 같은 기준입니다(연장 예상 제외). 맨 오른쪽 4칸(주행 km·주행 시간·NCP 예상 유류비·오피넷 기준)은 지도에 저장된 실제 경로 기준 참고값으로 물류비 합계에 넣지 않습니다. 주행 시간은 NAVER 예상 운전 시간(정차 시간 제외). NCP 예상 유류비는 차량 연비(없으면 NAVER 기본 14km/L), 오피넷 기준은 주행거리 ÷ 차량 연비 × 그날 오피넷 단가이며, 둘 다 연비를 넣거나 바꾸면 지난 날짜도 새 연비로 다시 계산됩니다."
      >
        {view.accounts.length === 0 ? (
          <p className="muted">이 기간에 매출·비용이 없습니다.</p>
        ) : (
          <DataTable columns={[{ label: "계정" }, ...COLUMNS]}>
            {view.accounts.map((a) => (
              <tr key={a.manager_id ?? "none"}>
                <td>{a.manager_name}{(a.fuel_tags || []).map((x) => <span key={x}> <Chip tone={x.includes("없음") || x.includes("미판정") ? "caution" : "neutral"}>{x}</Chip></span>)}{a.dinner_in ? <span> <Chip tone="neutral" title="[P8-b-1e-4b] 석식 상품 매출 중 이 계정의 중식 배송 기록에 붙은 금액 (상품 행 기준 참고값 · 순매출에 이미 포함 · 2026-11-29 이전은 석식 운행 노선 기록 없음)">석식 포함 {won(a.dinner_in)}</Chip></span> : null}</td>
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
  const [page, setPage] = useState<"sum" | "explain">("sum");   // [P8-0b-10] 요약 ↔ 산출 상세
  const pair = useMemo(() => (view ? adjustView(view) : null), [view]);
  const em: EstMode = !pair ? "rec" : estMode !== "rec" && !pair.hasProxy && !pair.hasPlan ? "rec" : estMode === "proxy" ? "plan" : estMode;   // [P8-a-22b]   // [P8-0b-7] 해당 없는 보기 = 기록 기준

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
            <div className="seg" role="group" aria-label="화면">
              <button type="button" className={page === "sum" ? "on" : undefined} onClick={() => setPage("sum")}>요약</button>
              <button type="button" className={page === "explain" ? "on" : undefined} onClick={() => setPage("explain")}
                title="비용 산출식·배분·추정/예상 기준·합계에 빠진 항목">산출 상세</button>
            </div>
            <div className="seg" role="group" aria-label="보기">
              <button type="button" className={em === "rec" ? "on" : undefined} onClick={() => setEstMode("rec")}>기록 기준</button>
              <button type="button" className={em === "plan" ? "on" : undefined} disabled={!pair?.hasProxy && !pair?.hasPlan}
                title={pair?.hasProxy || pair?.hasPlan ? "마감된 달 = 추적 안 된 유류비 추정 · 진행 중인 달 = 월말까지 예상" : "이 기간에는 추정·예상할 금액이 없습니다"}
                onClick={() => setEstMode("plan")}>추정·예상 포함</button>
            </div>
            {/* [P8-b-1e-4a] 보기 토글 왼쪽 · 월/기간 토글은 날짜 바로 앞 */}
            <div className="seg">{segBtn("month", "월")}{segBtn("range", "기간")}</div>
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
          {!loading && pair && page === "sum" && <Body pair={pair} mode={em} showDays={showDays} onShowDays={setShowDays} />}
          {page === "explain" && <CostExplainView from={qf} to={qt} tick={tick} />}
        </>
      )}
    </PageLayout>
  );
}
