import { useEffect, useState } from "react";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/logistics";
import type { CostDetail } from "@/api/logistics";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

/* [P8-0b-5e] 막대 클릭 → 계정별 인력·차량·거리·시간·비용 + 유류비 0원 원인 (금액 = 화면 조회 기간 계산 그대로) */
const hm = (min: number) => (min ? `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}` : "-");
const COLS = [
  { label: "계정" }, { label: "인력" }, { label: "차량 (판정)" }, { label: "운행일", num: true },
  { label: "주행 km", num: true }, { label: "주행 시간", num: true }, { label: "순매출", num: true },
  { label: "인건비", num: true }, { label: "인센티브·수당", num: true }, { label: "차량비", num: true },
  { label: "유류비 (기록)", num: true }, { label: "오피넷 기준", num: true }, { label: "물류비", num: true }, { label: "유류비 원인" },
];

export default function CostDetailPanel({ from, to, d1, d2, title, onClose }: {
  from: string; to: string; d1: string; d2: string; title: string; onClose: () => void;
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
          <DataTable columns={COLS}>
            {data.rows.map((r) => (
              <tr key={r.manager_id ?? "none"}>
                <td>{r.manager_name}</td>
                <td className="small">{r.workers.join(", ") || "-"}</td>
                <td className="small">{r.vehicles.length ? r.vehicles.map((v) => `${v.label}${data.d1 === data.d2 ? "" : ` ${v.days}일`}`).join(" / ") : "-"}</td>
                <td className="num">{r.days || "-"}</td>
                <td className="num muted">{r.route_km ? r.route_km.toLocaleString("ko-KR") : "-"}</td>
                <td className="num muted">{hm(r.route_min)}</td>
                <td className="num">{num(r.net_revenue)}</td>
                <td className="num">{num(r.labor + r.labor_est + r.ot_expected)}</td>
                <td className="num">{num(r.incentive + r.extras)}</td>
                <td className="num">{num(r.vehicle)}</td>
                <td className="num">{num(r.fuel + r.fuel_est)}{(r.fuel_plan || r.fuel_proxy) ? <div className="small muted">{r.fuel_plan ? `예상 +${num(r.fuel_plan)} ` : ""}{r.fuel_proxy ? `추정 ${num(r.fuel_proxy)}` : ""}</div> : null}</td>
                <td className="num muted">{r.calc_fuel ? num(r.calc_fuel) : "-"}</td>
                <td className="num"><b>{num(r.cost_total)}</b></td>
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
            상세 합계 {won(data.total)} {data.match ? "= 막대 물류비 (일치)" : `≠ 막대 물류비 ${won(data.bar_total)}`}
            {" · 유류비 "}{data.fuel_months.map((m) => `${m.month} ${m.state}`).join(", ")}
            {!data.stops_ok && " · 배송 조회 실패 — 경로 기록만으로 운행 판정"}
            {" · 확인(노란 칩) = 자차가 아닌데 유류비 0원인 원인 · 회색 = 정상 (배분됨 · 자차 · 차량 없음)"}
          </p>
        </>
      )}
    </div>
  );
}
// END CostDetail.tsx
