/** [P7-1b] 설정 → 환불 사유 — 메모 정리 · 카테고리·키워드 · 지정·변경 기록.
 *  권한: 매출 관리(sales) R = 보기·미리보기, U = 편집. 분류는 저장하지 않고 조회 때 계산(지난 기간에도 즉시 반영)
 *  [P7-1b-2] 지정은 확인 창에서만, 모든 지정·해제는 기록되고 되돌릴 수 있음. 건별 보기에 고객사·배송지
 *  [P7-1b-3] 메모 정리 = '정리 필요(미분류·복수사유 → 지정 요청)' / '분류 완료(근거·내역 보기만)'로 분리.
 *            분류 변경은 내역 창 안에서만. 기간 = 일·주·월·연 + 직접 기간, 기본 이번 달 1일~오늘 */
import { useCallback, useEffect, useMemo, useState } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import type { ChipTone } from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import Modal from "@/components/ui/Modal";
import PeriodPicker, { thisMonth } from "@/components/ui/PeriodPicker";
import type { Period } from "@/components/ui/PeriodPicker";
import { useCan } from "@/layouts/perm";
import * as api from "@/api/refundReasons";
import { KIND_LABEL } from "@/api/refundReasons";
import type {
  ClassKind, GroupsResp, HistoryRow, Impact, KwKind, MemoGroup, MemoOverride, RefundRow, RowOverride, RrCategory, RrKeyword, RrMajor,
} from "@/api/refundReasons";
import { errText } from "@/lib/form";
import { kstDateTime, num, won } from "@/lib/format";
import RefundSummary from "./RefundSummary"; // [P7-1e]

type Range = { from: string; to: string };
type Tab = "groups" | "tax" | "over" | "major";
// [P7-1d] 대분류 = 접근 빈도가 가장 낮아 맨 오른쪽
const TABS: Array<[Tab, string]> = [["groups", "메모 정리"], ["tax", "카테고리·키워드"], ["over", "지정·변경 기록"], ["major", "대분류"]];
const TAB_KEY = "ll.refund.tab";

const isLeft = (k: ClassKind | null) => k === "none" || k === "multi";
const className = (kind: ClassKind | null, category: string | null) =>
  kind === "none" ? "미분류" : kind === "multi" ? "복수사유" : category ?? "-";

/** 분류 근거 한 줄: 자동(어떤 키워드) / 직접 지정(누가·언제) / 건별 지정 */
function basis(g: MemoGroup, over?: MemoOverride): string {
  if (g.kind === "memo") return over ? `직접 지정 · ${over.updated_by ?? "-"} · ${kstDateTime(over.updated_at)}` : "직접 지정";
  if (g.kind === "auto") return g.keywords?.length ? `자동 · 키워드 ${g.keywords.map((k) => `'${k}'`).join(", ")}` : "자동";
  if (g.kind === "none" || g.kind === "multi") return "키워드로 정하지 못함";
  return g.row_override > 0 ? "모두 건별 지정" : "-";
}

