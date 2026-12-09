/** [P7-2b-6] 매출 관리 — 환불 분석. 원천 = /sales/refunds (fact_refund + 오늘·어제 실시간)
 *  사유 분류 = 설정 → 환불 사유(카테고리·키워드·직접 지정). 주력 라인업 · 직원식 제외 · 부가세 제외 · 배송일 기준
 *  식사 탭과 무관(전체 환불). 페이지의 추이·기준별 조회가 끝난 뒤(ready) 불러온다
 *  [P7-2b-6a] 사유 표 클릭 필터 제거 → 환불 상세 목록에 대분류·카테고리 복수 선택 필터 + 선택 범위 집계 */
import { useEffect, useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import type { Col } from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, BarSeg, TipRow } from "@/components/ui/BarChart";
import * as api from "@/api/sales";
import type { RefundAgg, RefundReport, SalesGran } from "@/api/sales";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

type By = "category" | "major";
type PRow = RefundAgg & { key: string; name: string; major?: string; manual?: number };
type Opt = { key: string; n: number; amount: number; major?: string };

const TOP = 6;
const PAGE = 20;
const AGG_TOP = 6;
const PALETTE = ["#f87171", "#fb923c", "#fbbf24", "#60a5fa", "#a78bfa", "#34d399"];
const REST = "#cbd5e1";
const MEAL_TXT: Record<string, string> = { lunch: "중식", dinner: "석식" };

const pct = (a: number, b: number) => (b ? `${(Math.round((a / b) * 1000) / 10).toFixed(1)}%` : "-");
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const normQ = (s: string) => s.toLowerCase().replace(/[^0-9a-z가-힣]/g, "");
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const toggle = (xs: string[], k: string) => (xs.includes(k) ? xs.filter((x) => x !== k) : [...xs, k]);

function tickOf(k: string, g: SalesGran): string {
  if (g === "month") return `${k.slice(2, 4)}.${k.slice(5, 7)}`;
  if (g === "year") return k;
  return md(k);
}
function titleOf(k: string, g: SalesGran): string {
  if (g === "day") return `${Number(k.slice(5, 7))}월 ${Number(k.slice(8, 10))}일`;
  if (g === "week") return `${md(k)} 시작 주`;
  if (g === "month") return `${k.slice(0, 4)}년 ${Number(k.slice(5, 7))}월`;
  return `${k}년`;
}

function Stat({ title, value, sub }: { title: string; value: string; sub: string }) {
  return (
    <div className="stat">
      <div className="stat-title">{title}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-sub">{sub}</div>
    </div>
  );
}

function KindChip({ kind }: { kind: string | null }) {
  if (kind === "row" || kind === "memo") return <Chip title={kind === "row" ? "건별 지정" : "메모 묶음 지정"}>직접 지정</Chip>;
  if (kind === "none") return <Chip tone="caution">미분류</Chip>;
  if (kind === "multi") return <Chip tone="caution">복수사유</Chip>;
  return null;
}

