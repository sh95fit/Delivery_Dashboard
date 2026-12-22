/** [P7-2a] 매출 관리 API — 백엔드 sales_routes (권한: 매출 관리 sales R). 금액 = 부가세 제외 */
import { http } from "./client";

export type SalesMeal = "all" | "lunch" | "dinner";
export type SalesGran = "day" | "week" | "month" | "year";
export type SalesDim = "weekday" | "lineup" | "manager" | "region" | "account";

export interface SalesMeta {
  from: string; to: string; live: string[]; pending: string[];
  failed: Array<{ date: string | null; error: string }>; estimated: string[];
}
export interface SalesTotals {
  gross_revenue: number; refund_amount: number; net_revenue: number; cancel_loss: number; internal_net: number;
  meals: number; lunch_meals: number; dinner_meals: number; stops: number; cancel_stops: number;
  addresses?: number; // [P7-2c-4] 서로 다른 배송지 수 (stops = 배송 건수)
  internal_stops?: number; internal_meals?: number; unlinked_stops?: number; unlinked_net?: number; // [P7-2c-5]
  open_days: number; accounts: number; data_days: number;
  avg_net: number | null; avg_meals: number | null; net_per_day: number | null;
  other_qty?: number | null; total_meals?: number | null; // [P7-2c-3] 기타 상품 수량 · 총 식수(주력 + 기타)
}
export interface SalesBucket extends SalesTotals { key: string; start: string; end: string }
// [P7-2c] 비교 기간 근거 (서버 규칙 sales_period)
export interface CmpBasis {
  cmp: string; unit: string; label: string; found: boolean;
  skipped: Array<{ date: string; why: string }>; closed: string | null;
}
export interface Overview {
  meta: SalesMeta; gran: SalesGran; meal: SalesMeal; totals: SalesTotals; series: SalesBucket[];
  compare?: { from: string; to: string; totals: SalesTotals; pending?: string[]; failed?: SalesMeta["failed"] }; // [P7-2a-1]
  cmp_basis?: CmpBasis;
  dinner_note?: string | null;   // [P8-b-1e-4b]
}
export interface DimRow extends Partial<SalesTotals> {
  unlinked_stops?: number; // [P7-2c-5] 노선 미연결 행 건수
  key: string; label: string | null; share: number;
  qty?: number; internal_qty?: number; group?: string; meal?: "lunch" | "dinner" | "mix";   // 라인업
  cmp_net_revenue?: number; delta?: number; delta_rate?: number | null; cmp_avg_net?: number | null;
  only_prev?: boolean;
  dinner_in?: number;   // [P8-b-1e-4b] 석식 상품 매출 중 중식 배송 기록에 붙은 금액 (표시 전용)
}
export interface Breakdown {
  meta: SalesMeta; dim: SalesDim; meal: SalesMeal; rows: DimRow[]; compare?: { from: string; to: string }; dinner_note?: string | null;
}

export type SalesQuery = { from: string; to: string; meal: SalesMeal; cmp_from?: string; cmp_to?: string; unit?: string; cmp?: string };
const qs = (o: Record<string, string | undefined>) =>
  Object.entries(o).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v ?? "")}`).join("&");

export const getOverview = (q: SalesQuery & { gran: SalesGran }) => http<Overview>(`/api/sales/overview?${qs(q)}`);
export const getBreakdown = (q: SalesQuery & { dim: SalesDim }) => http<Breakdown>(`/api/sales/breakdown?${qs(q)}`);

// [P7-2b-4] 매출 영향 내역 · 상품별 (판매된 모든 상품) — /sales/impact
export type PriceKind = "no_base" | "base" | "contract_free" | "contract_disc" | "contract_up" | "free"
  | "rule" | "prev_contract" | "special" | "adjust" | "order_adjust";   // [P7-2d-1]
export interface ImpactKind {
  key: PriceKind; label: string; n: number; qty: number; amount_ex: number; impact_ex: number; impact_vat: number; qty_share: number;
}
export interface ImpactProduct {
  key: string; group: "lineup" | "other"; label: string; product_ids: number[]; meal: "lunch" | "dinner" | "mix";
  qty: number; sales_ex: number; refund_ex: number; cancel_ex: number; impact_ex: number; net_ex: number; share: number;
}
export interface ImpactAccount {
  account_id: number | null; account_name: string | null; qty: number; amount_ex: number; impact_ex: number;
  base_ex: number; kinds: Record<string, number>;
}
export interface Impact {
  meta: { from: string; to: string; live: string[]; pending: string[]; failed: SalesMeta["failed"] };
  meal: SalesMeal; gran: SalesGran;
  waterfall: {
    steps: Array<{ key: string; label: string; value: number; total: boolean }>;
    base_sales: number; impact: number; gross: number; refund: number; cancel: number; net: number; internal_net: number;
  };
  kinds: ImpactKind[]; products: ImpactProduct[]; accounts: { count: number; rows: ImpactAccount[] };
  series: Array<{ key: string; kinds: Record<string, number>; total: number }>;
  order_check: { days: number; bad: number; missing: number; diff: number };
}
export interface ImpactRow {
  work_date: string; detail_id: number; order_id: number; account_id: number | null; account_name: string | null;
  address_id: number | null; street_address: string | null; product_id: number; product_name: string | null;
  meal: string; kind: PriceKind; qty: number; price: number; base_price: number | null;
  amount_vat: number; impact_vat: number; impact_ex: number;
}
export interface ImpactRows {
  kind: PriceKind; label: string; total: number; offset: number; limit: number; saved_to: string; rows: ImpactRow[];
}
export const getImpact = (q: { from: string; to: string; meal: SalesMeal; gran: SalesGran }) =>
  http<Impact>(`/api/sales/impact?${qs(q)}`);
export const getImpactRows = (q: { from: string; to: string; meal: SalesMeal; kind: PriceKind; offset: number; limit: number }) =>
  http<ImpactRows>(`/api/sales/impact/rows?${qs({ ...q, offset: String(q.offset), limit: String(q.limit) })}`);

// [P7-2b-6] 환불 분석 — /sales/refunds (fact_refund + 오늘·어제 실시간 · 주력 라인업 · 직원식 제외 · 부가세 제외)
export interface RefundAgg { n: number; qty: number; amount_vat: number; amount_ex: number; share?: number; cum_share?: number }
export interface RefundCat extends RefundAgg { category: string; major: string; manual: number }
export interface RefundMajor extends RefundAgg { major: string }
export interface RefundComp extends RefundAgg { comp: string }
export interface RefundIncident extends RefundAgg { incident: string; categories: string[] }
export interface RefundItem {
  work_date: string; detail_id: number | null; order_id: number | null; account_id: number | null; account_name: string | null;
  address_id: number | null; address_name: string | null; manager_name: string | null; meal: string | null;
  product_id: number | null; product_label: string | null; product_meal: string | null;
  qty: number; amount_vat: number; amount_ex: number; memo: string; category: string; major: string;
  kind: string | null; comp: string[]; incident: string | null;
}
export interface RefundReport {
  meta: SalesMeta; gran: SalesGran; total: RefundAgg; by_category: RefundCat[]; by_major: RefundMajor[];
  trend: { buckets: string[]; series: Array<{ category: string; values: number[] }> };
  comp: RefundComp[]; incidents: RefundIncident[]; items: RefundItem[]; base: Record<string, number>; check: number;
}
export const getRefunds = (q: { from: string; to: string; gran: SalesGran }) =>
  http<RefundReport>(`/api/sales/refunds?${qs(q)}`);
