import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip, { type ChipTone } from "@/components/ui/Chip";
import ErrorBox from "@/components/ui/ErrorBox";
import SimHelp from "./SimHelp";
import PeriodPicker, { addDays, daysOf, type Period } from "@/components/ui/PeriodPicker";
import * as api from "@/api/simulation";
import type {
  AdjustItem, AdjustView, BaseView, EvalResult, EvalView, GeoItem, SimKind, SimMeal, SimPoint, RouteStep, SimRow, SimStatus, VerifyView,
} from "@/api/simulation";
import { errText } from "@/lib/form";
import { num, todayKst, won } from "@/lib/format";
import SimMap, { ptKey, type MapCand, type MapLink } from "./SimMap";

/* [P9-2b] 신규 배송지 시뮬레이션 — PageLayout·.seg·PeriodPicker·.map-layout 공통 기준 (인라인 style = 데이터 색만). 규칙 = SIMULATION_RULES.md
 * 흐름: 상단 기준(자동 적용) → 왼쪽 목록에서 주소 검색·지도 클릭으로 신규 추가 → 판정 실행 → 신규 선택 → 요약·노선 비교·조정안·NAVER 확인 */

type Cand = { id: string; name: string; addr: string; lat: number; lng: number; target: string; dwell: string; rev: string };
type Tab = "sum" | "route" | "rows" | "adj" | "ver";
type VerifyState = { loading: boolean; err: string | null; data: VerifyView | null };
type NearPt = SimPoint & { d: number };
type NearRoute = { mid: number; n1: number; v1: number; n2: number; d: number; name: string | null };

const MAX = 10;
const MEAL_WON = 8800;   // [P9-4b-2] 일 매출 = 식수 × 8,800원
const QUICK_T = ["11:00", "11:30", "12:00", "12:30", "13:00"];
const TIME_OPTS = Array.from({ length: 25 }, (_, i) => { const m = 600 + i * 10; return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; });
const mealsOf = (s: string) => { const n = Number(s.replace(/[,\s명]/g, "")); return Number.isFinite(n) && n > 0 ? Math.round(n) : 0; };
const PAL = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d",
  "#ea580c", "#4f46e5", "#0d9488", "#b45309", "#9333ea", "#059669", "#e11d48", "#0284c7"];
const WD7 = ["월", "화", "수", "목", "금", "토", "일"];
const KIND_LABEL: Record<SimKind, string> = { all: "최근 28일", period: "기간", weekday: "요일" };
const MEAL_LABEL: Record<SimMeal, string> = { lunch: "중식", dinner: "석식" };
const STATUS: Record<SimStatus, { label: string; tone: ChipTone; tip: string }> = {
  ok: { label: "추천", tone: "ok", tip: "늦는 날 0일 · 안전한 날 50% 이상" },
  tight: { label: "추천 · 빠듯", tone: "caution", tip: "추천 노선 안전 비율 50% 미만 — 조정안 확인" },
  conditional: { label: "조건부", tone: "warn", tip: "켜 둔 조건을 통과한 노선 없음 — 조건 밖 최선 노선·조정안 확인" },
  far: { label: "가까운 노선 없음", tone: "danger", tip: "원거리·대신·운행 적은 노선만 — 노선 신설·전체 최적화 검토" },
  none: { label: "평가 불가", tone: "neutral", tip: "평가할 운행일 없음 — 기간·요일 확인" },
};
const TABS: Array<[Tab, string]> = [["sum", "요약"], ["route", "경로·순서"], ["rows", "노선 비교"], ["adj", "조정안"], ["ver", "NAVER 확인"]];
const BASIS: Record<string, string> = { own: "주 담당", "2d": "2일+", all: "전체" };

const pct = (v?: number | null) => (v == null ? "-" : `${Math.round(v * 100)}%`);
const f1 = (v?: number | null) => (v == null ? "-" : v.toFixed(1));
const sgn = (v?: number | null) => (v == null ? "-" : `${v > 0 ? "+" : ""}${v.toFixed(1)}분`);
const dist = (aLat: number, aLng: number, bLat: number, bLng: number) =>
  Math.hypot((aLat - bLat) * 111320, (aLng - bLng) * 111320 * Math.cos((aLat * Math.PI) / 180));
const Dot = ({ c }: { c: string }) => <span className="dot" style={{ background: c }} />;
const okText = (fail: boolean) => (fail ? "실패" : "지킴");

function flags(x: SimRow): string {
  const f: string[] = [];
  if ((x as SimRow & { same_addr?: boolean }).same_addr) f.push("동일 주소");
  if (x.few) f.push("운행 적음");
  if (x.support) f.push("대신 노선");
  if (x.far) f.push(x.far_m ? "원거리(주 담당 배송지 3km 밖)" : x.far_min ? "추가 30분 초과" : "원거리");
  if (!x.eligible && !x.few && !x.support && !x.far) f.push("조건 미달");
  return f.join(" · ");
}

function candBody(c: Cand) {
  const rv = mealsOf(c.rev) * MEAL_WON;
  const dw = c.dwell.trim() === "" ? null : Number(c.dwell);
  return {
    id: c.id, name: c.name || c.addr, lat: c.lat, lng: c.lng, target: c.target || null,
    dwell: dw != null && Number.isFinite(dw) ? dw : null, daily_revenue: Number.isFinite(rv) ? rv : 0,
  };
}

type Common = { nameOf: (m: number | null | undefined) => string; color: (m: number) => string; focusMid: number | null; onFocus: (m: number | null) => void };

