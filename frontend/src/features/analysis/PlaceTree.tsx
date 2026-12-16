import { Fragment, useState } from "react";
import DataTable from "@/components/ui/DataTable";
import type { Place, RankRow } from "@/api/analysis";
import { num, won } from "@/lib/format";

/* [P8-a-10] 배송지 트리: 고객사(권역) → 도로명 주소(통합 1건 단위) → 층별 배송지. 용어 = terms.tsx 6장 */
const MEAL: Record<string, string> = { lunch: "중식", dinner: "석식" };

function PlaceTag({ p }: { p: Place }) {
  if (p.shared > 0) return <span className="pt-tag pt-tag-share">공유</span>;
  if (p.merged > 0) return <span className="pt-tag pt-tag-merge">통합</span>;
  return null;
}

function DayList({ p }: { p: Place }) {
  const groupSum = p.members.reduce((a, m) => a + m.direct, 0);
  return (
    <div className="calc-box">
      {p.shared > 0 && (
        <p className="small">
          함께 간 배송의 직접비 합 {won(groupSum)} (공유 상대 포함, 통합 전 원래 금액) 중 이 고객사 몫 <b>{won(p.direct)}</b>
          {" "}· 환산 {p.equiv.toFixed(1)}건 → 건당 {p.unit_direct == null ? "-" : won(p.unit_direct)} (공유 상대와 같은 단가)
        </p>
      )}
      <DataTable columns={[{ label: "날짜" }, { label: "식사" }, { label: "노선" }, { label: "통합 1건 구성" },
        { label: "원 건수", num: true }, { label: "묶음 직접비", num: true }, { label: "이 고객사 몫", num: true }]}>
        {p.day_rows.map((d, i) => (
          <tr key={`${d.date}-${d.meal}-${i}`}>
            <td>{d.date}</td>
            <td>{MEAL[d.meal ?? ""] ?? "-"}</td>
            <td>{d.manager ?? "-"}</td>
            <td className="small">{d.n > 1 ? `통합 1건 = ${d.names.join(" · ")}` : d.names[0]}</td>
            <td className="num">{num(d.n)}</td>
            <td className="num">{num(d.group_direct)}</td>
            <td className="num">{num(d.direct)}{d.share != null ? ` (${d.share}%)` : ""}</td>
          </tr>
        ))}
      </DataTable>
      {p.day_total > p.day_rows.length && <p className="small muted">앞 {num(p.day_rows.length)}일만 표시 (전체 {num(p.day_total)}건)</p>}
    </div>
  );
}

export default function PlaceTree({ r, region = false }: { r: RankRow; region?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const ps = r.places ?? [];
  if (!ps.length) return null;
  const nMerged = ps.filter((p) => p.merged > 0).length;
  const nShared = ps.filter((p) => p.shared > 0).length;
  const raw = r.raw_stops ?? r.stops;
  return (
    <div className="calc-box">
      <div className="calc-title">
        배송지 {num(ps.length)}곳 · 같은 주소 묶음 {num(nMerged)}곳 · 공유 주소 {num(nShared)}곳 · 배송 건 {num(r.stops)}
        {raw !== r.stops ? ` (통합 전 ${num(raw)})` : ""}
      </div>
      <p className="small muted">주소 줄 = 통합 1건 단위(같은 날·노선·식사에 같은 도로명 주소). 그 아래 ├ 줄 = 묶인 층별 배송지와 원래 건수·직접비.{region ? "" : " 주소 줄을 누르면 날짜별 통합 건을 봅니다."}</p>
      {!region && r.unit_n != null && r.unit_n !== r.stops && (
        <p className="small">단가 환산 건수 {r.unit_n.toFixed(1)}건: 공유 주소 배송은 식수 비중만큼만 이 고객사 건수로 셉니다 (단가 = 비용 ÷ 환산 건수). 표의 배송 건은 실제로 간 횟수입니다.</p>
      )}
      {!region && r.adj ? (
        <p className="small">공유 주소 조정 {won(r.adj)}: 공유 상대와 식수 비중으로 다시 나눈 차액 (직접비 + 운영 공통비 몫). 아래 '배송 건별 산출'(층별 1줄)에는 들어 있지 않습니다.</p>
      ) : null}
      <DataTable columns={[{ label: "배송지 (도로명 주소) / 층별 배송지" }, { label: "묶인 방식" }, { label: "일수", num: true },
        { label: "배송 건", num: true }, { label: "통합 전", num: true }, { label: "식수", num: true },
        { label: "순매출", num: true }, { label: "직접비", num: true }, { label: "건당 직접비", num: true }]}>
        {ps.map((p) => {
          const isOpen = open === p.place;
          const meals = p.members.filter((m) => region || m.own).reduce((a, m) => a + m.meals, 0);
          const multi = p.members.length > 1;
          return (
            <Fragment key={p.place}>
              <tr className={region ? undefined : isOpen ? "click open" : "click"}
                onClick={region ? undefined : () => setOpen(isOpen ? null : p.place)}>
                <td>{region ? "" : isOpen ? "▾ " : "▸ "}{p.street}<PlaceTag p={p} /></td>
                <td className="small">{p.how ?? "단일 배송지"}</td>
                <td className="num">{num(p.days)}</td>
                <td className="num">{num(p.visits)}</td>
                <td className="num">{num(p.raw)}</td>
                <td className="num">{num(meals)}</td>
                <td className="num">{num(p.net_revenue)}</td>
                <td className="num">{num(p.direct)}</td>
                <td className="num">{p.unit_direct == null ? "-" : num(p.unit_direct)}</td>
              </tr>
              {multi && p.members.map((m, i) => (
                <tr key={`${p.place}-m${i}`} className="pt-sub">
                  <td>
                    {i === p.members.length - 1 ? "└ " : "├ "}{m.name}
                    {region ? <span className="pt-raw"> {m.account}</span>
                      : !m.own ? <span className="pt-tag pt-tag-other">다른 고객사: {m.account}</span> : null}
                  </td>
                  <td className="small">{region || m.own ? "" : "공유 상대 (금액은 원래 직접비)"}</td>
                  <td />
                  <td />
                  <td className="num">{num(m.n)}</td>
                  <td className="num">{num(m.meals)}</td>
                  <td />
                  <td className="num">{num(m.direct)}</td>
                  <td />
                </tr>
              ))}
              {isOpen && <tr className="detail-row nested"><td colSpan={9}><DayList p={p} /></td></tr>}
            </Fragment>
          );
        })}
      </DataTable>
    </div>
  );
}
