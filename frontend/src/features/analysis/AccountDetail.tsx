import { Fragment, useEffect, useMemo, useState } from "react";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/analysis";
import type { AccountDetail as Detail, DetailRow, Meal } from "@/api/analysis";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

/* [P8-a-3 · P8-a-4] 고객사 비용 산출 근거 — /analysis/account. 배송 건 행 클릭 = 기준·산출식 */
export const FLAG_INFO: Record<string, [string, string]> = {
  detour_maybe: ["추가 소요 10분 이상", "실제 완료 간격이 정상 소요(운전 + 처리)보다 10분 이상 김: 오래 정차·다른 곳 경유·정체·대기 등 (원인은 현장 확인)"],
  long_gap: ["추가 소요 30분 초과", "추가 소요 중 30분까지만 이 배송 건 직접비, 넘는 부분은 예외 비용으로 분리"],
  completion_doubt: ["완료 시각 의심", "완료 간격이 운전 시간보다 짧음: 완료를 몰아서 눌렀을 가능성, 처리 시간은 추정값"],
  estimated: ["처리 시간 추정", "완료 시각·경로 기록 없음: 노선 처리 시간 중앙값 사용"],
  no_route: ["그날 경로 없음", "경로 기록이 없는 날: 처리 시간 기준 균등에 가깝게 배분"],
  first_surrogate: ["첫 배송지 진입 대체", "회차 첫 배송지는 인근 거리 기준 몫만, 출발지 구간 나머지는 노선 진입으로 회차 전체가 나눔"],
  batch_complete: ["묶음 일괄 완료", "100m 이내 인근 배송지를 30초 안에 연달아 완료: 정상 처리"],
  dinner_split: ["석식 추정 분리", "11/29 이전 석식을 중식 회차와 추정으로 분리"],
  record_mismatch: ["퇴근 기록 불일치", "퇴근 기록이 마지막 완료보다 빠름: 근무 기록 확인 필요"],
  cancelled: ["취소", "취소 건은 비용 0원"],
};
const MEAL_LABEL: Record<string, string> = { lunch: "중식", dinner: "석식" };
const OVER_FLAG = 10 * 60000;   // [P8-a-8] cost_alloc_calc DETOUR_FLAG_MS
const OVER_CAP = 30 * 60000;    // LONG_GAP_MS
const NO_MEASURE: Record<string, string> = {
  first: "회차 첫 배송지 (출발 시각이 역산값이라 간격 없음)", doubt: "완료 시각 의심 (간격이 운전 시간보다 짧음)",
  estimated: "완료 기록 없음", no_route: "그날 경로 기록 없음", cluster: "묶음 배송지 (운전·추가 소요를 묶음 안에서 나눠 가짐)",
  cancelled: "취소",
};
const ROW_SHOW = 100;
const mins = (ms: number) => (ms / 60000).toFixed(1);
const km = (m: number) => (m / 1000).toFixed(2);
const wonOr = (v: number | null | undefined) => (v == null ? "-" : won(v));
const flagName = (f: string) => FLAG_INFO[f]?.[0] ?? f;

