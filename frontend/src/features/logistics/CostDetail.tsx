import { useEffect, useState } from "react";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/logistics";
import type { CostDetail, CostDetailRow, CostKey } from "@/api/logistics";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

/* [P8-0b-5e · P8-0b-7] 막대 클릭 → 계정별 상세. 금액 = 화면 보기(기록/추정/예상)와 같은 기준 */
type Est = "rec" | "proxy" | "plan";
const hm = (min: number) => (min ? `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}` : "-");
const FUEL_LABEL: Record<Est, string> = { rec: "유류비 (기록)", proxy: "유류비 (추정 포함)", plan: "유류비 (추정·예상 포함)" };
const EXTRA_LABEL: Record<Est, string> = { rec: "", proxy: "추정", plan: "추정·예상" };

function adj(r: CostDetailRow, est: Est) {
  const cut = est !== "plan";   // 기록·추정 = 오늘 이후 날짜 몫 제외
  const v = (k: CostKey) => r[k] - (cut ? (r.future?.[k] ?? 0) : 0);
  const extra = est === "rec" ? 0 : (r.fuel_proxy || 0) + (est === "plan" ? r.fuel_plan || 0 : 0);   // [P8-a-22b]
  const cost = api.COST_COLS.reduce((s, [k]) => s + v(k), 0) + extra;
  return { labor: v("labor") + v("labor_est") + v("ot_expected"), inc: v("incentive") + v("extras"), vat: v("vat"),
    veh: v("vehicle"), fuel: v("fuel") + v("fuel_est"), extra, cost };
}

export default function CostDetailPanel({ from, to, d1, d2, title, est = "rec", barTotal, onClose }: {
  from: string; to: string; d1: string; d2: string; title: string; est?: Est; barTotal?: number; onClose: () => void;
}) {
  const [data, setData] = useState<CostDetail | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    setData(null);
    api.getCostDetail(from, to, d1, d2)
      .then((v) => { if (alive) setData(v); })
      .catch((e) => { if (alive) setError(errText(e)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [from, to, d1, d2]);

  const cols = [
    { label: "계정" }, { label: "인력" }, { label: "차량 (판정)" }, { label: "운행일", num: true },
    { label: "주행 km", num: true }, { label: "주행 시간", num: true }, { label: "순매출", num: true },
    { label: "인건비", num: true }, { label: "인센티브·수당", num: true }, { label: "부가세", num: true }, { label: "차량비", num: true },
    { label: FUEL_LABEL[est], num: true }, { label: "오피넷 기준", num: true }, { label: "물류비", num: true }, { label: "유류비 원인" },
  ];
  const rows = data ? data.rows.map((r) => ({ r, a: adj(r, est) })) : [];
  const total = rows.reduce((s, x) => s + x.a.cost, 0);
  const bar = barTotal ?? data?.bar_total ?? 0;
  const future = data ? d2 > data.today : false;

  return (
    <div className="mt">
      <div className="row-gap" style={{ justifyContent: "space-between" }}>
        <b>{title} · 계정별 상세</b>
        <Button size="sm" onClick={onClose}>닫기</Button>
      </div>
      {loading && <Spinner label="상세 계산 중…" />}
      {error && <ErrorBox message={error} />}
      {data && (
        <>
          <DataTable columns={cols}>
            {rows.map(({ r, a }) => (
              <tr key={r.manager_id ?? "none"}>
                <td>{r.manager_name}</td>
                <td className="small">{r.workers.join(", ") || "-"}</td>
                <td className="small">{r.vehicles.length ? r.vehicles.map((v) => `${v.label}${data.d1 === data.d2 ? "" : ` ${v.days}일`}`).join(" / ") : "-"}</td>
                <td className="num">{r.days || "-"}</td>
                <td className="num muted">{r.route_km ? r.route_km.toLocaleString("ko-KR") : "-"}</td>
                <td className="num muted">{hm(r.route_min)}</td>
                <td className="num">{num(r.net_revenue)}</td>
                <td className="num">{num(a.labor)}</td>
                <td className="num">{num(a.inc)}</td>
                <td className="num">{num(a.vat)}</td>
                <td className="num">{num(a.veh)}</td>
                <td className="num">{num(a.fuel + a.extra)}{a.extra ? <div className="small muted">{EXTRA_LABEL[est]} +{num(a.extra)} 포함</div> : null}</td>
                <td className="num muted">{r.calc_fuel ? num(r.calc_fuel) : "-"}</td>
                <td className="num"><b>{num(a.cost)}</b></td>
                <td className="small">
                  {r.reasons.length === 0 ? <span className="muted">운행 없음</span> : r.reasons.map((x) => (
                    <span key={x.text} style={{ marginRight: 4 }}>
                      <Chip tone={x.level === "warn" ? "caution" : "neutral"}>{x.level === "ok" ? "✓ " : ""}{x.text}{data.d1 === data.d2 ? "" : ` ${x.days}일`}</Chip>
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </DataTable>
          <p className="small muted">
            상세 합계 {won(total)} {total === bar ? "= 막대 물류비 (일치)" : `≠ 막대 물류비 ${won(bar)}`}
            {est !== "plan" && future ? " · 오늘 이후 날짜 몫 제외" : ""}
            {est === "plan" ? " · 순매출 = 오늘까지 실제 (월말 예상 순매출은 위 카드)" : ""}
            {" · 유류비 "}{data.fuel_months.map((m) => `${m.month} ${m.state}`).join(", ")}
            {!data.stops_ok && " · 배송 조회 실패 — 경로 기록만으로 운행 판정"}
            {" · 노란 칩 = 자차가 아닌데 유류비 0원인 원인 · 회색 = 정상 (배분됨 · 자차 · 차량 없음)"}
          </p>
        </>
      )}
    </div>
  );
}
// END CostDetail.tsx
