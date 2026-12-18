/* [P8-0b-10] 물류비 산출 상세 — GET /logistics/explain.
 * 금액은 '요약'과 같은 계산(검산 표로 확인). 여기서는 어떻게 나왔는지 · 어디로 배분됐는지 · 무엇이 빠졌는지를 펼친다. */
import { Fragment, useEffect, useState } from "react";
import Panel from "@/components/ui/Panel";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import ErrorBox from "@/components/ui/ErrorBox";
import Spinner from "@/components/ui/Spinner";
import * as api from "@/api/logistics";
import type { CostExplain, CostView, ExplainMonth } from "@/api/logistics";
import { errText } from "@/lib/form";
import { num, won } from "@/lib/format";

type Ex = CostExplain;
const n0 = (v?: number | null) => (v ? num(v) : "-");
const pct = (c: number, r: number) => (r > 0 ? `${Math.round((c * 1000) / r) / 10}%` : "-");
const hm = (min: number) => (min ? `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}` : "-");
const FUT_LABEL: Record<string, string> = { fuel_plan: "유류비 예상 추가" };
api.COST_COLS.forEach(([k, l]) => { FUT_LABEL[k] = l; });
const GROUP_LABEL: Record<string, string> = { oil: "휘발유·경유·LPG", ev: "전기" };
const SUB = { background: "var(--bg-sub, #f7f7f8)", padding: "8px 12px" };

function useOpen() {
  const [s, setS] = useState<Set<string>>(new Set());
  const toggle = (k: string) => setS((p) => {
    const n = new Set(p);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });
  return [s, toggle] as const;
}

function Tog({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <button type="button" aria-expanded={on} onClick={onClick} title={on ? "접기" : "펼치기"}
      style={{ border: 0, background: "none", cursor: "pointer", padding: "0 4px" }}>{on ? "▾" : "▸"}</button>
  );
}

function Checks({ x }: { x: Ex }) {
  const bad = x.checks.filter((c) => c.diff !== 0);
  return (
    <p className="small mt">
      <Chip tone={bad.length ? "caution" : "neutral"}>{bad.length ? `검산 불일치 ${bad.length}건` : "검산 일치"}</Chip>{" "}
      {bad.length
        ? bad.map((c) => `${c.label} 상세 ${won(c.detail)} / 화면 ${won(c.view)}`).join(" · ")
        : `상세 표의 합 = 요약 화면 금액 (${x.checks.map((c) => c.label).join(" · ")})`}
    </p>
  );
}

function Summary({ x }: { x: Ex }) {
  const s = x.summary;
  const revAll = s.rev_actual + s.rev_plan;
  const rows: Array<[string, string, number, number, string]> = [
    ["기록 기준", "오늘까지 입력된 금액 (확정 + 근무 기록 없는 날 예상 인건비 + 마감 전 입력 주유)", s.rec, s.rec, pct(s.rec, s.rev_actual)],
  ];
  if (s.proxy_add) rows.push(["추정 포함", "+ 마감된 달에 주유 기록이 없는 회사 차량 유류비 (회사 충전 시설 등)", s.proxy_add, s.with_proxy, pct(s.with_proxy, s.rev_actual)]);
  if (s.future_cost) rows.push(["예상 포함", "+ 오늘 이후 날짜의 비용 몫 (월급·계약 기준)", s.future_cost, s.rec + s.future_cost, "-"]);
  if (s.plan_add) rows.push(["예상 포함", "+ 유류비 예상 추가 (한 달 예상 − 입력한 주유 기록)", s.plan_add, s.with_plan, pct(s.with_plan, revAll)]);
  return (
    <Panel title="① 금액 흐름 — 기록에서 예상까지" desc="물류비 합계·매출-비용 분석은 항상 '기록 기준'입니다. 추정·예상은 따로 관리하고 보기에서만 더합니다.">
      <DataTable columns={[{ label: "단계" }, { label: "더하는 것" }, { label: "금액", num: true }, { label: "누계", num: true }, { label: "비용률", num: true }]}>
        {rows.map(([st, what, amt, acc, r], i) => (
          <tr key={i}><td><b>{st}</b></td><td className="small">{what}</td><td className="num">{num(amt)}</td><td className="num"><b>{num(acc)}</b></td><td className="num">{r}</td></tr>
        ))}
      </DataTable>
      <p className="small muted">
        순매출 실제 {won(s.rev_actual)}{s.rev_plan ? ` + 남은 영업일 예상 ${won(s.rev_plan)} = 월말 ${won(revAll)}` : ""}
        {s.rev_order ? ` · 참고: 오늘 이후 이미 접수된 주문 ${won(s.rev_order)} (순매출 아님)` : ""}
      </p>
    </Panel>
  );
}

