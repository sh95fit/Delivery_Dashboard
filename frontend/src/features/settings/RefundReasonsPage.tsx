/** [P7-1b] 설정 → 환불 사유 — 메모 정리 · 카테고리·키워드 · 지정·변경 기록.
 *  권한: 매출 관리(sales) R = 보기·미리보기, U = 편집. 분류는 저장하지 않고 조회 때 계산(지난 기간에도 즉시 반영)
 *  [P7-1b-2] 지정은 확인 창에서만, 모든 지정·해제는 기록되고 되돌릴 수 있음. 건별 보기에 고객사·배송지 */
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
import { useCan } from "@/layouts/perm";
import * as api from "@/api/refundReasons";
import { KIND_LABEL } from "@/api/refundReasons";
import type {
  ClassKind, GroupsResp, HistoryRow, Impact, KwKind, MemoGroup, MemoOverride, RefundRow, RowOverride, RrCategory, RrKeyword,
} from "@/api/refundReasons";
import { errText } from "@/lib/form";
import { kstDateTime, num, todayKst, won } from "@/lib/format";

type Range = { from: string; to: string };
type Tab = "groups" | "tax" | "over";
const TABS: Array<[Tab, string]> = [["groups", "메모 정리"], ["tax", "카테고리·키워드"], ["over", "지정·변경 기록"]];
const TAB_KEY = "ll.refund.tab";

function addDays(d: string, n: number): string {
  const t = new Date(`${d}T00:00:00Z`);
  t.setUTCDate(t.getUTCDate() + n);
  return t.toISOString().slice(0, 10);
}

const isLeft = (k: ClassKind | null) => k === "none" || k === "multi";
const className = (kind: ClassKind | null, category: string | null) =>
  kind === "none" ? "미분류" : kind === "multi" ? "복수사유" : category ?? "-";