function Calc({ r }: { r: DetailRow }) {
  const b = r.basis;
  const tms = r.drive_ms + r.dwell_ms + r.extra_ms + r.entry_ms;
  return (
    <div className="calc-box">
      <div className="calc-title">{r.work_date} · {r.manager_name ?? `계정 ${r.manager_key}`} · {r.address_name ?? "-"} 산출 내역</div>
      <div className="calc-step">⓪ 직전 배송지 → 이 배송지 소요 시간</div>
      {r.actual_ms == null ? (
        <p className="muted">실제 간격 비교 불가: {NO_MEASURE[r.no_measure ?? ""] ?? "-"}</p>
      ) : (
        <table className="calc-tbl"><tbody>
          <tr><th>정상 소요</th><td>운전 {mins(r.drive_ms)} (NAVER 경로 예상) + 처리 {mins(r.dwell_ms)} (최근 90일 추정)</td><td className="num">{mins(r.plan_ms)}분</td></tr>
          <tr><th>실제 간격</th><td>{r.prev_name ?? "직전 배송지"} 완료 → 이 배송지 완료</td><td className="num">{mins(r.actual_ms)}분</td></tr>
          <tr><th>추가 소요</th><td>실제 − 정상 = 직접비 포함 {mins(r.extra_ms)}분{r.gap_ms ? ` + 30분 초과분 ${mins(r.gap_ms)}분 (예외 비용)` : ""}</td><td className="num"><b>{mins(r.over_ms)}분</b></td></tr>
        </tbody></table>
      )}
      <div className="calc-step">① 그날 이 노선의 기준 단가</div>
      {b ? (
        <table className="calc-tbl"><tbody>
          <tr><th>하루 물류비</th><td>직접비 {won(b.direct_day)} + 공통 운영비 {won(b.ops_day)} + 예외 비용 {won(b.day_cost - b.direct_day - b.ops_day)}</td><td className="num">{won(b.day_cost)}</td></tr>
          <tr><th>시간비 단가</th><td>시간비(인건비·연장·추가 비용·부가세) {won(b.time_cost)} ÷ 배분 시간 {b.time_min}분</td><td className="num">분당 {wonOr(b.time_per_min)}</td></tr>
          <tr><th>차량비 단가</th><td>차량비 {won(b.veh_cost)} ÷ 차량 운행 {b.veh_min}분</td><td className="num">분당 {wonOr(b.veh_per_min)}</td></tr>
          <tr><th>유류비 단가</th><td>유류비 {won(b.fuel_cost)} ÷ 이동 {b.dist_km}km</td><td className="num">km당 {wonOr(b.fuel_per_km)}</td></tr>
          <tr><th>인센티브</th><td>{won(b.inc_cost)} ÷ 취소 아닌 배송 {num(b.live_n)}건</td><td className="num">건당 {wonOr(b.inc_per_stop)}</td></tr>
        </tbody></table>
      ) : <p className="muted">그날 기준 정보 없음</p>}
      <div className="calc-step">② 이 배송 건 산출</div>
      <table className="calc-tbl"><tbody>
        <tr><th>배분 시간</th><td>운전 {mins(r.drive_ms)} + 처리 {mins(r.dwell_ms)} + 추가 소요 {mins(r.extra_ms)} (30분까지) + 노선 진입 {mins(r.entry_ms)}</td><td className="num">{mins(tms)}분</td></tr>
        <tr><th>시간비</th><td>{mins(tms)}분 × 분당 {wonOr(b?.time_per_min)}</td><td className="num">{won(r.time_cost)}</td></tr>
        <tr><th>차량비</th><td>{mins(tms)}분 × 분당 {wonOr(b?.veh_per_min)}</td><td className="num">{won(r.veh_cost)}</td></tr>
        <tr><th>유류비</th><td>{km(r.dist_m + r.entry_m)}km × km당 {wonOr(b?.fuel_per_km)}</td><td className="num">{won(r.fuel_cost)}</td></tr>
        <tr><th>인센티브</th><td>취소 아닌 배송 건 균등</td><td className="num">{won(r.inc_cost)}</td></tr>
        <tr><th>배송 직접비</th><td>위 4개 합</td><td className="num"><b>{won(r.cost)}</b></td></tr>
        <tr><th>공통 운영비 몫</th><td>그날 이 노선 공통 운영비 중 이 배송 건 직접비 비중만큼</td><td className="num">{won(r.ops_share)}</td></tr>
        <tr><th>공통비 포함</th><td>직접비 + 공통 운영비 몫</td><td className="num"><b>{won(r.cost_full)}</b></td></tr>
      </tbody></table>
      {r.gap_cost > 0 && <p>추가 소요 30분 초과분 {mins(r.gap_ms)}분 · {won(r.gap_cost)}은 예외 비용으로 분리돼 위 금액에 없습니다.</p>}
      {b?.no_route && <p className="muted">그날 경로 기록이 없어 처리 시간 기준으로 나눴습니다. 단가 × 시간과 차이가 날 수 있습니다.</p>}
      {r.flags.length > 0 && (
        <>
          <div className="calc-step">③ 판단 참고</div>
          {r.flags.map((f) => <p key={f}><Chip tone="neutral">{flagName(f)}</Chip> {FLAG_INFO[f]?.[1] ?? ""}</p>)}
        </>
      )}
      <p className="muted">시간비·차량비는 원 단위 나머지 배분 때문에 단가 × 시간과 몇 원 다를 수 있습니다.</p>
    </div>
  );
}

