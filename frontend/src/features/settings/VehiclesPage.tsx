import { useEffect, useMemo, useState } from "react";
import PageLayout from "@/layouts/PageLayout";
import Panel from "@/components/ui/Panel";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import { useCan } from "@/layouts/perm";
import * as api from "@/api/masters";
import { FUEL_LABEL } from "@/api/masters";
import type { FuelType, ManagerRow, Vehicle, VehicleInput } from "@/api/masters";
import { errText, parseAmount } from "@/lib/form";
import { won } from "@/lib/format";
import { CostSummaryTab, ExpenseTab, PeriodCostTab } from "./VehicleCostTabs";
import FuelTab from "./FuelTab";
import AssignBoardTab from "./AssignBoardTab";
import Modal from "@/components/ui/Modal";

type Tab = "list" | "period" | "expense" | "fuel" | "summary" | "assign";
const TABS: Array<[Tab, string]> = [["list", "차량"], ["period", "기간 비용"], ["expense", "지출 내역"], ["fuel", "유류비"], ["summary", "비용 요약"], ["assign", "배정 점검"]];
const TAB_KEY = "ll.vehicles.tab";

export default function VehiclesPage() {
  const canEdit = useCan("vehicles", "U"); // 편집 = PUT /vehicles (U)
  const canAdd = useCan("vehicles", "C");  // 차량 추가 = POST /vehicles (C)
  const canDel = useCan("vehicles", "D");  // 차량 삭제 = DELETE /vehicles (D)
  const [tab, setTab] = useState<Tab>(() => {
    const v = localStorage.getItem(TAB_KEY);
    return TABS.some(([k]) => k === v) ? (v as Tab) : "list";
  });
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [managers, setManagers] = useState<ManagerRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function reload() {
    const [v, m] = await Promise.allSettled([api.listVehicles(), api.listManagers()]);
    if (v.status === "fulfilled") { setVehicles(v.value.items); setError(""); } else setError(errText(v.reason));
    if (m.status === "fulfilled") setManagers(m.value.items);
    setLoading(false);
  }

  useEffect(() => { reload().catch(() => {}); }, []);
  useEffect(() => {
    try { localStorage.setItem(TAB_KEY, tab); } catch { /* 무시 */ }
  }, [tab]);

  return (
    <PageLayout
      title="차량·지출"
      right={
        <div className="seg">
          {TABS.map(([k, label]) => (
            <button key={k} type="button" className={tab === k ? "on" : undefined} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
      }
    >
      {error && <div className="mt"><ErrorBox message={error} /></div>}
      {loading ? (
        <Spinner />
      ) : (
        <>
          {tab === "list" && <VehicleListTab vehicles={vehicles} managers={managers} canEdit={canEdit} canAdd={canAdd} canDel={canDel} onChanged={reload} />}
          {tab === "period" && <PeriodCostTab vehicles={vehicles} canAdd={canAdd} canDel={canDel} />}
          {tab === "expense" && <ExpenseTab vehicles={vehicles} canAdd={canAdd} canDel={canDel} />}
          {tab === "fuel" && <FuelTab vehicles={vehicles} managers={managers} canAdd={canAdd} canDel={canDel} />}
          {tab === "summary" && <CostSummaryTab />}
          {tab === "assign" && <AssignBoardTab canAdd={canAdd} canDel={canDel} />}   
        </>
      )}
    </PageLayout>
  );
}

type VForm = { plate_no: string; model: string; fuel_type: FuelType; eff: string; pdate: string; price: string; memo: string; active: boolean; vat: boolean; disp: string };
const EMPTY: VForm = { plate_no: "", model: "", fuel_type: "diesel", eff: "", pdate: "", price: "", memo: "", active: true, vat: false, disp: "" };

function VehicleListTab({ vehicles, managers, canEdit, canAdd, canDel, onChanged }: {
  vehicles: Vehicle[]; managers: ManagerRow[]; canEdit: boolean; canAdd: boolean; canDel: boolean; onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [f, setF] = useState<VForm>(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const mgrName = useMemo(() => new Map(managers.map((m) => [m.manager_id, m.name ?? `#${m.manager_id}`])), [managers]);
  const set = <K extends keyof VForm>(k: K, v: VForm[K]) => setF((p) => ({ ...p, [k]: v }));

  function open(v?: Vehicle) {
    setError("");
    setEditing(v ? v.id : "new");
    setF(v ? {
      plate_no: v.plate_no, model: v.model ?? "", fuel_type: v.fuel_type,
      eff: v.fuel_efficiency != null ? String(v.fuel_efficiency) : "", pdate: v.purchase_date ?? "",
      price: v.purchase_price != null ? String(v.purchase_price) : "", memo: v.memo ?? "", active: v.active, vat: v.vat_deductible,
      disp: v.disposed_on ?? "",
    } : EMPTY);
  }

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await fn(); await onChanged(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  function save() {
    const eff = f.eff.trim() ? Number(f.eff) : null;
    const price = f.price.trim() ? parseAmount(f.price) : null;
    if (!f.plate_no.trim()) return setError("차량번호를 입력하세요");
    if (eff !== null && !(eff > 0)) return setError("연비는 0보다 큰 숫자로 입력하세요");
    if (price !== null && Number.isNaN(price)) return setError("구매가는 숫자로 입력하세요");
    if (f.disp && f.active) return setError("처분일을 넣으면 상태를 '중지'로 바꾸세요");    
    const body: VehicleInput = {
      plate_no: f.plate_no.trim(), model: f.model.trim() || null, fuel_type: f.fuel_type,
      fuel_efficiency: eff, purchase_date: f.pdate || null, purchase_price: price,
      memo: f.memo.trim() || null, active: f.active, vat_deductible: f.vat, disposed_on: f.disp || null,
    };
    run(async () => {
      if (editing === "new") await api.createVehicle(body);
      else if (editing != null) await api.updateVehicle(editing, body);
      setEditing(null);
    });
  }

  function remove(v: Vehicle) {
    if (!window.confirm(`${v.plate_no} 차량을 삭제할까요?\n목록에서 사라지지만 과거 비용·지출 기록은 유지됩니다.`)) return;
    run(() => api.deleteVehicle(v.id));
  }

  return (
    <>
      <Panel title={`차량 ${vehicles.length}대`} right={canAdd && <Button size="sm" variant="primary" onClick={() => open()}>차량 추가</Button>}>
        {error && !editing && <div className="stack"><ErrorBox message={error} /></div>}
        {vehicles.length === 0 ? (
          <div className="muted small">등록된 차량이 없습니다.</div>
        ) : (
          <DataTable columns={["차량번호", "차종", "연료", "부가세", { label: "공인연비", num: true }, "구매일", { label: "구매가", num: true }, "연결된 인력", "상태", ...(canEdit || canDel ? ["관리"] : [])]}>
            {vehicles.map((v) => (
              <tr key={v.id} className={v.active ? undefined : "off"}>
                <td>{v.plate_no}</td>
                <td>{v.model ?? "-"}</td>
                <td>{FUEL_LABEL[v.fuel_type]}</td>
                <td>{v.vat_deductible ? <Chip tone="internal">공제 · 공급가액</Chip> : <Chip>불공제 · 합계</Chip>}</td>
                <td className="num">{v.fuel_efficiency != null ? `${v.fuel_efficiency}${v.fuel_type === "ev" ? "km/kWh" : "km/L"}` : "-"}</td>
                <td>{v.purchase_date ?? "-"}</td>
                <td className="num">{v.purchase_price != null ? won(v.purchase_price) : "-"}</td>
                <td>
                  {v.holders.length ? v.holders.map((h) => h.name).join(", ")
                    : v.manager_ids.length
                      ? <span className="muted">고정 인력 없음 · 오늘 사용 계정 {v.manager_ids.map((id) => mgrName.get(id) ?? `#${id}`).join(", ")}</span>
                      : <span className="muted">미지정</span>}
                  {v.day_users.length > 0 && (
                    <div className="muted small">오늘 {v.day_users.map((u) => `${u.name}(${u.reason_label})`).join(", ")}</div>
                  )}
                </td>
                <td>{v.active ? <Chip tone="ok">사용</Chip> : <Chip>{v.disposed_on ? `처분 ${v.disposed_on}` : "중지"}</Chip>}</td>
                {(canEdit || canDel) && (
                  <td>
                    <div className="row-actions">
                      {canEdit && <Button size="sm" onClick={() => open(v)}>편집</Button>}
                      {canDel && <Button size="sm" variant="danger" disabled={busy} onClick={() => remove(v)}>삭제</Button>}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>

      <Modal
        open={editing != null && (editing === "new" ? canAdd : canEdit)}
        title={editing === "new" ? "차량 추가" : "차량 수정"}
        onClose={() => setEditing(null)}
        footer={
          <>
            <Button onClick={() => setEditing(null)}>취소</Button>
            <Button variant="primary" disabled={busy} onClick={save}>저장</Button>
          </>
        }
      >
        {error && <div className="stack"><ErrorBox message={error} /></div>}
        <div className="form-grid">
          <label className="field">차량번호 *<input className="input" value={f.plate_no} maxLength={20} onChange={(e) => set("plate_no", e.target.value)} placeholder="12가 3456" /></label>
          <label className="field">차종<input className="input" value={f.model} maxLength={100} onChange={(e) => set("model", e.target.value)} placeholder="포터2" /></label>
          <label className="field">연료
            <select className="input" value={f.fuel_type} onChange={(e) => set("fuel_type", e.target.value as FuelType)}>
              {(Object.keys(FUEL_LABEL) as FuelType[]).map((k) => <option key={k} value={k}>{FUEL_LABEL[k]}</option>)}
            </select>
          </label>
          <label className="field">공인연비 ({f.fuel_type === "ev" ? "km/kWh" : "km/L"})<input className="input" inputMode="decimal" value={f.eff} onChange={(e) => set("eff", e.target.value)} placeholder="9.5" /></label>
          <label className="field">구매일<input type="date" className="input" value={f.pdate} onChange={(e) => set("pdate", e.target.value)} /></label>
          <label className="field">구매가(원)<input className="input" inputMode="numeric" value={f.price} onChange={(e) => set("price", e.target.value)} /></label>
          <label className="field">상태
          <select className="input" value={f.active ? "1" : "0"}
              onChange={(e) => setF((p) => ({ ...p, active: e.target.value === "1", disp: e.target.value === "1" ? "" : p.disp }))}>
              <option value="1">사용</option><option value="0">중지</option>
            </select>
          </label>
          {!f.active && (
            <label className="field">처분일 (판매·폐차)
              <input type="date" className="input" value={f.disp} onChange={(e) => set("disp", e.target.value)} />
            </label>
          )}          
          <label className="field">부가세 공제
            <select className="input" value={f.vat ? "1" : "0"} onChange={(e) => set("vat", e.target.value === "1")}>
              <option value="0">불공제 (승용차 등) — 합계를 비용으로</option>
              <option value="1">공제 (화물차·경차·승합 등) — 공급가액을 비용으로</option>
            </select>
          </label>
          <label className="field field-wide">메모<input className="input" value={f.memo} maxLength={500} onChange={(e) => set("memo", e.target.value)} /></label>
        </div>
      </Modal>
    </>
  );
}
