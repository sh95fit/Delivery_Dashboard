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
import type { CostRow, CostView } from "@/api/logistics";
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

/* [P8-0b-6] 추정 미포함 = 유류비 추정 칸을 0으로 하고 물류비·이익·비용률 다시 계산 (화면 전용, 저장값 그대로) */
function strip<T extends CostRow>(r: T): T {
  const p = r.fuel_proxy || 0;
  if (!p) return r;
  const cost = r.cost_total - p;
  return { ...r, fuel_proxy: 0, cost_total: cost, profit: r.net_revenue - cost,
    cost_ratio: r.net_revenue > 0 ? Math.round((cost * 1000) / r.net_revenue) / 10 : null };
}
function stripProxy(v: CostView): CostView {
  return { ...v, accounts: v.accounts.map(strip), by_day: v.by_day.map(strip), totals: strip(v.totals) };
}

/* [S3-P2e · P8-0b-6] 유류비 카드 = 마감 + 미마감 기록 + 추정(기록 없는 회사 차량) */
function fuelCard(view: CostView) {
  const t = view.totals;
  const px = t.fuel_proxy || 0;
  const rec = t.fuel + t.fuel_est;
  const parts = [t.fuel ? `마감 ${won(t.fuel)}` : "", t.fuel_est ? `미마감 기록 ${won(t.fuel_est)}` : "", px ? `추정 ${won(px)}` : ""]
    .filter(Boolean).join(" · ");
  const title = px ? (rec ? "유류비 (기록 + 추정)" : "유류비 (추정)") : t.fuel_est ? "유류비 (미마감 포함)" : "확정 유류비";
  return { title, value: rec + px, sub: `${parts || "기록 없음"} · 참고 NCP ${won(t.ncp_fuel)} · 오피넷 ${won(t.calc_fuel)}` };
}

function Body({ view, showDays, onShowDays }: { view: CostView; showDays: boolean; onShowDays: (v: boolean) => void }) {
  const t = view.totals;
  const est = t.labor_est + t.ot_expected + t.fuel_est + (t.fuel_proxy || 0);
  const fc = fuelCard(view);
  return (
    <>
      <section className="stat-grid mt">
        <Card title="순매출" sub={t.cancel_loss ? `부가세 제외 · 배송 취소 −${won(t.cancel_loss)} 반영` : "부가세 제외"}>{won(t.net_revenue)}</Card>
        <Card title="물류비" sub={est ? `예상분 ${won(est)} 포함` : "확정"}>{won(t.cost_total)}</Card>
        <Card title="이익" sub="순매출 − 물류비">{won(t.profit)}</Card>
        <Card title="비용률" sub="물류비 ÷ 순매출">{ratio(t)}</Card>
        <Card title={fc.title} sub={fc.sub}>{won(fc.value)}</Card>
        <Card title="기간" sub={`${view.from} ~ ${view.to}`}>{`${view.days}일 · 영업 ${view.open_days}일`}</Card>
      </section>

      <CostMixPanel view={view} />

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
        desc="단위 원. 매출은 부가세 제외, 비용은 실제 부담액(부가세 공제 차량만 공급가액). 정규직 월급은 영업일(일요일·공휴일 제외)로 나눕니다. 유류비는 차량별 한 달 금액을 그 차가 실제 운행한 날(경로 또는 배송이 있는 날, 요일·공휴일 무관)의 주행거리 비중으로 나누고, 경로 기록이 없는 운행일은 그 차의 평소 하루 거리(중앙값)로 계산합니다. 차량 기간 비용은 영업일로 나눈 뒤 운행하지 않은 날의 몫을 같은 달 그 차의 운행일로 옮깁니다. 하루 금액은 그날 그 차로 실제 운행한 계정이 똑같이 나눕니다. '예상' 칸은 근무 기록이 없거나 유류비 마감 전인 금액입니다. '유류비 추정' 칸은 그달 주유 기록이 없는 회사 차량(전기차 회사 충전 시설 이용 등)의 실제 경로 거리 × NCP 유류비(전기차는 충전 단가) 추정값이며, 위 '유류비 추정 포함'을 끄면 물류비에서 빠집니다. 자차는 유류비가 인건비에 포함돼 추정하지 않습니다. 부가세 칸은 계약에 부가세 적용인 인력의 인건비+인센티브+특수 수당 × 10%로, 근무표 총지급액과 같은 기준입니다(연장 예상 제외). 맨 오른쪽 4칸(주행 km·주행 시간·NCP 예상 유류비·오피넷 기준)은 지도에 저장된 실제 경로 기준 참고값으로 물류비 합계에 넣지 않습니다. 주행 시간은 NAVER 예상 운전 시간(정차 시간 제외). NCP 예상 유류비는 차량 연비(없으면 NAVER 기본 14km/L), 오피넷 기준은 주행거리 ÷ 차량 연비 × 그날 오피넷 단가이며, 둘 다 연비를 넣거나 바꾸면 지난 날짜도 새 연비로 다시 계산됩니다."
      >
        {view.accounts.length === 0 ? (
          <p className="muted">이 기간에 매출·비용이 없습니다.</p>
        ) : (
          <DataTable columns={[{ label: "계정" }, ...COLUMNS]}>
            {view.accounts.map((a) => (
              <tr key={a.manager_id ?? "none"}>
                <td>{a.manager_name}{a.fuel_tag && <> <Chip tone="neutral">{a.fuel_tag}</Chip></>}</td>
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
  const [withEst, setWithEst] = useState(true);   // [P8-0b-6] 유류비 추정 포함
  const shown = useMemo(() => (view && !withEst ? stripProxy(view) : view), [view, withEst]);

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
            <label className="check" title="주유 기록 없는 회사 차량(회사 충전 시설 등)의 추정 유류비">
              <input type="checkbox" checked={withEst} onChange={(e) => setWithEst(e.target.checked)} />
              유류비 추정 포함
            </label>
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
          {!loading && shown && <Body view={shown} showDays={showDays} onShowDays={setShowDays} />}
        </>
      )}
    </PageLayout>
  );
}
