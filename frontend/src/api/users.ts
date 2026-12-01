import { http, post, put, del } from "./client";

export type UserStatus = "invited" | "expired" | "active" | "inactive" | "revoked" | "none";
export type UserRow = {
  email: string;
  permission_set_id: number | null;
  permission_set_name: string | null;
  status: UserStatus;
  days_left: number | null;
  is_super: boolean;
  is_me: boolean;
  can_deactivate: boolean;
  last_login_at: string | null;
  expires_at: string | null;
  memo: string | null;
};
export type PermSetLite = { id: number; name: string };
export type UserInput = { email: string; permission_set_id: number; days: number; memo: string | null };

export const statusLabel = (u: UserRow) =>
  ({
    invited: `초대대기 D-${u.days_left ?? 0}`,
    expired: "초대만료",
    active: "활성",
    inactive: "비활성",
    revoked: "초대취소",
    none: "초대 전",
  })[u.status];

export const fmtDate = (s: string | null) => (s ? new Date(s).toLocaleString("ko-KR") : "-");

const enc = (e: string) => encodeURIComponent(e);

export const listUsers = () => http<UserRow[]>("/api/users");
export const listPermSets = () => http<PermSetLite[]>("/api/permission-sets");
export type InviteResult = { email?: string; mail_sent: boolean; mail_error: string | null; counted?: boolean };
export const createUser = (b: UserInput) => post<InviteResult>("/api/users", b);
// 유효기간은 서버가 expires_at으로 계산 (클라이언트 값 사용 안 함)
export const resendInvite = (email: string) =>
  post<InviteResult>(`/api/users/${enc(email)}/invitation/resend`, {});
export const setUserPermSet = (email: string, permission_set_id: number) =>
  put<{ email: string }>(`/api/users/${enc(email)}/permission-set`, { permission_set_id });
export const setUserActive = (email: string, active: boolean) =>
  put<{ email: string }>(`/api/users/${enc(email)}/active`, { active });
export const revokeUserInvite = (email: string) =>
  del<{ email: string }>(`/api/users/${enc(email)}/invitation`);
export const deleteUser = (email: string) => del<{ email: string }>(`/api/users/${enc(email)}`);