function Flow({ x }: { x: Ex }) {
  return (
    <Panel title="② 항목별 산출 기준" desc="물류비 합계에 들어가는 항목입니다. '예상'은 기록이 들어오면 바뀌는 금액입니다.">
      <DataTable columns={[{ label: "항목" }, { label: "구분" }, { label: "산출식" }, { label: "원천" }, { label: "금액", num: true }, { label: "그중 오늘 이후", num: true }]}>
        {x.flow.map((f) => (
          <tr key={f.key}>
            <td>{f.label}</td>
            <td><Chip tone={f.state === "확정" ? "neutral" : "caution"}>{f.state}</Chip></td>
            <td className="small">{f.formula}</td>
            <td className="small muted">{f.source}</td>
            <td className="num">{n0(f.amount)}</td>
            <td className="num muted">{n0(f.future)}</td>
          </tr>
        ))}
      </DataTable>
    </Panel>
  );
}

function Labor({ x }: { x: Ex }) {
  const [open, toggle] = useOpen();
  return (
    <Panel title="③ 인력별 인건비" desc="▸를 누르면 날짜별 계정·근무 형태·출퇴근 시각을 봅니다. 확정 = 근무 기록·지난 월급 몫, 예상 = 기록 없는 날(계약 시간)·오늘 이후 월급 몫.">
      <DataTable columns={[{ label: "" }, { label: "인력" }, { label: "근무일", num: true }, { label: "기록 없음", num: true }, { label: "동승", num: true },
        { label: "확정", num: true }, { label: "예상", num: true }, { label: "연장 예상", num: true }, { label: "배분된 계정" }]}>
        {x.labor.map((r) => {
          const k = `w${r.worker_id}`;
          return (
            <Fragment key={k}>
              <tr>
                <td><Tog on={open.has(k)} onClick={() => toggle(k)} /></td>
                <td>{r.name}{r.vat_applied && <> <Chip tone="neutral">부가세 적용</Chip></>}</td>
                <td className="num">{r.days}</td>
                <td className="num">{r.missing ? <span className="neg">{r.missing}</span> : "-"}</td>
                <td className="num">{r.ride_along || "-"}</td>
                <td className="num">{n0(r.actual)}</td>
                <td className="num muted">{n0(r.est)}</td>
                <td className="num muted">{n0(r.ot)}</td>
                <td className="small">{r.accounts.map((a) => `${a.account} ${num(a.amount)}`).join(" · ")}</td>
              </tr>
              {open.has(k) && (
                <tr><td colSpan={9} style={SUB}>
                  <DataTable columns={[{ label: "날짜" }, { label: "계정" }, { label: "근무 형태" }, { label: "구분" }, { label: "출근" }, { label: "퇴근" }, { label: "인건비", num: true }, { label: "연장", num: true }]}>
                    {r.items.map((it, i) => (
                      <tr key={i}>
                        <td>{it.date.slice(5)}{it.ride_along && <> <Chip tone="neutral">동승</Chip></>}</td>
                        <td>{it.account}</td><td className="small">{it.kind}</td>
                        <td><Chip tone={it.state === "확정" ? "neutral" : "caution"}>{it.state}</Chip></td>
                        <td>{it.clock_in ?? "-"}</td><td>{it.clock_out ?? "-"}</td>
                        <td className="num">{n0(it.labor)}</td><td className="num muted">{n0(it.ot)}</td>
                      </tr>
                    ))}
                  </DataTable>
                </td></tr>
              )}
            </Fragment>
          );
        })}
      </DataTable>
    </Panel>
  );
}

