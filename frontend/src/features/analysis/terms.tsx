import { useState } from "react";
import Panel from "@/components/ui/Panel";
import DataTable from "@/components/ui/DataTable";

/* [P8-a-4 · 5 · 14] 분석 화면 용어·산정 기준 — backend analysis_calc(EXTRA_LABEL·OPS_KINDS·EXC_KINDS)와 같게 유지 */
export const ANALYSIS_FROM_LABEL = (d: string) => `${d}부터 물류비 적용`;

type KindInfo = { label: string; group: "ops" | "exc"; span: string; cost: string };
export const KIND_INFO: Record<string, KindInfo> = {
  prep: { label: "출근 후 출발 준비", group: "ops", span: "출근 기록 → 첫 출발 (첫 배송지 완료 − 출발지→첫 배송지 운전 시간)", cost: "시간비" },
  return: { label: "복귀 운전", group: "ops", span: "회차 마지막 배송지 → 출발지 운전 (NAVER 경로 시간·거리). 현장 퇴근이면 마지막 회차는 없음", cost: "시간비·차량비·유류비" },
  after_return: { label: "복귀 후 퇴근까지", group: "ops", span: "출발지 복귀 도착 → 퇴근 기록", cost: "시간비" },
  wait: { label: "회차 사이 대기", group: "ops", span: "중식 회차 복귀 도착 → 석식 회차 출발", cost: "시간비 (차량비 0)" },
  off_route: { label: "월급제 운행 외 시간", group: "ops", span: "출퇴근 기록이 없는 월급제: 기준 8시간 − 운행 시간(첫 출발 ~ 마지막 복귀)", cost: "시간비" },
  ride_along: { label: "동승 인건비", group: "ops", span: "동승 근무자의 그날 인건비", cost: "인건비 그대로" },
  after_off: { label: "현장 퇴근 후", group: "ops", span: "현장 퇴근일 때 마지막 완료 → 퇴근 기록", cost: "0원 (기록만)" },
  long_gap: { label: "추가 소요 30분 초과분", group: "exc", span: "배송 건 추가 소요(실제 간격 − 정상 소요) 중 30분을 넘는 부분 (30분까지는 그 배송 건 직접비)", cost: "시간비·차량비" },
  no_delivery: { label: "배송 없는 날", group: "exc", span: "근무·비용은 있는데 배송 건이 없는 날의 그 노선 비용 전체 (월급제 = 결원(유급)·백업 관리자 = 대기로 운영 공통비. 시급제는 근무 기록·배송 모두 없으면 결근 추정 0원 → 남는 것 = 근무 기록은 있는데 배송이 없는 날)", cost: "그날 비용 전체" },
  unassigned: { label: "노선 미지정", group: "exc", span: "노선(계정)이 지정되지 않은 근무자의 비용", cost: "그날 비용 전체" },
  backup_standby: { label: "백업 관리자 대기", group: "ops", span: "백업 관리자(설정 › 인력)의 배송 없는 날 비용 + 배송한 날의 운행 외 시간. 그날 전체 노선 배송 건에 직접비 비중대로 나눔 · 공통비 상한 제외", cost: "그날 대기 몫" },
  vacancy_paid: { label: "결원(유급)", group: "ops", span: "월급제 정규 노선의 배송 없는 날 비용 전부 (백업 배송 여부 무관 — 월급은 쉬어도 나감). 판정 순서 = ① 그 노선 배송(근무) 있으면 대상 아님(직접비) ② 휴무 지정(근무 기록 › 월 표) 있으면 '유급 휴무 · 사유' ③ 둘 다 없으면 '결원'. 그날 백업 관리자가 배송했으면 '백업 대체 배송' 표시. 그날 전체 노선 배송 건에 나눔 · 시급제 제외", cost: "그날 비용 전체" },
  ops_over: { label: "공통비 상한 초과분", group: "exc", span: "그날 노선 운영 공통비가 배송 직접비의 1.5배를 넘는 부분 (배송이 1~2건뿐인 날 월급제 운행 외 시간이 몇 건에 몰리는 경우)", cost: "넘는 부분 (운영 공통비에서 옮김)" },
};
const DIRECT: Array<[string, string]> = [
  ["운전", "직전 지점(출발지 또는 직전 배송지) → 이 배송지 NAVER 운전 시간·거리"],
  ["처리", "배송지 도착 → 완료까지 추정 시간 (최근 90일 관측 기준, 식수 구간 반영)"],
  ["추가 소요", "실제 완료 간격(직전 배송지 완료 → 이 배송지 완료) − 정상 소요(운전 + 처리). 오래 정차·경유·정체·대기 등으로 더 걸린 시간. 30분까지 직접비, 넘는 부분은 예외 비용. 대시보드의 '지연'(희망 시간 초과)과 다른 개념"],
  ["노선 진입", "출발지 → 첫 배송지 구간 중 첫 배송지 몫을 뺀 나머지. 그 회차 배송 건이 시간·거리 비중대로 나눔"],
];