/** 복수 선택 칩 — 아무것도 안 고르면 '전체' */
function FilterChips({ label, opts, value, onToggle, onAll }: {
  label: string; opts: Opt[]; value: string[]; onToggle: (k: string) => void; onAll: () => void;
}) {
  return (
    <div className="rf-row">
      <span className="rf-label">{label}</span>
      <div className="rf-chips" role="group" aria-label={label}>
        <button type="button" className={value.length === 0 ? "rf-chip on" : "rf-chip"} aria-pressed={value.length === 0} onClick={onAll}>
          전체
        </button>
        {opts.map((o) => {
          const on = value.includes(o.key);
          return (
            <button key={o.key} type="button" aria-pressed={on} className={on ? "rf-chip on" : "rf-chip"}
              title={`${o.major ? `${o.major} · ` : ""}${num(o.n)}건 · ${won(o.amount)}`} onClick={() => onToggle(o.key)}>
              {on && <span className="rf-check" aria-hidden="true">✓</span>}
              {o.key}
              <span className="rf-n">{num(o.n)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function SalesRefunds({ from, to, gran, ready }: {
  from: string; to: string; gran: SalesGran; ready: boolean;
}) {
  const key = `${from}|${to}|${gran}`;
  const [data, setData] = useState<RefundReport | null>(null);
  const [loaded, setLoaded] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [by, setBy] = useState<By>("category");
  const [majors, setMajors] = useState<string[]>([]);
  const [cats, setCats] = useState<string[]>([]);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);

  useEffect(() => {
    if (!ready || loaded === key) return;
    let alive = true;
    setBusy(true);
    setError("");
    api.getRefunds({ from, to, gran })
      .then((d) => {
        if (!alive) return;
        setData(d); setLoaded(key); setMajors([]); setCats([]); setPage(0);
      })
      .catch((e) => { if (alive) setError(errText(e)); })
      .finally(() => { if (alive) setBusy(false); });
    return () => { alive = false; };
  }, [key, ready, loaded]); // eslint-disable-line react-hooks/exhaustive-deps

  const colors = useMemo(() => {
    const m: Record<string, string> = {};
    (data?.by_category ?? []).slice(0, TOP).forEach((c, i) => { m[c.category] = PALETTE[i % PALETTE.length] ?? REST; });
    return m;
  }, [data]);

  const items: BarItem[] = useMemo(() => {
    if (!data) return [];
    const g = data.gran;
    return data.trend.buckets.map((k, i) => {
      const segs: BarSeg[] = [];
      const parts: Array<{ key: string; label: string; color: string; v: number }> = [];
      let total = 0;
      let rest = 0;
      for (const s of data.trend.series) {
        const v = s.values[i] ?? 0;
        if (!v) continue;
        total += v;
        const c = colors[s.category];
        if (c) {
          segs.push({ key: s.category, color: c, value: v });
          parts.push({ key: s.category, label: s.category, color: c, v });
        } else {
          rest += v;
        }
      }
      if (rest) {
        segs.push({ key: "_rest", color: REST, value: rest });
        parts.push({ key: "_rest", label: "그 외", color: REST, v: rest });
      }
      const rows: TipRow[] = parts.map((p) => ({ key: p.key, color: p.color, label: p.label, value: won(p.v), sub: pct(p.v, total) }));
      const title = titleOf(k, g);
      return {
        key: k, tick: tickOf(k, g), label: `${title} 환불 ${won(total)}`, segs,
        tip: <ChartTip title={title} total={won(total)} totalSub="환불 합계" rows={rows} />,
      };
    });
  }, [data, colors]);

  const pareto = useMemo<PRow[]>(() => {
    if (!data) return [];
    return by === "major"
      ? data.by_major.map((m) => ({ ...m, key: m.major, name: m.major }))
      : data.by_category.map((c) => ({ ...c, key: c.category, name: c.category }));
  }, [data, by]);

  // ---- [P7-2b-6a] 환불 상세 목록 필터
  const catMajor = useMemo(() => {
    const m: Record<string, string> = {};
    for (const c of data?.by_category ?? []) m[c.category] = c.major;
    return m;
  }, [data]);
  const majorOpts = useMemo<Opt[]>(
    () => (data?.by_major ?? []).map((m) => ({ key: m.major, n: m.n, amount: m.amount_ex })), [data]);
  const catOpts = useMemo<Opt[]>(
    () => (data?.by_category ?? [])
      .filter((c) => majors.length === 0 || majors.includes(c.major))
      .map((c) => ({ key: c.category, n: c.n, amount: c.amount_ex, major: c.major })),
    [data, majors]);

  const list = useMemo(() => {
    if (!data) return [];
    const k = normQ(q);
    return data.items.filter((x) => (majors.length === 0 || majors.includes(x.major))
      && (cats.length === 0 || cats.includes(x.category))
      && (!k || normQ(`${x.memo} ${x.account_name ?? ""} ${x.address_name ?? ""} ${x.manager_name ?? ""} ${x.category} ${x.major}`).includes(k)));
  }, [data, majors, cats, q]);

  const all = useMemo(() => {
    const xs = data?.items ?? [];
    return { n: xs.length, ex: xs.reduce((s, x) => s + x.amount_ex, 0) };
  }, [data]);

  const agg = useMemo(() => {
    const m = new Map<string, { n: number; amount: number; major: string }>();
    const acc = new Set<number>();
    const days = new Set<string>();
    let n = 0; let qty = 0; let ex = 0; let vat = 0;
    for (const x of list) {
      n += 1; qty += x.qty; ex += x.amount_ex; vat += x.amount_vat;
      if (x.account_id != null) acc.add(x.account_id);
      days.add(x.work_date);
      const b = m.get(x.category) ?? { n: 0, amount: 0, major: x.major };
      b.n += 1; b.amount += x.amount_ex;
      m.set(x.category, b);
    }
    const rows = [...m.entries()].map(([k, v]) => ({ key: k, ...v })).sort((a, b) => b.amount - a.amount);
    return { n, qty, ex, vat, accounts: acc.size, days: days.size, rows };
  }, [list]);

  if (!data) {
    return (
      <Panel title="환불 분석">
        {error ? <ErrorBox message={error} /> : <Spinner />}
      </Panel>
    );
  }

  const t = data.total;
  const gross = data.base.gross_revenue ?? 0;
  const top1 = data.by_category[0];
  const left = data.items.filter((x) => x.kind === "none" || x.kind === "multi");
  const leftAmt = left.reduce((s, x) => s + x.amount_ex, 0);
  const maxShare = pareto.reduce((m, r) => Math.max(m, r.share ?? 0), 0);
  const pages = Math.max(1, Math.ceil(list.length / PAGE));
  const pg = Math.min(page, pages - 1);
  const shown = list.slice(pg * PAGE, pg * PAGE + PAGE);
  const used = Object.keys(colors);
  const hasRest = items.some((it) => it.segs.some((s) => s.key === "_rest"));
  const filtered = majors.length > 0 || cats.length > 0 || q.trim() !== "";
  const aggMax = agg.rows[0]?.amount ?? 0;

  const toggleMajor = (k: string) => {
    const next = toggle(majors, k);
    setMajors(next);
    setCats((cs) => cs.filter((c) => next.length === 0 || next.includes(catMajor[c] ?? "")));
    setPage(0);
  };
  const reset = () => { setMajors([]); setCats([]); setQ(""); setPage(0); };

  const pCols: Col[] = by === "major"
    ? ["대분류", { label: "건수", num: true }, { label: "수량", num: true }, { label: "금액", num: true }, { label: "비중", num: true }, { label: "누적", num: true }]
    : ["카테고리", "대분류", { label: "건수", num: true }, { label: "수량", num: true }, { label: "금액", num: true },
       { label: "비중", num: true }, { label: "누적", num: true }, { label: "직접 지정", num: true }];
  const iCols: Col[] = ["배송일", "고객사", "배송지", "노선", "상품", { label: "수량", num: true }, { label: "금액", num: true }, "사유(메모)", "분류"];
  const aggCols: Col[] = ["", { label: "건수", num: true }, { label: "금액", num: true }];

  return (
    <>
      <Panel title="환불 분석" desc="주력 라인업 · 직원식 제외 · 부가세 제외 · 배송일 기준 · 식사 탭과 무관(전체)">
        <div className="sl-meta">
          {Math.abs(data.check) > t.n && (
            <Chip tone="danger" title="환불 행 합 − (하루 집계 환불 + 배송 취소 건 환불). 행마다 ±1원은 정상">
              환불 합계 대조 차이 {won(data.check)}
            </Chip>
          )}
          {data.meta.live.length > 0 && <span>실시간 {data.meta.live.map(md).join("·")}</span>}
          {data.meta.pending.length > 0 && (
            <Chip tone="caution" title={data.meta.pending.join(", ")}>저장 안 된 {data.meta.pending.length}일 제외됨</Chip>
          )}
          {data.meta.failed.length > 0 && (
            <Chip tone="danger" title={data.meta.failed.map((f) => `${f.date ?? "-"}: ${f.error}`).join("\n")}>집계 실패 {data.meta.failed.length}건</Chip>
          )}
          {busy && <span>갱신 중…</span>}
        </div>
        {error && <div className="mt"><ErrorBox message={error} /></div>}
        <div className="stat-grid mt">
          <Stat title="환불 합계" value={won(t.amount_ex)} sub={`${num(t.n)}건 · ${num(t.qty)}개 · 부가세 포함 ${won(t.amount_vat)}`} />
          <Stat title="총매출 대비" value={pct(t.amount_ex, gross)} sub={`주력 라인업 총매출 ${won(gross)} 기준`} />
          <Stat title="가장 큰 사유" value={top1 ? top1.category : "-"}
            sub={top1 ? `${won(top1.amount_ex)} · ${pct(top1.share ?? 0, 1)} · ${top1.major}` : "환불 없음"} />
          <Stat title="정리 필요" value={`${num(left.length)}건`}
            sub={left.length ? `미분류·복수사유 ${won(leftAmt)} — 설정 → 환불 사유에서 지정` : "모두 분류됨"} />
        </div>
        {left.length > 0 && (
          <div className="mt"><a href="/settings/refund-reasons"><Button size="sm">환불 사유 정리하기</Button></a></div>
        )}
      </Panel>

      <Panel title="환불 추이" desc={`사유별 금액 (상위 ${TOP}개 + 그 외) · 막대에 마우스를 올리면 상세`}>
        {t.n === 0
          ? <div className="muted small">이 기간에 환불이 없습니다.</div>
          : <BarChart items={items} fmtAxis={moneyAxis} />}
        {used.length > 0 && (
          <div className="rr-legend">
            {used.map((c) => <span key={c} className="rr-lg"><i style={{ background: colors[c] }} />{c}</span>)}
            {hasRest && <span className="rr-lg"><i style={{ background: REST }} />그 외</span>}
          </div>
        )}
      </Panel>

      <Panel title="사유별 비중" desc="금액 큰 순 · 누적 = 위에서부터 더한 비중"
        right={(
          <div className="seg seg-r" role="group" aria-label="사유 기준">
            {([["category", "카테고리"], ["major", "대분류"]] as Array<[By, string]>).map(([k, l]) => (
              <button key={k} type="button" className={by === k ? "on" : undefined} onClick={() => setBy(k)}>{l}</button>
            ))}
          </div>
        )}>
        {pareto.length === 0 ? <div className="muted small">환불이 없습니다.</div> : (
          <DataTable columns={pCols}>
            {pareto.map((r) => (
              <tr key={r.key}>
                <td>{r.name}</td>
                {by === "category" && <td className="muted">{r.major}</td>}
                <td className="num">{num(r.n)}</td>
                <td className="num">{num(r.qty)}</td>
                <td className="num">{won(r.amount_ex)}</td>
                <td className="num">
                  <span className="sl-share"><i style={{ width: `${maxShare ? ((r.share ?? 0) / maxShare) * 100 : 0}%` }} /></span>
                  {pct(r.share ?? 0, 1)}
                </td>
                <td className="num muted">{pct(r.cum_share ?? 0, 1)}</td>
                {by === "category" && <td className="num">{r.manual ? num(r.manual) : "-"}</td>}
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>

      {(data.comp.length > 0 || data.incidents.length > 0) && (
        <Panel title="보상 방식 · 사고 묶음" desc="메모에서 읽은 보상 방식, 같은 날 같은 원인으로 묶인 환불">
          <div className="sl-two">
            {data.comp.length > 0 && (
              <DataTable columns={[{ label: "보상 방식", num: false }, ...aggCols.slice(1)] as Col[]}>
                {data.comp.map((c) => (
                  <tr key={c.comp}><td>{c.comp}</td><td className="num">{num(c.n)}</td><td className="num">{won(c.amount_ex)}</td></tr>
                ))}
              </DataTable>
            )}
            {data.incidents.length > 0 && (
              <DataTable columns={[{ label: "사고 묶음 (상위 10)", num: false }, ...aggCols.slice(1)] as Col[]}>
                {data.incidents.slice(0, 10).map((x) => (
                  <tr key={x.incident}>
                    <td>{x.incident}<div className="muted small">{x.categories.join(", ")}</div></td>
                    <td className="num">{num(x.n)}</td><td className="num">{won(x.amount_ex)}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </div>
        </Panel>
      )}

      <Panel title="환불 상세 목록" desc="대분류·카테고리는 여러 개 선택 가능 · 고객사·배송지·노선 = 그날 배송 건 기준 · 최근 날짜 순">
        {/* 필터 */}
        <div className="rf-filter">
          <FilterChips label="대분류" opts={majorOpts} value={majors} onToggle={toggleMajor}
            onAll={() => { setMajors([]); setCats([]); setPage(0); }} />
          <FilterChips label="카테고리" opts={catOpts} value={cats}
            onToggle={(k) => { setCats(toggle(cats, k)); setPage(0); }} onAll={() => { setCats([]); setPage(0); }} />
          <div className="rf-row">
            <span className="rf-label">검색</span>
            <div className="rf-search">
              <input className="input input-sm" placeholder="메모·고객사·배송지·노선" value={q}
                onChange={(e) => { setQ(e.target.value); setPage(0); }} />
              <Button size="sm" onClick={reset} disabled={!filtered}>필터 초기화</Button>
            </div>
          </div>
        </div>

        {/* 선택 범위 집계 */}
        <div className="rf-agg">
          <div className="rf-agg-h">
            <b>{filtered ? "선택한 조건" : "전체"}</b>
            {filtered && (
              <span className="muted small">
                {[majors.length ? `대분류 ${majors.join("·")}` : "", cats.length ? `카테고리 ${cats.join("·")}` : "", q.trim() ? `"${q.trim()}"` : ""]
                  .filter(Boolean).join(" / ")}
              </span>
            )}
          </div>
          <div className="rf-agg-stats">
            <div><span>건수</span><b>{num(agg.n)}건</b><small>전체 {num(all.n)}건 중 {pct(agg.n, all.n)}</small></div>
            <div><span>금액</span><b>{won(agg.ex)}</b><small>전체 환불의 {pct(agg.ex, all.ex)} · 부가세 포함 {won(agg.vat)}</small></div>
            <div><span>수량</span><b>{num(agg.qty)}개</b><small>건당 {agg.n ? (agg.qty / agg.n).toFixed(1) : "-"}개</small></div>
            <div><span>범위</span><b>{num(agg.accounts)}곳</b><small>고객사 · {num(agg.days)}일</small></div>
          </div>
          {agg.rows.length > 1 && (
            <div className="rf-agg-bars">
              {agg.rows.slice(0, AGG_TOP).map((r) => (
                <div key={r.key} className="rf-bar">
                  <span className="nm" title={r.major}>{r.key}</span>
                  <span className="tr"><i style={{ width: `${aggMax ? (r.amount / aggMax) * 100 : 0}%` }} /></span>
                  <span className="v">{won(r.amount)}</span>
                  <span className="s">{num(r.n)}건 · {pct(r.amount, agg.ex)}</span>
                </div>
              ))}
              {agg.rows.length > AGG_TOP && <div className="muted small">외 {agg.rows.length - AGG_TOP}개 사유</div>}
            </div>
          )}
        </div>

        {/* 목록 */}
        {shown.length === 0 ? <div className="muted small mt">{filtered ? "조건에 맞는 환불이 없습니다." : "환불이 없습니다."}</div> : (
          <DataTable columns={iCols}>
            {shown.map((x, i) => (
              <tr key={x.detail_id ?? `${x.work_date}-${i}`}>
                <td>{x.work_date}{x.meal && <div className="muted small">{MEAL_TXT[x.meal] ?? ""}</div>}</td>
                <td>{x.account_name ?? (x.account_id ? `고객사 ${x.account_id}` : "-")}</td>
                <td className="muted">{x.address_name ?? "-"}</td>
                <td>{x.manager_name ?? <span className="muted">-</span>}</td>
                <td>{x.product_label ?? "-"}</td>
                <td className="num">{num(x.qty)}</td>
                <td className="num">{won(x.amount_ex)}</td>
                <td className="sl-memo">{x.memo || <span className="muted">-</span>}</td>
                <td>{x.category}<div className="muted small">{x.major} <KindChip kind={x.kind} /></div></td>
              </tr>
            ))}
          </DataTable>
        )}
        {pages > 1 && (
          <div className="rr-pager">
            <button type="button" className="rr-pg" disabled={pg === 0} onClick={() => setPage(pg - 1)} aria-label="이전 페이지">‹</button>
            <span>{pg + 1} / {pages}</span>
            <button type="button" className="rr-pg" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)} aria-label="다음 페이지">›</button>
          </div>
        )}
      </Panel>
    </>
  );
}