function formulaText(m: ExplainMonth): string {
  const f = m.formula;
  if (!f) return m.kind.startsWith("기록") ? "주유 기록을 그 차의 운행일 경로 거리 비중으로 날짜 배분" : "-";
  if (f.type === "proxy") {
    const fill = (f.routed_days ?? f.run_days) < f.run_days ? ` (경로 없는 ${f.run_days - (f.routed_days ?? 0)}일 = 하루 평균 ${num(f.avg)}원)` : "";
    return `운행 ${f.run_days}일의 그날 경로 기준 합 = ${num(f.total ?? 0)}원${fill}`;
  }
  return `지금까지 운행 ${f.run_days}일 ${num(f.so_far ?? 0)}원 + 남은 영업일 ${f.fut_days ?? 0}일 × 운행 비율 ${f.rate ?? 0}`
    + `(운행 ${f.run_days}일 ÷ 지난 영업일 ${f.past_open ?? 0}일) × 하루 평균 ${num(f.avg)}원 = 한 달 예상 ${num(f.month_total ?? 0)}원`
    + ` − 입력 기록 ${num(f.rec ?? 0)}원 = 예상 추가 ${num(f.extra ?? 0)}원`;
}

const odd = (r: number | null) => r != null && (r > 3 || r < 1);

function Vehicles({ x }: { x: Ex }) {
  const [open, toggle] = useOpen();
  return (
    <Panel title="④ 차량별 차량비·유류비" desc="경로 기준 = 배송 구간(route_legs) 거리 ÷ 연비·전비 × 단가 (전기차 = 기후에너지환경부 충전기 단가). ▸를 누르면 월별 판정·계산식과 날짜별 배분을 봅니다. '확인' = 주유 기록 ÷ 경로 기준이 1 미만이거나 3 초과 (번호 오입력·미판정 운행 의심).">
      <DataTable columns={[{ label: "" }, { label: "차량" }, { label: "연료" }, { label: "연비·전비" }, { label: "운행일 (경로)", num: true }, { label: "경로 km", num: true },
        { label: "경로 기준", num: true }, { label: "차량비", num: true }, { label: "유류비 기록", num: true }, { label: "판정" }]}>
        {x.vehicles.map((v) => {
          const k = `v${v.vehicle_id}`;
          return (
            <Fragment key={k}>
              <tr>
                <td><Tog on={open.has(k)} onClick={() => toggle(k)} /></td>
                <td>{v.plate}</td><td>{v.fuel_type}</td>
                <td className="small">{v.eff} {v.eff_unit} <span className="muted">({v.eff_src})</span></td>
                <td className="num">{v.run_days} ({v.routed_days})</td>
                <td className="num">{v.route_km.toLocaleString("ko-KR")}</td>
                <td className="num muted">{n0(v.base)}</td>
                <td className="num">{n0(v.vehicle_cost)}</td>
                <td className="num">{n0(v.fuel)}</td>
                <td>{v.months.map((m) => (
                  <span key={m.month}><Chip tone={m.kind.startsWith("추정") || odd(m.rec_ratio) ? "caution" : "neutral"}>{m.month.slice(5)}월 {m.kind}</Chip>{odd(m.rec_ratio) && <> <Chip tone="caution">확인 ×{m.rec_ratio}</Chip></>} </span>
                ))}</td>
              </tr>
              {open.has(k) && (
                <tr><td colSpan={10} style={SUB}>
                  <DataTable columns={[{ label: "월" }, { label: "판정" }, { label: "주유 기록 (건)", num: true }, { label: "경로 기준", num: true }, { label: "기록 ÷ 경로", num: true },
                    { label: "반영 (추정·예상)", num: true }, { label: "보정 참고", num: true }, { label: "계산식" }]}>
                    {v.months.map((m) => (
                      <tr key={m.month}>
                        <td>{m.month}{m.closed ? " (마감)" : ""}</td><td className="small">{m.kind}</td>
                        <td className="num">{n0(m.rec)}{m.rec_n ? ` (${m.rec_n})` : ""}</td>
                        <td className="num">{n0(m.base)}</td>
                        <td className="num">{m.rec_ratio ?? "-"}</td>
                        <td className="num"><b>{n0(m.applied)}</b></td>
                        <td className="num muted">{n0(m.adj_ref)}{m.ratio ? ` (×${m.ratio})` : ""}</td>
                        <td className="small">{formulaText(m)}</td>
                      </tr>
                    ))}
                  </DataTable>
                  <DataTable columns={[{ label: "날짜" }, { label: "운행 계정" }, { label: "경로 km", num: true }, { label: "주행", num: true }, { label: "경로 기준", num: true },
                    { label: "차량비", num: true }, { label: "유류비", num: true }, { label: "비고" }]}>
                    {v.days.map((d) => (
                      <tr key={d.date} className={d.operated ? undefined : "off"}>
                        <td>{d.date.slice(5)}</td><td>{d.accounts.join(", ") || "-"}</td>
                        <td className="num">{d.route_km || "-"}</td><td className="num">{hm(d.route_min)}</td>
                        <td className="num muted">{n0(d.base)}</td><td className="num">{n0(d.vehicle_cost)}</td><td className="num">{n0(d.fuel)}</td>
                        <td className="small muted">{d.moved ? "운행 없음 → 같은 달 운행일로 이동" : d.fuel_kind ?? ""}</td>
                      </tr>
                    ))}
                  </DataTable>
                </td></tr>
              )}
            </Fragment>
          );
        })}
      </DataTable>
    </Panel>
  );
}

