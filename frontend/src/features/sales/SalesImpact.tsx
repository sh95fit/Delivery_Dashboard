/** [P7-2b-4] 매출 관리 — 매출 영향 내역(가격 유형) · 상품별 매출(판매된 모든 상품). 원천 = /sales/impact (fact_sale_line)
 *  영향 = (판매 단가 − 기준가 products.price) × 수량. 금액 = 부가세 제외(행 목록은 부가세 포함), 직원식 제외
 *  페이지의 추이·기준별 조회가 끝난 뒤(ready) 불러온다 — 세 API 모두 저장 안 된 날을 채우므로 동시에 부르지 않음 */
import { useEffect, useMemo, useState } from "react";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import type { Col } from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import BarChart, { ChartTip } from "@/components/ui/BarChart";
import type { BarItem, TipRow } from "@/components/ui/BarChart";
import * as api from "@/api/sales";
import type { Impact, ImpactRows, PriceKind, SalesGran, SalesMeal } from "@/api/sales";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

const KIND_LABEL: Record<string, string> = {
  contract_disc: "계약 할인", contract_free: "계약 무료", contract_up: "계약 할증", free: "무상 제공",
  rule: "가격 규칙", prev_contract: "이전 계약 단가(추정)", special: "특별 단가", adjust: "단가 조정",
  base: "기준가", no_base: "기준가 없음", order_adjust: "주문 합계 보정", // [P7-2d]
};
const KIND_HELP: Record<string, string> = {
  contract_disc: "고객사 계약 단가가 기준가보다 낮음", contract_free: "계약 단가 0원",
  contract_up: "계약 단가가 기준가보다 높음", free: "계약 없이 0원 판매",
  rule: "가격 규칙 (50% 할인 · 프로모션가 2,200원)",
  prev_contract: "계약 수정 전 같은 단가로 3회 이상 판매 → 이전 계약 단가로 추정",
  special: "계약 없이 기준가보다 비싸게 판매 (예: 9,500원)", adjust: "위 어디에도 해당하지 않는 단가",
  base: "기준가 그대로 판매", no_base: "기준가가 없는 상품 (비교 불가)",
  order_adjust: "상품 행 합계와 주문 합계(실제 청구액)가 다른 주문의 차이 — 주문 합계 기준으로 맞춤",
};
const KIND_COLOR: Record<string, string> = {
  contract_disc: "#60a5fa", contract_free: "#93c5fd", free: "#f59e0b", rule: "#a78bfa",
  prev_contract: "#94a3b8", adjust: "#cbd5e1", contract_up: "#34d399", special: "#10b981", order_adjust: "#f87171",
};
const KIND_ORDER = ["contract_disc", "contract_free", "free", "rule", "prev_contract", "adjust", "contract_up", "special", "order_adjust"];
const MEAL_TXT: Record<string, string> = { lunch: "중식", dinner: "석식", mix: "중식·석식" };
const ROWS_LIMIT = 50;
const POLICY_FROM = "2023-11-27";     // [P7-2d] 계약 단가 표 시작일 — 이전 가격 유형은 참고 불가
const POLICY_LOG_FROM = "2025-12-01"; // 계약 단가 변경 기록 시작 — 이전은 현재 계약 기준 추정

const colorOf = (k: string) => KIND_COLOR[k] ?? "#cbd5e1";
const labelOf = (k: string) => KIND_LABEL[k] ?? k;
const pct = (a: number, b: number) => (b ? `${(Math.round((a / b) * 1000) / 10).toFixed(1)}%` : "-");
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
const moneyAxis = (v: number) => (v >= 1e8 ? `${Number((v / 1e8).toFixed(1))}억` : v >= 1e4 ? `${num(Math.round(v / 1e4))}만` : num(v));
const signed = (v: number) => (v > 0 ? `+${won(v)}` : won(v));

