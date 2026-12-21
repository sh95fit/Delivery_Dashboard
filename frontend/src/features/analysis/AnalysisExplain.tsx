import { Fragment } from "react";
import Panel from "@/components/ui/Panel";
import Card from "@/components/ui/Card";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import type { ExplainData, ExplainMatrixRow } from "@/api/analysis";
import { num, won } from "@/lib/format";

/* [P8-a-20b] 매출·비용 분석 산출 상세 — 금액은 분석 화면 그대로. 구성·규칙·빠진 금액·검산만 보여 줌 */
const GROUP_LABEL = { direct: "배송 직접비", ops: "운영 공통비", exc: "예외 비용" } as const;
const MEASURE: Record<string, string> = {
  direct: "배송 건에 귀속: 직전 지점→배송지 운전 + 배송지 처리 + 추가 소요(30분까지) + 노선 진입 몫",
  prep: "출근 시각 → 첫 출발까지",
  wait: "회차(중식·석식) 사이 대기",
  return: "마지막 배송지 → 복귀 운전 (복귀 유류비 포함)",
  after_return: "복귀 도착 → 퇴근 시각까지",
  off_route: "월급제 인력의 운행 외 근무 시간",
  ride_along: "동승 인력 인건비",
  after_off: "현장 퇴근 후",
  long_gap: "배송 간격이 30분 넘게 길어진 초과분",
  no_delivery: "근무(급여)는 있는데 배송이 없는 날의 그날 비용",
  unassigned: "노선(계정)에 연결 안 된 비용",
  backup_standby: "백업 관리자의 배송 없는 날 + 배송한 날 운행 외 시간 (그날 전체 노선에 나눔)",
  vacancy_paid: "백업이 배송한 날, 월급제 노선의 배송 없는 날 (그날 전체 노선에 나눔)",
};
type NumKey = "n" | "time" | "est" | "vehicle" | "fuel" | "incentive" | "cost";
const tot = (rows: ExplainMatrixRow[], k: NumKey) => rows.reduce((a, r) => a + r[k], 0);
const pct = (a: number, b: number) => (b ? `${Math.round((a / b) * 1000) / 10}%` : "-");

export function PeriodNotice({ ex, from, to }: { ex: ExplainData | null; from: string; to: string }) {
  if (!ex) return null;
  const m = ex.meta;
  const cut = m.from !== from || m.to !== to;
  const r = ex.recent;
  return (
    <Panel title="조회 기간 안내">
      <p className="small"><Chip tone={cut ? "warn" : "ok"}>{cut ? "기간 조정" : "전체 반영"}</Chip> 분석 = {m.from} ~ {m.to}
        {cut ? ` (요청 ${from} ~ ${to})` : ""} · 비용 배분은 그제({m.last})까지 확정 — 매출 관리·물류비 화면은 오늘까지 표시</p>
      {r && <p className="small"><Chip tone="neutral">참고</Chip> {r.from} ~ {r.to} 비용 배분 전 (합계·순위 제외): 물류비 {won(r.cost)} · 순매출 {r.net_revenue == null ? "-" : won(r.net_revenue)} · 비용률 {r.cost_rate == null ? "-" : `${r.cost_rate}%`}</p>}
      {ex.gaps.map((g, i) => <p key={i} className="small"><Chip tone="warn">입력 확인</Chip> {g.msg}</p>)}
    </Panel>
  );
}

function Row({ r, total }: { r: ExplainMatrixRow; total: number }) {
  return (
    <tr className="sub-row">
      <td>{r.label}{r.gap ? <> <Chip tone="danger">구성차 {num(r.gap)}</Chip></> : null}<div className="muted small">{MEASURE[r.kind] ?? ""}</div></td>
      <td className="num">{num(r.n)}</td>
      <td className="num">{num(r.time)}{r.est ? <div className="muted small">예상 {num(r.est)}</div> : null}</td>
      <td className="num">{num(r.vehicle)}</td><td className="num">{num(r.fuel)}</td><td className="num">{num(r.incentive)}</td>
      <td className="num"><b>{num(r.cost)}</b></td><td className="num">{pct(r.cost, total)}</td>
    </tr>
  );
}

