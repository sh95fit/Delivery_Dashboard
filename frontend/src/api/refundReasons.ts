/** [P7-1b] 환불 사유 관리 API — 백엔드 refund_reason_routes (권한: 매출 관리 sales) */
import { del, http, post, put } from "./client";

export type KwKind = "contains" | "exact" | "exclude";
export const KIND_LABEL: Record<KwKind, string> = { contains: "포함", exact: "일치", exclude: "제외" };
export type ClassKind = "auto" | "multi" | "none" | "memo" | "row";

export interface RrKeyword {
  id: number; category_id: number; keyword: string; kind: KwKind;
  updated_by?: string | null; updated_at?: string | null;
}
export interface RrCategory {
  id: number; major: string; major_id: number; name: string; sort: number; active: boolean;
  updated_by?: string | null; updated_at?: string | null; keywords: RrKeyword[];
}
export interface MemoGroup {
  memo_norm: string; examples: string[]; n: number; qty: number; amount_vat: number; row_override: number;
  category: string | null; major: string | null; kind: ClassKind | null; candidates: string[];
  keywords?: string[]; // [P7-1b-3] 자동 분류에 쓰인 키워드 (분류 근거 표시)
}
export interface GroupsResp {
  items: MemoGroup[]; total: { n: number; amount_vat: number }; left: number;
  live: string[]; failed: Array<{ date: string | null; error: string }>;
  cells?: RefundCell[]; // [P7-1e]
  fresh?: string[]; // [P7-1f] 원본에서 바로 읽은 날짜 (최근 10일)
}
/** [P7-1e] 집계·차트용 — (배송일, 메모 묶음, 분류)별 합계 */
export interface RefundCell {
  date: string; memo_norm: string; category: string; major: string | null; kind: ClassKind;
  n: number; qty: number; amount_vat: number;
}
export interface RefundRow {
  work_date: string; detail_id: number; order_id: number; product_id: number; qty: number; amount_vat: number;
  memo: string; category: string; kind: ClassKind; category_id: number | null; candidates: string[]; comp: string[];
  account_id: number | null; address_id: number | null; account_name: string | null; address_name: string | null;
}
export interface ImpactGroup { memo_norm: string; example: string; before: string; after: string; n: number; qty: number; amount_vat: number }
export interface Impact { changed: number; amount_vat: number; groups: ImpactGroup[]; more: number }
export interface MemoOverride {
  memo_norm: string; sample_memo: string | null; category_id: number; category: string; active: boolean;
  updated_by: string | null; updated_at: string | null;
}
export interface RowOverride {
  detail_id: number; memo_at_set: string | null; category_id: number; category: string; active: boolean;
  work_date: string | null; qty: number | null; amount_vat: number | null; updated_by: string | null; updated_at: string | null;
}
export interface CategoryInput { major_id: number; name: string; sort: number; active: boolean }
/** [P7-1d] 대분류 (관리 목록) */
export interface RrMajor {
  id: number; name: string; sort: number; n_categories: number; categories: string[];
  updated_by?: string | null; updated_at?: string | null;
}
export interface MajorInput { name: string; sort: number }
export type KeywordChange = { add: { category_id: number; keyword: string; kind: KwKind } } | { remove_id: number };

const B = "/api/refund-reasons";
const q = (from: string, to: string) => `from=${from}&to=${to}`;

export const getTaxonomy = () => http<{ categories: RrCategory[]; kinds: KwKind[]; majors: RrMajor[] }>(`${B}/taxonomy`);
export const createMajor = (b: MajorInput) => post<{ ok: boolean; id: number }>(`${B}/majors`, b);
export const updateMajor = (id: number, b: MajorInput) => put<{ ok: boolean }>(`${B}/majors/${id}`, b);
export const deleteMajor = (id: number) => del<{ ok: boolean }>(`${B}/majors/${id}`);
export const createCategory = (b: CategoryInput) => post<{ ok: boolean; id: number }>(`${B}/categories`, b);
export const updateCategory = (id: number, b: CategoryInput) => put<{ ok: boolean }>(`${B}/categories/${id}`, b);
export const addKeyword = (b: { category_id: number; keyword: string; kind: KwKind }) =>
  post<{ ok: boolean; id: number }>(`${B}/keywords`, b);
export const deleteKeyword = (id: number) => del<{ ok: boolean }>(`${B}/keywords/${id}`);
export const getGroups = (from: string, to: string) => http<GroupsResp>(`${B}/groups?${q(from, to)}`);
export const getRows = (from: string, to: string, memoNorm: string) =>
  http<{ items: RefundRow[] }>(`${B}/rows?${q(from, to)}&memo_norm=${encodeURIComponent(memoNorm)}`);
export const previewChange = (from: string, to: string, change: KeywordChange) =>
  post<Impact>(`${B}/preview`, { from, to, ...change });
export const getOverrides = () => http<{ memo: MemoOverride[]; row: RowOverride[] }>(`${B}/overrides`);
export const setMemoOverride = (memo: string, categoryId: number) =>
  put<{ ok: boolean; memo_norm: string }>(`${B}/memo-overrides`, { memo, category_id: categoryId });
export const clearMemoOverride = (memoNorm: string) =>
  del<{ ok: boolean }>(`${B}/memo-overrides?memo_norm=${encodeURIComponent(memoNorm)}`);
export const setRowOverride = (detailId: number, categoryId: number) =>
  put<{ ok: boolean }>(`${B}/row-overrides/${detailId}`, { category_id: categoryId });
export const clearRowOverride = (detailId: number) => del<{ ok: boolean }>(`${B}/row-overrides/${detailId}`);

/** [P7-1b-2] 지정 변경 기록 · 되돌리기 */
export interface HistoryRow {
  id: number; target: "memo" | "row"; target_key: string; sample_memo: string | null;
  before_category_id: number | null; after_category_id: number | null;
  before_name: string | null; after_name: string | null; changed_by: string | null; changed_at: string | null;
}
export const getHistory = (limit = 200) => http<{ items: HistoryRow[] }>(`${B}/history?limit=${limit}`);
export const undoHistory = (id: number) => post<{ ok: boolean }>(`${B}/history/${id}/undo`, {});
