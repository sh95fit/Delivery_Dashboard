import { useEffect, useMemo, useRef, useState } from "react";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import { nowHms } from "@/components/ui/SaveNote";
import type { ManagerRow } from "@/api/masters";
import { INCOME_LABEL } from "@/api/workers";
import { END_MODE_LABEL, OFF_LABEL, deleteWorkLog, getWorkDay, hmm, saveWorkDay } from "@/api/worklogs";
import type { WorkDayItem, WorkDayView, WorkLogInput } from "@/api/worklogs";
import { errText } from "@/lib/form";
import { num, todayKst } from "@/lib/format";
import { EMPTY_FORM, contractText, defaultBreak, defaultIn, earlyAble, isDefaultBreak, isDefaultIn, logToForm, preview, sameForm, toInput } from "./calc";
import type { LogForm } from "./calc";

const WD = "일월화수목금토";
const wd = (d: string) => WD[new Date(`${d}T00:00:00Z`).getUTCDay()];
function shift(d: string, n: number) {
  const t = new Date(`${d}T00:00:00Z`);
  t.setUTCDate(t.getUTCDate() + n);
  return t.toISOString().slice(0, 10);
}
const initOf = (it: WorkDayItem) => logToForm(it.log, it.contract, it.off);

type Props = { date: string; onDate: (d: string) => void; managers: ManagerRow[]; canEdit: boolean; canDel: boolean; reloadKey?: number };
type Result = { at: string; saved: number; unchanged: number; warns: Record<string, string[]> };

