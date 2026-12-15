import { useEffect, useMemo, useState } from "react";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/analysis";
import type { AccountDetail as Detail, Meal } from "@/api/analysis";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

/* [P8-a-3] 고객사 직접비 산정 근거 — 원천 /analysis/account (fact_cost_stop 배송 건 줄). 규칙 = ROADMAP 2장 */
export const FLAG_INFO: Record<string, [string, string]> = {
  detour_maybe: ["경유·정체 가능", "완료 간격 − 운전 − 처리 추정이 10분 이상: 정차가 길었거나 경유·정체"],
  long_gap: ["장시간 공백", "특이 시간 30분 초과분은 간접비로 분리. 이 고객사 비용에는 30분까지만 포함"],
  completion_doubt: ["완료 시각 의심", "완료 간격이 운전 시간보다 짧음(여유 1분 미만): 완료를 몰아서 눌렀을 가능성, 처리 시간은 추정값"],
  estimated: ["처리 시간 추정", "완료 시각·경로 기록 없음: 노선 처리 시간 중앙값 사용"],
  no_route: ["그날 경로 없음", "경로 기록이 없는 날: 그날 배송 건 균등 배분"],
  first_surrogate: ["첫 배송지 진입 대체", "회차 첫 배송지는 인근 배송지 거리 기준 몫만 부담, 출발지 구간 나머지는 노선 진입으로 회차 전체가 나눔"],
  batch_complete: ["묶음 일괄 완료", "100m 이내 인근 배송지를 30초 안에 연달아 완료: 정상 처리로 봄"],
  dinner_split: ["석식 추정 분리", "11/29 이전 석식을 중식 회차와 추정으로 분리한 회차"],
  record_mismatch: ["퇴근 기록 불일치", "퇴근 기록이 마지막 완료보다 빠름: 근무 기록 확인 필요"],
  cancelled: ["취소", "취소 건은 비용 0원 (배분 제외)"],
};
const MEAL_LABEL: Record<string, string> = { lunch: "중식", dinner: "석식" };
const ROW_SHOW = 100;
const mins = (ms: number) => (ms / 60000).toFixed(1);
const km = (m: number) => (m / 1000).toFixed(1);
const wonOr = (v: number | null) => (v == null ? "-" : won(v));
const flagName = (f: string) => FLAG_INFO[f]?.[0] ?? f;

