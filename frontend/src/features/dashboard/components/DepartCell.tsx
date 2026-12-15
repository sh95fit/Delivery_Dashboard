import type { Depart } from "@/api/types";

/* [P8-0b-3] 첫 출발 시각 셀 (관제 표 · 매니저별 현황 공용) */
const hm = (iso: string) =>
  new Date(iso).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hour12: false });

export function departView(d?: Depart | null): { text: string; title: string; muted: boolean } {
  if (!d) return { text: "-", title: "첫 배송지 완료 전 (또는 경로 수집 전)", muted: true };
  if (d.at) {
    const same = d.basis === "same" ? " · 첫 배송지가 출발지와 같은 자리" : "";
    return {
      text: hm(d.at),
      title: `첫 배송지 완료 ${d.first_done ? hm(d.first_done) : "-"} - 출발지->첫 배송지 운전 ${d.drive_min}분 (NAVER)${same}`,
      muted: false,
    };
  }
  if (d.basis === "unreachable") return { text: "연결 불가", title: "첫 배송지까지 NAVER 경로가 없어 출발 시각을 역산할 수 없음", muted: true };
  return { text: "추정 불가", title: "첫 구간이 출발지에서 시작하지 않음 (11/29 이전 석식 등)", muted: true };
}

export function DepartCell({ d }: { d?: Depart | null }) {
  const v = departView(d);
  return <span className={v.muted ? "muted small" : undefined} title={v.title}>{v.text}</span>;
}