function Summary({ r, near, nearRoutes, nameOf, color, focusMid, onFocus }: Common & { r: EvalResult; near: NearPt[]; nearRoutes: NearRoute[] }) {
  const st = STATUS[r.status] ?? STATUS.none;
  const pick = r.overall ?? r.fallback;
  return (
    <div className="stack">
      <div className="form-row">
        <Chip tone={st.tone} title={st.tip}>{st.label}</Chip>
        {pick != null && <span><Dot c={color(pick)} />{r.overall != null ? "추천 " : "조건부 후보 "}<b>{nameOf(pick)}</b></span>}
        <span className="muted small">희망 {r.target ?? "미입력"}</span>
      </div>
      {r.reason && <p className="muted small sim-p">{r.reason}</p>}
      {r.adjust.alt_near != null && <p className="sim-warn">{r.adjust.note} — 조정안 탭 확인</p>}
      {r.target == null && (
        <p className="sim-warn">
          희망 시각 미입력 — 신규 시간 조건 없이 판정했습니다(낙관적).
          {r.sens_warn ? ` ${r.sens_warn.join(" · ")} 마감이면 추천 노선 지킨 날 80% 미만입니다.` : ""}
        </p>
      )}
      <div className="sim-crit">
        {r.criteria.map((c) => (
          <Chip key={c.key} tone="neutral">{c.label}: {nameOf(c.first)}{c.second != null ? ` · ${nameOf(c.second)}` : ""}</Chip>
        ))}
      </div>
      <div className="sub-title">주변 배송지 <span className="muted small">반경 2km · 기준 기간 지도 점(대신 방문 포함) · 행을 누르면 지도 강조</span></div>
      {nearRoutes.length === 0 ? <p className="muted small sim-p">반경 2km 안 기존 배송지 없음</p> : (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th>노선</th><th className="num">1km 안 배송지</th><th className="num">1km 안 방문</th><th className="num">2km 안 배송지</th><th className="num">가장 가까운</th><th>가장 가까운 배송지</th></tr></thead>
            <tbody>
              {nearRoutes.map((x) => (
                <tr key={x.mid} className={`click${focusMid === x.mid ? " sel" : ""}`} onClick={() => onFocus(focusMid === x.mid ? null : x.mid)}>
                  <td><Dot c={color(x.mid)} />{nameOf(x.mid)}</td>
                  <td className="num">{x.n1}</td><td className="num">{num(x.v1)}</td><td className="num">{x.n2}</td>
                  <td className="num">{num(Math.round(x.d))}m</td><td className="muted small">{x.name ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {near.length > 0 && (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th>가까운 배송지 10곳</th><th>노선</th><th className="num">거리</th><th className="num">방문</th></tr></thead>
            <tbody>
              {near.slice(0, 10).map((p) => (
                <tr key={ptKey(p)}><td>{p.name ?? "-"}</td><td><Dot c={color(p.mid)} />{nameOf(p.mid)}</td><td className="num">{num(Math.round(p.d))}m</td><td className="num">{p.n}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {r.sens && r.sens.length > 0 && (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th>희망 시각별 지킨 날</th>{r.sens[0].by.map((b) => <th key={b.target} className="num">{b.target}</th>)}</tr></thead>
            <tbody>
              {r.sens.map((x) => (
                <tr key={x.mid}>
                  <td><Dot c={color(x.mid)} />{x.name}</td>
                  {x.by.map((b) => (
                    <td key={b.target} className="num"><span className={(b.ok_share ?? 0) < 0.8 ? "neg" : undefined}>{pct(b.ok_share)}</span> <span className="muted small">안전 {pct(b.safe_share)}</span></td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function RowsTable({ rows, color, focusMid, onFocus }: Omit<Common, "nameOf"> & { rows: SimRow[] }) {
  const sorted = [...rows].sort((a, b) => Number(b.eligible) - Number(a.eligible) || (a.score ?? 999) - (b.score ?? 999));
  return (
    <div className="tbl-wrap">
      <table className="tbl">
        <thead>
          <tr><th>노선</th><th className="num">점수</th><th className="num">지킨 날</th><th className="num">안전</th><th className="num">추가 시간</th><th className="num">추가 거리</th><th className="num">추가 비용</th><th className="num">남는 여유</th><th>가까운 배송지</th><th>막는 곳</th></tr>
        </thead>
        <tbody>
          {sorted.map((x) => (
            <tr key={x.mid} className={`click${focusMid === x.mid ? " sel" : ""}${x.eligible ? "" : " off"}`} onClick={() => onFocus(focusMid === x.mid ? null : x.mid)}>
              <td><Dot c={color(x.mid)} />{x.name}{flags(x) ? <div className="muted small">{flags(x)}</div> : null}</td>
              <td className="num">{x.score ?? "-"}</td>
              <td className="num"><span className={(x.ok_share ?? 0) < 1 ? "neg" : undefined}>{pct(x.ok_share)}</span></td>
              <td className="num">{pct(x.safe_share)}</td>
              <td className="num">{sgn(x.delta_med)}{x.real != null ? <div className="small">실제 경로 {x.real > 0 ? "+" : ""}{x.real.toFixed(1)}분 반영</div> : null}{x.delta_p25 != null && x.delta_p75 != null ? <div className="muted small">{f1(x.delta_p25)}~{f1(x.delta_p75)}</div> : null}</td>
              <td className="num">{x.dkm_med == null ? "-" : `+${x.dkm_med.toFixed(2)}km`}</td>
              <td className="num">{x.add_cost == null ? "미확정" : won(x.add_cost)}</td>
              <td className="num">{x.after_med == null ? "-" : `${f1(x.after_med)}분`}</td>
              <td>{x.near_m == null ? "-" : `${num(x.near_m)}m`}<div className="muted small">{x.near_name ?? ""}{x.near_basis ? ` (${BASIS[x.near_basis] ?? x.near_basis})` : ""}</div></td>
              <td className="muted small">{x.blockers && x.blockers.length ? x.blockers.map(([n, d]) => `${n} ${d}일`).join(", ") : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AdjustBox({ adj, preview, onPreview, nameOf }: { adj: AdjustView; preview: number | null; onPreview: (i: number | null) => void; nameOf: Common["nameOf"] }) {
  if (!adj.items.length && !adj.note) {
    return <p className="muted small sim-p">조정안 없음 — 빠듯·조건부이거나 가까운 노선이 기준에 조금 못 미칠 때만 계산합니다.</p>;
  }
  return (
    <div className="stack">
      {adj.note && <p className="muted small sim-p">{adj.note}</p>}
      {adj.blockers.length > 0 && (
        <div className="sim-crit">
          {adj.blockers.map((b) => (
            <Chip key={String(b.key)} tone="caution">막는 곳 {b.name ?? b.key} · 마감 {b.target ?? "-"} · {b.days}일 → 받을 노선 {nameOf(b.recv)}</Chip>
          ))}
        </div>
      )}
      {adj.items.length > 0 && (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th>방법</th><th>배송지</th><th>신규 → 노선</th><th>받는 노선</th><th className="num">순 추가</th><th className="num">비용</th><th /></tr></thead>
            <tbody>
              {adj.items.map((it: AdjustItem, i) => (
                <tr key={i} className={preview === i ? "sel" : undefined}>
                  <td><Chip tone={it.kind === "move" ? "ok" : "neutral"}>{it.kind === "move" ? "옮기기" : "순서 바꾸기"}</Chip></td>
                  <td>{it.stops.map((s) => `${s.name ?? s.key} (마감 ${s.target ?? "-"})`).join(", ")}</td>
                  <td>
                    {it.route}
                    <div className="muted small">
                      지킨 날 {pct(it.base.ok_share)}→{pct(it.new.ok_share)} · 안전 {pct(it.base.safe_share)}→{pct(it.new.safe_share)}
                      {(it.new.safe_share ?? 0) < (it.base.safe_share ?? 0) ? " (안전 낮아짐)" : ""}
                    </div>
                  </td>
                  <td>
                    {it.recv.length ? it.recv.map((x) => (
                      <div key={String(x.key)}>{x.route} <span className="muted small">지킨 날 {pct(x.ok_share)} · 안전 {pct(x.safe_share)} · {sgn(x.delta_med)}</span></div>
                    )) : <span className="muted">같은 노선</span>}
                  </td>
                  <td className="num">{sgn(it.net_min)}</td>
                  <td className="num">{it.add_cost == null ? "미확정" : won(it.add_cost)}</td>
                  <td><Button size="sm" variant={preview === i ? "primary" : "default"} onClick={() => onPreview(preview === i ? null : i)}>{preview === i ? "끄기" : "미리보기"}</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function VerifyBox({ v, off, onRun, color }: { v?: VerifyState; off: boolean; onRun: () => void; color: Common["color"] }) {
  return (
    <div className="stack">
      <div className="form-row">
        <Button variant="primary" disabled={Boolean(v?.loading) || off} onClick={onRun}>
          {v?.loading ? "길찾기 확인 중…" : v?.data ? "NAVER 길찾기 다시 확인" : "NAVER 길찾기로 확인"}
        </Button>
        <span className="muted small">추천·기준별 1순위 최대 3노선 × 대표 날 2일 · 같은 시각 앞→뒤로 시각 보정 · 같은 구간 6시간 재사용</span>
        {off && <span className="sim-warn">입력이 바뀌었습니다 — 다시 판정 후 확인</span>}
        {v?.data && <span className="muted small">이번 호출 {v.data.calls.new}회 · 오늘 {v.data.calls.today}/{v.data.calls.cap}회</span>}
      </div>
      {v?.err && <ErrorBox message={v.err} />}
      {v?.data && (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th>노선</th><th>날짜</th><th>넣는 위치</th><th className="num">추정</th><th className="num">NAVER</th><th className="num">차이</th><th className="num">시각 보정</th><th>시간 조건 (추정→NAVER)</th><th className="num">NAVER 기준 여유</th></tr></thead>
            <tbody>
              {v.data.routes.flatMap((rt) => rt.items.map((it, j) => (
                <tr key={`${rt.mid}-${it.day}`}>
                  <td>{j === 0 ? <><Dot c={color(rt.mid)} />{rt.name}<div className="muted small">{rt.verdict}</div></> : ""}</td>
                  <td>{it.day}{it.cached ? <span className="muted small"> 재사용</span> : null}</td>
                  <td className="muted small">{it.prev_name ?? "-"} → 신규 → {it.next_name ?? "(마지막)"}</td>
                  <td className="num">{sgn(it.est_delta)}</td>
                  <td className="num">{it.error ?? sgn(it.real_delta)}</td>
                  <td className="num"><span className={it.diff != null && Math.abs(it.diff) > 3.7 ? "neg" : undefined}>{sgn(it.diff)}</span></td>
                  <td className="num">{it.tf == null ? "-" : `×${it.tf}`}<div className="muted small">{it.tf_src === "median" ? "중앙 배수" : it.tf_src === "none" ? "보정 없음" : ""}</div></td>
                  <td>{okText(it.est_fail)} → {it.real_fail == null ? "-" : okText(it.real_fail)}{it.newly && it.newly.length ? <div className="muted small">늦어짐: {it.newly.join(", ")}</div> : null}</td>
                  <td className="num">{it.real_after == null ? "-" : `${f1(it.real_after)}분`}</td>
                </tr>
              )))}
            </tbody>
          </table>
          <p className="muted small sim-p">차이 = NAVER − 추정 (±3.7분 안이면 일치) · 시각 보정 = 저장 실측 앞→뒤 ÷ 지금 NAVER 앞→뒤 (0.5~1.5)</p>
        </div>
      )}
    </div>
  );
}

/* [P9-4c] 기준별 1순위 노선 · 대표 날 배송 순서 */
const CRIT_HINT: Record<string, string> = {
  overall: "순위 합 최소 (조건 통과 · 동일 주소 우선)", near: "주 담당 배송지까지 직선 거리", delay: "안전한 날 비율 → 지킨 날 비율",
  move: "추가 시간 중앙", cost: "추가 비용 (분당 비용 × 추가 시간)", slack: "넣은 뒤 남는 여유 중앙",
};
const STEP_TXT: Record<string, string> = { origin: "출발", ok: "", new: "신규", late: "새로 늦음", base_late: "원래 늦음" };

function critVal(k: string, x?: SimRow): string {
  if (!x) return "-";
  if (k === "near") return x.near_m == null ? "-" : `${num(x.near_m)}m`;
  if (k === "delay") return `안전 ${pct(x.safe_share)} · 지킴 ${pct(x.ok_share)}`;
  if (k === "move") return sgn(x.delta_med);
  if (k === "cost") return x.add_cost == null ? "미확정" : won(x.add_cost);
  if (k === "slack") return x.after_med == null ? "-" : `${f1(x.after_med)}분`;
  return `점수 ${x.score ?? "-"} · ${sgn(x.delta_med)} · 지킴 ${pct(x.ok_share)}`;
}

function RouteBox({ r, crit, onCrit, nameOf, color }: { r: EvalResult; crit: string; onCrit: (k: string) => void; nameOf: Common["nameOf"]; color: Common["color"] }) {
  const by = new Map(r.rows.map((x) => [x.mid, x] as const));
  const items: Array<{ key: string; label: string; first: number | null; second: number | null }> = [
    { key: "overall", label: "종합", first: r.overall ?? r.fallback, second: null }, ...r.criteria];
  const cur = items.find((c) => c.key === crit) ?? items[0];
  const row = cur.first != null ? by.get(cur.first) : undefined;
  const steps = row?.sample?.route ?? [];
  return (
    <div className="stack">
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th>기준</th><th>1순위 노선</th><th className="num">기준 값</th><th>2순위</th><th>실제 경로</th></tr></thead>
          <tbody>
            {items.map((c) => {
              const x = c.first != null ? by.get(c.first) : undefined;
              return (
                <tr key={c.key} className={`click${c.key === cur.key ? " sel" : ""}`} onClick={() => onCrit(c.key)}>
                  <td>{c.label}<div className="muted small">{CRIT_HINT[c.key] ?? ""}</div></td>
                  <td>{c.first != null ? <><Dot c={color(c.first)} />{nameOf(c.first)}</> : "-"}</td>
                  <td className="num">{critVal(c.key, x)}</td>
                  <td>{nameOf(c.second)}</td>
                  <td className="muted small">{x?.real != null ? `${x.real > 0 ? "+" : ""}${x.real.toFixed(1)}분 반영` : "직선 추정"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="sub-title">
        {cur.label} 1순위 {nameOf(cur.first)} — 대표 날 {row?.sample?.day ?? "-"} 배송 순서
        <span className="muted small"> 추가 시간이 중앙값인 날 · 출발지부터 · 빨강 = 새로 늦음 · 회색 점선 = 원래 늦음(실패 아님)</span>
      </div>
      {!steps.length ? <p className="muted small sim-p">경로 없음</p> : (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th className="num">순서</th><th>배송지</th><th className="num">도착(추정)</th><th className="num">희망</th><th className="num">여유</th><th>상태</th></tr></thead>
            <tbody>
              {steps.map((s) => (
                <tr key={s.no} className={s.new ? "sel" : undefined}>
                  <td className="num">{s.no === 0 ? "출발" : s.no}</td>
                  <td>{s.new ? <b>{s.name ?? "신규"}</b> : (s.name ?? "-")}</td>
                  <td className="num">{s.eta ?? "-"}</td>
                  <td className="num">{s.target ?? "-"}</td>
                  <td className="num"><span className={s.state === "late" ? "neg" : undefined}>{s.slack == null ? "-" : `${f1(s.slack)}분`}</span></td>
                  <td>{STEP_TXT[s.state] ? <Chip tone={s.state === "late" ? "danger" : s.state === "new" ? "ok" : "neutral"}>{STEP_TXT[s.state]}</Chip> : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function SimulationPage() {
  const yday = addDays(todayKst(), -1);
  const [kind, setKind] = useState<SimKind>("all");
  const [per, setPer] = useState<Period>({ gran: "range", from: addDays(yday, -27), to: yday });
  const [wds, setWds] = useState<number[]>([0]);
  const [meal, setMeal] = useState<SimMeal>("lunch");
  const [base, setBase] = useState<BaseView | null>(null);
  const [baseErr, setBaseErr] = useState<string | null>(null);
  const [baseLoading, setBaseLoading] = useState(false);
  const [q, setQ] = useState("");
  const [geo, setGeo] = useState<GeoItem[]>([]);
  const [geoErr, setGeoErr] = useState<string | null>(null);
  const [geoLoading, setGeoLoading] = useState(false);
  const [pickMode, setPickMode] = useState(false);
  const [cands, setCands] = useState<Cand[]>([]);
  const [res, setRes] = useState<EvalView | null>(null);
  const [resSig, setResSig] = useState("");
  const [evalErr, setEvalErr] = useState<string | null>(null);
  const [evalLoading, setEvalLoading] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const [focusMid, setFocusMid] = useState<number | null>(null);
  const [preview, setPreview] = useState<{ cid: string; i: number } | null>(null);
  const [ver, setVer] = useState<Record<string, VerifyState>>({});
  const [tab, setTab] = useState<Tab>("sum");
  const [crit, setCrit] = useState<string>("overall");   // [P9-4c] 기준 선택
  const [real, setReal] = useState(true);   // [P9-4c] 실제 경로 반영
  const reqId = useRef(0);

  const perErr = kind === "all" ? ""
    : per.from > per.to ? `기간 끝은 어제(${yday})까지입니다`
    : daysOf(per) > 92 ? "92일 이내로 고르세요"
    : kind === "weekday" && !wds.length ? "요일을 1개 이상 고르세요" : "";
  const baseKey = JSON.stringify([kind, meal, kind === "all" ? null : [per.from, per.to], kind === "weekday" ? wds : null]);
  useEffect(() => {
    if (perErr) return;
    const id = ++reqId.current;
    setBaseLoading(true);
    setBaseErr(null);
    api.getBase(kind, per.from, per.to, wds, meal)
      .then((b) => {
        if (id !== reqId.current) return;
        setBase(b); setRes(null); setVer({}); setPreview(null); setFocusMid(null);
      })
      .catch((e: unknown) => { if (id === reqId.current) setBaseErr(errText(e)); })
      .finally(() => { if (id === reqId.current) setBaseLoading(false); });
  }, [baseKey, perErr]);
  const onPeriod = (p: Period) => setPer({ ...p, to: p.to > yday ? yday : p.to });

  const colorMap = useMemo(() => {
    const m = new Map<number, string>();
    (base?.routes ?? []).forEach((r, i) => m.set(r.mid, PAL[i % PAL.length]));
    return m;
  }, [base]);
  const color = useCallback((mid: number) => colorMap.get(mid) ?? "#9ca3af", [colorMap]);
  const names = useMemo(() => {
    const m = new Map<number, string>();
    (base?.routes ?? []).forEach((r) => m.set(r.mid, r.name));
    res?.results.forEach((x) => x.rows.forEach((r) => { if (!m.has(r.mid)) m.set(r.mid, r.name); }));
    return m;
  }, [base, res]);
  const nameOf = useCallback((mid: number | null | undefined) => (mid == null ? "-" : names.get(mid) ?? `노선 ${mid}`), [names]);

  const sig = JSON.stringify([base?.meta.kind, base?.meta.from, base?.meta.to, base?.meta.weekdays, base?.meta.meal,
    cands.map((c) => [c.id, c.lat, c.lng, c.target, c.dwell, c.rev]), real]);
  const stale = res != null && sig !== resSig;
  const resById = useMemo(() => new Map((res?.results ?? []).map((r) => [r.id, r] as const)), [res]);

  const search = async () => {
    if (!q.trim()) return;
    setGeoLoading(true);
    setGeoErr(null);
    try {
      const r = await api.geocode(q.trim());
      setGeo(r.items);
      if (!r.items.length) setGeoErr("검색 결과 없음 — 도로명·지번으로 다시 검색하거나 '지도 클릭으로 추가'를 켜고 지도를 누르세요");
    } catch (e) {
      setGeoErr(errText(e));
    } finally {
      setGeoLoading(false);
    }
  };
  const addCand = (lat: number, lng: number, name: string, addr: string) => {
    if (cands.length >= MAX) return;
    const id = `n${Date.now().toString(36)}${cands.length}`;
    setCands((cs) => [...cs, { id, name: name || `신규 ${cs.length + 1}`, addr, lat, lng, target: "", dwell: "", rev: "" }]);
    setSel(id); setFocusMid(null); setPreview(null);
  };
  const upd = (id: string, p: Partial<Cand>) => setCands((cs) => cs.map((c) => (c.id === id ? { ...c, ...p } : c)));
  const remove = (id: string) => {
    setCands((cs) => cs.filter((c) => c.id !== id));
    if (sel === id) setSel(null);
  };
  const pick = (id: string) => { setSel(id); setFocusMid(null); setPreview(null); };

  const run = async () => {
    if (!base) return;
    setEvalLoading(true); setEvalErr(null); setPreview(null); setFocusMid(null);
    const m = base.meta;
    try {
      const r = await api.evaluate({ kind: m.kind, from: m.from, to: m.to, weekdays: m.weekdays, meal: m.meal, cands: cands.map(candBody), real });
      setRes(r); setResSig(sig); setVer({}); setTab("sum"); setCrit("overall");
      if (!sel || !r.results.some((x) => x.id === sel)) setSel(r.results[0]?.id ?? null);
    } catch (e) {
      setEvalErr(errText(e));
    } finally {
      setEvalLoading(false);
    }
  };
  const verifyOne = async (id: string) => {
    if (!res || stale) return;
    const c = cands.find((x) => x.id === id);
    if (!c) return;
    setVer((v) => ({ ...v, [id]: { loading: true, err: null, data: v[id]?.data ?? null } }));
    const m = res.meta;
    try {
      const d = await api.verify({ kind: m.kind, from: m.from, to: m.to, weekdays: m.weekdays, meal: m.meal, cand: candBody(c) });
      setVer((v) => ({ ...v, [id]: { loading: false, err: null, data: d } }));
    } catch (e) {
      setVer((v) => ({ ...v, [id]: { loading: false, err: errText(e), data: v[id]?.data ?? null } }));
    }
  };

  const selCand = useMemo(() => cands.find((c) => c.id === sel) ?? null, [cands, sel]);
  const selNo = selCand ? cands.indexOf(selCand) + 1 : 0;
  const selRes = sel ? resById.get(sel) ?? null : null;
  const routeMid = useMemo<number | null>(() => {   // [P9-4c] 고른 기준의 1순위 노선
    if (!selRes) return null;
    if (crit === "overall") return selRes.overall ?? selRes.fallback ?? null;
    return selRes.criteria.find((c) => c.key === crit)?.first ?? null;
  }, [selRes, crit]);
  const routeSteps = useMemo<RouteStep[] | null>(() => {
    if (routeMid == null || !selRes || stale) return null;
    return selRes.rows.find((x) => x.mid === routeMid)?.sample?.route ?? null;
  }, [selRes, routeMid, stale]);
  const prevItem = useMemo<AdjustItem | null>(() => {
    if (!preview || !res) return null;
    return res.results.find((x) => x.id === preview.cid)?.adjust.items[preview.i] ?? null;
  }, [preview, res]);
  const focus = useMemo<number[] | null>(() => {
    if (prevItem) return [prevItem.mid, ...prevItem.recv.map((x) => x.mid)];
    if (focusMid != null) return [focusMid];
    const m = routeMid;
    return m != null ? [m] : null;
  }, [prevItem, focusMid, routeMid]);
  const links = useMemo<MapLink[]>(() => {
    if (!prevItem) return [];
    return prevItem.stops.map((s) => ({
      lat: s.lat, lng: s.lng, kind: prevItem.kind,
      toMid: prevItem.kind === "move" ? (prevItem.recv.find((x) => String(x.key) === String(s.key))?.mid ?? null) : null,
    }));
  }, [prevItem]);
  const mapCands = useMemo<MapCand[]>(
    () => cands.map((c, i) => ({ id: c.id, no: i + 1, name: c.name, lat: c.lat, lng: c.lng, sel: c.id === sel })), [cands, sel]);
  const points = useMemo(() => base?.points ?? [], [base]);
  const nearPts = useMemo<NearPt[]>(() => {
    if (!selCand) return [];
    return points.map((p) => ({ ...p, d: dist(selCand.lat, selCand.lng, p.lat, p.lng) }))
      .filter((p) => p.d <= 2000).sort((a, b) => a.d - b.d);
  }, [selCand, points]);
  const nearKeys = useMemo(() => new Set(nearPts.filter((p) => p.d <= 1000).map(ptKey)), [nearPts]);
  const nearRoutes = useMemo<NearRoute[]>(() => {
    const m = new Map<number, NearRoute>();
    for (const p of nearPts) {
      const x = m.get(p.mid) ?? { mid: p.mid, n1: 0, v1: 0, n2: 0, d: Infinity, name: null };
      x.n2 += 1;
      if (p.d <= 1000) { x.n1 += 1; x.v1 += p.n; }
      if (p.d < x.d) { x.d = p.d; x.name = p.name; }
      m.set(p.mid, x);
    }
    return Array.from(m.values()).sort((a, b) => b.v1 - a.v1 || a.d - b.d);
  }, [nearPts]);
  const guide = useMemo<[number, number, number, number] | null>(() => {
    if (!selCand || !focus || !focus.length || prevItem) return null;
    let best: SimPoint | null = null;
    let bd = Infinity;
    for (const p of points) {
      if (p.mid !== focus[0]) continue;
      const d = dist(selCand.lat, selCand.lng, p.lat, p.lng);
      if (d < bd) { bd = d; best = p; }
    }
    return best ? [selCand.lat, selCand.lng, best.lat, best.lng] : null;
  }, [selCand, focus, prevItem, points]);

  const [help, setHelp] = useState(false);   // [P9-4b-3] 판정 기준 모달
  const mapDesc = prevItem
    ? `조정안 미리보기 — 진한 점 = ${prevItem.route}${prevItem.recv.length ? ` · ${prevItem.recv.map((x) => x.route).join(", ")}` : ""} · 빨간 고리 = 옮기는 배송지(점선 = 받는 노선) · 주황 고리 = 순서 바꾸는 배송지`
    : focus ? `진한 점 = ${focus.map((m) => nameOf(m)).join(", ")} · 점선 = 가장 가까운 배송지 · 고리 = 1km·2km`
    : "점 = 기존 배송지(노선 색, 누르면 이름) · 번호 = 신규 배송지 · 범례를 누르면 그 노선 강조";

  return (
    <PageLayout title="배송지 시뮬레이션" right={
      <div className="sim-top">
        <button type="button" className="sim-help-btn" title="판정 기준" aria-label="판정 기준 보기" onClick={() => setHelp(true)}>?</button>
        <div className="seg sim-seg">
          {(["all", "period", "weekday"] as SimKind[]).map((k) => (
            <button key={k} type="button" className={kind === k ? "on" : undefined} onClick={() => setKind(k)}>{KIND_LABEL[k]}</button>
          ))}
        </div>
        <div className="seg sim-seg">
          {(["lunch", "dinner"] as SimMeal[]).map((m) => (
            <button key={m} type="button" className={meal === m ? "on" : undefined} onClick={() => setMeal(m)}>{MEAL_LABEL[m]}</button>
          ))}
        </div>
      </div>
    }>
      {kind !== "all" && (
        <div className="toolbar sim-bar">
          <PeriodPicker value={per} onChange={onPeriod} maxDays={92} />
          {kind === "weekday" && (
            <div className="form-row">
              {WD7.slice(0, 6).map((w, i) => (
                <label key={w} className="check">
                  <input type="checkbox" checked={wds.includes(i)}
                    onChange={() => setWds((v) => (v.includes(i) ? v.filter((x) => x !== i) : [...v, i].sort((a, b) => a - b)))} />
                  {w}
                </label>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="form-row small muted sim-bar">
        {perErr ? <span className="form-error">{perErr}</span>
          : baseLoading ? <span>기준 배송지 불러오는 중… (첫 계산 수 초)</span>
          : base ? (
            <span>
              기준 {base.meta.from}~{base.meta.to}{base.meta.weekdays.length ? ` (${base.meta.weekdays.map((i) => WD7[i]).join("")})` : ""}
              {" "}· {MEAL_LABEL[base.meta.meal]} · 운행일 {base.meta.days} · 노선 {base.routes.length} · 배송지 점 {num(base.points.length)}
            </span>
          ) : null}
        {base?.meta.meal === "dinner" && <span className="sim-warn">석식은 희망 시각이 거의 없어 사실상 시간 조건 없이 판정</span>}
        {base && base.meta.late_ignored.length > 0 && (
          <>
            <span>희망 시각 점검 필요(판정 제외):</span>
            {base.meta.late_ignored.map((x) => (
              <Chip key={`${x.mid}-${x.aid}`} tone="caution" title={`${nameOf(x.mid)} · ${x.n}회 중 ${x.late}회 늦음 · 여유 중앙 ${x.slack_med}분`}>
                {x.name ?? x.aid} {x.target ?? ""}
              </Chip>
            ))}
          </>
        )}
      </div>
      {baseErr && <ErrorBox message={baseErr} />}

      <div className="map-layout">
        <aside className="rl">
          <div className="rl-tools">
            <input className="input grow" value={q} placeholder="주소 검색 (예: 아차산로 38)"
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void search(); }} />
            <Button onClick={() => void search()} disabled={geoLoading || !q.trim()}>{geoLoading ? "…" : "검색"}</Button>
          </div>
          <div className="rl-body">
            {geoErr && <div className="rl-foot">{geoErr}</div>}
            {geo.map((g, i) => (
              <button key={`g${i}`} type="button" className="rl-row" disabled={cands.length >= MAX}
                onClick={() => { addCand(g.lat, g.lng, "", g.road ?? g.jibun ?? ""); setGeo([]); setQ(""); }}>
                <div className="rl-line"><span className="rl-name">{g.road ?? g.jibun}</span><span className="rl-count">+ 추가</span></div>
                {g.road && g.jibun ? <div className="rl-meta">{g.jibun}</div> : null}
              </button>
            ))}
            {cands.map((c, i) => {
              const r = resById.get(c.id);
              const st = r ? STATUS[r.status] ?? STATUS.none : null;
              const pm = r ? (r.overall ?? r.fallback) : null;
              const stop = (e: { stopPropagation: () => void }) => e.stopPropagation();
              return (
                <div key={c.id} role="button" tabIndex={0} className={`rl-row sim-cand${sel === c.id ? " active" : ""}`}
                  style={{ "--c": pm != null ? color(pm) : undefined } as CSSProperties}
                  onClick={() => pick(c.id)} onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) pick(c.id); }}>
                  <div className="rl-line">
                    <span className="iw-no iw-no-sm sim-no">{i + 1}</span>
                    <input className="input input-sm grow" value={c.name} aria-label="이름" onClick={stop}
                      onChange={(e) => upd(c.id, { name: e.target.value })} />
                    {st && <Chip tone={st.tone}>{st.label}</Chip>}
                    <button type="button" className="sim-x" title="삭제" onClick={(e) => { e.stopPropagation(); remove(c.id); }}>×</button>
                  </div>
                  <div className="rl-meta">{c.addr}</div>
                  <div className="sim-cand-in" onClick={stop}>
                    <div className="sim-t">
                      <span className="sim-lb">희망 시각</span>
                      <div className="sim-tq">
                        {QUICK_T.map((t) => (
                          <button key={t} type="button" className={`sim-tbtn${c.target === t ? " on" : ""}`}
                            onClick={() => upd(c.id, { target: c.target === t ? "" : t })}>{t}</button>
                        ))}
                        <select className="input input-sm sim-tsel" value={c.target} aria-label="희망 시각"
                          onChange={(e) => upd(c.id, { target: e.target.value })}>
                          <option value="">미입력</option>
                          {c.target && !TIME_OPTS.includes(c.target) && <option value={c.target}>{c.target}</option>}
                          {TIME_OPTS.map((t) => <option key={t} value={t}>{t}</option>)}
                        </select>
                      </div>
                    </div>
                    <label>머무는 분<input type="number" min={0} max={60} step={0.5} placeholder="4.5" className="input input-sm"
                      value={c.dwell} onChange={(e) => upd(c.id, { dwell: e.target.value })} /></label>
                    <label>식수(명)<input inputMode="numeric" placeholder="0" className="input input-sm"
                      value={c.rev} onChange={(e) => upd(c.id, { rev: e.target.value })} />
                      <span className="sim-rev">{mealsOf(c.rev) ? `≈ ${won(mealsOf(c.rev) * MEAL_WON)}/일` : "매출 0 (물류비율 미계산)"}</span></label>
                  </div>
                  {!c.target && <div className="rl-meta sim-hint">희망 시각 미입력 — 시간 조건 없이 판정(낙관적)</div>}
                  {pm != null && <div className="rl-meta"><Dot c={color(pm)} />{r?.overall != null ? "추천" : "조건부"} {nameOf(pm)}</div>}
                </div>
              );
            })}
            {!cands.length && !geo.length && !geoErr && (
              <div className="rl-foot">주소를 검색하거나 아래 '지도 클릭으로 추가'를 켜고 지도를 누르세요 (최대 {MAX}곳)</div>
            )}
          </div>
          <div className="rl-foot sim-foot">
            <label className="switch">
              <input type="checkbox" checked={pickMode} onChange={(e) => setPickMode(e.target.checked)} />
              <span className="switch-track" />지도 클릭으로 추가
            </label>
            <label className="switch" title="추천·상위 노선 대표 날을 NAVER 실제 경로로 확인해 순위에 반영 (신규 3곳 이하 · 1곳당 최대 12회)">
              <input type="checkbox" checked={real} onChange={(e) => setReal(e.target.checked)} />
              <span className="switch-track" />실제 경로 반영
            </label>
            <Button variant="primary" disabled={!base || !cands.length || evalLoading} onClick={() => void run()}>
              {evalLoading ? "판정 중…" : `판정 실행 (${cands.length}/${MAX})`}
            </Button>
            {stale && <Chip tone="caution">입력 바뀜 — 다시 판정</Chip>}
          </div>
        </aside>
        <div>
          <div className="map-box">
            <SimMap points={points} color={color} names={nameOf} focus={focus} near={nearKeys} cands={mapCands} links={links}
              guide={guide} guideColor={focus && focus.length ? color(focus[0]) : "#111827"} origin={base?.meta.origin ?? null}
              onPick={(lat, lng) => { if (pickMode && cands.length < MAX) addCand(lat, lng, "", `지도 지정 ${lat.toFixed(5)}, ${lng.toFixed(5)}`); }}
              onCand={pick} route={prevItem || focusMid != null ? null : routeSteps}
              routeColor={routeMid != null ? color(routeMid) : "#111827"} routeKey={`${sel ?? ""}:${routeMid ?? ""}:${crit}`} fitMid={focusMid} />
          </div>
          <div className="map-foot">
            {(base?.routes ?? []).map((r) => (
              <button key={r.mid} type="button" className={`lg-btn${focusMid === r.mid ? " on" : ""}`}
                onClick={() => { setPreview(null); setFocusMid(focusMid === r.mid ? null : r.mid); }}>
                <Dot c={color(r.mid)} />{r.name}{r.support ? " (대신)" : r.few ? " (운행 적음)" : ""}
              </button>
            ))}
          </div>
          {selRes && !stale && (
            <div className="seg sim-crit-bar">
              {([["overall", "종합"]] as Array<[string, string]>).concat(selRes.criteria.map((c) => [c.key, c.label] as [string, string])).map(([k, l]) => (
                <button key={k} type="button" className={crit === k ? "on" : undefined}
                  onClick={() => { setPreview(null); setFocusMid(null); setCrit(k); }}>{l}</button>
              ))}
            </div>
          )}
          <p className="muted small sim-p">{mapDesc}</p>
        </div>
      </div>
      {evalErr && <ErrorBox message={evalErr} />}

      {res && (
        <Panel title={selRes ? `판정 결과 — #${selNo} ${selRes.name}` : "판정 결과"}
          desc={`${res.meta.from}~${res.meta.to} · 운행일 ${res.meta.days} · 계산 ${res.meta.calc_s ?? "-"}초 · 시간 = 완료 기록 기준 추정(±3.7분) · 추가 비용 = 분당 배분 비용(한계비용 아님)`}
          right={selRes ? (
            <div className="seg">
              {TABS.map(([k, l]) => (
                <button key={k} type="button" className={tab === k ? "on" : undefined} onClick={() => setTab(k)}>
                  {k === "adj" && selRes.adjust.items.length ? `${l} ${selRes.adjust.items.length}` : l}
                </button>
              ))}
            </div>
          ) : undefined}>
          {stale && <p className="sim-warn">입력이 바뀌었습니다 — 다시 판정하면 반영됩니다</p>}
          {res.meta.real && (res.meta.real.on || res.meta.real.note) && (
            <p className="muted small sim-p">
              {res.meta.real.on ? `실제 경로(NAVER) 반영 — 확인 ${res.meta.real.checked}노선 · 새 호출 ${res.meta.real.calls}회` : "실제 경로 반영 꺼짐"}
              {res.meta.real.note ? ` · ${res.meta.real.note}` : ""}
            </p>
          )}
          {!selRes ? <p className="muted small sim-p">왼쪽 목록에서 판정한 신규 배송지를 고르세요 (새로 추가한 곳은 다시 판정 필요)</p> : (
            <>
              {tab === "sum" && <Summary r={selRes} near={nearPts} nearRoutes={nearRoutes} nameOf={nameOf} color={color} focusMid={focusMid} onFocus={(m) => { setPreview(null); setFocusMid(m); }} />}
              {tab === "route" && <RouteBox r={selRes} crit={crit} onCrit={(k) => { setPreview(null); setFocusMid(null); setCrit(k); }} nameOf={nameOf} color={color} />}
              {tab === "rows" && <RowsTable rows={selRes.rows} color={color} focusMid={focusMid} onFocus={(m) => { setPreview(null); setFocusMid(m); }} />}
              {tab === "adj" && (
                <AdjustBox adj={selRes.adjust} nameOf={nameOf} preview={preview?.cid === selRes.id ? preview.i : null}
                  onPreview={(k) => { setFocusMid(null); setPreview(k == null ? null : { cid: selRes.id, i: k }); }} />
              )}
              {tab === "ver" && <VerifyBox v={ver[selRes.id]} off={stale} onRun={() => void verifyOne(selRes.id)} color={color} />}
            </>
          )}
        </Panel>
      )}

      {res?.combined && res.combined.length > 0 && (
        <Panel title="함께 배치 (여러 곳 동시)" desc="다른 노선으로 가면 손해가 큰 곳부터 차례로 넣고, 넣은 노선은 다음 판정에 반영 · 가능 노선 없는 곳은 맨 나중">
          <div className="tbl-wrap">
            <table className="tbl">
              <thead><tr><th className="num">순서</th><th>신규</th><th>배치 노선</th><th>상태</th><th>개별 판정</th><th>비교 상위</th></tr></thead>
              <tbody>
                {res.combined.map((s) => (
                  <tr key={s.id}>
                    <td className="num">{s.order}</td>
                    <td>{s.name}</td>
                    <td>{s.mid != null ? <><Dot c={color(s.mid)} />{s.route}</> : (s.reason ?? "-")}</td>
                    <td>{s.status ? <Chip tone={STATUS[s.status].tone}>{STATUS[s.status].label}</Chip> : "-"}</td>
                    <td>{nameOf(s.solo)} {s.changed && <Chip tone="caution" title="앞 순서 배치 영향으로 개별 판정과 다른 노선">다름</Chip>}</td>
                    <td className="muted small">{(s.top ?? []).map((t) => `${t.name}${t.eligible ? "" : "(불가)"} 지킨 날 ${pct(t.ok_share)} 안전 ${pct(t.safe_share)} ${sgn(t.delta_med)}`).join(" / ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {base && (
        <Panel title="기준 노선 현황" desc="색 = 지도 점 색 · 행을 누르면 지도 강조">
          <div className="tbl-wrap">
            <table className="tbl">
              <thead><tr><th>노선</th><th className="num">운행일</th><th className="num">배송지 중앙</th><th className="num">완료 중앙</th><th className="num">하루 최소 여유 중앙 (p10)</th><th className="num">일 비용</th><th className="num">물류비율</th><th className="num">분당 비용</th><th className="num">km당 유류</th></tr></thead>
              <tbody>
                {base.routes.map((r) => (
                  <tr key={r.mid} className={`click${focusMid === r.mid ? " sel" : ""}`} onClick={() => { setPreview(null); setFocusMid(focusMid === r.mid ? null : r.mid); }}>
                    <td><Dot c={color(r.mid)} />{r.name}{r.support ? <span className="muted small"> 대신</span> : null}{r.few ? <span className="muted small"> 운행 적음</span> : null}</td>
                    <td className="num">{r.route_days}</td>
                    <td className="num">{r.stops_med ?? "-"}</td>
                    <td className="num">{r.finish_med ?? "-"}</td>
                    <td className="num">{r.slack_med == null ? "-" : `${f1(r.slack_med)}분`} <span className="muted small">({f1(r.slack_p10)})</span></td>
                    <td className="num">{r.cost_day == null ? "미확정" : won(r.cost_day)}</td>
                    <td className="num">{r.ratio == null ? "-" : `${r.ratio}%`}</td>
                    <td className="num">{r.cost_per_min == null ? "-" : won(r.cost_per_min)}</td>
                    <td className="num">{r.fuel_per_km == null ? "-" : won(r.fuel_per_km)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
      <SimHelp open={help} onClose={() => setHelp(false)} />
    </PageLayout>
  );
}
