import { Fragment, useState } from "react";
import DataTable from "@/components/ui/DataTable";
import type { Place, PlaceMember, RankRow } from "@/api/analysis";
import { num, won } from "@/lib/format";

/* [P8-a-10 · 10c] 배송지 트리: 고객사(권역) → 도로명 주소(통합 1건 단위) → 층별 배송지. 용어 = terms.tsx 6장
 * 단가: 배송 단가 = 직접비 ÷ 건, 정상 단가 = (직접비 + 운영 공통비) ÷ 건. 건 = 실제 방문 횟수 (공유 주소는 비용만 식수 비중). 합계 줄 = 순위 행 */
const MEAL: Record<string, string> = { lunch: "중식", dinner: "석식" };
const COLS = 11;
const signed = (v: number) => (v > 0 ? `+${num(v)}` : num(v));

function PlaceTag({ p }: { p: Place }) {
  if (p.shared > 0) return <span className="pt-tag pt-tag-share">공유</span>;
  if (p.merged > 0) return <span className="pt-tag pt-tag-merge">통합</span>;
  return null;
}

/* [P8-a-16] 권역 상세: 주소 줄에 고객사·배송지명 (주소만으로는 식별 어려움) */
function whoOf(p: Place): string {
  const ms = p.members;
  if (!ms.length) return "";
  const accs = [...new Set(ms.map((m) => m.account).filter(Boolean))];
  if (ms.length === 1) {
    const m = ms[0];
    return !m.account || m.name.includes(m.account) ? m.name : `${m.account} · ${m.name}`;
  }
  if (accs.length === 1) return `${accs[0]} (배송지 ${ms.length}곳)`;
  return accs.slice(0, 3).join(" · ") + (accs.length > 3 ? ` 외 ${accs.length - 3}곳` : "");
}