function KindTable({ group }: { group: "ops" | "exc" }) {
  return (
    <DataTable columns={[{ label: "항목" }, { label: "측정 구간" }, { label: "들어가는 비용" }]}>
      {Object.entries(KIND_INFO).filter(([, v]) => v.group === group).map(([k, v]) => (
        <tr key={k}><td><b>{v.label}</b></td><td>{v.span}</td><td>{v.cost}</td></tr>
      ))}
    </DataTable>
  );
}

function Sec({ n, title, lead, children }: { n: number; title: string; lead?: string; children: React.ReactNode }) {
  return (
    <section style={{ marginBottom: 18 }}>
      <h3>{n}. {title}</h3>
      {lead && <p className="small muted">{lead}</p>}
      {children}
    </section>
  );
}

export default function TermsPanel({ from }: { from: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Panel
      title="용어·산정 기준"
      right={<label className="check"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} />펼치기</label>}
    >
      <p className="small"><b>물류비</b> = <b>배송 직접비</b> (배송 건에 귀속) + <b>운영 공통비</b> (매일 생기지만 배송 건 하나에 귀속 안 됨) + <b>예외 비용</b> (특이 케이스)</p>
      <p className="small"><b>비용률</b> = 물류비 ÷ 순매출 · <b>단가</b> = 비용 ÷ 배송 건 · <b>1식당 단가</b> = 비용 ÷ 식수 · 금액은 모두 부가세 제외</p>
      {open && (
        <div className="terms">
          <Sec n={1} title="핵심 지표" lead="같은 비용을 무엇으로 나누느냐에 따라 보는 관점이 달라집니다.">
            <DataTable columns={[{ label: "지표" }, { label: "산식" }, { label: "읽는 법" }]}>
              <tr><td><b>비용률 (물류비율)</b></td><td>물류비 ÷ 순매출 × 100</td><td>매출 100원을 벌 때 드는 물류비. 낮을수록 좋음 → <b>수익성</b></td></tr>
              <tr><td><b>공헌이익</b></td><td>순매출 − 물류비</td><td>물류비를 내고 남는 금액 (식자재·공장 비용 차감 전)</td></tr>
              <tr><td><b>총 단가</b></td><td>(직접비 + 운영 공통비 + 예외 비용) ÷ 배송 건</td><td>실제로 쓴 돈 기준. 손익 판단</td></tr>
              <tr><td><b>정상 단가</b></td><td>(직접비 + 운영 공통비) ÷ 배송 건</td><td>특이 케이스를 뺀 평소 수준</td></tr>
              <tr><td><b>배송 단가</b></td><td>직접비 ÷ 배송 건</td><td>배송지·고객사끼리 순수 배송 효율 비교</td></tr>
              <tr><td><b>1식당 단가</b></td><td>기준 비용 ÷ 식수 (취소 제외)</td><td>한 끼 배달에 드는 돈. 규모가 다른 노선·고객사 비교 → <b>효율</b></td></tr>
            </DataTable>
            <p className="small">1식당 단가가 높아도 객단가가 높으면 비용률은 낮을 수 있습니다. <b>두 값이 모두 높은 곳</b>이 관리 대상입니다.</p>
            <DataTable columns={[{ label: "순위 기준 탭" }, { label: "들어가는 비용" }, { label: "맞는 단가" }]}>
              <tr><td><b>전체</b> (노선)</td><td>직접비 + 운영 공통비 + 예외 비용</td><td>총 단가</td></tr>
              <tr><td><b>예외 제외 · 공통비 포함</b></td><td>직접비 + 운영 공통비</td><td>정상 단가</td></tr>
              <tr><td><b>직접비만</b></td><td>직접비</td><td>배송 단가</td></tr>
            </DataTable>
            <p className="small muted">비용률·공헌이익·1식당 단가는 선택한 기준 탭의 비용으로 계산합니다. 고객사·권역은 예외 비용을 나누지 않으므로 '전체' 탭이 없습니다.</p>
          </Sec>

          <Sec n={2} title="물류비 구성">
            <DataTable columns={[{ label: "분류" }, { label: "정의" }, { label: "고객사 단가에" }]}>
              <tr><td><b>배송 직접비</b></td><td>특정 배송 건에 귀속되는 운전·처리·추가 소요·노선 진입 비용 (3장)</td><td>항상 포함</td></tr>
              <tr><td><b>운영 공통비</b></td><td>정상 운영 비용이지만 특정 배송 건에 귀속할 수 없음 (4장)</td><td>'공통비 포함' 기준에서 그날 그 노선 배송 건에 직접비 비중대로 나눔</td></tr>
              <tr><td><b>예외 비용</b></td><td>평소 운영과 다른 특이 케이스 (5장). 단가에 넣으면 왜곡됨</td><td>나누지 않음 (노선 순위·전체 합계에만)</td></tr>
            </DataTable>
          </Sec>

          <Sec n={3} title="배송 직접비 구성 (배송 건마다)">
            <DataTable columns={[{ label: "시간" }, { label: "측정 구간" }]}>
              {DIRECT.map(([k, v]) => <tr key={k}><td><b>{k}</b></td><td>{v}</td></tr>)}
            </DataTable>
            <p className="small">그날 그 노선의 하루 비용을 아래 기준으로 나눕니다.</p>
            <ul className="small">
              <li><b>시간비</b> (인건비·연장·추가 비용·부가세): 배분 시간 비중</li>
              <li><b>차량비</b>: 차량 운행 시간 비중</li>
              <li><b>유류비·충전비</b>: NAVER 거리 비중</li>
              <li><b>인센티브</b>: 취소 아닌 배송 건 균등</li>
            </ul>
            <p className="small muted">배송이 적은 날은 하루 고정 비용이 적은 건에 몰려 건당 비용이 커집니다.</p>
          </Sec>

          <Sec n={4} title="운영 공통비 항목" lead="정상 운영이라 단가에 포함하되, 배송 건 하나에 귀속할 수 없는 시간·비용">
            <KindTable group="ops" />
          </Sec>

          <Sec n={5} title="예외 비용 항목" lead="평소와 다른 케이스라 고객사 단가에서 뺍니다 (물류비 합계에는 포함)">
            <KindTable group="exc" />
          </Sec>

          <Sec n={6} title="통합 배송 건 · 공유 주소">
            <ul className="small">
              <li><b>통합 배송 건</b>: 같은 날 · 같은 노선 · 같은 식사에 <b>도로명 주소가 같은</b> 배송 건은 1건으로 셉니다. 층·부서만 다른 배송지를 따로 세면 건수가 부풀어 단가가 낮아 보이기 때문입니다.</li>
              <li>주소는 괄호·공백을 정리해 비교하고, 도로명이 없으면 좌표(약 10m)로 봅니다. 취소 건은 묶지 않고, 노선이 다르면 실제로 두 번 간 것이라 따로 셉니다.</li>
              <li>비용 합계는 그대로이고 나누는 건수만 바뀝니다.</li>
            </ul>
            <p className="small"><span className="pt-tag pt-tag-merge">통합</span> 같은 고객사의 여러 배송지(층)를 한 주소로 묶음. 배송 건 아래 작은 글씨 = 통합 전 건수.</p>
            <p className="small"><span className="pt-tag pt-tag-share">공유</span> 서로 다른 고객사가 같은 주소를 씀.</p>
            <ul className="small">
              <li>그 배송의 직접비·운영 공통비는 <b>식수 비중</b>으로 고객사에 나눕니다.</li>
              <li>단가 = 이 고객사 몫 ÷ <b>실제 방문 횟수</b>. 건수까지 식수 비중으로 나누면 비중이 상쇄돼 1회 전체 비용이 되므로 나누지 않습니다.</li>
              <li>식수가 많은 고객사가 방문당 더 많이 부담하므로, 같은 주소 고객사끼리는 <b>1식당 단가</b>가 같은 수준이 됩니다.</li>
              <li>순위 합계 줄은 공유 주소 중복을 뺀 방문 수로 나눕니다. 그래서 고객사 배송 건 합계가 카드보다 많을 수 있지만 비용 합계는 같습니다.</li>
            </ul>
            <p className="small"><b>배송지 트리</b>: 고객사·권역 행을 펼치면 도로명 주소 줄(통합 1건 단위) 아래 ├ 층별 배송지 줄이 나옵니다. '묶인 방식' 칸에 층 묶음인지, 어느 고객사와 몇 % 비중으로 공유하는지 표시합니다. 주소 줄을 누르면 날짜별로 어떤 배송지가 1건으로 묶였는지 봅니다.</p>
            <p className="small"><b>단가 검산</b>: 배송지 표 맨 아래 합계 줄 = 순위 행. 주소 줄 단가는 그 주소만의 단가라, 주소가 여러 곳인 고객사는 순위 행 단가와 다를 수 있습니다. 공유 주소는 층별 직접비 합 + '식수 비중 재배분' 줄 = 주소 줄 직접비입니다.</p>
          </Sec>

          <Sec n={7} title="1식당 단가 읽는 법" lead="계산 오류는 아니지만 값이 높게 나오는 대표 경우입니다. 순위를 볼 때 함께 확인하세요.">
            <DataTable columns={[{ label: "경우" }, { label: "왜 높거나 낮게 나오나" }, { label: "확인 방법" }]}>
              <tr><td><b>방문이 적은 고객사</b></td><td>방문 1~2회·식수 몇 식이면 분모가 작아 값이 크게 튑니다</td><td>배송 건 열에서 방문 횟수 확인</td></tr>
              <tr><td><b>석식 회차</b></td><td>석식은 배송지가 적어 운전 몫이 몇 곳에 몰립니다. 같은 고객사도 석식 1회가 중식의 약 3배인 경우가 있습니다 (실제 비용)</td><td>식사 탭 중식·석식 나눠 보기</td></tr>
              <tr><td><b>직원식 노선</b></td><td>인건비가 녹아 있지 않은 직원식 담당은 비용 0원 → 1식당 0원</td><td>노선 순위에서만 보임 (고객사 순위는 직원식 제외)</td></tr>
              <tr><td><b>입력 전인 달</b></td><td>월 주유액·근무표를 입력하기 전에는 비용이 덜 잡혀 낮게 나옵니다</td><td>상단 '확인 사항', 물류비 화면 입력 상태</td></tr>
              <tr><td><b>영업 직접 방문</b></td><td>영업자가 고객사에 직접 간 비용이 배송 1건에 실린 경우 (분리 예정)</td><td>펼침 → 배송 건별 산출에서 '경로 없음'</td></tr>
            </DataTable>
            <p className="small muted">카드의 1식당 물류비는 예외 비용·직원식까지 포함한 전체 물류비 ÷ 식수라, 고객사 순위 합계 줄의 1식당 단가보다 높습니다.</p>
          </Sec>

          <Sec n={8} title="기준">
            <ul className="small">
              <li><b>기간</b>: {ANALYSIS_FROM_LABEL(from)}. 그 이전은 근무·차량 입력 보정 전이라 제외합니다. 오늘·어제는 배송 기록·비용 배분이 저장되기 전이라, 조회 기간에 걸칠 때만 잘라내고 '확인 사항'에 표시합니다.</li>
              <li><b>직원식</b>: 비용은 똑같이 부담(직접비 + 공통비 몫)하되 따로 합계를 내고, 고객사 순위에서는 제외합니다.</li>
              <li><b>식사 탭</b>: 중식·석식 배송 건 비용 + 그 배송 건에 나눈 운영 공통비 + 그 식사의 예외 비용. 식사를 가를 수 없는 비용(배송 없는 날 등)은 전체 탭에만 들어가므로 중식 + 석식 ≠ 전체입니다.</li>
              <li><b>인센티브</b>: 실제 지급은 담당자별 하루 제품 수·배송지 수 구간 단가지만, 배분은 아직 '취소 아닌 배송 건 균등'이라 식수가 적은 곳에 조금 더 실립니다 (물류비의 약 2%, 보정 예정).</li>
            </ul>
          </Sec>

          {/* [P8-b-1e-4c] 판정 기준 · 2026-11-29 이전 석식 — backend analysis_basis_calc 와 같게 유지 */}
          <Sec n={9} title="판정 기준 · 2026-11-29 이전 석식" lead="금액은 원 단위로 맞추고, 근거가 약한 금액이 많은 곳은 판정을 보류합니다.">
            <DataTable columns={[{ label: "판정" }, { label: "불확실 금액" }, { label: "분모" }]}>
              <tr><td><b>월 합계 판정</b></td><td>근무 기록 미입력 인건비 · 예상 연장 · 유류비 추정 + 필수 점검 (근무 마감 · 배분 저장 · 차량비 입력 · 인센티브 · 매출 행 대조 · 2026-11-30 이후 석식 기록 누락 0)</td><td>그달 물류비</td></tr>
              <tr><td><b>비교 판정</b></td><td>석식 귀속 추정 비용 · 담당 미기록 석식 매출 — 둘 중 나쁜 쪽</td><td>물류비 · 노선 매출</td></tr>
              <tr><td><b>고객사 판정</b></td><td>그 고객사 석식 운행 추정 직접비</td><td>공통비 포함 비용 + 추정</td></tr>
            </DataTable>
            <ul className="small">
              <li><b>판정 가능</b> = 불확실 비중 1% 미만 · <b>참고 (소액 불확실)</b> = 1% 이상이지만 10만 원 미만 · <b>판정 보류</b> = 1% 이상이고 10만 원 이상. 월 상태 = 판정 보류 → 잠정 → 내부 확정 (외부 대사 전) → 확정</li>
              <li><b>2026-11-29 이전 석식</b>: 석식은 중식과 따로 배송됐지만 배송 기록은 중식 1건뿐입니다. 식사 구분은 상품 기준(석식 상품)으로 봅니다.</li>
              <li><b>석식 이동</b>: 같은 고객사의 다른 배송 기록이 석식 운행으로 분리돼 있으면 그 노선으로 매출을 옮깁니다. 운행 기록이 없으면 <b>석식 노선 미기록 [미귀속]</b> 줄에 둡니다 — 어느 노선인지 추측하지 않습니다. 금액·합계는 그대로입니다.</li>
              <li><b>석식 귀속 추정</b>: 미기록 석식의 운행비 = 그 고객사 2026-11-30 이후 석식 방문 직접비 중앙값 × 석식일. 토글을 켤 때만 고객사에 더하고 같은 금액을 '석식 운행비 조정 (노선 미상)' 줄에서 빼므로 합계는 같습니다. 상단 '추정·예상 포함'(유류비)과 별개입니다.</li>
              <li><b>석식 포함 N</b> (물류비·매출 관리): 석식 상품 매출 중 중식 배송 기록에 붙은 금액. 순매출에 이미 들어 있고 노선·식사 귀속만 다릅니다. 2026-11-30 이후에 생기면 석식 기록 누락 경고입니다.</li>
              <li><b>식사 탭</b>: 2026-11-29 이전은 비용 쪽 석식 기록이 없어 중식·석식 비교를 판정 보류로 표시합니다. 비교는 전체 탭 또는 2026-11-30 이후 기간으로 보세요.</li>
            </ul>
          </Sec>
        </div>
      )}
    </Panel>
  );
}
// END terms.tsx
