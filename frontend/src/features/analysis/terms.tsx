import { useState } from "react";
import Panel from "@/components/ui/Panel";
import DataTable from "@/components/ui/DataTable";

/* [P8-a-4] 분석 화면 용어·산정 기준 — backend analysis_calc 정의와 같게 유지 */
export const ANALYSIS_FROM_LABEL = (d: string) => `${d}부터 물류비 적용 · 오늘·어제 제외`;

export default function TermsPanel({ from }: { from: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Panel
      title="용어·산정 기준"
      desc="숫자를 읽기 전에 확인하세요. 모든 금액은 부가세 제외."
      right={
        <label className="check">
          <input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} />
          펼치기
        </label>
      }
    >
      {open ? (
        <>
          <DataTable columns={[{ label: "구분" }, { label: "정의" }, { label: "포함 항목" }, { label: "고객사 단가" }]}>
            <tr>
              <td><b>물류비</b></td>
              <td>노선(계정)×일 비용 전체. 물류비 화면과 같은 숫자</td>
              <td>인건비·예상 연장·추가 비용·부가세·차량비·유류비·인센티브</td>
              <td>-</td>
            </tr>
            <tr>
              <td><b>배송 직접비</b></td>
              <td>배송 건 하나에 귀속되는 비용</td>
              <td>들어오는 운전, 처리, 추가 소요(정차·경유, 30분까지), 노선 진입 몫</td>
              <td>항상 포함</td>
            </tr>
            <tr>
              <td><b>운영 공통비</b></td>
              <td>정상 운영 비용이지만 특정 배송 건에 귀속할 수 없음</td>
              <td>출발 전 준비, 복귀, 복귀 후, 회차 사이 대기, 배송 외 근무(월급제 8시간 중 운행 외), 동승</td>
              <td>공통비 포함 기준에서 그날 그 노선 배송 건에 직접비 비중대로 나눔</td>
            </tr>
            <tr>
              <td><b>예외 비용</b></td>
              <td>특이 케이스. 고객사 단가에 넣으면 왜곡됨</td>
              <td>장시간 공백(추가 소요 30분 초과분), 배송 없는 날, 계정 미지정</td>
              <td>나누지 않고 따로 표시 (노선 순위·전체 합계에만)</td>
            </tr>
          </DataTable>
          <p className="small mt"><b>배송 건당 비용</b>: 총 단가 = 물류비 ÷ 배송 건 (손익 판단) · 정상 단가 = (물류비 − 예외 비용) ÷ 배송 건 (평소 수준) · 배송 단가 = 직접비 ÷ 배송 건 (배송지끼리 비교).</p>
          <p className="small"><b>직접비 배분</b>: 그날 그 노선 하루 비용을 시간비(인건비 등)는 운전·처리·추가 소요·진입 시간 비중, 차량비는 차량 운행 시간 비중, 유류비는 NAVER 거리 비중, 인센티브는 취소 아닌 배송 건 균등으로 나눔. 배송이 적은 날은 건당 비용이 커짐.</p>
          <p className="small"><b>기간</b>: {ANALYSIS_FROM_LABEL(from)}. 그 이전은 근무·차량 입력이 완전하지 않아 제외(입력 보정 후 앞당김). 오늘·어제는 배송 기록이 확정되지 않아 제외.</p>
          <p className="small"><b>직원식</b>: 비용은 똑같이 부담하되 따로 합계, 고객사 순위에서는 제외.</p>
        </>
      ) : (
        <p className="small muted">물류비 = 배송 직접비 + 운영 공통비 + 예외 비용. 펼치면 정의·포함 항목·단가 산식을 봅니다.</p>
      )}
    </Panel>
  );
}