export default function AccountDetail({ accountId, from, to, meal }: {
  accountId: number; from: string; to: string; meal: Meal;
}) {
  const [d, setD] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [order, setOrder] = useState<"cost" | "date">("cost");
  const [all, setAll] = useState(false);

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
    const r = order === "cost" ? d.rows : [...d.rows].sort((a, b) => a.work_date.localeCompare(b.work_date) || b.cost - a.cost);
    return all ? r : r.slice(0, ROW_SHOW);
  }, [d, order, all]);

  if (loading) return <Spinner label="비용 근거 불러오는 중…" />;
  if (error) return <ErrorBox message={error} />;
  if (!d) return null;
  const s = d.summary;
  const tm = s.drive_ms + s.dwell_ms + s.extra_ms + s.entry_ms;
  const share = (v: number) => (tm ? `${Math.round((v / tm) * 100)}%` : "-");

  return (
    <div style={{ padding: "8px 4px" }}>
      <p className="small">
        <b>산정 방식</b>: 같은 노선(계정)·같은 날의 하루 물류비를 배송 건마다 [운전 + 처리 + 특이 시간 + 노선 진입 몫]
        시간 비중으로 인건비·차량비를, NAVER 거리 비중으로 유류비를, 취소 아닌 배송 건 균등으로 인센티브를 나눈 값(직접비)입니다.
        그날 그 노선의 배송 건이 적을수록 건당 비용이 커집니다. 직원식 배송 건은 제외됩니다.
      </p>
      <p className="small">
        배송 {num(s.n)}건 · 직접비 {won(s.cost)} · 건당 평균 {wonOr(s.avg)} · 중앙값 {wonOr(s.median)}
        {s.cancelled ? ` · 취소 ${num(s.cancelled)}건(0원)` : ""}
      </p>

      <DataTable columns={[{ label: "시간 구성(분)" }, { label: "운전", num: true }, { label: "처리", num: true },
        { label: "특이 시간", num: true }, { label: "노선 진입", num: true }, { label: "거리(km)", num: true }]}>
        <tr>
          <td>합계 (비중)</td>
          <td className="num">{mins(s.drive_ms)} ({share(s.drive_ms)})</td>
          <td className="num">{mins(s.dwell_ms)} ({share(s.dwell_ms)})</td>
          <td className="num">{mins(s.extra_ms)} ({share(s.extra_ms)})</td>
          <td className="num">{mins(s.entry_ms)} ({share(s.entry_ms)})</td>
          <td className="num">{km(s.dist_m + s.entry_m)}</td>
        </tr>
      </DataTable>

      <DataTable columns={[{ label: "비용 구성" }, { label: "시간비(인건비·부가세 등)", num: true }, { label: "차량비", num: true },
        { label: "유류비", num: true }, { label: "인센티브", num: true }]}>
        <tr>
          <td>금액</td>
          <td className="num">{num(s.time_cost)}</td>
          <td className="num">{num(s.veh_cost)}</td>
          <td className="num">{num(s.fuel_cost)}</td>
          <td className="num">{num(s.inc_cost)}</td>
        </tr>
      </DataTable>

      {d.flags.length > 0 && (
        <DataTable columns={[{ label: "근거 표시" }, { label: "건수", num: true }, { label: "해당 건 비용", num: true },
          { label: "비중", num: true }, { label: "의미" }]}>
          {d.flags.map((f) => (
            <tr key={f.flag}>
              <td><Chip tone="neutral">{flagName(f.flag)}</Chip></td>
              <td className="num">{num(f.n)}</td>
              <td className="num">{num(f.cost)}</td>
              <td className="num">{f.share == null ? "-" : `${f.share}%`}</td>
              <td className="small">{FLAG_INFO[f.flag]?.[1] ?? ""}</td>
            </tr>
          ))}
        </DataTable>
      )}
      {s.gap_n > 0 && (
        <p className="small muted mt">
          장시간 공백 {num(s.gap_n)}건 · {mins(s.gap_ms)}분 · {won(s.gap_cost)}은 간접비로 분리돼 이 고객사 비용에 들어 있지 않습니다.
        </p>
      )}

      <div className="row-gap mt">
        <select className="input input-sm" value={order} onChange={(e) => setOrder(e.target.value as "cost" | "date")}>
          <option value="cost">비용 높은 순</option>
          <option value="date">날짜순</option>
        </select>
        {d.rows.length > ROW_SHOW && (
          <label className="check">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
            전체 보기
          </label>
        )}
      </div>
      <DataTable columns={[{ label: "날짜" }, { label: "노선" }, { label: "배송지" }, { label: "식사" },
        { label: "식수", num: true }, { label: "운전(분)", num: true }, { label: "처리(분)", num: true },
        { label: "특이(분)", num: true }, { label: "진입(분)", num: true }, { label: "km", num: true },
        { label: "직접비", num: true }, { label: "주요인" }, { label: "표시" }]}>
        {rows.map((r) => (
          <tr key={`${r.work_date}-${r.manager_key}-${r.address_name}-${r.cost}-${r.flags.join(",")}`}>
            <td>{r.work_date.slice(5)}</td>
            <td>{r.manager_name ?? `계정 ${r.manager_key}`}</td>
            <td>{r.address_name ?? "-"}{r.cluster_size && r.cluster_size > 1 ? ` (묶음 ${r.cluster_size})` : ""}</td>
            <td>{r.meal ? MEAL_LABEL[r.meal] ?? r.meal : "-"}</td>
            <td className="num">{num(r.meals)}</td>
            <td className="num">{mins(r.drive_ms)}</td>
            <td className="num">{mins(r.dwell_ms)}</td>
            <td className="num">{mins(r.extra_ms)}</td>
            <td className="num">{mins(r.entry_ms)}</td>
            <td className="num">{km(r.dist_m + r.entry_m)}</td>
            <td className="num"><b>{num(r.cost)}</b></td>
            <td>{r.main ?? "-"}</td>
            <td className="small">
              {r.flags.map(flagName).join(" · ")}
              {r.gap_cost ? ` (공백 ${mins(r.gap_ms)}분·${num(r.gap_cost)}원 별도)` : ""}
            </td>
          </tr>
        ))}
      </DataTable>
      {d.total_rows > d.rows.length && (
        <p className="small muted">비용 상위 {num(d.rows.length)}건만 받았습니다 (전체 {num(d.total_rows)}건, 합계는 전체 기준).</p>
      )}
    </div>
  );
}
