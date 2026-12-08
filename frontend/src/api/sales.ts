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
  open_days: number; accounts: number; data_days: number;
  avg_net: number | null; avg_meals: number | null; net_per_day: number | null;
}
export interface SalesBucket extends SalesTotals { key: string; start: string; end: string }
export interface Overview {
  meta: SalesMeta; gran: SalesGran; meal: SalesMeal; totals: SalesTotals; series: SalesBucket[];
  compare?: { from: string; to: string; totals: SalesTotals; pending?: string[]; failed?: SalesMeta["failed"] }; // [P7-2a-1]
}
export interface DimRow extends Partial<SalesTotals> {
  key: string; label: string | null; share: number;
  qty?: number; internal_qty?: number; group?: string; meal?: "lunch" | "dinner" | "mix";   // 라인업
  cmp_net_revenue?: number; delta?: number; delta_rate?: number | null; cmp_avg_net?: number | null;
  only_prev?: boolean;
}
export interface Breakdown {
  meta: SalesMeta; dim: SalesDim; meal: SalesMeal; rows: DimRow[]; compare?: { from: string; to: string };
}

export type SalesQuery = { from: string; to: string; meal: SalesMeal; cmp_from?: string; cmp_to?: string };
const qs = (o: Record<string, string | undefined>) =>
  Object.entries(o).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v ?? "")}`).join("&");

export const getOverview = (q: SalesQuery & { gran: SalesGran }) => http<Overview>(`/api/sales/overview?${qs(q)}`);
export const getBreakdown = (q: SalesQuery & { dim: SalesDim }) => http<Breakdown>(`/api/sales/breakdown?${qs(q)}`);
