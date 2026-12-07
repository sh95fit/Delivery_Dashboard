/** [P7-1b-3] 기간 선택 — 일·주·월·연 단위(이전/다음 이동) + 직접 기간. 매출 관리 등에서 같이 쓴다.
 *  주 = 월요일 시작. 진행 중인 주·월·연은 오늘까지로 자름. 날짜는 KST 기준 YYYY-MM-DD */
import { useEffect, useState } from "react";
import Button from "@/components/ui/Button";
import { monthRange, todayKst } from "@/lib/format";

export type Gran = "day" | "week" | "month" | "year" | "range";
export type Period = { gran: Gran; from: string; to: string };

const GRANS: Array<[Gran, string]> = [["day", "일"], ["week", "주"], ["month", "월"], ["year", "연"], ["range", "기간"]];
const NOW: Record<Exclude<Gran, "range">, string> = { day: "오늘", week: "이번 주", month: "이번 달", year: "올해" };

export function addDays(d: string, n: number): string {
  const t = new Date(`${d}T00:00:00Z`);
  t.setUTCDate(t.getUTCDate() + n);
  return t.toISOString().slice(0, 10);
}
export const daysOf = (p: { from: string; to: string }) =>
  Math.round((Date.parse(`${p.to}T00:00:00Z`) - Date.parse(`${p.from}T00:00:00Z`)) / 86400000) + 1;
const cut = (to: string) => { const t = todayKst(); return to > t ? t : to; };

/** anchor 날짜가 속한 단위 기간 */
export function periodOf(gran: Gran, anchor: string): Period {
  if (gran === "week") {
    const wd = (new Date(`${anchor}T00:00:00Z`).getUTCDay() + 6) % 7;
    const from = addDays(anchor, -wd);
    return { gran, from, to: cut(addDays(from, 6)) };
  }
  if (gran === "month") {
    const [from, to] = monthRange(anchor.slice(0, 7));
    return { gran, from, to: cut(to) };
  }
  if (gran === "year") {
    const y = anchor.slice(0, 4);
    return { gran, from: `${y}-01-01`, to: cut(`${y}-12-31`) };
  }
  return { gran, from: anchor, to: anchor };
}

/** 기본값: 이번 달 1일 ~ 오늘 */
export const thisMonth = (): Period => periodOf("month", todayKst());

function shifted(p: Period, dir: 1 | -1): Period {
  if (p.gran === "day") return periodOf("day", addDays(p.from, dir));
  if (p.gran === "week") return periodOf("week", addDays(p.from, 7 * dir));
  if (p.gran === "month") {
    const [y, m] = p.from.split("-").map(Number);
    return periodOf("month", new Date(Date.UTC(y, m - 1 + dir, 1)).toISOString().slice(0, 10));
  }
  return periodOf("year", `${Number(p.from.slice(0, 4)) + dir}-01-01`);
}

export default function PeriodPicker({ value, onChange, maxDays = 400 }: {
  value: Period; onChange: (p: Period) => void; maxDays?: number;
}) {
  const today = todayKst();
  const [f, setF] = useState(value.from);
  const [t, setT] = useState(value.to);
  useEffect(() => { setF(value.from); setT(value.to); }, [value.from, value.to]);

  const g = value.gran;
  const pick = (k: Gran) => {
    if (k === g) return;
    onChange(k === "range" ? { ...value, gran: "range" } : periodOf(k, value.to));
  };
  const next = g === "range" ? null : shifted(value, 1);
  const err = !f || !t ? "날짜를 고르세요" : f > t ? "시작일이 종료일보다 늦습니다"
    : daysOf({ from: f, to: t }) > maxDays ? `${maxDays}일 이내로 고르세요` : "";
  const years = Array.from({ length: 5 }, (_, i) => String(Number(today.slice(0, 4)) - i));

  return (
    <div className="pp">
      <div className="seg seg-r">{/* [P7-1b-4] 둥근 탭 */}
        {GRANS.map(([k, label]) => (
          <button key={k} type="button" className={g === k ? "on" : undefined} onClick={() => pick(k)}>{label}</button>
        ))}
      </div>
      {g === "range" ? (
        <>
          <input type="date" className="input" value={f} max={today} onChange={(e) => setF(e.target.value)} />
          <span>~</span>
          <input type="date" className="input" value={t} max={today} onChange={(e) => setT(e.target.value)} />
          <Button variant="primary" disabled={!!err || (f === value.from && t === value.to)}
            onClick={() => onChange({ gran: "range", from: f, to: t })}>조회</Button>
          {err && <span className="form-error">{err}</span>}
        </>
      ) : (
        <>
          <Button className="pp-arrow" aria-label="이전 기간" onClick={() => onChange(shifted(value, -1))}>‹</Button>
          {g === "month" ? (
            <input type="month" className="input" value={value.from.slice(0, 7)} max={today.slice(0, 7)}
              onChange={(e) => e.target.value && onChange(periodOf("month", `${e.target.value}-01`))} />
          ) : g === "year" ? (
            <select className="input" value={value.from.slice(0, 4)}
              onChange={(e) => onChange(periodOf("year", `${e.target.value}-01-01`))}>
              {years.map((y) => <option key={y} value={y}>{y}년</option>)}
            </select>
          ) : (
            <input type="date" className="input" value={value.from} max={today}
              onChange={(e) => e.target.value && onChange(periodOf(g, e.target.value))} />
          )}
          <Button className="pp-arrow" aria-label="다음 기간" disabled={!next || next.from > today}
            onClick={() => next && onChange(next)}>›</Button>
          <Button disabled={periodOf(g, today).from === value.from}
            onClick={() => onChange(periodOf(g, today))}>{NOW[g]}</Button>
        </>
      )}
      <span className="muted small">{value.from} ~ {value.to} · {daysOf(value)}일</span>
    </div>
  );
}
