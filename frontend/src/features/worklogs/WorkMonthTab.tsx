import { useEffect, useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import Chip from "@/components/ui/Chip";
import Button from "@/components/ui/Button";
import ExportModal from "./ExportModal";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import type { ManagerRow } from "@/api/masters";
import { INCOME_LABEL } from "@/api/workers";
import { OFF_LABEL, getWorkMonth, hmm, isMonthly } from "@/api/worklogs";
import type { WorkMonthView } from "@/api/worklogs";
import { errText } from "@/lib/form";
import { num, todayKst, won } from "@/lib/format";
import BulkOffModal from "./BulkOffModal";
import CloseModal from "./CloseModal";
import WorkPersonModal from "./WorkPersonModal";

type Filter = "all" | "labor" | "business";
const FILTERS: Array<[Filter, string]> = [["all", "전체"], ["labor", "근로소득"], ["business", "사업소득"]];
const WD = "일월화수목금토";

type Props = {
  month: string; onMonth: (m: string) => void;
  managers: ManagerRow[]; canEdit: boolean; onSaved: () => void;
};

export default function WorkMonthTab({ month, onMonth, managers, canEdit, onSaved }: Props) {
  const [view, setView] = useState<WorkMonthView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [ver, setVer] = useState(0);
  const [edit, setEdit] = useState<{ wid: number; day: number | null } | null>(null);
  const [note, setNote] = useState("");
  const [exp, setExp] = useState(false);
  const [bulk, setBulk] = useState<number | null>(null);   // 휴무 일괄 창: 열린 날짜
  const [closing, setClosing] = useState(false);   // 마감 관리 창
  const [closeNote, setCloseNote] = useState("");   // 마감 창 바로가기 → 저장 결과 (마감 창에 표시)

  useEffect(() => {
    let alive = true;
    setLoading(true);
    getWorkMonth(`${month}-01`)
      .then((v) => { if (alive) { setView(v); setError(""); } })
      .catch((e) => { if (alive) { setView(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [month, ver]);
  useEffect(() => { setNote(""); setEdit(null); setExp(false); setBulk(null); setClosing(false); setCloseNote(""); }, [month]);
  const canBulk = canEdit && !!view && !view.closed;

  const [y, m] = month.split("-").map(Number);
  const all = view?.people ?? [];
  const days = useMemo(() => Array.from({ length: view?.last_day ?? 0 }, (_, i) => i + 1), [view]);
  const people = useMemo(() => all.filter((p) => filter === "all" || p.sheet === filter), [all, filter]);
  const tot = useMemo(() => people.reduce((a, p) => ({
    days: a.days + p.summary.days, paid: a.paid + p.summary.paid_min, base: a.base + p.summary.base,
    sheet: a.sheet + p.pay.sheet.total, ot: a.ot + p.summary.ot_min, otPay: a.otPay + (p.pay.ot_allow ?? 0),
    exp: a.exp + (p.pay.expected?.total ?? p.pay.sheet.total),
    wkd: a.wkd + p.summary.weekend_days, wkm: a.wkm + p.summary.weekend_min, off: a.off + Object.keys(p.offs).length,
    allow: a.allow + p.allow.daily + p.allow.special + p.allow.manual + p.allow.weekend,
  }), { days: 0, paid: 0, base: 0, sheet: 0, ot: 0, otPay: 0, exp: 0, wkd: 0, wkm: 0, off: 0, allow: 0 }), [people]);
  const count = (f: Filter) => all.filter((p) => f === "all" || p.sheet === f).length;
  const editing = edit ? all.find((p) => p.worker_id === edit.wid) ?? null : null;

  return (
    <Panel
      title={`${y}년 ${m}월 · ${num(people.length)}명`}
      right={
        <>
          {view && (
            <Button size="sm" onClick={() => setClosing(true)} title="마감 점검·마감·해제·이력">
              {view.closed ? "✓ 마감됨 · 이력" : "마감 점검"}
            </Button>
          )}
          <div className="seg">
            {FILTERS.map(([k, label]) => (
              <button key={k} type="button" className={filter === k ? "on" : undefined} onClick={() => setFilter(k)}>
                {label} {num(count(k))}
              </button>
            ))}
          </div>
          <input type="month" className="input input-sm" value={month} onChange={(e) => e.target.value && onMonth(e.target.value)} />
          {canBulk && (
            <Button size="sm" onClick={() => { const t = todayKst(); setBulk(t.startsWith(month) ? Number(t.slice(8)) : 1); }}>
              휴무 일괄 지정
            </Button>
          )}
          {view && <Button size="sm" variant="primary" onClick={() => setExp(true)}>근무표 다운로드</Button>}
        </>
      }
      desc={<>
        <b>이름</b>을 누르면 그 사람의 한 달 입력, <b>날짜 칸</b>을 누르면 같은 창이 그날로 열립니다.
        <b> 근무표 지급</b> = 엑셀 총지급액 = 기본급 + 인센티브(데일리·특수 수당·수기) + 주말특별수당, 부가세 대상은 이 합계에 10% (초과수당 제외).
        회색 <b>예상</b> 칸은 초과 기준이 있는 사람만 참고로 표시하며 엑셀에는 들어가지 않습니다.
        {" "}<b>휴</b> = 휴무(사유는 관리용, 엑셀 제외), <b>!</b> = 어제까지 근무 요일인데 근무·휴무가 없는 날, 파란 테두리 = 주말 근무,
        {" "}<b className="wl-cin-early">주황 출근 시각</b> = 조기 출근 인정.
        {" "}<b>날짜 머리글</b>을 누르면 그날부터 여러 날짜 × 여러 명의 휴무를 한 번에 지정·해제합니다 (공휴일·연휴·공장 휴무).
      </>}
    >
      {error && <ErrorBox message={error} />}
      {view?.allow_error && <ErrorBox message={view.allow_error} />}
      {note && <div className="notice mt">✓ {note}</div>}
      {loading && !view ? (
        <Spinner />
      ) : people.length === 0 ? (
        <div className="muted small">이 달 근무 기록·대상이 없습니다.</div>
      ) : (
        <div className="tbl-wrap">
          <table className="tbl wl-month">
            <thead>
              <tr>
                <th className="wl-name">이름</th>
                {days.map((d) => {
                  const w = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
                  return (
                    <th key={d} className={w === 0 ? "wl-sun" : w === 6 ? "wl-sat" : undefined}>
                      {canBulk ? (
                        <button type="button" className="wl-dayhead" onClick={() => setBulk(d)}
                          title={`${d}일 여러 명 휴무 지정·해제`}>{d}<br />{WD[w]}</button>
                      ) : <>{d}<br />{WD[w]}</>}
                    </th>
                  );
                  
                })}
                <th className="num">근무일</th>
                <th className="num">주말 근무</th>
                <th className="num">휴무</th>                
                <th className="num">유급시간</th>
                <th className="num">기본급</th>
                <th className="num">인센티브·수당</th>
                <th className="num">근무표 지급</th>
                <th className="num wl-exp">계약 외</th>
                <th className="num wl-exp">예상 초과수당</th>
                <th className="num wl-exp">예상 총액</th>
              </tr>
            </thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.worker_id} className={p.active ? undefined : "off"}>
                  <td className="wl-name">
                    <div className="wl-namecell">
                      <span className="wl-who">
                        <button type="button" className="wl-namebtn" onClick={() => setEdit({ wid: p.worker_id, day: null })}
                          title="한 달 입력 열기">{p.name}</button>
                        <span className="muted small">{INCOME_LABEL[p.income_type]}{isMonthly(p) ? " · 월급제" : ""}</span>
                      </span>
                      {Object.values(p.days).some((l) => l.ride_along) && (
                        <span className="wl-flags">
                          <Chip tone="internal" title="동승 근무 — 담당·차량 판정에서 제외">동승 {Object.values(p.days).filter((l) => l.ride_along).length}일</Chip>
                        </span>
                      )}                      
                      {(p.summary.nocontract > 0 || p.missing_days.length > 0) && (
                        <span className="wl-flags">
                          {p.summary.nocontract > 0 && <Chip tone="danger">계약 없는 날 {p.summary.nocontract}</Chip>}
                          {p.missing_days.length > 0 && <Chip tone="caution">미입력 {p.missing_days.length}</Chip>}
                        </span>
                      )}
                    </div>
                  </td>
                  {days.map((d) => {
                    const lg = p.days[String(d)];
                    const off = p.offs[String(d)];
                    const w = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
                    const wk = w === 0 || w === 6;
                    const open = () => setEdit({ wid: p.worker_id, day: d });
                    return (
                      <td key={d}>
                        {lg ? (
                          <button type="button" className={`wl-cell${lg.no_contract ? " wl-bad" : ""}${wk ? " wl-wkend" : ""}`} onClick={open}
                            title={`${lg.ride_along ? "동승 · " : ""}${wk ? "주말 근무 · " : ""}출근 ${lg.clock_in}${lg.punch_in ? ` (지문 ${lg.punch_in})` : ""}${lg.early_ok ? " · 조기 출근 인정" : ""} · 퇴근 ${lg.clock_out} · 휴게 ${lg.sheet_break ?? 0}분${lg.memo ? ` · ${lg.memo}` : ""}`}>
                            <span className={lg.early_ok ? "wl-cin-early" : undefined}>{lg.clock_in}</span><span>{lg.clock_out}</span><b>{hmm(lg.paid_min)}</b>
                            {lg.ride_along && <span className="wl-ride">동승</span>}                            
                          </button>
                        ) : off ? (
                          <button type="button" className="wl-cell wl-offcell" onClick={open}
                            title={`휴무 · ${OFF_LABEL[off.reason]}${off.memo ? ` · ${off.memo}` : ""}`}>
                            <span>휴</span><span>{OFF_LABEL[off.reason].slice(0, 2)}</span>
                          </button>
                        ) : p.missing_days.includes(d) ? (
                          <button type="button" className="wl-cell wl-empty wl-miss" onClick={open}
                            aria-label={`${d}일 미입력`} title="근무 요일인데 근무·휴무 기록이 없습니다">!</button>
                        ) : (
                          <button type="button" className="wl-cell wl-empty" onClick={open} aria-label={`${d}일 입력`}>·</button>
                        )}
                      </td>
                    );
                  })}
                  <td className="num">{num(p.summary.days)}</td>
                  <td className="num">{p.summary.weekend_days ? `${num(p.summary.weekend_days)}일 · ${hmm(p.summary.weekend_min)}` : "-"}</td>
                  <td className="num">{Object.keys(p.offs).length || "-"}</td>
                  <td className="num">{hmm(p.summary.paid_min)}</td>
                  <td className="num">{won(p.summary.base)}</td>
                  <td className="num" title={`데일리 ${won(p.allow.daily)} + 특수 ${won(p.allow.special)}${p.allow.manual ? ` + 수기 ${won(p.allow.manual)}` : ""} + 주말특별 ${won(p.allow.weekend)}`}>
                    {won(p.allow.daily + p.allow.special + p.allow.manual + p.allow.weekend)}
                    {p.allow.pending_days > 0 && <div className="muted small">고객사 수 미입력 {p.allow.pending_days}일</div>}
                  </td>
                  <td className="num" title={`공급가 ${won(p.pay.sheet.supply)} + 부가세 ${won(p.pay.sheet.vat)}`}><b>{won(p.pay.sheet.total)}</b></td>
                  <td className="num wl-exp">{hmm(p.summary.ot_min)}</td>
                  <td className="num wl-exp">{p.pay.ot_allow == null ? "기준 없음" : won(p.pay.ot_allow)}</td>
                  <td className="num wl-exp">{p.pay.expected ? won(p.pay.expected.total) : "-"}</td>
                </tr>
              ))}
              <tr className="wl-total">
                <td className="wl-name">합계</td>
                <td colSpan={days.length} />
                <td className="num">{num(tot.days)}</td>
                <td className="num">{tot.wkd ? `${num(tot.wkd)}일 · ${hmm(tot.wkm)}` : "-"}</td>
                <td className="num">{tot.off || "-"}</td>
                <td className="num">{hmm(tot.paid)}</td>
                <td className="num">{won(tot.base)}</td>
                <td className="num">{won(tot.allow)}</td>
                <td className="num">{won(tot.sheet)}</td>
                <td className="num wl-exp">{hmm(tot.ot)}</td>
                <td className="num wl-exp">{won(tot.otPay)}</td>
                <td className="num wl-exp" title="기준 없는 사람은 근무표 지급액으로 합산">{won(tot.exp)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {editing && view && (
        <WorkPersonModal
          key={`${editing.worker_id}-${month}`}
          person={editing} month={month} lastDay={view.last_day} focusDay={edit?.day ?? null}
          closed={view.closed} canEdit={canEdit} managers={managers}
          onClose={() => setEdit(null)}
          onSaved={(msg) => { setEdit(null); if (closing) setCloseNote(msg); else setNote(msg); setVer((v) => v + 1); onSaved(); }}
        />
      )}
      {exp && view && (
        <ExportModal month={month} lastDay={view.last_day} people={all} onClose={() => setExp(false)} />
      )}
      {bulk != null && view && (
        <BulkOffModal
          key={`${month}-${bulk}`}
          month={month} lastDay={view.last_day} day={bulk} people={all} closed={view.closed}
          onClose={() => setBulk(null)}
          onSaved={(msg) => { setBulk(null); setNote(msg); setVer((v) => v + 1); onSaved(); }}
        />
      )}
      {closing && view && !editing && (
        <CloseModal month={month} canEdit={canEdit} note={closeNote}
          onClose={() => { setClosing(false); setCloseNote(""); }}
          onJump={(wid, day) => { setCloseNote(""); setEdit({ wid, day }); }}
          onChanged={(msg) => { setClosing(false); setCloseNote(""); setNote(msg); setVer((v) => v + 1); onSaved(); }}
        />
      )}
    </Panel>
  );
}