function Ratio({ x, plate }: { x: Ex; plate: Record<number, string> }) {
  const [open, toggle] = useOpen();
  const gs = Object.entries(x.fuel_ratio.groups);
  return (
    <Panel title="⑤ 보정 배율 (참고)" desc={x.fuel_ratio.rule}>
      {gs.length === 0 ? <p className="muted small">마감된 달 주유 기록이 없어 배율이 없습니다.</p> : (
        <DataTable columns={[{ label: "" }, { label: "연료" }, { label: "배율", num: true }, { label: "표본", num: true }, { label: "비고" }]}>
          {gs.map(([g, v]) => (
            <Fragment key={g}>
              <tr>
                <td><Tog on={open.has(g)} onClick={() => toggle(g)} /></td>
                <td>{GROUP_LABEL[g] ?? g}</td><td className="num"><b>×{v.ratio}</b></td>
                <td className="num">{v.n}건 · {v.vehicles}대</td>
                <td>{v.vehicles < 2 ? <Chip tone="caution">표본 {v.vehicles}대 — 참고만 (일부만 기록된 달이 섞이면 낮게 나옴)</Chip> : <span className="muted small">기간 {x.fuel_ratio.months.join(", ")}</span>}</td>
              </tr>
              {open.has(g) && (
                <tr><td colSpan={5} style={SUB}>
                  <DataTable columns={[{ label: "차량" }, { label: "월" }, { label: "주유 기록", num: true }, { label: "경로 기준", num: true }, { label: "기록 ÷ 경로", num: true }]}>
                    {v.samples.map((s, i) => (
                      <tr key={i}><td>{plate[s.vehicle_id] ?? `차량 ${s.vehicle_id}`}</td><td>{s.month}</td><td className="num">{num(s.rec)}</td><td className="num">{num(s.base)}</td>
                        <td className="num">{odd(s.ratio) ? <Chip tone="caution">{s.ratio}</Chip> : s.ratio}</td></tr>
                    ))}
                  </DataTable>
                </td></tr>
              )}
            </Fragment>
          ))}
        </DataTable>
      )}
    </Panel>
  );
}

