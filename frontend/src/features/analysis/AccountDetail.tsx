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
  detour_maybe: ["정차·경유 김", "완료 간격 − 운전 − 처리 추정이 10분 이상: 정차가 길었거나 경유·정체"],
  long_gap: ["장시간 공백", "추가 소요 30분 초과분은 예외 비용으로 분리. 이 배송 건에는 30분까지만 포함"],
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
const ROW_SHOW = 100;
const mins = (ms: number) => (ms / 60000).toFixed(1);
const km = (m: number) => (m / 1000).toFixed(2);
const wonOr = (v: number | null | undefined) => (v == null ? "-" : won(v));
const flagName = (f: string) => FLAG_INFO[f]?.[0] ?? f;

function Calc({ r }: { r: DetailRow }) {
  const b = r.basis;
  const tms = r.drive_ms + r.dwell_ms + r.extra_ms + r.entry_ms;
  return (
    <div className="small" style={{ padding: "6px 8px" }}>
      {b ? (
        <>
          <p><b>① 기준 (그날 {r.manager_name ?? `계정 ${r.manager_key}`} 하루)</b>: 물류비 {won(b.day_cost)} = 직접비 {won(b.direct_day)} + 운영 공통비 {won(b.ops_day)} + 기타 {won(b.day_cost - b.direct_day - b.ops_day)}</p>
          <p>　시간비 {won(b.time_cost)} ÷ 배분 시간 {b.time_min}분 = <b>분당 {wonOr(b.time_per_min)}</b> · 차량비 {won(b.veh_cost)} ÷ {b.veh_min}분 = 분당 {wonOr(b.veh_per_min)}</p>
          <p>　유류비 {won(b.fuel_cost)} ÷ {b.dist_km}km = <b>km당 {wonOr(b.fuel_per_km)}</b> · 인센티브 {won(b.inc_cost)} ÷ {num(b.live_n)}건 = 건당 {wonOr(b.inc_per_stop)}</p>
        </>
      ) : <p>그날 기준 정보 없음</p>}
      <p className="mt"><b>② 이 배송 건 산출</b>: 시간 {mins(tms)}분 (운전 {mins(r.drive_ms)} + 처리 {mins(r.dwell_ms)} + 추가 소요 {mins(r.extra_ms)} + 진입 {mins(r.entry_ms)})</p>
      <p>　시간비 {mins(tms)}분 × 분당 {wonOr(b?.time_per_min)} ≈ {won(r.time_cost)} · 차량비 ≈ {won(r.veh_cost)}</p>
      <p>　유류비 {km(r.dist_m + r.entry_m)}km × km당 {wonOr(b?.fuel_per_km)} ≈ {won(r.fuel_cost)} · 인센티브 {won(r.inc_cost)}</p>
      <p>　<b>직접비 {won(r.cost)}</b> + 운영 공통비 몫 {won(r.ops_share)} (그날 공통비 중 직접비 비중) = <b>공통비 포함 {won(r.cost_full)}</b></p>
      {r.gap_cost > 0 && <p>　장시간 공백 {mins(r.gap_ms)}분 · {won(r.gap_cost)}은 예외 비용으로 분리 (위 금액에 없음)</p>}
      {b?.no_route && <p className="muted">그날 경로 기록이 없어 시간 비중이 처리 시간 기준이라 분당 기준과 차이가 날 수 있습니다.</p>}
      {r.flags.length > 0 && <p className="mt"><b>③ 판단 참고</b>: {r.flags.map((f) => `${flagName(f)}(${FLAG_INFO[f]?.[1] ?? ""})`).join(" / ")}</p>}
      <p className="muted">≈ 는 원 단위 나머지 배분 때문에 생기는 차이입니다.</p>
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
  const COLS = 14;

  return (
    <div style={{ padding: "8px 4px" }}>
      <p className="small">
        배송 {num(s.n)}건{s.cancelled ? ` (취소 ${num(s.cancelled)}건 0원)` : ""} · 직접비 {won(s.cost)} + 운영 공통비 {won(s.ops)} = <b>공통비 포함 {won(s.full)}</b>
        {" "}· 건당 직접비 평균 {wonOr(s.avg)} (중앙값 {wonOr(s.median)}) · 건당 공통비 포함 {wonOr(s.avg_full)}
      </p>
      <DataTable columns={[{ label: "시간·거리" }, { label: "운전", num: true }, { label: "처리", num: true },
        { label: "추가 소요", num: true }, { label: "노선 진입", num: true }, { label: "이동 km", num: true }]}>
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
            <tr key={f.flag} onClick={() => setFlag(flag === f.flag ? null : f.flag)} style={{ cursor: "pointer" }}>
              <td><Chip tone="neutral">{flag === f.flag ? "✓ " : ""}{flagName(f.flag)}</Chip></td>
              <td className="num">{num(f.n)}</td>
              <td className="num">{num(f.cost)}</td>
              <td className="num">{f.share == null ? "-" : `${f.share}%`}</td>
              <td className="small">{FLAG_INFO[f.flag]?.[1] ?? ""}</td>
            </tr>
          ))}
        </DataTable>
      )}
      {s.gap_n > 0 && (
        <p className="small muted mt">장시간 공백 {num(s.gap_n)}건 · {mins(s.gap_ms)}분 · {won(s.gap_cost)}은 예외 비용이라 이 고객사 금액에 없습니다.</p>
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
        { label: "추가(분)", num: true }, { label: "km", num: true }, { label: "유류비", num: true },
        { label: "직접비", num: true }, { label: "공통비 포함", num: true }, { label: "주요인" }, { label: "표시" }]}>
        {rows.map((r, i) => (
          <Fragment key={i}>
            <tr onClick={() => setOpen(open === i ? null : i)} style={{ cursor: "pointer" }}>
              <td>{open === i ? "▾ " : "▸ "}{r.work_date.slice(5)}</td>
              <td>{r.manager_name ?? `계정 ${r.manager_key}`}</td>
              <td>{r.address_name ?? "-"}{r.cluster_size && r.cluster_size > 1 ? ` (묶음 ${r.cluster_size})` : ""}</td>
              <td>{r.meal ? MEAL_LABEL[r.meal] ?? r.meal : "-"}</td>
              <td className="num">{num(r.meals)}</td>
              <td className="num">{mins(r.drive_ms + r.entry_ms)}</td>
              <td className="num">{mins(r.dwell_ms)}</td>
              <td className="num">{mins(r.extra_ms)}</td>
              <td className="num">{km(r.dist_m + r.entry_m)}</td>
              <td className="num">{num(r.fuel_cost)}</td>
              <td className="num"><b>{num(r.cost)}</b></td>
              <td className="num">{num(r.cost_full)}</td>
              <td>{r.main ?? "-"}</td>
              <td className="small">{r.flags.map(flagName).join(" · ")}</td>
            </tr>
            {open === i && <tr><td colSpan={COLS}><Calc r={r} /></td></tr>}
          </Fragment>
        ))}
      </DataTable>
      {d.total_rows > d.rows.length && (
        <p className="small muted">직접비 상위 {num(d.rows.length)}건만 받았습니다 (전체 {num(d.total_rows)}건, 합계는 전체 기준).</p>
      )}
    </div>
  );
}