export default function RefundReasonsPage() {
  const canEdit = useCan("sales", "U");
  const [tab, setTab] = useState<Tab>(() => {
    const v = localStorage.getItem(TAB_KEY);
    return TABS.some(([k]) => k === v) ? (v as Tab) : "groups";
  });
  const [period, setPeriod] = useState<Period>(thisMonth);
  const [cats, setCats] = useState<RrCategory[]>([]);
  const [majors, setMajors] = useState<RrMajor[]>([]); // [P7-1d]
  const [error, setError] = useState("");

  const reloadTax = useCallback(async () => {
    try {
      const t = await api.getTaxonomy();
      setCats(t.categories);
      setMajors(t.majors ?? []);
      setError("");
    } catch (e) {
      setError(errText(e));
    }
  }, []);
  useEffect(() => { reloadTax().catch(() => {}); }, [reloadTax]);
  useEffect(() => {
    try { localStorage.setItem(TAB_KEY, tab); } catch { /* 무시 */ }
  }, [tab]);
  const activeCats = useMemo(() => cats.filter((c) => c.active), [cats]);

  return (
    <PageLayout
      title="환불 사유"
      right={
        <div className="seg seg-r">{/* [P7-1b-4] */}
          {TABS.map(([k, label]) => (
            <button key={k} type="button" className={tab === k ? "on" : undefined} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
      }
    >
      <div className="notice">
        환불 메모는 <b>카테고리 키워드로 자동 분류</b>됩니다. 키워드로 정하지 못한 <b>미분류·복수사유만 직접 지정</b>하면 됩니다.
        <br />
        판정 순서: 건별 지정 &gt; 메모 묶음 지정 &gt; 키워드 자동. 지정은 분류 규칙만 저장하며 원본 환불 데이터는 바뀌지 않고,
        '지정·변경 기록'에서 되돌릴 수 있습니다. 금액은 부가세 포함, 직원식 제외.
      </div>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      {(tab === "groups" || tab === "tax") && (
        <Panel>
          <PeriodPicker value={period} onChange={setPeriod} />
          <div className="muted small mt">배송일 기준 · 키워드 변경 미리보기도 이 기간 기준 · 최근 10일은 실시간(원본) 반영</div>
        </Panel>
      )}
      {tab === "groups" && <GroupsTab range={period} cats={activeCats} majors={majors} canEdit={canEdit} />}
      {tab === "tax" && <TaxonomyTab range={period} cats={cats} majors={majors} canEdit={canEdit} onChanged={reloadTax} />}
      {tab === "over" && <OverridesTab canEdit={canEdit} />}
      {tab === "major" && <MajorsTab majors={majors} canEdit={canEdit} onChanged={reloadTax} />}
    </PageLayout>
  );
}

function ClassChip({ kind, category, candidates }: { kind: ClassKind | null; category: string | null; candidates: string[] }) {
  if (kind === "none") return <Chip tone="warn">미분류</Chip>;
  if (kind === "multi") return <Chip tone="caution" title={candidates.join(", ")}>복수사유 · {candidates.join("/")}</Chip>;
  if (kind === "memo") return <Chip tone="ok" title="메모 묶음 지정">{category} · 묶음</Chip>;
  if (kind === "row") return <Chip tone="ok" title="건별 지정">{category} · 건별</Chip>;
  if (kind === "auto") return <Chip>{category}</Chip>;
  return <span className="muted">-</span>;
}

function CatSelect({ cats, value, onChange, small }: { cats: RrCategory[]; value: string; onChange: (v: string) => void; small?: boolean }) {
  return (
    <select className={small ? "input input-sm" : "input"} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">카테고리 선택</option>
      {groupByMajor(cats).map(([major, list]) => (
        <optgroup key={major} label={major}>
          {list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </optgroup>
      ))}
    </select>
  );
}

// ---------------------------------------------------------------- 메모 정리 (정리 필요 / 분류 완료)
/** [P7-1d] 메모 검색 · 대분류/카테고리 필터 */
type Filter = { q: string; major: string; cat: string };
const EMPTY_FILTER: Filter = { q: "", major: "", cat: "" };
/** 백엔드 calc.norm과 같은 규칙: 소문자 + 한글·영문·숫자만 */
const normText = (s: string) => s.toLowerCase().replace(/[^0-9a-z가-힣]/g, "");
/** 필터 대상 카테고리: 복수사유 = 후보 전부, 미분류 = 없음 */
const namesOf = (g: MemoGroup) => (g.kind === "multi" ? g.candidates : g.kind === "none" || !g.category ? [] : [g.category]);
function hitFilter(g: MemoGroup, f: Filter, catMajor: Record<string, string>): boolean {
  const k = normText(f.q);
  if (k && !g.memo_norm.includes(k) && !g.examples.some((e) => normText(e).includes(k))) return false;
  const names = namesOf(g);
  if (f.cat && !names.includes(f.cat)) return false;
  if (f.major && !names.some((n) => catMajor[n] === f.major)) return false;
  return true;
}
function groupByMajor(cats: RrCategory[]): Array<[string, RrCategory[]]> {
  const m = new Map<string, RrCategory[]>();
  for (const c of cats) m.set(c.major, [...(m.get(c.major) ?? []), c]);
  return Array.from(m);
}

function GroupsTab({ range, cats, majors, canEdit }: { range: Range; cats: RrCategory[]; majors: RrMajor[]; canEdit: boolean }) {
  const [f, setF] = useState<Filter>(EMPTY_FILTER); // [P7-1d]
  const [data, setData] = useState<GroupsResp | null>(null);
  const [memoOver, setMemoOver] = useState<Record<string, MemoOverride>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [assign, setAssign] = useState<MemoGroup | null>(null);
  const [detail, setDetail] = useState<MemoGroup | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [g, o] = await Promise.all([api.getGroups(range.from, range.to), api.getOverrides()]);
      setData(g);
      setMemoOver(Object.fromEntries(o.memo.map((m) => [m.memo_norm, m])));
    } catch (e) {
      setError(errText(e));
    } finally {
      setLoading(false);
    }
  }, [range.from, range.to]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  const items = useMemo(() => data?.items ?? [], [data]);
  const catMajor = useMemo(() => Object.fromEntries(cats.map((c) => [c.name, c.major])), [cats]);
  const catOpts = useMemo(() => cats.filter((c) => !f.major || c.major === f.major), [cats, f.major]);
  const filtered = normText(f.q) !== "" || f.major !== "" || f.cat !== "";
  const shown = useMemo(() => items.filter((g) => hitFilter(g, f, catMajor)), [items, f, catMajor]);
  const left = shown.filter((g) => isLeft(g.kind));
  const done = shown.filter((g) => !isLeft(g.kind));
  const anyLeft = items.some((g) => isLeft(g.kind));
  const sumN = (gs: MemoGroup[]) => gs.reduce((s, g) => s + g.n, 0);
  // [P7-1e] 집계·차트 = 메모 정리 필터와 같은 범위 (보이는 메모 묶음의 건만)
  const cells = useMemo(() => {
    const keys = new Set(shown.map((g) => g.memo_norm));
    return (data?.cells ?? []).filter((c) => keys.has(c.memo_norm));
  }, [data, shown]);
  const memoCell = (g: MemoGroup) => (
    <td className="rr-memo">
      {g.examples.length ? g.examples.join(" / ") : <span className="muted">(빈 메모)</span>}
      {g.row_override > 0 && <div className="muted small">건별 지정 {g.row_override}건 포함</div>}
    </td>
  );

  return (
    <>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      {data && data.failed.length > 0 && (
        <div className="mt"><ErrorBox message={`저장 실패한 날짜가 있어 일부 환불이 빠졌을 수 있습니다: ${data.failed.map((f) => f.date ?? f.error).join(", ")}`} /></div>
      )}
      <Panel>{/* [P7-1d] 메모 검색 · 대분류/카테고리 필터 */}
        <div className="rr-filter">
          <input className="input rr-q" value={f.q} placeholder="메모 검색 (띄어쓰기·기호 무시)" aria-label="메모 검색"
            onChange={(e) => setF((p) => ({ ...p, q: e.target.value }))} />
          <select className="input" value={f.major} aria-label="대분류"
            onChange={(e) => {
              const major = e.target.value;
              setF((p) => ({ ...p, major, cat: major && p.cat && catMajor[p.cat] !== major ? "" : p.cat }));
            }}>
            <option value="">대분류 전체</option>
            {majors.map((m) => <option key={m.id} value={m.name}>{m.name}</option>)}
          </select>
          <select className="input" value={f.cat} aria-label="카테고리" onChange={(e) => setF((p) => ({ ...p, cat: e.target.value }))}>
            <option value="">카테고리 전체</option>
            {catOpts.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
          </select>
          <Button disabled={!filtered} onClick={() => setF(EMPTY_FILTER)}>필터 초기화</Button>
          {filtered && <span className="muted small">{num(shown.length)} / {num(items.length)}개 메모 묶음</span>}
        </div>
        <div className="muted small mt">카테고리 필터는 복수사유의 후보 카테고리도 포함합니다. 미분류는 대분류·카테고리 필터를 걸면 빠집니다(검색으로는 찾을 수 있음).</div>
      </Panel>
      {data && (
        <RefundSummary cells={cells} range={range} filtered={filtered}
          onPick={(dim, name) => setF((p) => (dim === "major" ? { ...p, major: name, cat: "" } : { ...p, major: "", cat: name }))}
          onShowLeft={() => document.getElementById("rr-left")?.scrollIntoView({ behavior: "smooth", block: "start" })} />
      )}
      <div id="rr-left" className="rr-anchor" />{/* [P7-1e] 정리 필요 카드 → 여기로 이동 */}
      <Panel
        title={data ? `정리 필요 ${num(sumN(left))}건${filtered ? " · 필터 적용" : ""}` : "정리 필요"}
        desc="키워드로 카테고리를 정하지 못한 환불입니다 (미분류 = 맞는 키워드 없음, 복수사유 = 2개 이상 해당). 지정하면 같은 메모는 앞으로도 그 카테고리로 분류됩니다."
        right={data && <span className="muted small">이 기간 환불 {num(data.total.n)}건 · {won(data.total.amount_vat)}</span>}
      >
        {loading ? (
          <Spinner />
        ) : left.length === 0 && anyLeft ? (
          <div className="muted small">조건에 맞는 메모가 없습니다.</div>
        ) : left.length === 0 ? (
          <div className="rr-clear"><Chip tone="ok">정리 완료</Chip><span className="small">이 기간의 환불은 모두 분류되었습니다. 지정할 메모가 없습니다.</span></div>
        ) : (
          <DataTable columns={["메모", "상태", { label: "건수", num: true }, { label: "금액", num: true }, "관리"]}>
            {left.map((g) => (
              <tr key={g.memo_norm || "(empty)"}>
                {memoCell(g)}
                <td><ClassChip kind={g.kind} category={g.category} candidates={g.candidates} /></td>
                <td className="num">{num(g.n)}</td>
                <td className="num">{won(g.amount_vat)}</td>
                <td className="rr-act">
                  <div className="row-actions">
                    {canEdit && g.memo_norm && <Button size="sm" variant="primary" onClick={() => setAssign(g)}>분류 지정</Button>}
                    <Button size="sm" onClick={() => setDetail(g)}>{canEdit && !g.memo_norm ? "건별 지정" : "내역"}</Button>
                  </div>
                </td>
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
      <Panel
        title={data ? `분류 완료 ${num(sumN(done))}건${filtered ? " · 필터 적용" : ""}` : "분류 완료"}
        desc="자동(키워드) 또는 직접 지정으로 분류가 끝난 환불입니다. 할 일은 없으며, '내역'에서 어느 고객사·배송지의 환불인지와 분류 근거를 볼 수 있습니다."
      >
        {loading ? (
          <Spinner />
        ) : done.length === 0 ? (
          <div className="muted small">{filtered ? "조건에 맞는 메모가 없습니다." : "이 기간에 분류된 환불이 없습니다."}</div>
        ) : (
          <DataTable columns={["메모", "카테고리", "분류 근거", { label: "건수", num: true }, { label: "금액", num: true }, "보기"]}>
            {done.map((g) => (
              <tr key={g.memo_norm || "(empty)"}>
                {memoCell(g)}
                <td>{g.category ?? "건별 지정"}{g.major && <div className="muted small">{g.major}</div>}</td>
                <td className="muted small">{basis(g, memoOver[g.memo_norm])}</td>
                <td className="num">{num(g.n)}</td>
                <td className="num">{won(g.amount_vat)}</td>
                <td className="rr-act"><Button size="sm" onClick={() => setDetail(g)}>내역</Button></td>
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
      {data && data.live.length > 0 && (
        <div className="muted small mt">저장 전이라 아직 포함되지 않은 날짜: {data.live.join(", ")}</div>
      )}
      {assign && <AssignModal group={assign} cats={cats} onClose={() => setAssign(null)} onDone={load} />}
      {detail && (
        <RowsModal group={detail} over={memoOver[detail.memo_norm]} range={range} cats={cats} canEdit={canEdit}
          onClose={() => setDetail(null)} onChanged={load}
          onAssignGroup={() => { setAssign(detail); setDetail(null); }} />
      )}
    </>
  );
}

function AssignModal({ group, cats, onClose, onDone }: {
  group: MemoGroup; cats: RrCategory[]; onClose: () => void; onDone: () => Promise<void>;
}) {
  const [cid, setCid] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ex = group.examples[0] ?? group.memo_norm;
  const cur = className(group.kind, group.category);
  const target = cats.find((c) => String(c.id) === cid);
  const same = target != null && group.kind === "memo" && target.name === group.category;

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await fn(); await onDone(); onClose(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  return (
    <Modal open title={isLeft(group.kind) ? "분류 지정" : "분류 변경"} onClose={onClose}
      footer={
        <>
          {group.kind === "memo" && (
            <Button className="grow" disabled={busy} onClick={() => run(() => api.clearMemoOverride(group.memo_norm))}>지정 해제 (자동 분류로)</Button>
          )}
          <Button onClick={onClose}>취소</Button>
          <Button variant="primary" disabled={busy || !target || same} onClick={() => target && run(() => api.setMemoOverride(ex, target.id))}>적용</Button>
        </>
      }>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      <div className="stack small">
        <div>메모 <b>{group.examples.join(" / ") || "(빈 메모)"}</b> · {num(group.n)}건 · {won(group.amount_vat)}</div>
        <div className="rr-cur">현재 분류 <ClassChip kind={group.kind} category={group.category} candidates={group.candidates} /></div>
      </div>
      <label className="field">바꿀 카테고리<CatSelect cats={cats} value={cid} onChange={setCid} /></label>
      {same && <div className="form-error mt">이미 같은 카테고리로 지정되어 있습니다.</div>}
      {target && !same && (
        <div className="notice mt">
          <b>{cur} → {target.name}</b>
          <br />
          같은 메모(띄어쓰기·기호 무시) <b>{num(group.n)}건</b>과 앞으로 들어올 같은 메모에 적용됩니다.
          {group.row_override > 0 && <> 건별 지정 {group.row_override}건은 그대로 유지됩니다.</>}
          <br />
          원본 환불 데이터는 바뀌지 않으며, '지정·변경 기록' 탭에서 언제든 되돌릴 수 있습니다.
        </div>
      )}
    </Modal>
  );
}

/** 내역 = 기본은 보기 전용. 정리 필요 메모는 건별 지정이 열린 상태, 분류 완료 메모는 버튼을 눌러야 변경 가능 */
function RowsModal({ group, over, range, cats, canEdit, onClose, onChanged, onAssignGroup }: {
  group: MemoGroup; over?: MemoOverride; range: Range; cats: RrCategory[]; canEdit: boolean;
  onClose: () => void; onChanged: () => Promise<void>; onAssignGroup: () => void;
}) {
  const left = isLeft(group.kind);
  const [rows, setRows] = useState<RefundRow[] | null>(null);
  const [pick, setPick] = useState<Record<number, string>>({});
  const [editing, setEditing] = useState(canEdit && left);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setRows((await api.getRows(range.from, range.to, group.memo_norm)).items); } catch (e) { setError(errText(e)); }
  }, [range.from, range.to, group.memo_norm]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await fn(); await load(); await onChanged(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  function assign(r: RefundRow) {
    const cat = cats.find((c) => String(c.id) === pick[r.detail_id]);
    if (!cat) return;
    if (!window.confirm(`이 환불 1건을 '${className(r.kind, r.category)}' → '${cat.name}'(으)로 지정할까요?\n지정·변경 기록에서 되돌릴 수 있습니다.`)) return;
    run(() => api.setRowOverride(r.detail_id, cat.id));
  }

  const edit = canEdit && editing;
  return (
    <Modal open size="xl" title={`내역 · ${group.examples[0] ?? "(빈 메모)"} (${group.n}건)`} onClose={onClose}
      footer={
        <>
          {canEdit && (
            <Button className="grow" onClick={() => setEditing((v) => !v)}>{editing ? "건별 지정 닫기" : "건별로 지정"}</Button>
          )}
          <Button onClick={onClose}>닫기</Button>
          {canEdit && group.memo_norm && (
            <Button variant={left ? "primary" : "default"} onClick={onAssignGroup}>
              {left ? "메모 전체 지정" : "메모 전체 변경"}
            </Button>
          )}
        </>
      }>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      <div className="stack small rr-cur">
        분류 <ClassChip kind={group.kind} category={group.category} candidates={group.candidates} />
        <span className="muted">{basis(group, over)}</span>
      </div>
      {!left && !edit && (
        <div className="muted small stack">분류가 끝난 메모입니다. 잘못 분류된 경우에만 아래 버튼으로 바꾸세요 (기록에 남고 되돌릴 수 있음).</div>
      )}
      {!rows ? (
        <Spinner />
      ) : (
        <DataTable columns={["배송일", "고객사 · 배송지", "상품", { label: "수량", num: true }, { label: "금액", num: true }, "메모", "분류", ...(edit ? ["건별 지정"] : [])]}>
          {rows.map((r) => (
            <tr key={r.detail_id}>
              <td>{r.work_date}<div className="muted small">주문 {r.order_id}</div></td>
              <td>
                {r.account_name ?? (r.account_id ? `고객사 #${r.account_id}` : "-")}
                {(!r.address_name || r.address_name !== r.account_name) && (
                  <div className="muted small">{r.address_name ?? (r.address_id ? `배송지 #${r.address_id}` : "배송지 미연결")}</div>
                )}
              </td>
              <td>{r.product_id}</td>
              <td className="num">{num(r.qty)}</td>
              <td className="num">{won(r.amount_vat)}</td>
              <td>{r.memo || <span className="muted">(빈 메모)</span>}{r.comp.length > 0 && <div className="muted small">{r.comp.join(" · ")}</div>}</td>
              <td><ClassChip kind={r.kind} category={r.category} candidates={r.candidates} /></td>
              {edit && (
                <td className="rr-act">
                  <div className="row-actions">
                    <CatSelect small cats={cats} value={pick[r.detail_id] ?? ""} onChange={(v) => setPick((p) => ({ ...p, [r.detail_id]: v }))} />
                    <Button size="sm" variant="primary" disabled={busy || !pick[r.detail_id]} onClick={() => assign(r)}>지정</Button>
                    {r.kind === "row" && (
                      <Button size="sm" disabled={busy} onClick={() => run(() => api.clearRowOverride(r.detail_id))}>해제</Button>
                    )}
                  </div>
                </td>
              )}
            </tr>
          ))}
        </DataTable>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------- 카테고리·키워드
type KwTarget = { mode: "add"; cat: RrCategory } | { mode: "del"; cat: RrCategory; kw: RrKeyword };

function TaxonomyTab({ range, cats, majors, canEdit, onChanged }: {
  range: Range; cats: RrCategory[]; majors: RrMajor[]; canEdit: boolean; onChanged: () => Promise<void>;
}) {
  const [catEdit, setCatEdit] = useState<RrCategory | "new" | null>(null);
  const [kw, setKw] = useState<KwTarget | null>(null);
  const nextSort = cats.reduce((m, c) => Math.max(m, c.sort), 0) + 10;
  const tone = (k: KwKind): ChipTone => (k === "exclude" ? "danger" : k === "exact" ? "internal" : "neutral");

  return (
    <>
      <Panel
        title={`카테고리 ${cats.length}개`}
        desc="띄어쓰기·기호는 무시하고 비교합니다. 겹치면 긴 키워드가 우선합니다(예: '배송누락'이 '누락'보다 우선). 카테고리는 지우지 않고 끕니다."
        right={canEdit && <Button size="sm" variant="primary" onClick={() => setCatEdit("new")}>카테고리 추가</Button>}
      >
        <DataTable columns={[{ label: "순서", num: true }, "대분류", "카테고리", "키워드 (포함 · 일치 · 제외)", "상태", ...(canEdit ? ["관리"] : [])]}>
          {cats.map((c) => (
            <tr key={c.id} className={c.active ? undefined : "off"}>
              <td className="num">{c.sort}</td>
              <td>{c.major}</td>
              <td>{c.name}</td>
              <td>
                <div className="rr-kws">
                  {c.keywords.map((k) => (
                    <span key={k.id} className="rr-kw">
                      <Chip tone={tone(k.kind)} title={`${KIND_LABEL[k.kind]} · ${k.updated_by ?? "기본값"}`}>
                        {k.kind !== "contains" && `${KIND_LABEL[k.kind]}: `}{k.keyword}
                      </Chip>
                      {canEdit && (
                        <button type="button" className="rr-x" aria-label={`${k.keyword} 삭제`} onClick={() => setKw({ mode: "del", cat: c, kw: k })}>✕</button>
                      )}
                    </span>
                  ))}
                  {c.keywords.length === 0 && <span className="muted small">키워드 없음 (지정으로만 분류)</span>}
                </div>
              </td>
              <td>{c.active ? <Chip tone="ok">사용</Chip> : <Chip>꺼짐</Chip>}</td>
              {canEdit && (
                <td className="rr-act">
                  <div className="row-actions">
                    <Button size="sm" onClick={() => setKw({ mode: "add", cat: c })}>키워드 추가</Button>
                    <Button size="sm" onClick={() => setCatEdit(c)}>편집</Button>
                  </div>
                </td>
              )}
            </tr>
          ))}
        </DataTable>
      </Panel>
      {catEdit && <CategoryModal cat={catEdit} majors={majors} nextSort={nextSort} onClose={() => setCatEdit(null)} onDone={onChanged} />}
      {kw && <KeywordModal target={kw} range={range} onClose={() => setKw(null)} onDone={onChanged} />}
    </>
  );
}

function CategoryModal({ cat, majors, nextSort, onClose, onDone }: {
  cat: RrCategory | "new"; majors: RrMajor[]; nextSort: number; onClose: () => void; onDone: () => Promise<void>;
}) {
  const [f, setF] = useState(() => (cat === "new"
    ? { majorId: "", name: "", sort: String(nextSort), active: true }
    : { majorId: String(cat.major_id), name: cat.name, sort: String(cat.sort), active: cat.active }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    const sort = f.sort.trim() === "" ? 0 : Number(f.sort);
    if (!f.majorId || !f.name.trim()) return setError("대분류를 고르고 카테고리 이름을 입력하세요");
    if (!Number.isInteger(sort) || sort < 0) return setError("순서는 0 이상의 정수로 입력하세요");
    if (cat !== "new" && cat.active && !f.active
      && !window.confirm(`'${cat.name}'을(를) 끌까요?\n이 카테고리의 키워드와 지정 내역이 무시되고, 해당 환불은 다시 자동 분류됩니다(미분류가 생길 수 있음).`)) return;
    setBusy(true);
    setError("");
    try {
      const body = { major_id: Number(f.majorId), name: f.name.trim(), sort, active: f.active };
      if (cat === "new") await api.createCategory(body);
      else await api.updateCategory(cat.id, body);
      await onDone();
      onClose();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title={cat === "new" ? "카테고리 추가" : `카테고리 수정 · ${cat.name}`} onClose={onClose}
      footer={<><Button onClick={onClose}>취소</Button><Button variant="primary" disabled={busy} onClick={save}>저장</Button></>}>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      <div className="form-grid">
        <label className="field">대분류 *{/* [P7-1d] 목록에서 선택 */}
          <select className="input" value={f.majorId} onChange={(e) => setF((p) => ({ ...p, majorId: e.target.value }))}>
            <option value="">대분류 선택</option>
            {majors.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          {majors.length === 0 && <span className="muted small">'대분류' 탭에서 먼저 추가하세요</span>}
        </label>
        <label className="field">카테고리 이름 *<input className="input" value={f.name} maxLength={20}
          onChange={(e) => setF((p) => ({ ...p, name: e.target.value }))} /></label>
        <label className="field">순서 (작을수록 위)<input className="input" inputMode="numeric" value={f.sort}
          onChange={(e) => setF((p) => ({ ...p, sort: e.target.value }))} /></label>
        <label className="field">상태
          <select className="input" value={f.active ? "1" : "0"} onChange={(e) => setF((p) => ({ ...p, active: e.target.value === "1" }))}>
            <option value="1">사용</option><option value="0">꺼짐</option>
          </select>
        </label>
      </div>
    </Modal>
  );
}

function ImpactView({ imp, range }: { imp: Impact; range: Range }) {
  if (imp.changed === 0) {
    return <div className="muted small">{range.from} ~ {range.to} 기간에 분류가 바뀌는 환불 건이 없습니다.</div>;
  }
  return (
    <>
      <div className="small">분류가 바뀌는 환불 <b>{num(imp.changed)}건</b> · {won(imp.amount_vat)} ({range.from} ~ {range.to})</div>
      <div className="mt">
        <DataTable columns={["메모", "현재", "변경 후", { label: "건수", num: true }, { label: "금액", num: true }]}>
          {imp.groups.map((g) => (
            <tr key={`${g.memo_norm}|${g.before}|${g.after}`}>
              <td>{g.example || <span className="muted">(빈 메모)</span>}</td>
              <td>{g.before}</td>
              <td><b>{g.after}</b></td>
              <td className="num">{num(g.n)}</td>
              <td className="num">{won(g.amount_vat)}</td>
            </tr>
          ))}
        </DataTable>
      </div>
      {imp.more > 0 && <div className="muted small mt">외 {imp.more}개 묶음</div>}
    </>
  );
}

function KeywordModal({ target, range, onClose, onDone }: {
  target: KwTarget; range: Range; onClose: () => void; onDone: () => Promise<void>;
}) {
  const [kind, setKind] = useState<KwKind>("contains");
  const [word, setWord] = useState("");
  const [imp, setImp] = useState<Impact | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  const preview = () => run(async () => {
    setImp(await api.previewChange(range.from, range.to, target.mode === "del"
      ? { remove_id: target.kw.id }
      : { add: { category_id: target.cat.id, keyword: word.trim(), kind } }));
  });

  useEffect(() => {
    if (target.mode === "del") preview().catch(() => {});
    // 삭제는 열자마자 미리보기 1번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = () => run(async () => {
    if (target.mode === "del") await api.deleteKeyword(target.kw.id);
    else await api.addKeyword({ category_id: target.cat.id, keyword: word.trim(), kind });
    await onDone();
    onClose();
  });

  const isDel = target.mode === "del";
  return (
    <Modal open size="lg" title={isDel ? `키워드 삭제 · ${target.cat.name}` : `키워드 추가 · ${target.cat.name}`} onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>취소</Button>
          {!isDel && <Button disabled={busy || !word.trim()} onClick={preview}>영향 미리보기</Button>}
          <Button variant={isDel ? "danger" : "primary"} disabled={busy || !imp} onClick={save}>{isDel ? "삭제" : "저장"}</Button>
        </>
      }>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      {target.mode === "del" ? (
        <div className="stack small">{KIND_LABEL[target.kw.kind]} 키워드 <b>'{target.kw.keyword}'</b>를 삭제합니다.</div>
      ) : (
        <>
          <div className="form-grid">
            <label className="field">종류
              <select className="input" value={kind} onChange={(e) => { setKind(e.target.value as KwKind); setImp(null); }}>
                <option value="contains">포함 — 메모에 들어 있으면</option>
                <option value="exact">일치 — 메모 전체가 같을 때만</option>
                <option value="exclude">제외 — 이 말이 있으면 이 카테고리에서 뺌</option>
              </select>
            </label>
            <label className="field">키워드<input className="input" value={word} maxLength={30} placeholder="예: 질김"
              onChange={(e) => { setWord(e.target.value); setImp(null); }} /></label>
          </div>
          <div className="muted small stack">저장 전에 '영향 미리보기'로 분류가 바뀌는 건을 확인하세요. 미리보기는 저장하지 않습니다.</div>
        </>
      )}
      {busy && !imp ? <Spinner /> : imp && <ImpactView imp={imp} range={range} />}
    </Modal>
  );
}

// ---------------------------------------------------------------- 지정·변경 기록
function OverridesTab({ canEdit }: { canEdit: boolean }) {
  const [data, setData] = useState<{ memo: MemoOverride[]; row: RowOverride[] } | null>(null);
  const [hist, setHist] = useState<HistoryRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [o, h] = await Promise.all([api.getOverrides(), api.getHistory()]);
      setData(o);
      setHist(h.items);
    } catch (e) {
      setError(errText(e));
    }
  }, []);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function run(msg: string, fn: () => Promise<unknown>) {
    if (!window.confirm(msg)) return;
    setBusy(true);
    setError("");
    try { await fn(); await load(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  const catCell = (name: string, active: boolean) =>
    active ? name : <>{name} <Chip title="꺼진 카테고리 지정은 무시되고 자동 분류됩니다">꺼짐</Chip></>;
  const st = (name: string | null, id: number | null) => (id == null ? "자동 분류" : name ?? `#${id}`);

  if (!data) return error ? <ErrorBox message={error} /> : <Spinner />;
  return (
    <>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      <Panel title={`변경 기록 ${hist.length}건`} desc="최근 200건. '되돌리기'는 그 변경 직전 상태로 복원하며, 되돌린 것도 기록됩니다. 이후에 다시 바뀐 대상은 최근 기록부터 되돌리세요.">
        {hist.length === 0 ? <div className="muted small">없음</div> : (
          <DataTable columns={["일시", "대상", "메모", "변경", "변경자", ...(canEdit ? ["관리"] : [])]}>
            {hist.map((h) => (
              <tr key={h.id}>
                <td>{kstDateTime(h.changed_at)}</td>
                <td>{h.target === "memo" ? <Chip>묶음</Chip> : <Chip>건별 #{h.target_key}</Chip>}</td>
                <td className="rr-memo">{h.sample_memo || <span className="muted">{h.target === "memo" ? h.target_key : "(빈 메모)"}</span>}</td>
                <td>{st(h.before_name, h.before_category_id)} → <b>{st(h.after_name, h.after_category_id)}</b></td>
                <td>{h.changed_by ?? "-"}</td>
                {canEdit && (
                  <td className="rr-act"><Button size="sm" disabled={busy}
                    onClick={() => run(`'${st(h.after_name, h.after_category_id)}' → '${st(h.before_name, h.before_category_id)}'(으)로 되돌릴까요?`, () => api.undoHistory(h.id))}>되돌리기</Button></td>
                )}
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
      <Panel title={`메모 묶음 지정 ${data.memo.length}건`} desc="같은 메모(띄어쓰기·기호 무시)는 기간과 관계없이 이 카테고리로 분류됩니다.">
        {data.memo.length === 0 ? <div className="muted small">없음</div> : (
          <DataTable columns={["메모", "카테고리", "지정", ...(canEdit ? ["관리"] : [])]}>
            {data.memo.map((o) => (
              <tr key={o.memo_norm}>
                <td className="rr-memo">{o.sample_memo || o.memo_norm}</td>
                <td>{catCell(o.category, o.active)}</td>
                <td>{o.updated_by ?? "-"}<div className="muted small">{kstDateTime(o.updated_at)}</div></td>
                {canEdit && <td className="rr-act"><Button size="sm" disabled={busy}
                  onClick={() => run(`'${o.sample_memo || o.memo_norm}' 묶음 지정을 해제할까요? (기록에서 되돌릴 수 있음)`, () => api.clearMemoOverride(o.memo_norm))}>해제</Button></td>}
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
      <Panel title={`건별 지정 ${data.row.length}건`} desc="환불 한 건에만 적용되며 묶음 지정보다 우선합니다.">
        {data.row.length === 0 ? <div className="muted small">없음</div> : (
          <DataTable columns={["배송일", "환불 행 ID", "메모(지정 당시)", { label: "금액", num: true }, "카테고리", "지정", ...(canEdit ? ["관리"] : [])]}>
            {data.row.map((o) => (
              <tr key={o.detail_id}>
                <td>{o.work_date ?? "-"}</td>
                <td>{o.detail_id}</td>
                <td className="rr-memo">{o.memo_at_set || <span className="muted">(빈 메모)</span>}</td>
                <td className="num">{o.amount_vat != null ? won(o.amount_vat) : "-"}</td>
                <td>{catCell(o.category, o.active)}</td>
                <td>{o.updated_by ?? "-"}<div className="muted small">{kstDateTime(o.updated_at)}</div></td>
                {canEdit && <td className="rr-act"><Button size="sm" disabled={busy}
                  onClick={() => run(`환불 행 ${o.detail_id} 건별 지정을 해제할까요? (기록에서 되돌릴 수 있음)`, () => api.clearRowOverride(o.detail_id))}>해제</Button></td>}
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
    </>
  );
}

// ---------------------------------------------------------------- [P7-1d] 대분류
function MajorsTab({ majors, canEdit, onChanged }: { majors: RrMajor[]; canEdit: boolean; onChanged: () => Promise<void> }) {
  const [edit, setEdit] = useState<RrMajor | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const nextSort = majors.reduce((m, x) => Math.max(m, x.sort), 0) + 10;

  async function remove(m: RrMajor) {
    if (!window.confirm(`대분류 '${m.name}'을(를) 삭제할까요?`)) return;
    setBusy(true);
    setError("");
    try { await api.deleteMajor(m.id); await onChanged(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  return (
    <>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      <Panel
        title={`대분류 ${majors.length}개`}
        desc="카테고리를 묶는 상위 분류입니다. 카테고리를 만들거나 고칠 때 이 목록에서 고릅니다. 이름을 바꾸면 소속 카테고리에 바로 반영되고, 쓰는 카테고리가 있으면 삭제할 수 없습니다(카테고리 편집에서 대분류를 먼저 바꾸세요)."
        right={canEdit && <Button size="sm" variant="primary" onClick={() => setEdit("new")}>대분류 추가</Button>}
      >
        <DataTable columns={[{ label: "순서", num: true }, "대분류", "소속 카테고리", ...(canEdit ? ["관리"] : [])]}>
          {majors.map((m) => (
            <tr key={m.id}>
              <td className="num">{m.sort}</td>
              <td>{m.name}</td>
              <td>{m.categories.length ? m.categories.join(", ") : <span className="muted small">없음</span>}</td>
              {canEdit && (
                <td className="rr-act">
                  <div className="row-actions">
                    <Button size="sm" onClick={() => setEdit(m)}>편집</Button>
                    <Button size="sm" variant="danger" disabled={busy || m.n_categories > 0}
                      title={m.n_categories > 0 ? "소속 카테고리의 대분류를 먼저 바꾸세요" : undefined}
                      onClick={() => remove(m)}>삭제</Button>
                  </div>
                </td>
              )}
            </tr>
          ))}
        </DataTable>
      </Panel>
      {edit && <MajorModal major={edit} nextSort={nextSort} onClose={() => setEdit(null)} onDone={onChanged} />}
    </>
  );
}

function MajorModal({ major, nextSort, onClose, onDone }: {
  major: RrMajor | "new"; nextSort: number; onClose: () => void; onDone: () => Promise<void>;
}) {
  const [f, setF] = useState(() => (major === "new" ? { name: "", sort: String(nextSort) } : { name: major.name, sort: String(major.sort) }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    const name = f.name.trim();
    const sort = f.sort.trim() === "" ? 0 : Number(f.sort);
    if (!name) return setError("대분류 이름을 입력하세요");
    if (!Number.isInteger(sort) || sort < 0) return setError("순서는 0 이상의 정수로 입력하세요");
    if (major !== "new" && major.name !== name && major.n_categories > 0
      && !window.confirm(`'${major.name}' → '${name}'\n소속 카테고리 ${major.n_categories}개의 대분류 표시가 함께 바뀝니다.`)) return;
    setBusy(true);
    setError("");
    try {
      if (major === "new") await api.createMajor({ name, sort });
      else await api.updateMajor(major.id, { name, sort });
      await onDone();
      onClose();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title={major === "new" ? "대분류 추가" : `대분류 수정 · ${major.name}`} onClose={onClose}
      footer={<><Button onClick={onClose}>취소</Button><Button variant="primary" disabled={busy} onClick={save}>저장</Button></>}>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      <div className="form-grid">
        <label className="field">대분류 이름 *<input className="input" value={f.name} maxLength={10} placeholder="예: 배송"
          onChange={(e) => setF((p) => ({ ...p, name: e.target.value }))} /></label>
        <label className="field">순서 (작을수록 위)<input className="input" inputMode="numeric" value={f.sort}
          onChange={(e) => setF((p) => ({ ...p, sort: e.target.value }))} /></label>
      </div>
    </Modal>
  );
}