export default function AccountDetail({ accountId, from, to, meal }: {
  accountId: number; from: string; to: string; meal: Meal;
}) {
  const [d, setD] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [order, setOrder] = useState<"cost" | "date">("cost");
  const [flag, setFlag] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    api.getAccountDetail(accountId, from, to, meal)
      .then((x) => { if (alive) setD(x); })
      .catch((e) => { if (alive) { setD(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [accountId, from, to, meal]);

  const rows = useMemo(() => {
    if (!d) return [];
    let r = flag ? d.rows.filter((x) => x.flags.includes(flag)) : d.rows;
    if (order === "date") r = [...r].sort((a, b) => a.work_date.localeCompare(b.work_date) || b.cost - a.cost);
    return all ? r : r.slice(0, ROW_SHOW);
  }, [d, order, all, flag]);

  if (loading) return <Spinner label="비용 근거 불러오는 중…" />;
  if (error) return <ErrorBox message={error} />;
  if (!d) return null;
  const s = d.summary;
  const tm = s.drive_ms + s.dwell_ms + s.extra_ms + s.entry_ms;
  const share = (v: number) => (tm ? `${Math.round((v / tm) * 100)}%` : "-");
  const COLS = 16;

  return (
    <div className="detail-box">
      <p className="small">
        배송 {num(s.n)}건{s.cancelled ? ` (취소 ${num(s.cancelled)}건 0원)` : ""} · 직접비 {won(s.cost)} + 운영 공통비 {won(s.ops)} = <b>공통비 포함 {won(s.full)}</b>
        {" "}· 건당 직접비 평균 {wonOr(s.avg)} (중앙값 {wonOr(s.median)}) · 건당 공통비 포함 {wonOr(s.avg_full)}
      </p>
      <DataTable columns={[{ label: "시간·거리" }, { label: "운전", num: true }, { label: "처리", num: true },
        { label: "추가 소요(30분까지)", num: true }, { label: "노선 진입", num: true }, { label: "이동 km", num: true }]}>
        <tr>
          <td>합계 분 (비중)</td>
          <td className="num">{mins(s.drive_ms)} ({share(s.drive_ms)})</td>
          <td className="num">{mins(s.dwell_ms)} ({share(s.dwell_ms)})</td>
          <td className="num">{mins(s.extra_ms)} ({share(s.extra_ms)})</td>
          <td className="num">{mins(s.entry_ms)} ({share(s.entry_ms)})</td>
          <td className="num">{km(s.dist_m + s.entry_m)}</td>
        </tr>
      </DataTable>
      <DataTable columns={[{ label: "비용 항목" }, { label: "시간비(인건비·부가세 등)", num: true }, { label: "차량비", num: true },
        { label: "유류비", num: true }, { label: "인센티브", num: true }, { label: "운영 공통비 몫", num: true }]}>
        <tr>
          <td>금액</td>
          <td className="num">{num(s.time_cost)}</td>
          <td className="num">{num(s.veh_cost)}</td>
          <td className="num">{num(s.fuel_cost)}</td>
          <td className="num">{num(s.inc_cost)}</td>
          <td className="num">{num(s.ops)}</td>
        </tr>
      </DataTable>
      {d.flags.length > 0 && (
        <DataTable columns={[{ label: "근거 표시 (누르면 해당 건만)" }, { label: "건수", num: true }, { label: "해당 건 직접비", num: true },
          { label: "비중", num: true }, { label: "의미" }]}>
          {d.flags.map((f) => (
            <tr key={f.flag} className={flag === f.flag ? "click open" : "click"} onClick={() => setFlag(flag === f.flag ? null : f.flag)}>
              <td><Chip tone="neutral">{flag === f.flag ? "✓ " : ""}{flagName(f.flag)}</Chip></td>
              <td className="num">{num(f.n)}</td>
              <td className="num">{num(f.cost)}</td>
              <td className="num">{f.share == null ? "-" : `${f.share}%`}</td>
              <td className="small">{FLAG_INFO[f.flag]?.[1] ?? ""}</td>
            </tr>
          ))}
        </DataTable>
      )}
      <p className="small mt">추가 소요 10분 이상 {num(s.over10_n)}건 · 30분 초과 {num(s.over30_n)}건 · 실제 간격 비교 가능 {num(s.measured_n)}건 / {num(s.n)}건 (회차 첫 배송지·묶음·완료 시각 의심 건은 비교 불가)</p>
      {s.gap_n > 0 && (
        <p className="small muted mt">추가 소요 30분 초과분 {num(s.gap_n)}건 · {mins(s.gap_ms)}분 · {won(s.gap_cost)}은 예외 비용이라 이 고객사 금액에 없습니다.</p>
      )}
      <div className="row-gap mt">
        <select className="input input-sm" value={order} onChange={(e) => setOrder(e.target.value as "cost" | "date")}>
          <option value="cost">직접비 높은 순</option>
          <option value="date">날짜순</option>
        </select>
        {flag && <span className="small">표시 필터: {flagName(flag)} (표에서 다시 누르면 해제)</span>}
        {d.rows.length > ROW_SHOW && (
          <label className="check">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
            전체 보기
          </label>
        )}
      </div>
      <DataTable columns={[{ label: "날짜" }, { label: "노선" }, { label: "배송지" }, { label: "식사" },
        { label: "식수", num: true }, { label: "운전(분)", num: true }, { label: "처리(분)", num: true },
        { label: "정상 소요(분)", num: true }, { label: "실제 간격(분)", num: true }, { label: "추가 소요(분)", num: true },
        { label: "km", num: true }, { label: "유류비", num: true },
        { label: "직접비", num: true }, { label: "공통비 포함", num: true }, { label: "주요인" }, { label: "표시" }]}>
        {rows.map((r, i) => (
          <Fragment key={i}>
            <tr className={open === i ? "click open" : "click"} onClick={() => setOpen(open === i ? null : i)}>
              <td>{open === i ? "▾ " : "▸ "}{r.work_date.slice(5)}</td>
              <td>{r.manager_name ?? `계정 ${r.manager_key}`}</td>
              <td>{r.address_name ?? "-"}{r.cluster_size && r.cluster_size > 1 ? ` (묶음 ${r.cluster_size})` : ""}
                {r.prev_name ? <div className="small muted">← {r.prev_name}</div> : null}</td>
              <td>{r.meal ? MEAL_LABEL[r.meal] ?? r.meal : "-"}</td>
              <td className="num">{num(r.meals)}</td>
              <td className="num">{mins(r.drive_ms)}</td>
              <td className="num">{mins(r.dwell_ms)}</td>
              <td className="num">{mins(r.plan_ms)}</td>
              <td className="num">{r.actual_ms == null ? <span className="muted" title={NO_MEASURE[r.no_measure ?? ""] ?? ""}>-</span> : mins(r.actual_ms)}</td>
              <td className={r.over_ms > OVER_CAP ? "num over-hi" : r.over_ms >= OVER_FLAG ? "num over-mid" : "num"}>{mins(r.over_ms)}</td>
              <td className="num">{km(r.dist_m + r.entry_m)}</td>
              <td className="num">{num(r.fuel_cost)}</td>
              <td className="num"><b>{num(r.cost)}</b></td>
              <td className="num">{num(r.cost_full)}</td>
              <td>{r.main ?? "-"}</td>
              <td className="small">{r.flags.map(flagName).join(" · ")}</td>
            </tr>
            {open === i && <tr className="detail-row nested"><td colSpan={COLS}><Calc r={r} /></td></tr>}
          </Fragment>
        ))}
      </DataTable>
      {d.total_rows > d.rows.length && (
        <p className="small muted">직접비 상위 {num(d.rows.length)}건만 받았습니다 (전체 {num(d.total_rows)}건, 합계는 전체 기준).</p>
      )}
    </div>
  );
}