export default function RefundReasonsPage() {
  const canEdit = useCan("sales", "U");
  const [tab, setTab] = useState<Tab>(() => {
    const v = localStorage.getItem(TAB_KEY);
    return TABS.some(([k]) => k === v) ? (v as Tab) : "groups";
  });
  const [range, setRange] = useState<Range>(() => {
    const to = todayKst();
    return { from: addDays(to, -89), to };
  });
  const [cats, setCats] = useState<RrCategory[]>([]);
  const [error, setError] = useState("");

  const reloadTax = useCallback(async () => {
    try {
      setCats((await api.getTaxonomy()).categories);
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
        <div className="seg">
          {TABS.map(([k, label]) => (
            <button key={k} type="button" className={tab === k ? "on" : undefined} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
      }
    >
      <div className="notice">
        환불 메모를 <b>카테고리 키워드로 자동 분류</b>합니다. 판정 순서: <b>건별 지정 &gt; 메모 묶음 지정 &gt; 키워드 자동</b>
        (맞는 카테고리 0개 = 미분류, 2개 이상 = 복수사유).
        <br />
        지정은 <b>분류 규칙만 저장</b>하며 원본 환불 데이터는 바뀌지 않습니다. 모든 지정·해제는 '지정·변경 기록'에 남고 되돌릴 수 있습니다.
        금액은 부가세 포함, 직원식 제외.
      </div>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      {tab !== "over" && <RangeBar range={range} onApply={setRange} />}
      {tab === "groups" && <GroupsTab range={range} cats={activeCats} canEdit={canEdit} />}
      {tab === "tax" && <TaxonomyTab range={range} cats={cats} canEdit={canEdit} onChanged={reloadTax} />}
      {tab === "over" && <OverridesTab canEdit={canEdit} />}
    </PageLayout>
  );
}

function RangeBar({ range, onApply }: { range: Range; onApply: (r: Range) => void }) {
  const [f, setF] = useState(range.from);
  const [t, setT] = useState(range.to);
  const bad = !f || !t || f > t;
  return (
    <Panel>
      <div className="form-row">
        <span className="muted small">조회 기간 (배송일)</span>
        <input type="date" className="input" value={f} onChange={(e) => setF(e.target.value)} />
        <span>~</span>
        <input type="date" className="input" value={t} onChange={(e) => setT(e.target.value)} />
        <Button variant="primary" disabled={bad} onClick={() => onApply({ from: f, to: t })}>조회</Button>
        <span className="muted small">키워드 변경 미리보기도 이 기간 기준 · 오늘·어제는 저장 전이라 제외</span>
      </div>
    </Panel>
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
      {cats.map((c) => <option key={c.id} value={c.id}>{c.major} · {c.name}</option>)}
    </select>
  );
}

// ---------------------------------------------------------------- 메모 정리
function GroupsTab({ range, cats, canEdit }: { range: Range; cats: RrCategory[]; canEdit: boolean }) {
  const [data, setData] = useState<GroupsResp | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [onlyLeft, setOnlyLeft] = useState(true);
  const [assign, setAssign] = useState<MemoGroup | null>(null);
  const [detail, setDetail] = useState<MemoGroup | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await api.getGroups(range.from, range.to));
    } catch (e) {
      setError(errText(e));
    } finally {
      setLoading(false);
    }
  }, [range.from, range.to]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  const items = (data?.items ?? []).filter((g) => !onlyLeft || isLeft(g.kind));
  return (
    <>
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      <Panel
        title={data ? `환불 ${num(data.total.n)}건 · ${won(data.total.amount_vat)} · 정리 필요 ${num(data.left)}건` : "환불 메모"}
        right={
          <label className="check">
            <input type="checkbox" checked={onlyLeft} onChange={(e) => setOnlyLeft(e.target.checked)} /> 미분류·복수사유만
          </label>
        }
      >
        {data && data.failed.length > 0 && (
          <div className="stack"><ErrorBox message={`저장 실패한 날짜가 있어 일부 환불이 빠졌을 수 있습니다: ${data.failed.map((f) => f.date ?? f.error).join(", ")}`} /></div>
        )}
        {loading ? (
          <Spinner />
        ) : items.length === 0 ? (
          <div className="muted small">{onlyLeft ? "정리할 메모가 없습니다. 모든 환불이 분류되었습니다. (체크를 끄면 전체 메모)" : "기간 내 환불이 없습니다."}</div>
        ) : (
          <DataTable columns={["메모", "분류", { label: "건수", num: true }, { label: "수량", num: true }, { label: "금액", num: true }, "관리"]}>
            {items.map((g) => (
              <tr key={g.memo_norm || "(empty)"}>
                <td className="rr-memo">
                  {g.examples.length ? g.examples.join(" / ") : <span className="muted">(빈 메모)</span>}
                  {g.row_override > 0 && <div className="muted small">건별 지정 {g.row_override}건 포함</div>}
                </td>
                <td><ClassChip kind={g.kind} category={g.category} candidates={g.candidates} /></td>
                <td className="num">{num(g.n)}</td>
                <td className="num">{num(g.qty)}</td>
                <td className="num">{won(g.amount_vat)}</td>
                <td className="rr-act">
                  <div className="row-actions">
                    <Button size="sm" onClick={() => setDetail(g)}>건별 보기</Button>
                    {canEdit && g.memo_norm && (
                      <Button size="sm" variant={isLeft(g.kind) ? "primary" : "default"} onClick={() => setAssign(g)}>
                        {isLeft(g.kind) ? "분류 지정" : "분류 변경"}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
      {assign && <AssignModal group={assign} cats={cats} onClose={() => setAssign(null)} onDone={load} />}
      {detail && (
        <RowsModal group={detail} range={range} cats={cats} canEdit={canEdit}
          onClose={() => setDetail(null)} onChanged={load} />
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

function RowsModal({ group, range, cats, canEdit, onClose, onChanged }: {
  group: MemoGroup; range: Range; cats: RrCategory[]; canEdit: boolean; onClose: () => void; onChanged: () => Promise<void>;
}) {
  const [rows, setRows] = useState<RefundRow[] | null>(null);
  const [pick, setPick] = useState<Record<number, string>>({});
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

  return (
    <Modal open size="xl" title={`건별 보기 · ${group.examples[0] ?? "(빈 메모)"} (${group.n}건)`} onClose={onClose}
      footer={<Button onClick={onClose}>닫기</Button>}>
      {error && <div className="stack"><ErrorBox message={error} /></div>}
      {!rows ? (
        <Spinner />
      ) : (
        <DataTable columns={["배송일", "고객사 · 배송지", "상품", { label: "수량", num: true }, { label: "금액", num: true }, "메모", "분류", ...(canEdit ? ["건별 지정"] : [])]}>
          {rows.map((r) => (
            <tr key={r.detail_id}>
              <td>{r.work_date}<div className="muted small">주문 {r.order_id}</div></td>
              <td>
                {r.account_name ?? (r.account_id ? `고객사 #${r.account_id}` : "-")}
                <div className="muted small">{r.address_name ?? (r.address_id ? `배송지 #${r.address_id}` : "배송지 미연결")}</div>
              </td>
              <td>{r.product_id}</td>
              <td className="num">{num(r.qty)}</td>
              <td className="num">{won(r.amount_vat)}</td>
              <td>{r.memo || <span className="muted">(빈 메모)</span>}{r.comp.length > 0 && <div className="muted small">{r.comp.join(" · ")}</div>}</td>
              <td><ClassChip kind={r.kind} category={r.category} candidates={r.candidates} /></td>
              {canEdit && (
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

function TaxonomyTab({ range, cats, canEdit, onChanged }: {
  range: Range; cats: RrCategory[]; canEdit: boolean; onChanged: () => Promise<void>;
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
      {catEdit && <CategoryModal cat={catEdit} nextSort={nextSort} onClose={() => setCatEdit(null)} onDone={onChanged} />}
      {kw && <KeywordModal target={kw} range={range} onClose={() => setKw(null)} onDone={onChanged} />}
    </>
  );
}

function CategoryModal({ cat, nextSort, onClose, onDone }: {
  cat: RrCategory | "new"; nextSort: number; onClose: () => void; onDone: () => Promise<void>;
}) {
  const [f, setF] = useState(() => (cat === "new"
    ? { major: "", name: "", sort: String(nextSort), active: true }
    : { major: cat.major, name: cat.name, sort: String(cat.sort), active: cat.active }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    const sort = f.sort.trim() === "" ? 0 : Number(f.sort);
    if (!f.major.trim() || !f.name.trim()) return setError("대분류와 카테고리 이름을 입력하세요");
    if (!Number.isInteger(sort) || sort < 0) return setError("순서는 0 이상의 정수로 입력하세요");
    if (cat !== "new" && cat.active && !f.active
      && !window.confirm(`'${cat.name}'을(를) 끌까요?\n이 카테고리의 키워드와 지정 내역이 무시되고, 해당 환불은 다시 자동 분류됩니다(미분류가 생길 수 있음).`)) return;
    setBusy(true);
    setError("");
    try {
      const body = { major: f.major.trim(), name: f.name.trim(), sort, active: f.active };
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
        <label className="field">대분류 *<input className="input" value={f.major} maxLength={10} placeholder="배송 · 품질 · 구성 · 운영"
          onChange={(e) => setF((p) => ({ ...p, major: e.target.value }))} /></label>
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