function Sums({ label, rows, total, cls }: { label: string; rows: ExplainMatrixRow[]; total: number; cls: string }) {
  const c = tot(rows, "cost");
  return (
    <tr className={cls}>
      <td>{label}</td><td className="num">{num(tot(rows, "n"))}</td>
      <td className="num">{num(tot(rows, "time"))}{tot(rows, "est") ? <div className="muted small">예상 {num(tot(rows, "est"))}</div> : null}</td>
      <td className="num">{num(tot(rows, "vehicle"))}</td><td className="num">{num(tot(rows, "fuel"))}</td>
      <td className="num">{num(tot(rows, "incentive"))}</td><td className="num"><b>{num(c)}</b></td><td className="num">{pct(c, total)}</td>
    </tr>
  );
}

export default function AnalysisExplain({ ex }: { ex: ExplainData }) {
  const s = ex.summary;
  const m = ex.meta;
  const total = tot(ex.matrix, "cost");
  const ok = ex.checks.every((c) => c.diff === 0);
  const groups = (["direct", "ops", "exc"] as const).map((g) => ({ g, rows: ex.matrix.filter((r) => r.group === g) }));
  const nd = ex.no_delivery.reduce((a, r) => a + r.cost, 0);
  const rc = ex.reclass ?? [];   // [P8-a-21]
  const shift = rc.filter((r) => r.shift).reduce((a, r) => a + r.cost, 0);
  return (
    <>
      <p className="small muted">산출 상세는 식사 탭과 관계없이 전체 기준 · 금액은 요약 화면과 같은 계산 (저장값·순위 불변)</p>
      <section className="stat-grid stat-grid-wide">
        <Card title="물류비" sub={<Chip tone={ok ? "ok" : "danger"}>{ok ? "검산 일치" : "검산 차이"}</Chip>}>{won(s.cost)}</Card>
        <Card title="배송 직접비" sub={`물류비의 ${pct(s.direct, s.cost)}`}>{won(s.direct)}</Card>
        <Card title="운영 공통비" sub={`${pct(s.ops, s.cost)} · 상한 초과 ${won(s.moved)} 예외로 이동${shift ? ` · 백업·결원 ${won(shift)} 포함` : ""}`}>{won(s.ops)}</Card>
        <Card title="예외 비용" sub={`${pct(s.exc, s.cost)} · 상한 초과분 포함`}>{won(s.exc)}</Card>
      </section>

      <Panel title="① 비용 구성 (저장값 기준)" desc="물류비 = 배송 직접비 + 운영 공통비 + 예외 비용. 열 = 비용 원천: 시간 인건비(근무시간 × 시급·월급 일할, 근무 기록 없는 날 예상 포함 · 특수수당·부가세 포함) · 차량비 · 유류비(마감 주유 기록 배분) · 인센티브. 공통비는 '공통비 포함' 기준에서 그날 그 노선 배송 건에 직접비 비중대로 나눔 · 예외 비용은 고객사에 나누지 않음.">
        <DataTable columns={[{ label: "종류 · 측정 구간" }, { label: "건", num: true }, { label: "시간 인건비", num: true }, { label: "차량비", num: true },
          { label: "유류비", num: true }, { label: "인센티브", num: true }, { label: "합계", num: true }, { label: "비중", num: true }]}>
          {groups.map(({ g, rows }) => rows.length ? (
            <Fragment key={g}>
              <Sums label={GROUP_LABEL[g]} rows={rows} total={total} cls="group-row" />
              {rows.map((r) => <Row key={r.kind} r={r} total={total} />)}
            </Fragment>
          ) : null)}
          <Sums label="합계 (저장)" rows={ex.matrix} total={total} cls="sum" />
        </DataTable>
        {shift > 0 && <p className="small">위 표는 저장값입니다. 분석 화면은 백업 관리자 대기·결원(유급) {won(shift)}을 예외 비용 '배송 없는 날'에서 운영 공통비로 옮겨 계산합니다 (③ 참고). 백업 관리자의 운행 외 시간은 공통비 안에서 이름·배분 범위만 바뀝니다.</p>}
        {s.moved > 0 && <p className="small">위 표는 저장값입니다. 분석 화면은 여기서 공통비 {won(s.moved)}을 예외 비용 '공통비 상한 초과분'으로 옮겨 계산합니다 (② 참고) → 공통비 {won(s.ops)} · 예외 비용 {won(s.exc)}.</p>}
      </Panel>

      <Panel title="② 공통비 상한" desc={`그날 한 노선의 운영 공통비가 배송 직접비 × ${m.cap}배를 넘으면, 넘는 부분을 예외 비용 '공통비 상한 초과분'으로 옮깁니다. 배송이 거의 없는 날 공통비가 몇 건에 몰려 고객사 단가가 튀는 것을 막기 위함 · 저장값·물류비 합계는 그대로.`}>
        {ex.moved.length === 0 ? <p className="muted small">이 기간 상한에 걸린 날이 없습니다.</p> : (
          <>
            <p className="small">옮긴 금액: {ex.moved.map((x) => `${x.label} ${won(x.cost)}`).join(" · ")} = {won(s.moved)}</p>
            <DataTable columns={[{ label: "일자" }, { label: "노선" }, { label: "직접비", num: true }, { label: `상한 (×${m.cap})`, num: true },
              { label: "원래 공통비", num: true }, { label: "남긴 공통비", num: true }, { label: "예외로 옮김", num: true }]}>
              {ex.caps.map((c) => (
                <tr key={`${c.date}-${c.key}`}><td>{c.date}</td><td>{c.name}</td><td className="num">{num(c.direct)}</td><td className="num">{num(c.limit)}</td>
                  <td className="num">{num(c.ops_before)}</td><td className="num">{num(c.kept)}</td><td className="num"><b>{num(c.over)}</b></td></tr>
              ))}
            </DataTable>
          </>
        )}
      </Panel>

      <Panel title="③ 백업 관리자 · 결원(유급) — 분석 분류" desc="백업 관리자(설정 › 인력에서 지정)는 평소 대기하다 연차·부재 노선을 대신 배송합니다. 하루 비용은 배송 여부와 관계없이 같고 분류만 바뀝니다. 대기(배송 없는 날·운행 외 시간) → '백업 관리자 대기'. 백업이 배송한 날 월급제 노선의 배송 없는 날 → '결원(유급)' (대신 배송했으므로 겹친 비용). 시급제는 일한 만큼만 받으므로 옮기지 않습니다. 두 항목 모두 운영 공통비로, 그날 전체 노선 배송 건에 직접비 비중대로 나누고 공통비 상한에서 뺍니다 · 저장값·물류비 합계 불변.">
        {rc.length === 0 ? <p className="muted small">재분류 없음 — 백업 관리자가 지정되지 않았거나 이 기간 해당 비용이 없습니다.</p> : (
          <DataTable columns={[{ label: "저장 종류" }, { label: "분석 종류" }, { label: "일수", num: true }, { label: "건", num: true }, { label: "금액", num: true }, { label: "그룹" }]}>
            {rc.map((r) => (
              <tr key={`${r.from}-${r.to}`}><td>{r.from_label}</td><td>{r.to_label}</td><td className="num">{num(r.days)}</td><td className="num">{num(r.n)}</td>
                <td className="num"><b>{num(r.cost)}</b></td><td>{r.shift ? <Chip tone="warn">예외 → 공통비</Chip> : <Chip tone="neutral">공통비 그대로</Chip>}</td></tr>
            ))}
            <tr className="sum"><td colSpan={4}>예외 → 공통비로 옮긴 금액</td><td className="num">{num(shift)}</td><td /></tr>
          </DataTable>
        )}
      </Panel>

      <Panel title="④ 배송 없는 날 비용 (저장 기준)" desc="근무(급여)는 있는데 그 노선 배송 건이 없는 날의 그날 비용 (저장값). 이 중 ③의 백업 관리자 대기·결원(유급)은 운영 공통비로 계산하고, 나머지(백업이 배송하지 않은 날·시급제)만 예외 비용으로 두어 고객사에 나누지 않습니다.">
        {ex.no_delivery.length === 0 ? <p className="muted small">없음</p> : (
          <DataTable columns={[{ label: "노선(계정)" }, { label: "일수", num: true }, { label: "금액", num: true }, { label: "하루 평균", num: true },
            { label: "그중 예상 인건비", num: true }, { label: "비중", num: true }]}>
            {ex.no_delivery.map((r) => (
              <tr key={r.key}><td>{r.name}</td><td className="num">{r.days}</td><td className="num">{num(r.cost)}</td>
                <td className="num">{r.days ? num(Math.round(r.cost / r.days)) : "-"}</td><td className="num">{num(r.est)}</td><td className="num">{pct(r.cost, nd)}</td></tr>
            ))}
            <tr className="sum"><td>합계</td><td /><td className="num">{num(nd)}</td><td /><td /><td /></tr>
          </DataTable>
        )}
        {ex.unalloc.length > 0 && <p className="small"><Chip tone="warn">배분 불가</Chip> 나눌 배송 건이 없는 공통비: {ex.unalloc.map((u) => `${u.name} ${won(u.cost)}`).join(" · ")}</p>}
      </Panel>

      <Panel title="⑤ 이 화면 합계에 안 들어간 금액" desc="데이터 정합성을 위해 따로 관리 — 물류비·순위·단가에 넣지 않습니다.">
        <DataTable columns={[{ label: "항목" }, { label: "금액", num: true }, { label: "이유 · 어디서 보나" }]}>
          {ex.recent && <tr><td>최근 {ex.recent.from} ~ {ex.recent.to} 물류비</td><td className="num">{num(ex.recent.cost)}</td><td>비용 배분(배송 건 단위) 전 — 물류비 화면에는 포함</td></tr>}
          {ex.recent?.net_revenue != null && <tr><td>같은 기간 순매출</td><td className="num">{num(ex.recent.net_revenue)}</td><td>매출 관리·물류비 화면에는 포함</td></tr>}
          <tr><td>유류비 추정 (마감 후 추적 안 됨)</td><td className="num">{num(ex.excluded.fuel_proxy)}</td><td>주유 기록 없는 회사 차량(회사 충전 등) — 물류비 › 추정 포함</td></tr>
          <tr><td>유류비 예상 추가 (마감 전)</td><td className="num">{num(ex.excluded.fuel_plan)}</td><td>진행 중인 달 한 달 예상 − 입력 기록 — 물류비 › 월말 예상</td></tr>
        </DataTable>
        {ex.gaps.map((g, i) => <p key={i} className="small"><Chip tone="warn">입력 확인</Chip> {g.msg}</p>)}
      </Panel>

      <Panel title="⑥ 검산">
        <DataTable columns={[{ label: "항목" }, { label: "왼쪽", num: true }, { label: "오른쪽", num: true }, { label: "차이", num: true }]}>
          {ex.checks.map((c) => (
            <tr key={c.name}><td>{c.name}</td><td className="num">{num(c.left)}</td><td className="num">{num(c.right)}</td>
              <td className="num">{c.diff === 0 ? <Chip tone="ok">0</Chip> : <Chip tone="danger">{num(c.diff)}</Chip>}</td></tr>
          ))}
        </DataTable>
      </Panel>
    </>
  );
}
