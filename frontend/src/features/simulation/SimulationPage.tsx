import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip, { type ChipTone } from "@/components/ui/Chip";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/simulation";
import type { AdjustItem, BaseView, EvalResult, EvalView, GeoItem, SimKind, SimMeal, SimRow, SimStatus, VerifyView } from "@/api/simulation";
import { errText } from "@/lib/form";
import { num, todayKst, won } from "@/lib/format";
import SimMap, { type MapCand, type MapLink } from "./SimMap";

/* [P9-2] 신규 배송지 시뮬레이션 — /simulation/base · /geocode · /evaluate (저장 없음). 판정 규칙 = SIMULATION_RULES.md
 * 흐름: 기준 배송지 적용 → 신규 배송지(주소 검색·지도 클릭, 최대 10곳) → 판정 실행 → 상태·기준별 순위·노선 비교·조정안 미리보기·함께 배치 */

type Cand = { id: string; name: string; addr: string; lat: number; lng: number; target: string; dwell: string; rev: string };

const MAX = 10;
const PAL = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d",
  "#ea580c", "#4f46e5", "#0d9488", "#b45309", "#9333ea", "#059669", "#e11d48", "#0284c7"];
const WD7 = ["월", "화", "수", "목", "금", "토", "일"];
const QUICK: Array<[string, number]> = [["1주", 7], ["4주", 28], ["3개월", 91]];
const KIND_LABEL: Record<SimKind, string> = { all: "전체 (최근 28일)", period: "기간", weekday: "요일" };
const STATUS: Record<SimStatus, { label: string; tone: ChipTone; tip: string }> = {
  ok: { label: "추천", tone: "ok", tip: "지킨 날 80% 이상 · 추천 노선 안전 50% 이상" },
  tight: { label: "추천 · 빠듯", tone: "caution", tip: "추천 노선 안전 비율 50% 미만 — 조정안 확인" },
  conditional: { label: "조건부", tone: "warn", tip: "지킨 날 80% 이상인 담당 노선 없음 — 조정안 확인" },
  far: { label: "가까운 노선 없음", tone: "danger", tip: "원거리·대신·운행 적은 노선만 — 노선 신설·전체 최적화 검토" },
  none: { label: "평가 불가", tone: "neutral", tip: "평가할 운행일 없음 — 기간·요일 확인" },
};
const TBL: CSSProperties = { width: "100%", borderCollapse: "collapse", fontSize: 13 };
const TH: CSSProperties = { textAlign: "left", padding: "4px 6px", borderBottom: "1px solid #e5e7eb", color: "#6b7280", fontWeight: 500, whiteSpace: "nowrap" };
const TD: CSSProperties = { padding: "4px 6px", borderBottom: "1px solid #f3f4f6", verticalAlign: "top" };
const ROW: CSSProperties = { display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" };
const MUTED: CSSProperties = { color: "#6b7280", fontSize: 12 };
const WARN: CSSProperties = { color: "#b45309", fontSize: 12 };
const INPUT: CSSProperties = { padding: "4px 6px", border: "1px solid #d1d5db", borderRadius: 6, fontSize: 13 };

const pct = (v?: number | null) => (v == null ? "-" : `${Math.round(v * 100)}%`);
const f1 = (v?: number | null) => (v == null ? "-" : v.toFixed(1));
const sgn = (v?: number | null) => (v == null ? "-" : `${v > 0 ? "+" : ""}${v.toFixed(1)}분`);
const addDays = (d: string, n: number) => new Date(Date.parse(`${d}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
const Dot = ({ c }: { c: string }) => (
  <span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: c, verticalAlign: "middle" }} />
);
function flags(x: SimRow): string {
  const f: string[] = [];
  if (x.few) f.push("운행 적음");
  if (x.support) f.push("대신 노선");
  if (x.far) f.push(x.far_m ? "원거리(주 담당 배송지 3km 밖)" : x.far_min ? "추가 30분 초과" : "원거리");
  if (!x.eligible && !x.few && !x.support && !x.far) f.push("지킨 날 80% 미만");
  return f.join(" · ");
}

type VerifyState = { loading: boolean; err: string | null; data: VerifyView | null };   // [P9-3]
const okText = (fail: boolean) => (fail ? "실패" : "지킴");

type CardProps = {
  ver?: VerifyState; verifyOff: boolean; onVerify: () => void;
  r: EvalResult; no: number; selected: boolean; preview: number | null; focusMid: number | null;
  nameOf: (m: number | null | undefined) => string; color: (m: number) => string;
  onSelect: () => void; onPreview: (i: number | null) => void; onFocus: (m: number | null) => void;
};

function ResultCard({ r, no, selected, preview, focusMid, nameOf, color, onSelect, onPreview, onFocus, ver, verifyOff, onVerify }: CardProps) {
  const st = STATUS[r.status] ?? STATUS.none;
  const pick = r.overall ?? r.fallback;
  return (
    <div style={{ border: `1px solid ${selected ? "#111827" : "#e5e7eb"}`, borderRadius: 8, padding: 12, display: "grid", gap: 8 }}>
      <div style={{ ...ROW, cursor: "pointer" }} onClick={onSelect} title="지도에서 보기">
        <b>#{no} {r.name}</b>
        <span style={MUTED}>희망 {r.target ?? "미입력"}</span>
        <Chip tone={st.tone} title={st.tip}>{st.label}</Chip>
        {pick != null && (
          <span><Dot c={color(pick)} /> {r.overall != null ? "추천" : "조건부 후보"} <b>{nameOf(pick)}</b></span>
        )}
      </div>
      {r.reason && <div style={MUTED}>{r.reason}</div>}
      {r.target == null && (
        <div style={WARN}>
          희망 시각 미입력 — 신규 시간 조건 없이 판정했습니다(낙관적).
          {r.sens_warn ? ` ${r.sens_warn.join(" · ")} 마감이면 추천 노선 지킨 날 80% 미만입니다.` : ""}
        </div>
      )}
      {r.sens && r.sens.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <table style={TBL}>
            <thead><tr><th style={TH}>희망 시각별 지킨 날</th>{r.sens[0].by.map((b) => <th key={b.target} style={TH}>{b.target}</th>)}</tr></thead>
            <tbody>
              {r.sens.map((x) => (
                <tr key={x.mid}>
                  <td style={TD}><Dot c={color(x.mid)} /> {x.name}</td>
                  {x.by.map((b) => (
                    <td key={b.target} style={{ ...TD, color: (b.ok_share ?? 0) < 0.8 ? "#b91c1c" : undefined }}>
                      {pct(b.ok_share)} <span style={MUTED}>안전 {pct(b.safe_share)}</span>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div style={{ ...ROW, fontSize: 12 }}>
        {r.criteria.map((c) => (
          <span key={c.key} style={{ border: "1px solid #e5e7eb", borderRadius: 6, padding: "2px 6px" }}>
            {c.label}: <b>{nameOf(c.first)}</b>{c.second != null ? ` · ${nameOf(c.second)}` : ""}
          </span>
        ))}
      </div>
      <div style={{ overflowX: "auto" }}>
        <table style={TBL}>
          <thead>
            <tr>{["노선", "점수", "지킨 날", "안전", "추가 시간 (p25~p75)", "추가 거리", "추가 비용", "추가 유류", "남는 여유", "가까운 배송지", "막는 곳"].map((h) => <th key={h} style={TH}>{h}</th>)}</tr>
          </thead>
          <tbody>
            {r.rows.slice(0, 6).map((x) => (
              <tr key={x.mid} onClick={() => onFocus(focusMid === x.mid ? null : x.mid)}
                style={{ cursor: "pointer", background: focusMid === x.mid ? "#eff6ff" : undefined, opacity: x.eligible ? 1 : 0.75 }}>
                <td style={TD}><Dot c={color(x.mid)} /> {x.name}{flags(x) ? <div style={MUTED}>{flags(x)}</div> : null}</td>
                <td style={TD}>{x.score ?? "-"}</td>
                <td style={TD}>{pct(x.ok_share)}</td>
                <td style={TD}>{pct(x.safe_share)}</td>
                <td style={TD}>
                  {sgn(x.delta_med)}{" "}
                  <span style={MUTED}>{x.delta_p25 != null && x.delta_p75 != null ? `${f1(x.delta_p25)}~${f1(x.delta_p75)}` : ""}</span>
                </td>
                <td style={TD}>{x.dkm_med == null ? "-" : `+${x.dkm_med.toFixed(2)}km`}</td>
                <td style={TD}>{x.add_cost == null ? "미확정" : won(x.add_cost)}</td>
                <td style={TD}>{x.add_fuel == null ? "-" : won(x.add_fuel)}</td>
                <td style={TD}>{x.after_med == null ? "-" : `${f1(x.after_med)}분`}</td>
                <td style={TD}>{x.near_m == null ? "-" : `${num(x.near_m)}m`}{x.near_name ? <div style={MUTED}>{x.near_name}</div> : null}</td>
                <td style={{ ...TD, ...MUTED }}>{x.blockers && x.blockers.length ? x.blockers.map(([n, d]) => `${n} ${d}일`).join(", ") : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {r.rows.length > 6 && <div style={MUTED}>외 {r.rows.length - 6}개 노선 · 행을 누르면 지도에서 그 노선만 진하게</div>}
      </div>
      <div style={{ display: "grid", gap: 4 }}>
        <div style={ROW}>
          <Button size="sm" variant="ghost" disabled={Boolean(ver?.loading) || verifyOff} onClick={onVerify}
            title="추천·기준별 1순위 최대 3노선 × 대표 날 2일(추가 시간 중앙 · 가장 빠듯한 날)의 앞 배송지→신규→뒤 배송지를 NAVER 실제 경로로 (최대 6회 호출 · 같은 구간 6시간 재사용)">
            {ver?.loading ? "길찾기 확인 중…" : ver?.data ? "NAVER 길찾기 다시 확인" : "NAVER 길찾기로 확인"}
          </Button>
          {verifyOff && <span style={MUTED}>입력이 바뀌었습니다 — 다시 판정 후 확인</span>}
          {ver?.data && <span style={MUTED}>이번 호출 {ver.data.calls.new}회 · 오늘 {ver.data.calls.today}/{ver.data.calls.cap}회</span>}
        </div>
        {ver?.err && <ErrorBox message={ver.err} />}
        {ver?.data && (
          <div style={{ overflowX: "auto" }}>
            <table style={TBL}>
              <thead><tr>{["노선", "날짜", "넣는 위치", "추정 +분", "NAVER +분", "차이", "시간 조건 (추정→NAVER)", "NAVER 기준 남는 여유"].map((h) => <th key={h} style={TH}>{h}</th>)}</tr></thead>
              <tbody>
                {ver.data.routes.flatMap((rt) => rt.items.map((it, j) => (
                  <tr key={`${rt.mid}-${it.day}`}>
                    <td style={TD}>{j === 0 ? <><Dot c={color(rt.mid)} /> {rt.name}<div style={MUTED}>{rt.verdict}</div></> : ""}</td>
                    <td style={TD}>{it.day}{it.cached ? <span style={MUTED}> 재사용</span> : null}</td>
                    <td style={{ ...TD, ...MUTED }}>{it.prev_name ?? "-"} → 신규 → {it.next_name ?? "(마지막)"}</td>
                    <td style={TD}>{sgn(it.est_delta)}</td>
                    <td style={TD}>{it.error ?? sgn(it.real_delta)}</td>
                    <td style={{ ...TD, color: it.diff != null && Math.abs(it.diff) > 3.7 ? "#b91c1c" : undefined }}>{sgn(it.diff)}</td>
                    <td style={TD}>
                      {okText(it.est_fail)} → {it.real_fail == null ? "-" : okText(it.real_fail)}
                      {it.newly && it.newly.length ? <div style={MUTED}>늦어짐: {it.newly.join(", ")}</div> : null}
                    </td>
                    <td style={TD}>{it.real_after == null ? "-" : `${f1(it.real_after)}분`}</td>
                  </tr>
                )))}
              </tbody>
            </table>
            <div style={MUTED}>차이 = NAVER − 추정 (±3.7분 안이면 추정과 일치) · NAVER 소요 시간은 호출 시점 교통 기준 · 기존 구간 실측도 같은 NAVER 값</div>
          </div>
        )}
      </div>
      {(r.adjust.items.length > 0 || r.adjust.note) && (
        <div style={{ display: "grid", gap: 4 }}>
          <div style={{ fontWeight: 600, fontSize: 13 }}>조정안{r.adjust.items.length ? ` ${r.adjust.items.length}개` : ""}</div>
          {r.adjust.note && <div style={MUTED}>{r.adjust.note}</div>}
          {r.adjust.items.map((it, i) => (
            <div key={i} style={{ ...ROW, padding: "6px 4px", borderBottom: "1px dashed #e5e7eb", background: preview === i ? "#eff6ff" : undefined }}>
              <Chip tone={it.kind === "move" ? "ok" : "neutral"}>{it.kind === "move" ? "옮기기" : "순서 바꾸기"}</Chip>
              <span>
                {it.stops.map((s) => `${s.name ?? s.key} (마감 ${s.target ?? "-"} · 막은 날 ${s.days})`).join(", ")}
                {it.kind === "move" ? ` → ${it.recv.map((x) => x.route).join(", ")}` : " → 같은 노선 다른 순서"}
              </span>
              <span style={MUTED}>
                신규 → {it.route}: 지킨 날 {pct(it.base.ok_share)}→{pct(it.new.ok_share)} · 안전 {pct(it.base.safe_share)}→{pct(it.new.safe_share)} · 노선 {sgn(it.new.delta_med)}
              </span>
              {it.recv.map((x) => (
                <span key={String(x.key)} style={MUTED}>{x.route}: 지킨 날 {pct(x.ok_share)} · 안전 {pct(x.safe_share)} · {sgn(x.delta_med)}</span>
              ))}
              <span style={MUTED}>순 {sgn(it.net_min)} · {it.add_cost == null ? "비용 미확정" : won(it.add_cost)}</span>
              {(it.new.safe_share ?? 0) < (it.base.safe_share ?? 0) && <Chip tone="caution" title="지킨 날은 늘지만 남는 여유 6분 이상인 날이 줄어듦">안전 낮아짐</Chip>}
              <Button size="sm" variant={preview === i ? "primary" : "ghost"} onClick={() => onPreview(preview === i ? null : i)}>
                {preview === i ? "미리보기 끄기" : "미리보기"}
              </Button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function SimulationPage() {
  const today = todayKst();
  const yday = addDays(today, -1);
  const [kind, setKind] = useState<SimKind>("all");
  const [from, setFrom] = useState(addDays(today, -28));
  const [to, setTo] = useState(yday);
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
  const [ver, setVer] = useState<Record<string, VerifyState>>({});   // [P9-3]

  const loadBase = async () => {
    setBaseLoading(true);
    setBaseErr(null);
    try {
      setBase(await api.getBase(kind, from, to, wds, meal));
      setRes(null);
      setVer({});
      setPreview(null);
      setFocusMid(null);
    } catch (e) {
      setBaseErr(errText(e));
    } finally {
      setBaseLoading(false);
    }
  };
  useEffect(() => { void loadBase(); }, []);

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
    cands.map((c) => [c.id, c.lat, c.lng, c.target, c.dwell, c.rev])]);
  const stale = res != null && sig !== resSig;

  const search = async () => {
    if (!q.trim()) return;
    setGeoLoading(true);
    setGeoErr(null);
    try {
      const r = await api.geocode(q.trim());
      setGeo(r.items);
      if (!r.items.length) setGeoErr("검색 결과 없음 — 도로명·지번 주소로 다시 검색하거나 '지도 클릭으로 추가'를 켜고 지도에서 지정하세요");
    } catch (e) {
      setGeoErr(errText(e));
    } finally {
      setGeoLoading(false);
    }
  };
  const addCand = (lat: number, lng: number, name: string, addr: string) =>
    setCands((cs) => (cs.length >= MAX ? cs : [...cs, {
      id: `n${Date.now().toString(36)}${cs.length}`, name: name || `신규 ${cs.length + 1}`, addr, lat, lng, target: "", dwell: "", rev: "",
    }]));
  const upd = (id: string, p: Partial<Cand>) => setCands((cs) => cs.map((c) => (c.id === id ? { ...c, ...p } : c)));
  const remove = (id: string) => {
    setCands((cs) => cs.filter((c) => c.id !== id));
    if (sel === id) setSel(null);
  };

  const run = async () => {
    if (!base) return;
    setEvalLoading(true);
    setEvalErr(null);
    setPreview(null);
    setFocusMid(null);
    const m = base.meta;
    try {
      const r = await api.evaluate({
        kind: m.kind, from: m.from, to: m.to, weekdays: m.weekdays, meal: m.meal,
        cands: cands.map((c) => {
          const rv = Number(c.rev.replace(/[,\s원]/g, ""));
          const dw = c.dwell.trim() === "" ? null : Number(c.dwell);
          return {
            id: c.id, name: c.name || c.addr, lat: c.lat, lng: c.lng, target: c.target || null,
            dwell: dw != null && Number.isFinite(dw) ? dw : null, daily_revenue: Number.isFinite(rv) ? rv : 0,
          };
        }),
      });
      setRes(r);
      setResSig(sig);
      setVer({});
      setSel(r.results[0]?.id ?? null);
    } catch (e) {
      setEvalErr(errText(e));
    } finally {
      setEvalLoading(false);
    }
  };

  const verifyOne = async (id: string) => {   // [P9-3]
    if (!res || stale) return;
    const c = cands.find((x) => x.id === id);
    if (!c) return;
    setVer((v) => ({ ...v, [id]: { loading: true, err: null, data: v[id]?.data ?? null } }));
    const m = res.meta;
    const rv = Number(c.rev.replace(/[,\s원]/g, ""));
    const dw = c.dwell.trim() === "" ? null : Number(c.dwell);
    try {
      const d = await api.verify({
        kind: m.kind, from: m.from, to: m.to, weekdays: m.weekdays, meal: m.meal,
        cand: {
          id: c.id, name: c.name || c.addr, lat: c.lat, lng: c.lng, target: c.target || null,
          dwell: dw != null && Number.isFinite(dw) ? dw : null, daily_revenue: Number.isFinite(rv) ? rv : 0,
        },
      });
      setVer((v) => ({ ...v, [id]: { loading: false, err: null, data: d } }));
    } catch (e) {
      setVer((v) => ({ ...v, [id]: { loading: false, err: errText(e), data: v[id]?.data ?? null } }));
    }
  };

  const selRes = useMemo(() => res?.results.find((x) => x.id === sel) ?? null, [res, sel]);
  const prevItem = useMemo<AdjustItem | null>(() => {
    if (!preview || !res) return null;
    return res.results.find((x) => x.id === preview.cid)?.adjust.items[preview.i] ?? null;
  }, [preview, res]);
  const focus = useMemo<number[] | null>(() => {
    if (prevItem) return [prevItem.mid, ...prevItem.recv.map((x) => x.mid)];
    if (focusMid != null) return [focusMid];
    const m = selRes ? (selRes.overall ?? selRes.fallback) : null;
    return m != null ? [m] : null;
  }, [prevItem, focusMid, selRes]);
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

  const mapDesc = prevItem
    ? `조정안 미리보기 — 진한 점 = ${prevItem.route}${prevItem.recv.length ? ` · ${prevItem.recv.map((x) => x.route).join(", ")}` : ""} · 빨간 고리 = 옮기는 배송지(점선 = 받는 노선) · 주황 고리 = 순서 바꾸는 배송지`
    : focus
      ? `진한 점 = ${focus.map((m) => nameOf(m)).join(", ")} · 번호 = 신규 배송지`
      : "점 = 기존 배송지(노선 색) · 번호 = 신규 배송지 · 결과 카드·노선 행을 누르면 강조";

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(460px, 1fr))", gap: 16, alignItems: "start" }}>
      <div style={{ display: "grid", gap: 16, minWidth: 0 }}>
        <Panel title="기준 배송지" desc="판정에 쓸 기존 운행 — 전체(최근 28일) · 특정 기간 · 기간 중 특정 요일"
          right={<Button size="sm" variant="primary" onClick={() => void loadBase()} disabled={baseLoading}>기준 적용</Button>}>
          <div style={{ display: "grid", gap: 8 }}>
            <div style={ROW}>
              {(["all", "period", "weekday"] as SimKind[]).map((k) => (
                <Button key={k} size="sm" variant={kind === k ? "primary" : "ghost"} onClick={() => setKind(k)}>{KIND_LABEL[k]}</Button>
              ))}
              <select value={meal} onChange={(e) => setMeal(e.target.value as SimMeal)} style={INPUT}>
                <option value="lunch">중식</option>
                <option value="dinner">석식</option>
              </select>
            </div>
            {kind !== "all" && (
              <div style={ROW}>
                <input type="date" style={INPUT} value={from} max={yday} onChange={(e) => setFrom(e.target.value)} />
                <span>~</span>
                <input type="date" style={INPUT} value={to} max={yday} onChange={(e) => setTo(e.target.value)} />
                {QUICK.map(([l, n]) => (
                  <Button key={l} size="sm" variant="ghost" onClick={() => { setTo(yday); setFrom(addDays(yday, -(n - 1))); }}>{`최근 ${l}`}</Button>
                ))}
                <span style={MUTED}>최대 92일 · 어제까지</span>
              </div>
            )}
            {kind === "weekday" && (
              <div style={ROW}>
                {WD7.slice(0, 6).map((w, i) => (
                  <label key={w} style={{ fontSize: 13 }}>
                    <input type="checkbox" checked={wds.includes(i)}
                      onChange={() => setWds((v) => (v.includes(i) ? v.filter((x) => x !== i) : [...v, i].sort((a, b) => a - b)))} /> {w}
                  </label>
                ))}
              </div>
            )}
            {baseLoading && <Spinner label="기준 배송지 불러오는 중… (첫 계산 수 초)" />}
            {baseErr && <ErrorBox message={baseErr} />}
            {base && (
              <div style={MUTED}>
                적용: {KIND_LABEL[base.meta.kind]} {base.meta.from}~{base.meta.to}
                {base.meta.weekdays.length ? ` (${base.meta.weekdays.map((i) => WD7[i]).join("")})` : ""} · {base.meta.meal === "lunch" ? "중식" : "석식"}
                {" "}· 운행일 {base.meta.days} · 노선 {base.routes.length} · 배송지 점 {num(base.points.length)}
              </div>
            )}
            {base?.meta.meal === "dinner" && <div style={WARN}>석식은 희망 시각 있는 배송지가 거의 없어 사실상 시간 조건 없이 판정합니다.</div>}
            {base && base.meta.late_ignored.length > 0 && (
              <div style={ROW}>
                <span style={MUTED}>희망 시각 점검 필요 (판정 제외):</span>
                {base.meta.late_ignored.map((x) => (
                  <Chip key={`${x.mid}-${x.aid}`} tone="caution" title={`${nameOf(x.mid)} · ${x.n}회 중 ${x.late}회 늦음 · 여유 중앙 ${x.slack_med}분`}>
                    {x.name ?? x.aid} {x.target ?? ""}
                  </Chip>
                ))}
              </div>
            )}
            {base && (
              <details>
                <summary style={{ cursor: "pointer", fontSize: 13 }}>노선 현황 · 색 범례 ({base.routes.length})</summary>
                <div style={{ overflowX: "auto" }}>
                  <table style={TBL}>
                    <thead><tr>{["노선", "운행일", "배송지 중앙", "완료 중앙", "하루 최소 여유 중앙 (p10)", "일 비용", "물류비율", "분당 비용", "km당 유류"].map((h) => <th key={h} style={TH}>{h}</th>)}</tr></thead>
                    <tbody>
                      {base.routes.map((r) => (
                        <tr key={r.mid}>
                          <td style={TD}>
                            <Dot c={color(r.mid)} /> {r.name}
                            {r.support ? <span style={MUTED}> 대신</span> : null}{r.few ? <span style={MUTED}> 운행 적음</span> : null}
                          </td>
                          <td style={TD}>{r.route_days}</td>
                          <td style={TD}>{r.stops_med ?? "-"}</td>
                          <td style={TD}>{r.finish_med ?? "-"}</td>
                          <td style={TD}>{r.slack_med == null ? "-" : `${f1(r.slack_med)}분`} <span style={MUTED}>({f1(r.slack_p10)})</span></td>
                          <td style={TD}>{r.cost_day == null ? "미확정" : won(r.cost_day)}</td>
                          <td style={TD}>{r.ratio == null ? "-" : `${r.ratio}%`}</td>
                          <td style={TD}>{r.cost_per_min == null ? "-" : won(r.cost_per_min)}</td>
                          <td style={TD}>{r.fuel_per_km == null ? "-" : won(r.fuel_per_km)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </div>
        </Panel>

        <Panel title="신규 배송지" desc="주소 검색 또는 지도 클릭 · 최대 10곳 · 희망 시각 = 그 시각까지 배송 완료(배송지 마감) — 비우면 낙관적 판정">
          <div style={{ display: "grid", gap: 8 }}>
            <div style={ROW}>
              <input style={{ ...INPUT, flex: "1 1 240px" }} value={q} placeholder="도로명·지번 주소 (예: 테헤란로 152)"
                onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void search(); }} />
              <Button size="sm" onClick={() => void search()} disabled={geoLoading || !q.trim()}>{geoLoading ? "검색 중…" : "검색"}</Button>
              <label style={MUTED}><input type="checkbox" checked={pickMode} onChange={(e) => setPickMode(e.target.checked)} /> 지도 클릭으로 추가</label>
            </div>
            {geoErr && <div style={MUTED}>{geoErr}</div>}
            {geo.length > 0 && (
              <div style={{ display: "grid", gap: 4 }}>
                {geo.map((g, i) => (
                  <div key={i} style={ROW}>
                    <span style={{ flex: 1 }}>{g.road ?? g.jibun}{g.road && g.jibun ? <span style={MUTED}> {g.jibun}</span> : null}</span>
                    <Button size="sm" variant="ghost" disabled={cands.length >= MAX}
                      onClick={() => { addCand(g.lat, g.lng, "", g.road ?? g.jibun ?? ""); setGeo([]); setQ(""); }}>추가</Button>
                  </div>
                ))}
              </div>
            )}
            {cands.length > 0 && (
              <div style={{ overflowX: "auto" }}>
                <table style={TBL}>
                  <thead><tr>{["#", "이름 · 주소", "희망 시각", "머무는 분", "일 매출(원)", ""].map((h, i) => <th key={i} style={TH}>{h}</th>)}</tr></thead>
                  <tbody>
                    {cands.map((c, i) => (
                      <tr key={c.id} style={{ background: sel === c.id ? "#f9fafb" : undefined }}>
                        <td style={TD}>{i + 1}</td>
                        <td style={TD}>
                          <input style={{ ...INPUT, width: "100%" }} value={c.name} onChange={(e) => upd(c.id, { name: e.target.value })} />
                          <div style={MUTED}>{c.addr}</div>
                        </td>
                        <td style={TD}><input type="time" style={INPUT} value={c.target} onChange={(e) => upd(c.id, { target: e.target.value })} /></td>
                        <td style={TD}>
                          <input type="number" min={0} max={60} step={0.5} placeholder="4.5" style={{ ...INPUT, width: 64 }}
                            value={c.dwell} onChange={(e) => upd(c.id, { dwell: e.target.value })} />
                        </td>
                        <td style={TD}>
                          <input inputMode="numeric" placeholder="0" style={{ ...INPUT, width: 96 }}
                            value={c.rev} onChange={(e) => upd(c.id, { rev: e.target.value })} />
                        </td>
                        <td style={TD}><Button size="sm" variant="ghost" onClick={() => remove(c.id)}>삭제</Button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div style={ROW}>
              <Button variant="primary" disabled={!base || !cands.length || evalLoading} onClick={() => void run()}>
                {evalLoading ? "판정 중…" : "판정 실행"}
              </Button>
              {stale && <Chip tone="caution">입력이 바뀌었습니다 — 다시 판정</Chip>}
              <span style={MUTED}>{cands.length}/{MAX}곳 · 2곳 이상이면 함께 배치도 계산</span>
            </div>
            {evalErr && <ErrorBox message={evalErr} />}
          </div>
        </Panel>

        {res && (
          <Panel title="판정 결과"
            desc={`${res.meta.from}~${res.meta.to} · 운행일 ${res.meta.days} · 계산 ${res.meta.calc_s ?? "-"}초 · 시간 = 완료 기록 기준 추정(±3.7분) · 추가 비용 = 분당 배분 비용 기준(한계비용 아님)`}>
            <div style={{ display: "grid", gap: 12 }}>
              {res.results.map((r, i) => (
                <ResultCard key={r.id} r={r} no={i + 1} selected={sel === r.id}
                  preview={preview?.cid === r.id ? preview.i : null} focusMid={sel === r.id ? focusMid : null}
                  nameOf={nameOf} color={color}
                  onSelect={() => { setSel(r.id); setFocusMid(null); setPreview(null); }}
                  onPreview={(k) => { setSel(r.id); setFocusMid(null); setPreview(k == null ? null : { cid: r.id, i: k }); }}
                  onFocus={(m) => { setSel(r.id); setPreview(null); setFocusMid(m); }}
                  ver={ver[r.id]} verifyOff={stale} onVerify={() => void verifyOne(r.id)} />
              ))}
            </div>
          </Panel>
        )}

        {res?.combined && res.combined.length > 0 && (
          <Panel title="함께 배치 (여러 곳 동시)" desc="다른 노선으로 가면 손해가 큰 곳부터 차례로 넣고, 넣은 노선은 다음 판정에 반영 · 가능 노선 없는 곳은 맨 나중">
            <div style={{ overflowX: "auto" }}>
              <table style={TBL}>
                <thead><tr>{["순서", "신규", "배치 노선", "상태", "개별 판정", "비교 상위"].map((h) => <th key={h} style={TH}>{h}</th>)}</tr></thead>
                <tbody>
                  {res.combined.map((s) => (
                    <tr key={s.id}>
                      <td style={TD}>{s.order}</td>
                      <td style={TD}>{s.name}</td>
                      <td style={TD}>{s.mid != null ? <><Dot c={color(s.mid)} /> {s.route}</> : (s.reason ?? "-")}</td>
                      <td style={TD}>{s.status ? <Chip tone={STATUS[s.status].tone}>{STATUS[s.status].label}</Chip> : "-"}</td>
                      <td style={TD}>
                        {nameOf(s.solo)}{" "}
                        {s.changed && <Chip tone="caution" title="앞 순서 배치 영향으로 개별 판정과 다른 노선">다름</Chip>}
                      </td>
                      <td style={{ ...TD, ...MUTED }}>
                        {(s.top ?? []).map((t) => `${t.name}${t.eligible ? "" : "(불가)"} 지킨 날 ${pct(t.ok_share)} 안전 ${pct(t.safe_share)} ${sgn(t.delta_med)}`).join(" / ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        )}
      </div>

      <div style={{ position: "sticky", top: 12, minWidth: 0 }}>
        <Panel title="지도" desc={mapDesc}>
          <SimMap points={points} color={color} focus={focus} cands={mapCands} links={links} origin={base?.meta.origin ?? null}
            onPick={(lat, lng) => { if (pickMode && cands.length < MAX) addCand(lat, lng, "", `지도 지정 ${lat.toFixed(5)}, ${lng.toFixed(5)}`); }}
            onCand={(id) => { setSel(id); setFocusMid(null); setPreview(null); }} />
        </Panel>
      </div>
    </div>
  );
}