function Plan({ x }: { x: Ex }) {
  const fut = Object.entries(x.plan.future || {}).filter(([, v]) => v);
  const rp: CostView["rev_plan"] = x.plan.rev;
  const basis = rp?.basis || [];
  if (!fut.length && !basis.length) return <Panel title="⑥ 예상 구성"><p className="muted small">이 기간은 모두 지난 날짜라 예상이 없습니다.</p></Panel>;
  return (
    <Panel title="⑥ 예상 구성 (진행 중인 달)" desc="'예상 포함' 보기에서만 더해집니다. 유류비 예상 계산식은 ④ 차량별에서 펼쳐 봅니다.">
      {fut.length > 0 && (
        <DataTable columns={[{ label: "오늘 이후 비용 몫" }, { label: "금액", num: true }]}>
          {fut.map(([k, v]) => <tr key={k}><td>{FUT_LABEL[k] ?? k}</td><td className="num">{num(v)}</td></tr>)}
          <tr className="sum"><td>합계</td><td className="num">{num(fut.reduce((s, [, v]) => s + v, 0))}</td></tr>
        </DataTable>
      )}
      {basis.length > 0 && (
        <DataTable columns={[{ label: "순매출 예상 · 요일" }, { label: "남은 영업일", num: true }, { label: "하루 평균", num: true }, { label: "기준" }, { label: "금액", num: true }]}>
          {basis.map((b) => <tr key={b.wd}><td>{b.wd}</td><td className="num">{b.days}</td><td className="num">{num(b.avg)}</td><td className="small">{b.how}</td><td className="num">{num(b.avg * b.days)}</td></tr>)}
          <tr className="sum"><td>합계</td><td className="num">{basis.reduce((s, b) => s + b.days, 0)}</td><td /><td className="small muted">{rp?.window ? `표본 ${rp.window.join(" ~ ")} 실제 배송 영업일` : ""}</td><td className="num">{num(rp?.total ?? 0)}</td></tr>
        </DataTable>
      )}
    </Panel>
  );
}

function Excluded({ x }: { x: Ex }) {
  const [open, toggle] = useOpen();
  return (
    <Panel title="⑦ 물류비 합계에 들어가지 않은 것 · 계정 미배분" desc="빠진 이유와 금액입니다. ▸를 누르면 해당 날짜·계정을 봅니다.">
      <DataTable columns={[{ label: "" }, { label: "항목" }, { label: "금액", num: true }, { label: "건 · 거리" }, { label: "설명" }]}>
        {x.excluded.map((e) => (
          <Fragment key={e.key}>
            <tr>
              <td>{e.items && e.items.length > 0 ? <Tog on={open.has(e.key)} onClick={() => toggle(e.key)} /> : null}</td>
              <td>{e.label}</td><td className="num">{n0(e.amount)}</td>
              <td className="small">{e.n ? `${e.n}건 · ${(e.km ?? 0).toLocaleString("ko-KR")}km` : e.months?.length ? e.months.join(", ") : "-"}</td>
              <td className="small muted">{e.note}</td>
            </tr>
            {open.has(e.key) && e.items && (
              <tr><td colSpan={5} style={SUB}>
                <DataTable columns={[{ label: "날짜" }, { label: "계정" }, { label: "경로 km", num: true }, { label: "경로 기준", num: true }]}>
                  {e.items.map((it, i) => <tr key={i}><td>{it.date.slice(5)}</td><td>{it.account}</td><td className="num">{it.km}</td><td className="num">{n0(it.base)}</td></tr>)}
                </DataTable>
              </td></tr>
            )}
          </Fragment>
        ))}
      </DataTable>
    </Panel>
  );
}

export default function CostExplainView({ from, to, tick }: { from: string; to: string; tick: number }) {
  const [x, setX] = useState<Ex | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    api.getCostExplain(from, to)
      .then((v) => { if (alive) setX(v); })
      .catch((e) => { if (alive) { setX(null); setError(errText(e)); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [from, to, tick]);
  if (loading) return <Spinner label="산출 상세 계산 중… (3~5초)" />;
  if (error) return <div className="mt"><ErrorBox message={error} /></div>;
  if (!x) return null;
  const plate: Record<number, string> = {};
  x.vehicles.forEach((v) => { plate[v.vehicle_id] = v.plate; });
  return (
    <>
      <p className="small muted mt">산출 상세 · {x.from} ~ {x.to} (오늘 {x.today}) — 금액은 '요약'과 같은 계산입니다. 어떻게 나왔는지, 어디로 배분됐는지, 무엇이 빠졌는지를 펼쳐 봅니다.</p>
      <Checks x={x} />
      <Summary x={x} />
      <Flow x={x} />
      <Labor x={x} />
      <Vehicles x={x} />
      <Ratio x={x} plate={plate} />
      <Plan x={x} />
      <Excluded x={x} />
      {x.notes.length > 0 && <Panel title="참고 칸 안내 (NCP·충전 단가)">{x.notes.map((s, i) => <p key={i} className="small muted">{s}</p>)}</Panel>}
    </>
  );
}
// END CostExplain.tsx