function DayList({ p }: { p: Place }) {
  const groupSum = p.members.reduce((a, m) => a + m.direct, 0);
  return (
    <div className="calc-box">
      {p.shared > 0 && (
        <p className="small">
          함께 간 배송의 직접비 합 {won(groupSum)} (공유 상대 포함, 통합 전 원래 금액) 중 이 고객사 몫 <b>{won(p.direct)}</b>
          {" "}· 방문 {num(p.visits)}회 → 배송 단가 {p.unit_direct == null ? "-" : won(p.unit_direct)} (이 고객사 몫 ÷ 방문 횟수)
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

function MemberRow({ m, last, region }: { m: PlaceMember; last: boolean; region: boolean }) {
  const other = !region && !m.own;
  return (
    <tr className="pt-sub">
      <td>
        {last ? "└ " : "├ "}{m.name}
        {region ? <span className="pt-raw"> {m.account}</span>
          : other ? <span className="pt-tag pt-tag-other">다른 고객사: {m.account}</span> : null}
      </td>
      <td className="small">{other ? "공유 상대 · 참고 (합산 안 함)" : ""}</td>
      <td /><td />
      <td className={other ? "num pt-ref" : "num"}>{num(m.n)}</td>
      <td className={other ? "num pt-ref" : "num"}>{num(m.meals)}</td>
      <td />
      <td className={other ? "num pt-ref" : "num"}>{num(m.direct)}</td>
      <td /><td /><td />
    </tr>
  );
}

export default function PlaceTree({ r, region = false }: { r: RankRow; region?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const ps = r.places ?? [];
  if (!ps.length) return null;
  const nMerged = ps.filter((p) => p.merged > 0).length;
  const nShared = ps.filter((p) => p.shared > 0).length;
  const raw = r.raw_stops ?? r.stops;
  const un = r.unit_n ?? r.stops;
  const unit = (v: number) => (un ? num(Math.round(v / un)) : "-");
  const meals = (p: Place) => p.members.filter((m) => region || m.own).reduce((a, m) => a + m.meals, 0);
  const totMeals = ps.reduce((a, p) => a + meals(p), 0);
  const mealU = (v: number) => (totMeals ? won(Math.round(v / totMeals)) : "-");
  return (
    <div className="calc-box">
      <div className="calc-title">
        배송지 {num(ps.length)}곳 · 같은 주소 묶음 {num(nMerged)}곳 · 공유 주소 {num(nShared)}곳 · 배송 건 {num(r.stops)}
        {raw !== r.stops ? ` (통합 전 ${num(raw)})` : ""}
      </div>
      <p className="small muted">주소 줄 = 통합 1건 단위(같은 날·노선·식사에 같은 도로명 주소). 그 아래 ├ 줄 = 묶인 층별 배송지와 원래 건수·직접비.{region ? "" : " 주소 줄을 누르면 날짜별 통합 건을 봅니다."} 맨 아래 합계 줄 = 순위 행 (두 단가 = 순위의 두 기준 탭 값).</p>
      <p className="small">식수 {num(totMeals)}식 · 1식당 배송 단가 {mealU(r.direct)} · 1식당 정상 단가 {mealU(r.direct + r.ops)} (식수 규모가 다른 고객사끼리 비교)</p>
      {!region && !!r.shared && (
        <p className="small">공유 주소: 함께 간 1회 비용을 식수 비중으로 나눠 이 고객사 몫만 담습니다. 단가 = 이 고객사 몫 ÷ 실제 방문 횟수. 1회 전체 비용은 주소 줄을 눌러 묶음 직접비에서 봅니다.</p>
      )}
      {!region && r.adj ? (
        <p className="small">공유 주소 조정 {won(r.adj)}: 공유 상대와 식수 비중으로 다시 나눈 차액 (직접비 + 운영 공통비 몫). 아래 '배송 건별 산출'(층별 1줄)에는 들어 있지 않습니다.</p>
      ) : null}
      <DataTable columns={[{ label: region ? "고객사·배송지 / 도로명 주소" : "배송지 (도로명 주소) / 층별 배송지" }, { label: "묶인 방식" }, { label: "일수", num: true },
        { label: "배송 건", num: true }, { label: "통합 전", num: true }, { label: "식수", num: true },
        { label: "순매출", num: true }, { label: "직접비", num: true }, { label: "운영 공통비", num: true },
        { label: "배송 단가 (직접비)", num: true }, { label: "정상 단가 (공통비 포함)", num: true }]}>
        {ps.map((p) => {
          const isOpen = open === p.place;
          const own = p.members.filter((m) => region || m.own);
          const others = p.members.filter((m) => !region && !m.own);
          const redist = p.direct - own.reduce((a, m) => a + m.direct, 0);
          const pct = p.partners.find((x) => x.own)?.pct;
          const multi = p.members.length > 1;
          return (
            <Fragment key={p.place}>
              <tr className={region ? undefined : isOpen ? "click open" : "click"}
                onClick={region ? undefined : () => setOpen(isOpen ? null : p.place)}>
                <td>{region ? (
                  <><b>{whoOf(p) || p.street}</b><PlaceTag p={p} />{whoOf(p) ? <div className="pt-raw">{p.street}</div> : null}</>
                ) : <>{isOpen ? "▾ " : "▸ "}{p.street}<PlaceTag p={p} /></>}</td>
                <td className="small">{p.how ?? "단일 배송지"}</td>
                <td className="num">{num(p.days)}</td>
                <td className="num">{num(p.visits)}{!region && p.equiv !== p.visits ? <div className="pt-raw">몫 {(p.equiv / p.visits * 100).toFixed(1)}%</div> : null}</td>
                <td className="num">{num(p.raw)}</td>
                <td className="num">{num(meals(p))}</td>
                <td className="num">{num(p.net_revenue)}</td>
                <td className="num">{num(p.direct)}</td>
                <td className="num">{num(p.ops)}</td>
                <td className="num">{p.unit_direct == null ? "-" : num(p.unit_direct)}</td>
                <td className="num">{p.unit_full == null ? "-" : num(p.unit_full)}</td>
              </tr>
              {multi && own.map((m, i) => (
                <MemberRow key={`${p.place}-o${i}`} m={m} region={region} last={i === own.length - 1 && !(p.shared > 0 && !region) && !others.length} />
              ))}
              {!region && p.shared > 0 && redist !== 0 && (
                <tr className="pt-sub pt-adj">
                  <td>{others.length ? "├ " : "└ "}식수 비중 재배분{pct != null ? ` (이 고객사 ${pct}%)` : ""}</td>
                  <td className="small">함께 간 배송 직접비를 식수 비중으로 다시 나눈 차액 → 층별 합 + 이 줄 = 주소 줄 직접비</td>
                  <td /><td /><td /><td /><td />
                  <td className="num">{signed(redist)}</td>
                  <td /><td /><td />
                </tr>
              )}
              {others.map((m, i) => <MemberRow key={`${p.place}-x${i}`} m={m} region={region} last={i === others.length - 1} />)}
              {isOpen && <tr className="detail-row nested"><td colSpan={COLS}><DayList p={p} /></td></tr>}
            </Fragment>
          );
        })}
        <tr className="sum">
          <td>합계 (= 순위 행)</td>
          <td className="small">{!region && un !== r.stops ? `단가 = 비용 ÷ 환산 ${un.toFixed(3)}건 (화면 소수 3자리, 계산 동일)` : `단가 분모 = ${num(r.stops)}건`}</td>
          <td />
          <td className="num">{num(r.stops)}</td>
          <td className="num">{num(raw)}</td>
          <td className="num">{num(ps.reduce((a, p) => a + meals(p), 0))}</td>
          <td className="num">{num(r.net_revenue)}</td>
          <td className="num">{num(r.direct)}</td>
          <td className="num">{num(r.ops)}</td>
          <td className="num"><b>{unit(r.direct)}</b></td>
          <td className="num"><b>{unit(r.direct + r.ops)}</b></td>
        </tr>
      </DataTable>
    </div>
  );
}