export default function WorkDayTab({ date, onDate, managers, canEdit, canDel, reloadKey = 0 }: Props) {
  const [view, setView] = useState<WorkDayView | null>(null);
  const [forms, setForms] = useState<Record<number, LogForm>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const outRefs = useRef<Record<number, HTMLInputElement | null>>({});

  async function load(d: string) {
    setLoading(true);
    try {
      const v = await getWorkDay(d);
      setView(v);
      setForms(Object.fromEntries(v.items.map((it) => [it.worker_id, initOf(it)])));
      setError("");
    } catch (e) {
      setView(null);
      setError(errText(e));
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { setResult(null); load(date); }, [date]);

  const rows = useMemo(() => (view?.items ?? []).map((it) => {
    const init = initOf(it);
    const f = forms[it.worker_id] ?? init;
    const dirty = !sameForm(f, init);
    return { it, f, dirty, pv: preview(it.contract, f), cleared: dirty && !!it.log && f.out === "" };
  }), [view, forms]);

  const toSave = rows.filter((r) => r.dirty && r.f.out !== "");
  const blocked = toSave.filter((r) => r.pv.err || !r.it.contract);
  const needOut = rows.filter((r) => r.dirty && !r.it.log && r.f.out === "");
  const dirtyCount = rows.filter((r) => r.dirty).length;
  // 월 표 팝업에서 저장하면 다시 불러옴 (입력 중인 값이 있으면 덮어쓰지 않음)
  useEffect(() => { if (reloadKey && dirtyCount === 0) load(date); }, [reloadKey]);
  const locked = !canEdit || !view || view.closed || view.future;
  const delLocked = !canDel || !view || view.closed || view.future;   // 삭제 = D 권한
  const sortedManagers = useMemo(
    () => managers.filter((m) => m.name).sort((a, b) => (a.name ?? "").localeCompare(b.name ?? "", "ko", { numeric: true })),
    [managers],
  );

  function set(wid: number, patch: Partial<LogForm>) {
    setForms((s) => ({ ...s, [wid]: { ...(s[wid] ?? EMPTY_FORM), ...patch } }));
  }
  function go(d: string) {
    if (d === date) return;
    if (dirtyCount > 0 && !confirm(`저장하지 않은 입력 ${dirtyCount}건이 있습니다. 취소하고 이동할까요?`)) return;
    onDate(d);
  }
  function next(i: number) {
    for (let k = i + 1; k < rows.length; k++) {
      const el = outRefs.current[rows[k].it.worker_id];
      if (el && !el.disabled) { el.focus(); return; }
    }
  }

  async function save() {
    if (!view || toSave.length === 0) return;
    setBusy(true);
    try {
      const body: WorkLogInput[] = toSave.map(({ it, f }) => ({ worker_id: it.worker_id, ...toInput(it.contract, f) }));
      const r = await saveWorkDay(view.date, body);
      await load(view.date);
      setResult({ at: nowHms(), saved: r.saved, unchanged: r.unchanged, warns: r.warns });
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(it: WorkDayItem) {
    if (!view || !it.log) return;
    if (!confirm(`${it.name}님의 ${view.date} 기록을 삭제할까요? (비근무 처리 · 삭제 이력은 남음)`)) return;
    setBusy(true);
    try {
      await deleteWorkLog(it.log.id);
      await load(view.date);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const worked = rows.filter((r) => r.it.log).length;

  return (
    <Panel
      title={`${date} (${wd(date)}) · 근무 ${num(worked)}명 / 대상 ${num(rows.length)}명`}
      right={
        <>
          {view?.closed && <Chip tone="warn">마감된 달 · 수정 불가</Chip>}
          {view?.future && <Chip tone="caution">미래 날짜</Chip>}
          <Button size="sm" onClick={() => go(shift(date, -1))} aria-label="전날">◀</Button>
          <input type="date" className="input input-sm" value={date} onChange={(e) => e.target.value && go(e.target.value)} />
          <Button size="sm" onClick={() => go(shift(date, 1))} aria-label="다음날">▶</Button>
          <Button size="sm" onClick={() => go(todayKst())}>오늘</Button>
          {canEdit && (
            <Button size="sm" variant="primary" onClick={save}
              disabled={locked || busy || toSave.length === 0 || blocked.length > 0 || needOut.length > 0}>
              {busy ? "저장 중…" : `${num(toSave.length)}건 저장`}
            </Button>
          )}
        </>
      }
      desc={<>
        출근·휴게는 계약 기본값이 <span className="wl-def-sample">회색</span>으로 채워져 있습니다.
        퇴근(지문)만 입력하고, 지문 출근이 지정보다 늦은 날이나 휴게가 다른 날만 고치세요 (고친 값은 검정).
        지문이 지정보다 빠르면 지정 시각으로 인정 (그날만 출근을 앞당겼으면 출근 칸 아래 '조기 출근 인정' 체크 → 지문 시각 그대로). 휴게 = 실제 휴게 시간 (인력 계약이 무급 휴게면 유급시간에서 빼고, 유급 휴게면 빼지 않음). 기록이 없는 날은 비근무입니다.
        휴무 지정·해제는 월 표 → 한 달 입력의 근무/휴무 칸에서 합니다.
      </>}
    >
      {error && <ErrorBox message={error} />}
      {result && (
        <div className="notice mt">
          ✓ {result.at} 저장 {num(result.saved)}건{result.unchanged ? ` · 기존과 같아 건너뜀 ${num(result.unchanged)}건` : ""}
          {Object.entries(result.warns).map(([n, ws]) => <div key={n} className="wl-warn">⚠ {n}: {ws.join(", ")}</div>)}
        </div>
      )}
      {blocked.length > 0 && (
        <div className="wl-block">
          저장 불가 {blocked.length}건: {blocked.map((r) => `${r.it.name}(${r.pv.err || "계약 없음"})`).join(", ")}
        </div>
      )}
      {needOut.length > 0 && (
        <div className="wl-block">
          퇴근 입력 필요 {needOut.length}건: {needOut.map((r) => r.it.name).join(", ")}
          {" "}(출근·휴게·메모만 바꾼 상태 — 퇴근을 넣거나 원래대로 되돌리세요)
        </div>
      )}
      {loading ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <div className="muted small">이 날짜에 근무 대상(입사일~퇴사일 안 · 시급 계약)이 없습니다.</div>
      ) : (
        <DataTable columns={["이름", "지정", "출근(지문)", "퇴근(지문)", "휴게(분)", "그날 계정", "퇴근 방식", "메모",
          { label: "유급", num: true }, "상태", ""]}>
          {rows.map(({ it, f, dirty, pv, cleared }, i) => {
            const c = it.contract;
            const dis = locked || !c || !!it.off;
            const cls = [it.active ? "" : "off", dirty ? "wl-dirty" : ""].filter(Boolean).join(" ");
            return (
              <tr key={it.worker_id} className={cls || undefined}>
                <td>{it.name} <span className="muted small">{INCOME_LABEL[it.income_type]}</span></td>
                <td className="small">{c ? contractText(c) : <Chip tone="danger">계약 없음</Chip>}</td>
                <td>
                  <input type="time" className={`input input-sm wl-time${isDefaultIn(c, f.punch) ? " wl-def" : ""}`}
                    value={f.punch} disabled={dis}
                    onChange={(e) => set(it.worker_id, { punch: e.target.value })}
                    onBlur={() => { if (!f.punch) set(it.worker_id, { punch: defaultIn(c) }); }} />
                  {pv.cin != null && toMinSafe(f.punch) !== pv.cin && <div className="muted small">인정 {hmm(pv.cin)}</div>}
                  {(earlyAble(c, f.punch) || f.early) && (
                    <label className={`wl-early${f.early ? " on" : ""}`} title="그날 한시적으로 출근 시각을 앞당긴 경우만 체크 — 지문 시각 그대로 인정">
                      <input type="checkbox" checked={f.early} disabled={dis}
                        onChange={(e) => set(it.worker_id, { early: e.target.checked })} /> 조기 출근 인정
                    </label>
                  )}                  
                </td>
                <td>
                  <input type="time" className="input input-sm wl-time" value={f.out} disabled={dis}
                    ref={(el) => { outRefs.current[it.worker_id] = el; }}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); next(i); } }}
                    onChange={(e) => set(it.worker_id, { out: e.target.value })} />
                </td>
                <td>
                  <input type="number" min={0} max={600} className={`input input-sm wl-num${isDefaultBreak(c, f.brk) ? " wl-def" : ""}`}
                    value={f.brk} disabled={dis}
                    onChange={(e) => set(it.worker_id, { brk: e.target.value })}
                    onBlur={() => { if (f.brk === "" && c) set(it.worker_id, { brk: String(defaultBreak(c)) }); }} />
                </td>
                <td>
                  <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                    <select className="input input-sm wl-sel" style={{ width: 230, minWidth: 230, flex: "0 0 230px" }} value={f.mid} disabled={dis}
                      onChange={(e) => set(it.worker_id, { mid: e.target.value })}>
                      <option value="">고정: {it.fixed_manager_name ?? "없음"}</option>
                      {sortedManagers.map((m) => <option key={m.manager_id} value={m.manager_id}>{m.name}</option>)}
                    </select>
                    <label className="small" style={{ whiteSpace: "nowrap" }}
                      title="다른 노선에 함께 타서 교육·인수인계한 날 — 인건비는 고른 계정으로, 담당·차량은 그 계정의 고정 담당 그대로">
                      <input type="checkbox" checked={f.ride} disabled={dis}
                        onChange={(e) => set(it.worker_id, { ride: e.target.checked })} /> 동승
                    </label>
                  </div>
                </td>
                <td>
                  <select className="input input-sm" value={f.end ?? ""} disabled={dis} title="그날만 다르게 (기본 = 인력 › 계약 조건의 퇴근 방식)"
                    onChange={(e) => set(it.worker_id, { end: e.target.value })}>
                    <option value="">계약 · {END_MODE_LABEL[c?.end_mode ?? "return"]}</option>
                    <option value="return">{END_MODE_LABEL.return}</option>
                    <option value="last_stop">{END_MODE_LABEL.last_stop}</option>
                  </select>
                </td>
                <td>
                  <input className="input input-sm wl-memo" value={f.memo} maxLength={200} disabled={dis}
                    onChange={(e) => set(it.worker_id, { memo: e.target.value })} />
                </td>
                <td className="num">
                  {pv.err ? <Chip tone="danger">{pv.err}</Chip> : f.out ? hmm(pv.paid) : ""}
                  {!dirty && it.log?.ot_min ? <div className="muted small">계약 외 {hmm(it.log.ot_min)}</div> : null}
                </td>
                <td>
                  {it.off ? <Chip>휴무 · {OFF_LABEL[it.off.reason]}</Chip>
                    : cleared ? <Chip tone="caution">퇴근 비움 · 삭제 버튼 사용</Chip>
                    : dirty && !it.log && f.out === "" ? <Chip tone="danger">퇴근 필요</Chip>
                    : dirty ? <Chip tone="caution">{it.log ? "수정 · 저장 전" : "새 입력 · 저장 전"}</Chip>
                    : it.log ? <Chip tone="ok">저장됨</Chip>
                    : <span className="muted small">{it.workday ? "미입력" : "쉬는 요일"}</span>}
                </td>
                <td>{it.log && !delLocked && <Button size="sm" variant="ghost" disabled={busy} onClick={() => remove(it)}>삭제</Button>}</td>
              </tr>
            );
          })}
        </DataTable>
      )}
    </Panel>
  );
}

/** "06:41" → 401 (인정 출근 안내 표시 여부 판단용) */
function toMinSafe(v: string): number | null {
  const m = /^(\d{1,2}):(\d{2})/.exec(v);
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}