function tickOf(key: string, g: SalesGran): string {
  if (g === "month") return `${key.slice(2, 4)}.${key.slice(5, 7)}`;
  if (g === "year") return key.slice(0, 4);
  return md(key);
}
function titleOf(key: string, g: SalesGran): string {
  if (g === "day") return `${Number(key.slice(5, 7))}월 ${Number(key.slice(8, 10))}일`;
  if (g === "week") return `${md(key)} 시작 주`;
  if (g === "month") return `${key.slice(0, 4)}년 ${Number(key.slice(5, 7))}월`;
  return `${key.slice(0, 4)}년`;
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

export default function SalesImpact({ from, to, meal, gran, ready }: {
  from: string; to: string; meal: SalesMeal; gran: SalesGran; ready: boolean;
}) {
  const key = `${from}|${to}|${meal}|${gran}`;
  const [data, setData] = useState<Impact | null>(null);
  const [loaded, setLoaded] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [kind, setKind] = useState<PriceKind | null>(null);
  const [off, setOff] = useState(0);
  const [rows, setRows] = useState<ImpactRows | null>(null);
  const [rowsBusy, setRowsBusy] = useState(false);

  useEffect(() => {
    if (!ready || loaded === key) return;
    let alive = true;
    setBusy(true);
    setError("");
    api.getImpact({ from, to, meal, gran })
      .then((d) => { if (!alive) return; setData(d); setLoaded(key); setKind(null); setRows(null); setOff(0); })
      .catch((e) => { if (alive) setError(errText(e)); })
      .finally(() => { if (alive) setBusy(false); });
    return () => { alive = false; };
  }, [key, ready, loaded]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!kind || !data) return;
    let alive = true;
    setRowsBusy(true);
    api.getImpactRows({ from: data.meta.from, to: data.meta.to, meal: data.meal, kind, offset: off, limit: ROWS_LIMIT })
      .then((r) => { if (alive) setRows(r); })
      .catch((e) => { if (alive) setError(errText(e)); })
      .finally(() => { if (alive) setRowsBusy(false); });
    return () => { alive = false; };
  }, [kind, off, data]);

  const items: BarItem[] = useMemo(() => {
    if (!data) return [];
    const g = data.gran;
    return data.series.map((b) => {
      const ks = KIND_ORDER.filter((k) => b.kinds[k]);
      const segs = ks.filter((k) => (b.kinds[k] ?? 0) < 0)
        .map((k) => ({ key: k, color: colorOf(k), value: -(b.kinds[k] ?? 0) }));
      const tip: TipRow[] = ks.map((k) => ({ key: k, color: colorOf(k), label: labelOf(k), value: signed(b.kinds[k] ?? 0) }));
      const title = titleOf(b.key, g);
      return {
        key: b.key, tick: tickOf(b.key, g), label: `${title} 매출 영향 ${won(b.total)}`, segs,
        tip: <ChartTip title={title} total={signed(b.total)} totalSub="매출 영향 합" rows={tip} />,
      };
    });
  }, [data]);

  if (!data) {
    return (
      <Panel title="매출 영향 내역">
        {error ? <ErrorBox message={error} /> : busy || !ready ? <Spinner /> : <div className="muted small">데이터가 없습니다.</div>}
      </Panel>
    );
  }

  const w = data.waterfall;
  const noPolicy = data.meta.to < POLICY_FROM;   // [P7-2c-2] 계약 단가 기록 전 기간 = 가격 유형·기준가 비교 숨김
  const oc = data.order_check;
  const kinds = data.kinds.filter((k) => k.key !== "no_base");
  const maxAbs = kinds.reduce((m, k) => Math.max(m, Math.abs(k.impact_ex)), 0);
  const maxShare = data.products.reduce((m, p) => Math.max(m, p.share), 0);
  const used = KIND_ORDER.filter((k) => items.some((it) => it.segs.some((s) => s.key === k)));
  const rowPages = rows ? Math.max(1, Math.ceil(rows.total / ROWS_LIMIT)) : 1;
  const rowPg = Math.floor(off / ROWS_LIMIT);

  const kindCols: Col[] = ["가격 유형", { label: "행 수", num: true }, { label: "수량", num: true }, { label: "수량 비중", num: true },
    { label: "판매 매출", num: true }, { label: "매출 영향", num: true }, ""];
  const prodCols: Col[] = ["상품", "구분", "식사", { label: "판매 수량", num: true }, { label: "판매 매출", num: true },
    { label: "환불", num: true }, { label: "가격 영향", num: true }, { label: "순매출", num: true }, { label: "비중", num: true }];
  const accCols: Col[] = ["고객사", { label: "수량", num: true }, { label: "기준가 매출", num: true }, { label: "판매 매출", num: true },
    { label: "매출 영향", num: true }, "주요 유형"];
  const rowCols: Col[] = ["배송일", "고객사", "배송지", "상품", "식사", { label: "수량", num: true }, { label: "판매 단가", num: true },
    { label: "기준가", num: true }, { label: "영향(부가세 포함)", num: true }];

  return (
    <>
      <Panel title="매출 영향 내역"
        desc="기준가(상품 공급가) 대비 실제 판매 단가 차이 · 판매된 모든 상품 · 부가세 제외 · 직원식 제외">
        <div className="sl-meta">
          {oc.bad === 0 && oc.missing === 0
            ? <Chip tone="neutral" title="상품 행 합계(판매 − 환불) = 주문 합계(orders.total_amount)">주문 합계 대조 이상 없음 ({num(oc.days)}일)</Chip>
            : <Chip tone="danger" title="상품 행 합계(판매 − 환불)와 주문 합계(orders.total_amount)가 다른 날">
                주문 합계 불일치 {oc.bad}일 · 미대조 {oc.missing}일 (차이 {won(oc.diff)}, 부가세 포함)</Chip>}
          {w.internal_net !== 0 && <span>직원식 {won(w.internal_net)} 별도 (매출 제외)</span>}
          {data.meta.live.length > 0 && <span>실시간 {data.meta.live.map(md).join("·")}</span>}
          {data.meta.pending.length > 0 && (
            <Chip tone="caution" title={data.meta.pending.join(", ")}>저장 안 된 {data.meta.pending.length}일 제외됨</Chip>
          )}
          {data.meta.failed.length > 0 && (
            <Chip tone="danger" title={data.meta.failed.map((f) => `${f.date ?? "-"}: ${f.error}`).join("\n")}>집계 실패 {data.meta.failed.length}건</Chip>
          )}
          {data.meta.from < POLICY_FROM && (
            <Chip tone="caution" title="계약 단가 표는 2023-11-27부터 — 그 전 기간의 계약 할인·단가 조정 등 유형 구분은 참고 불가 (금액 합계는 정확)">
              {data.meta.to < POLICY_FROM ? "계약 단가 기록 없음 — 가격 유형 참고 불가" : "2023-11-27 이전 가격 유형 참고 불가"}</Chip>
          )}
          {data.meta.to >= POLICY_FROM && data.meta.from < POLICY_LOG_FROM && (
            <Chip tone="caution" title="계약 단가 변경 기록은 2025-12부터 — 그 전 기간은 현재 계약 단가로 판정한 추정">현재 계약 기준 추정 (2025-11 이전)</Chip>
          )}
          {busy && <span>갱신 중…</span>}
        </div>
        {error && <div className="mt"><ErrorBox message={error} /></div>}
        <div className="stat-grid mt">
          {!noPolicy && <Stat title="기준가 매출" value={won(w.base_sales)} sub="모든 판매를 기준가로 팔았을 때" />}
          {!noPolicy && <Stat title="가격 영향" value={signed(w.impact)} sub={`기준가 매출의 ${pct(Math.abs(w.impact), w.base_sales)}`} />}
          <Stat title="판매 총매출" value={won(w.gross)} sub={`환불 ${won(w.refund)} · 배송 취소 손실 ${won(w.cancel)}`} />
          <Stat title="순매출" value={won(w.net)} sub="판매 총매출 − 환불 − 배송 취소 손실" />
        </div>
        {noPolicy ? (
          <div className="muted small mt">
            계약 단가 기록(2023-11-27~) 이전 기간이라 가격 유형을 구분하지 않습니다. 판매 총매출 · 순매출 · 상품별 매출은 정확합니다.
          </div>
        ) : <div className="mt">
          <DataTable columns={kindCols}>
            {kinds.map((k) => (
              <tr key={k.key}>
                <td title={KIND_HELP[k.key]}>
                  {k.impact_ex !== 0 && <i className="rr-dot" style={{ background: colorOf(k.key) }} />}{labelOf(k.key)}
                </td>
                <td className="num">{num(k.n)}</td>
                <td className="num">{num(k.qty)}</td>
                <td className="num">{pct(k.qty_share, 1)}</td>
                <td className="num">{won(k.amount_ex)}</td>
                <td className="num">
                  <span className="sl-share"><i style={{ width: `${maxAbs ? (Math.abs(k.impact_ex) / maxAbs) * 100 : 0}%`, background: colorOf(k.key) }} /></span>
                  {k.impact_ex ? signed(k.impact_ex) : "-"}
                </td>
                <td>
                  {k.key !== "base" && k.impact_ex !== 0 && (
                    <Button size="sm" onClick={() => { setKind(k.key); setOff(0); setRows(null); }}
                      disabled={kind === k.key}>행 보기</Button>
                  )}
                </td>
              </tr>
            ))}
          </DataTable>
        </div>}
      </Panel>

      {kind && (
        <Panel title={`${labelOf(kind)} 행`}
          desc={`${KIND_HELP[kind] ?? ""} · 영향 큰 순 · 오늘·어제 판매는 저장 후 표시${rows ? ` (${rows.saved_to}까지)` : ""}`}
          right={<Button size="sm" onClick={() => { setKind(null); setRows(null); }}>닫기</Button>}>
          {!rows || rowsBusy ? <Spinner /> : rows.rows.length === 0 ? <div className="muted small">행이 없습니다.</div> : (
            <>
              <div className="muted small">{num(rows.total)}건</div>
              <DataTable columns={rowCols}>
                {rows.rows.map((r) => (
                  <tr key={r.detail_id}>
                    <td>{r.work_date}</td>
                    <td>{r.account_name ?? (r.account_id ? `고객사 ${r.account_id}` : "-")}</td>
                    <td className="muted">{r.street_address ?? "-"}</td>
                    <td>{r.product_name ?? `상품 ${r.product_id}`}</td>
                    <td>{MEAL_TXT[r.meal] ?? "-"}</td>
                    <td className="num">{num(r.qty)}</td>
                    <td className="num">{won(r.price)}</td>
                    <td className="num">{r.base_price == null ? "-" : won(r.base_price)}</td>
                    <td className="num">{signed(r.impact_vat)}</td>
                  </tr>
                ))}
              </DataTable>
              {rowPages > 1 && (
                <div className="rr-pager">
                  <button type="button" className="rr-pg" disabled={rowPg === 0} onClick={() => setOff(off - ROWS_LIMIT)} aria-label="이전 페이지">‹</button>
                  <span>{rowPg + 1} / {rowPages}</span>
                  <button type="button" className="rr-pg" disabled={rowPg >= rowPages - 1} onClick={() => setOff(off + ROWS_LIMIT)} aria-label="다음 페이지">›</button>
                </div>
              )}
            </>
          )}
        </Panel>
      )}

      {!noPolicy && <Panel title="매출 영향 추이" desc="할인·무상 등 기준가보다 낮게 판 금액 (막대) · 마우스를 올리면 유형별 금액 · 할증·특별 단가는 툴팁에 표시">
        {items.every((it) => it.segs.length === 0)
          ? <div className="muted small">이 기간에 기준가보다 낮게 판 내역이 없습니다.</div>
          : <BarChart items={items} fmtAxis={moneyAxis} />}
        {used.length > 0 && (
          <div className="rr-legend">
            {used.map((k) => <span key={k} className="rr-lg"><i style={{ background: colorOf(k) }} />{labelOf(k)}</span>)}
          </div>
        )}
      </Panel>}

      <Panel title="상품별 매출 (판매된 모든 상품)"
        desc="주력 라인업 = 구·신 상품 ID 합산 · 기타 = 상품별 한 줄 (새 상품 자동 추가) · 직원식 제외 · 합계 = 순매출">
        <DataTable columns={prodCols}>
          {data.products.map((p) => (
            <tr key={p.key}>
              <td title={`상품 ID ${p.product_ids.join(", ")}`}>{p.label}</td>
              <td>{p.group === "lineup" ? "주력" : <Chip>기타</Chip>}</td>
              <td>{MEAL_TXT[p.meal] ?? "-"}</td>
              <td className="num">{num(p.qty)}</td>
              <td className="num">{won(p.sales_ex)}</td>
              <td className="num">{p.refund_ex ? won(p.refund_ex) : "-"}</td>
              <td className="num">{p.impact_ex ? signed(p.impact_ex) : "-"}</td>
              <td className="num">{won(p.net_ex)}</td>
              <td className="num">
                <span className="sl-share"><i style={{ width: `${maxShare ? (p.share / maxShare) * 100 : 0}%` }} /></span>
                {pct(p.share, 1)}
              </td>
            </tr>
          ))}
        </DataTable>
      </Panel>

      {!noPolicy && <Panel title="매출 영향 큰 고객사" desc={`기준가 대비 영향이 큰 순 상위 ${data.accounts.rows.length}곳 / 전체 ${num(data.accounts.count)}곳 · 직원식 제외`}>
        {data.accounts.rows.length === 0 ? <div className="muted small">없습니다.</div> : (
          <DataTable columns={accCols}>
            {data.accounts.rows.map((a) => {
              const top = Object.entries(a.kinds).sort((x, y) => x[1] - y[1])[0];
              return (
                <tr key={String(a.account_id)}>
                  <td>{a.account_name ?? (a.account_id ? `고객사 ${a.account_id}` : "고객사 없음")}</td>
                  <td className="num">{num(a.qty)}</td>
                  <td className="num">{won(a.base_ex)}</td>
                  <td className="num">{won(a.amount_ex)}</td>
                  <td className="num">{signed(a.impact_ex)}</td>
                  <td>{top ? `${labelOf(top[0])} ${signed(top[1])}` : "-"}</td>
                </tr>
              );
            })}
          </DataTable>
        )}
      </Panel>}
    </>
  );
}
