// 規劃模擬:左側選分析功能 (潮流 what-if / 新增建物 / 短路 / N-1) → 設參數執行 → 中間地圖疊加結果、右側顯示結果。
import { Button, Card, Divider, Empty, Segmented, Input, InputNumber, Select, Slider, Spin, Tag, Tooltip, message } from "antd";
import { useEffect, useMemo, useState } from "react";
import { api, getNetwork, setNetwork } from "../api/client";
import type { BuildingSummary, DashboardSummary, FeederDetail, N1Report, PlanSimulateResult, PowerFlowResult, ScenarioComparison, ScenarioRequest, ShortCircuitParams, ShortCircuitReport, TransformerDetail } from "../api/types";
import { N1ParamsPanel, N1Results, n1Key } from "../components/studies/N1Study";
import { SC_DEFAULTS, ShortCircuitParamsPanel, ShortCircuitResults, scRatioByBuildingId } from "../components/studies/ShortCircuitStudy";
import CampusMapStatic, { type MapMarker } from "../components/CampusMapStatic";
import { useFocus } from "../focus/FocusContext";
import { useActiveScenario } from "../scenario/ActiveScenarioContext";
import { buildingLetter, type Pt, SOURCE_LETTER_BY_NET } from "../lib/campusPositions";
import { appendTransformer, KVA_OPTIONS, LV_OPTIONS, newPlanBuilding, PLAN_COLOR, USAGE_OPTIONS, usePlanBuildings } from "../lib/planBuildings";

type StudyMode = "scenario" | "plan" | "sc" | "n1";
// 左側分析功能選單 (仿商用電力分析軟體);soon = 規劃中,先顯示但不可點
const STUDIES: { key: string; icon: string; label: string; desc: string; soon?: boolean }[] = [
  { key: "scenario", icon: "⚡", label: "潮流分析", desc: "負載 / 容量 / 線長 what-if" },
  { key: "plan", icon: "🏢", label: "新增建物", desc: "規劃建物與變壓器" },
  { key: "sc", icon: "💥", label: "短路分析", desc: "IEC 60909 遮斷容量檢核" },
  { key: "n1", icon: "🔌", label: "N-1 事故", desc: "單一設備故障影響排名" },
  { key: "motor", icon: "🌀", label: "馬達啟動", desc: "冰水主機啟動瞬間的電壓降", soon: true },
  { key: "pf", icon: "🔋", label: "功因改善", desc: "電容最佳位置與容量、功因與無功購電", soon: true },
  { key: "ts", icon: "📈", label: "24 小時潮流", desc: "整天逐時潮流,看哪個時段先過載", soon: true },
];

function markersFrom(result: PowerFlowResult, buildings: BuildingSummary[], net: string): MapMarker[] {
  const tr = new Map(result.transformer_loadings.map((t) => [t.transformer_id, t.load_ratio_percent]));
  const zones = new Map<string, { name: string; ratio: number | null }>();
  for (const b of buildings) {
    const L = buildingLetter(b.id);
    if (!zones.has(L)) zones.set(L, { name: b.name.replace(/\s*\(.*\)/, ""), ratio: null });
    const r = tr.get(b.transformer_name);
    if (r != null) { const z = zones.get(L)!; z.ratio = Math.max(z.ratio ?? 0, r); }
  }
  const zoneList = [...zones.entries()].map(([letter, z]) => ({ letter, name: z.name, ratio: z.ratio }));
  // 受電站:北 X 非建物需另加;南 H1 本身即建物(已在清單)。
  const srcLetter = SOURCE_LETTER_BY_NET[net];
  const needSrc = srcLetter && !zoneList.some((m) => m.letter === srcLetter);
  return [...(needSrc ? [{ letter: srcLetter, name: `受電站(${srcLetter}棟)`, ratio: null }] : []), ...zoneList];
}

function CompareRow({ label, before, after, unit, worseWhenUp = true }: { label: string; before: number; after: number; unit?: string; worseWhenUp?: boolean }) {
  const worse = worseWhenUp ? after > before : after < before;
  const color = after === before ? "#888" : worse ? "#cf1322" : "#3f8600";
  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr auto 16px auto", gap: 6, alignItems: "center", padding: "3px 0", fontSize: 13 }}>
      <span style={{ color: "#666" }}>{label}</span>
      <span style={{ color: "#999" }}>{before}{unit}</span>
      <span style={{ color }}>→</span>
      <b style={{ color }}>{after}{unit}</b>
    </div>
  );
}

export default function Scenario() {
  const { focus } = useFocus();
  const { setScenario } = useActiveScenario();
  const [base, setBase] = useState<DashboardSummary>();
  const [basePf, setBasePf] = useState<PowerFlowResult>();
  const [buildings, setBuildings] = useState<BuildingSummary[]>([]);
  const [trafos, setTrafos] = useState<TransformerDetail[]>([]);
  const [feeders, setFeeders] = useState<FeederDetail[]>([]);

  const [total, setTotal] = useState<number>(0);
  const [zone, setZone] = useState<string>();
  const [zoneKw, setZoneKw] = useState<number | null>(null);
  const [tr, setTr] = useState<string>();
  const [trKva, setTrKva] = useState<number | null>(null);
  const [fd, setFd] = useState<string>();
  const [fdM, setFdM] = useState<number | null>(null);

  // 分散式電源 (what-if,接在變壓器二次側):單一時刻只看功率 → 一個帶正負號的 kW
  // 正 = 發電 / 放電 (太陽能、儲能放電),負 = 充電 (多用電);太陽能與儲能的差別 (日照、電量) 待 24 小時潮流
  const [ders, setDers] = useState<{ id: number; trafo: string; kw: number }[]>([]);
  const [derTrafo, setDerTrafo] = useState<string>();
  const [derKw, setDerKw] = useState<number | null>(100);
  const [pfTab, setPfTab] = useState<"load" | "trafo" | "feeder" | "der">("load");
  const [baseTs, setBaseTs] = useState<string>();

  const [cmp, setCmp] = useState<ScenarioComparison | null>(null);
  const [running, setRunning] = useState(false);

  const [networks, setNetworks] = useState<{ id: string; name: string }[]>([]);   // 可切換電網 (南/北)
  const [currentNet, setCurrentNet] = useState(getNetwork());                       // 當前電網 (state → 切換重抓重繪,不刷頁)
  useEffect(() => { api.networks().then(setNetworks).catch(() => undefined); }, []);

  // 規劃建物(what-if 新增建物;此版純前端 localStorage,尚未接潮流)
  const [mode, setMode] = useState<StudyMode>("scenario");
  // 短路分析 / N-1:結果依電網各自保留,切換電網時清空
  const [scParams, setScParams] = useState<ShortCircuitParams>(SC_DEFAULTS);
  const [scRes, setScRes] = useState<ShortCircuitReport | null>(null);
  const [scSel, setScSel] = useState<string | null>(null);
  const [n1Res, setN1Res] = useState<N1Report | null>(null);
  const [n1Sel, setN1Sel] = useState<string | null>(null);
  const { items: plans, add: addPlan, update: updatePlan, remove: removePlan } = usePlanBuildings(currentNet);
  const [placing, setPlacing] = useState(false);
  const [selPlan, setSelPlan] = useState<string | null>(null);
  const [planCmp, setPlanCmp] = useState<PlanSimulateResult | null>(null);   // 加入模擬結果
  const sel = useMemo(() => plans.find((p) => p.id === selPlan) ?? null, [plans, selPlan]);

  // VCB 下拉:由饋線清單去重(此版只存代號,不驗證連接合法性)
  const vcbOptions = useMemo(() => {
    const m = new Map<string, string>();
    for (const f of feeders) m.set(f.vcb_id, f.vcb_name);
    return [...m].map(([value, label]) => ({ value, label }));
  }, [feeders]);

  const placePlan = (at: Pt) => {
    const b = newPlanBuilding(at, plans);
    addPlan(b);
    setSelPlan(b.id);
    setPlacing(false);
    setPlanCmp(null);   // 新增建物 → 舊模擬結果作廢
  };

  // 選一棟來編輯 → 收起模擬結果(避免顯示過期數字)
  const editPlan = (id: string) => { setSelPlan(id); setPlacing(false); setPlanCmp(null); };

  // 加入模擬:把所有規劃建物疊入模型跑潮流 + 護欄
  const runPlan = () => {
    if (!plans.length) return;
    setRunning(true);
    api.planSimulate({
      buildings: plans.map((p) => ({
        id: p.id, name: p.name, cable_length_m: p.cableLength_m, cross_section_mm2: null,
        transformers: p.transformers.map((t) => ({ capacity_kva: t.capacity_kva, lv_voltage: t.lv_voltage, load_kw: t.load_kw, pf: t.pf })),
      })),
    }).then((r) => { setPlanCmp(r); setSelPlan(null); setScenario(r.scenario, "whatif", currentNet, "新增建物"); })
      .catch((e) => message.error(String(e.message ?? e))).finally(() => setRunning(false));
  };

  // Esc 取消放置模式
  useEffect(() => {
    if (!placing) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setPlacing(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [placing]);

  // 切換電網 (含首載) → 重抓該網 base 資料;先清掉上一網的模擬結果/情境/手動 what-if 選擇,避免殘留。
  useEffect(() => {
    setCmp(null); setScenario(null);
    setZone(undefined); setZoneKw(null); setTr(undefined); setTrKva(null); setFd(undefined); setFdM(null);
    setSelPlan(null); setPlacing(false); setPlanCmp(null);
    setScRes(null); setScSel(null); setN1Res(null); setN1Sel(null);
    setDers([]); setDerTrafo(undefined); setBaseTs(undefined);
    api.metersOf(currentNet).then((r) => setBaseTs(r.base_timestamp)).catch(() => undefined);
    Promise.all([api.dashboard(), api.powerflow(), api.buildings(), api.transformers(), api.feeders()])
      .then(([d, p, b, t, f]) => { setBase(d); setBasePf(p); setBuildings(b); setTrafos(t); setFeeders(f); setTotal(d.total_load_kw); })
      .catch((e) => message.error(String(e.message ?? e)));
  }, [currentNet]);   // eslint-disable-line react-hooks/exhaustive-deps

  // 區域彙總(棟別 → 該區所有負載 + 現況總和)
  const zones = useMemo(() => {
    const m = new Map<string, { letter: string; name: string; loads: { id: string; kw: number }[]; total: number }>();
    for (const b of buildings) {
      const L = buildingLetter(b.id);
      if (!m.has(L)) m.set(L, { letter: L, name: b.name.replace(/\s*\(.*\)/, ""), loads: [], total: 0 });
      const z = m.get(L)!; z.loads.push({ id: b.id, kw: b.estimated_load_kw }); z.total += b.estimated_load_kw;
    }
    return m;
  }, [buildings]);

  // 從焦點帶入
  useEffect(() => {
    if (!focus || !buildings.length) return;
    if (focus.kind === "building") { const L = buildingLetter(focus.id); setZone(L); setZoneKw(zones.get(L)?.total ?? null); }
    else if (focus.kind === "transformer") { setTr(focus.id); setTrKva(trafos.find((t) => t.id === focus.id)?.capacity_kva ?? null); }
  }, [focus, buildings, trafos, zones]);

  const run = () => {
    if (!base) return;
    const req: ScenarioRequest = {};
    if (total && Math.round(total) !== Math.round(base.total_load_kw)) req.total_load_kw = Math.round(total);
    if (zone && zoneKw != null) {
      const z = zones.get(zone);
      if (z) req.building_loads = z.total > 0
        ? z.loads.map((l) => ({ building_id: l.id, load_kw: Math.round((zoneKw * l.kw / z.total) * 10) / 10 }))
        : z.loads.map((l) => ({ building_id: l.id, load_kw: Math.round((zoneKw / z.loads.length) * 10) / 10 }));
    }
    if (tr && trKva != null) req.transformer_capacities = { [tr]: trKva };
    if (fd && fdM != null) req.feeder_lengths = { [fd]: fdM };
    if (ders.length) req.ders = ders.map((d) => ({ kind: d.kw >= 0 ? "pv" : "ess", transformer_id: d.trafo, p_kw: d.kw }));
    setRunning(true);
    api.runScenario(req).then((c) => { setCmp(c); setScenario(c.scenario, "whatif", currentNet, "情境模擬"); }).catch((e) => message.error(String(e.message ?? e))).finally(() => setRunning(false));
  };
  const reset = () => { setTotal(base?.total_load_kw ?? 0); setZone(undefined); setZoneKw(null); setTr(undefined); setTrKva(null); setFd(undefined); setFdM(null); setDers([]); setCmp(null); setScenario(null); };

  const shown = cmp ? cmp.scenario : basePf;
  const mapResult = mode === "plan" && planCmp ? planCmp.scenario : mode === "scenario" ? shown : basePf;   // 加入模擬後,既有建物依新潮流重新上色
  const pfMarkers = useMemo(() => (mapResult ? markersFrom(mapResult, buildings, currentNet) : []), [mapResult, buildings, currentNet]);
  // 短路:每棟上色 = 該棟低壓主斷路器遮斷容量使用率 (沿用負載率色階:≥100% 紅)
  const markers = useMemo(() => {
    if (mode !== "sc" || !scRes) return pfMarkers;
    const byId = scRatioByBuildingId(scRes);
    const byLetter = new Map<string, number>();
    for (const b of buildings) { const v = byId.get(b.id); if (v != null) { const L = buildingLetter(b.id); byLetter.set(L, Math.max(byLetter.get(L) ?? 0, v)); } }
    return pfMarkers.map((m) => ({ ...m, ratio: byLetter.get(m.letter) ?? null }));
  }, [mode, scRes, pfMarkers, buildings]);
  // 短路選取母線 → 聚焦該棟;N-1 選取 → 停電範圍紅色亮起
  const scFocus = useMemo(() => {
    const r = scRes?.rows.find((x) => x.bus === scSel);
    return r?.buildings[0] ? buildingLetter(r.buildings[0]) : null;
  }, [scRes, scSel]);
  const n1Outage = useMemo(() => {
    const r = n1Res?.rows.find((x) => n1Key(x) === n1Sel);
    if (!r) return undefined;
    const names = new Set(r.buildings);
    return new Set(buildings.filter((b) => names.has(b.name)).map((b) => buildingLetter(b.id)));
  }, [n1Res, n1Sel, buildings]);
  const runSc = () => {
    setRunning(true); setScSel(null);
    api.shortCircuit(scParams).then(setScRes).catch((e) => message.error(String(e.message ?? e))).finally(() => setRunning(false));
  };
  const runN1 = () => {
    setRunning(true); setN1Sel(null);
    api.contingency().then(setN1Res).catch((e) => message.error(String(e.message ?? e))).finally(() => setRunning(false));
  };
  const netName = (networks.find((n) => n.id === currentNet)?.name) ?? (currentNet === "south" ? "南電錶" : "北電錶");
  const study = STUDIES.find((x) => x.key === mode)!;
  // 加入模擬後:規劃建物 id→負載率,交給地圖以熱力色階替鬼影上色
  const planRatios = useMemo(() => {
    if (!planCmp) return undefined;
    return Object.fromEntries(planCmp.building_loadings.map((b) => [b.id, b.load_ratio_percent]));
  }, [planCmp]);
  const switchNet = (id: string) => { if (id !== currentNet) { setNetwork(id); setCurrentNet(id); } };
  const netList = networks.length ? networks : [{ id: "north", name: "北電錶" }, { id: "south", name: "南電錶" }];
  const newOverload = useMemo(() => {
    if (!cmp) return [];
    const baseR = new Map(cmp.base.transformer_loadings.map((t) => [t.transformer_id, t.load_ratio_percent]));
    return cmp.scenario.transformer_loadings.filter((t) => t.load_ratio_percent > 100)
      .map((t) => ({ name: t.transformer_name, before: baseR.get(t.transformer_id) ?? 0, after: t.load_ratio_percent }));
  }, [cmp]);

  if (!base || !basePf) return <Spin size="large" style={{ display: "block", marginTop: 120 }} />;

  return (
    <div className="cmd-stagger" style={{ height: "100%", display: "grid", gridTemplateColumns: "300px 1fr 320px", gridTemplateRows: "minmax(0, 1fr)", gap: 10 }}>
      {/* 左:情境設定 */}
      <Card size="small" title={<span className="cmd-accentbar">分析功能</span>} style={{ height: "100%", display: "flex", flexDirection: "column" }} styles={{ body: { flex: 1, minHeight: 0, overflow: "auto", display: "flex", flexDirection: "column" } }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 4 }}>
          {STUDIES.filter((x) => !x.soon).map((x) => {
            const on = x.key === mode;
            return (
              <Tooltip key={x.key} title={x.desc} mouseEnterDelay={0.5}>
                <div onClick={() => setMode(x.key as StudyMode)}
                  style={{ padding: "4px 6px", borderRadius: 6, cursor: "pointer", fontSize: 12.5, fontWeight: 700, whiteSpace: "nowrap",
                    border: `1px solid ${on ? "#1677ff" : "#e8e8e8"}`, background: on ? "#e6f4ff" : "#fff", color: on ? "#1677ff" : "#333" }}>
                  {x.icon} {x.label}
                </div>
              </Tooltip>
            );
          })}
        </div>
        <Tooltip title={STUDIES.filter((x) => x.soon).map((x) => `${x.label}:${x.desc}`).join("\n")}>
          <div style={{ fontSize: 11, color: "#aaa", margin: "4px 2px 0" }}>規劃中:{STUDIES.filter((x) => x.soon).map((x) => x.label).join("、")}</div>
        </Tooltip>
        <Divider style={{ margin: "6px 0" }} orientation="left" plain>{study.icon} {study.label}</Divider>

        {mode === "sc" && <ShortCircuitParamsPanel value={scParams} onChange={setScParams} onRun={runSc} running={running} />}
        {mode === "n1" && <N1ParamsPanel onRun={runN1} running={running} />}

        {mode === "plan" && (
          <>
            <Button type={placing ? "default" : "primary"} block onClick={() => setPlacing((p) => !p)}>
              {placing ? "點地圖空白處放置…(Esc 取消)" : "＋ 在地圖上新增建物"}
            </Button>
            <div style={{ color: "#999", fontSize: 11.5, lineHeight: 1.6, margin: "6px 0 2px" }}>
              到中間地圖點一下放一棟規劃建物,再點它、於右側填電氣規格。可拖曳移動位置。
            </div>
            <Divider style={{ margin: "8px 0" }} orientation="left" plain>規劃建物({plans.length})</Divider>
            {plans.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="尚無規劃建物" style={{ margin: "20px 0" }} />
            ) : (
              plans.map((p) => (
                <div key={p.id} onClick={() => editPlan(p.id)}
                  style={{ display: "flex", alignItems: "center", gap: 6, padding: "6px 8px", marginBottom: 4, cursor: "pointer",
                    borderRadius: 6, border: `1px solid ${p.id === selPlan ? PLAN_COLOR : "#eee"}`,
                    background: p.id === selPlan ? `${PLAN_COLOR}12` : "#fafafa" }}>
                  <span style={{ width: 8, height: 8, borderRadius: 2, background: PLAN_COLOR, flex: "0 0 auto" }} />
                  <span style={{ flex: 1, fontSize: 13, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{p.name}</span>
                  <span style={{ fontSize: 11, color: "#999" }}>
                    {p.vcb ? (vcbOptions.find((o) => o.value === p.vcb)?.label ?? p.vcb) : "未接"}｜{p.transformers.length}台
                  </span>
                  <Button size="small" type="text" danger onClick={(e) => { e.stopPropagation(); removePlan(p.id); setPlanCmp(null); if (selPlan === p.id) setSelPlan(null); }}>刪</Button>
                </div>
              ))
            )}
            <Button type="primary" block loading={running} disabled={!plans.length} onClick={runPlan} style={{ marginTop: 12 }}>
              🔌 加入模擬（{plans.length} 棟)
            </Button>
            <div style={{ color: "#999", fontSize: 11, lineHeight: 1.6, marginTop: 4 }}>
              每棟自受電匯流排新拉一路獨立饋線,疊入模型跑潮流,並檢查變壓器/電纜是否過載。
            </div>
          </>
        )}

        {mode === "scenario" && (() => {
          const trafoOpts = trafos.map((t) => ({ value: t.id, label: `${t.name}（${t.capacity_kva}kVA）` }));
          const trName = (id: string) => trafos.find((t) => t.id === id)?.name ?? id;
          const chips: { key: string; text: string; tab: typeof pfTab; clear: () => void }[] = [];
          if (Math.round(total) !== Math.round(base.total_load_kw)) chips.push({ key: "tot", text: `總負載 ${Math.round(total)} kW`, tab: "load", clear: () => setTotal(base.total_load_kw) });
          if (zone && zoneKw != null) chips.push({ key: "zone", text: `${zone}棟 ${Math.round(zoneKw)} kW`, tab: "load", clear: () => { setZone(undefined); setZoneKw(null); } });
          if (tr && trKva != null) chips.push({ key: "tr", text: `${trName(tr)} ${trKva} kVA`, tab: "trafo", clear: () => { setTr(undefined); setTrKva(null); } });
          if (fd && fdM != null) chips.push({ key: "fd", text: `${feeders.find((f) => f.id === fd)?.name ?? fd} ${Math.round(fdM)} m`, tab: "feeder", clear: () => { setFd(undefined); setFdM(null); } });
          for (const d of ders) chips.push({ key: `d${d.id}`, text: `${d.kw > 0 ? "+" : ""}${d.kw} kW @${trName(d.trafo)}`, tab: "der", clear: () => setDers((x) => x.filter((y) => y.id !== d.id)) });
          const lbl = { color: "#888", fontSize: 12, margin: "6px 0 2px" } as const;
          return (
            <div style={{ display: "flex", flexDirection: "column", gap: 6, flex: 1, minHeight: 0 }}>
              <div style={{ color: "#999", fontSize: 11.5, lineHeight: 1.5 }}>
                以平台基準 <b style={{ color: "#555" }}>{baseTs ?? "實測尖峰"}</b> 為起點調整後重算潮流(單一時刻)。
              </div>
              {/* 基準現況:調整前的起點數值 (與右側「修改前」一致) */}
              {base && (
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 4 }}>
                  {[
                    ["總負載", `${Math.round(base.total_load_kw).toLocaleString()} kW`],
                    ["台電購電", `${Math.round(base.grid_import_kw).toLocaleString()} kW`],
                    ["最低電壓", `${base.min_voltage_pu.toFixed(4)} pu`],
                    ["最大變壓器", `${base.max_transformer_load_ratio_percent.toFixed(1)} %`],
                  ].map(([k, v]) => (
                    <div key={k} style={{ background: "#f7f9fc", border: "1px solid #eef1f5", borderRadius: 6, padding: "3px 8px" }}>
                      <div style={{ fontSize: 10.5, color: "#999" }}>{k}</div>
                      <div style={{ fontSize: 13, fontWeight: 700, color: "#333", fontVariantNumeric: "tabular-nums" }}>{v}</div>
                    </div>
                  ))}
                </div>
              )}
              <Segmented block size="small" value={pfTab} onChange={(v) => setPfTab(v as typeof pfTab)}
                options={[{ label: "負載", value: "load" }, { label: "變壓器", value: "trafo" }, { label: "饋線", value: "feeder" }, { label: "電源", value: "der" }]} />
              <div>
                {pfTab === "load" && (<>
                  <div style={lbl}>總負載</div>
                  <InputNumber size="small" style={{ width: "100%" }} addonAfter="kW" value={Math.round(total)} onChange={(v) => setTotal(v ?? 0)} />
                  <Slider min={base.total_load_kw ? 500 / base.total_load_kw : 0.1} max={3} step={0.05} value={base.total_load_kw ? total / base.total_load_kw : 1} style={{ margin: "2px 4px 16px" }}
                    onChange={(f) => setTotal(Math.round(base.total_load_kw * f))} marks={{ 1: "現況", 2: "×2", 3: "×3" }} tooltip={{ formatter: (f) => `×${f?.toFixed(2)}` }} />
                  <div style={lbl}>單區負載</div>
                  <Select size="small" style={{ width: "100%", marginBottom: 4 }} placeholder="選區域(棟)" allowClear showSearch optionFilterProp="label"
                    value={zone} onChange={(v) => { setZone(v); setZoneKw(v ? (zones.get(v)?.total ?? null) : null); }}
                    options={[...zones.values()].map((z) => ({ value: z.letter, label: `${z.name}（${z.letter}棟,${z.loads.length}台）` }))} />
                  <InputNumber size="small" style={{ width: "100%" }} addonAfter="kW" min={0} value={zoneKw} onChange={setZoneKw} disabled={!zone} placeholder="區域總負載 kW" />
                </>)}
                {pfTab === "trafo" && (<>
                  <div style={lbl}>變壓器容量</div>
                  <Select size="small" style={{ width: "100%", marginBottom: 4 }} placeholder="選變壓器" allowClear showSearch optionFilterProp="label"
                    value={tr} onChange={(v) => { setTr(v); setTrKva(trafos.find((t) => t.id === v)?.capacity_kva ?? null); }} options={trafoOpts} />
                  <InputNumber size="small" style={{ width: "100%" }} addonAfter="kVA" min={0} value={trKva} onChange={setTrKva} disabled={!tr} placeholder="容量 kVA" />
                </>)}
                {pfTab === "feeder" && (<>
                  <div style={lbl}>饋線長度</div>
                  <Select size="small" style={{ width: "100%", marginBottom: 4 }} placeholder="選饋線" allowClear showSearch optionFilterProp="label"
                    value={fd} onChange={(v) => { setFd(v); setFdM(feeders.find((f) => f.id === v)?.length_m ?? null); }}
                    options={feeders.map((f) => ({ value: f.id, label: `${f.name}（${f.length_m.toFixed(0)}m）` }))} />
                  <InputNumber size="small" style={{ width: "100%" }} addonAfter="m" min={0} value={fdM} onChange={setFdM} disabled={!fd} placeholder="長度 m" />
                </>)}
                {pfTab === "der" && (<>
                  <div style={lbl}>位置(變壓器二次側)<span style={{ color: "#bbb" }}> · 或點地圖建物</span></div>
                  <Select size="small" style={{ width: "100%", marginBottom: 4 }} placeholder="選變壓器" showSearch optionFilterProp="label"
                    value={derTrafo} onChange={setDerTrafo} options={trafoOpts} />
                  <div style={{ display: "flex", gap: 6 }}>
                    <InputNumber size="small" style={{ flex: 1 }} addonAfter="kW" min={-5000} max={5000} value={derKw} onChange={setDerKw} placeholder="功率 kW" />
                    <Button size="small" disabled={!derTrafo || !derKw}
                      onClick={() => { setDers((x) => [...x, { id: Date.now(), trafo: derTrafo!, kw: derKw! }]); }}>加入</Button>
                  </div>
                  <div style={{ color: "#aaa", fontSize: 11, lineHeight: 1.5, marginTop: 4 }}>
                    <b>正</b> = 發電 / 放電(太陽能、儲能放電),<b>負</b> = 充電(多用電)。
                    單一時刻只看功率;太陽能與儲能的差別(日照、電量)待 24 小時潮流。
                  </div>
                </>)}
              </div>
              {/* 待執行變更:填滿剩餘高度,按鈕固定在底部 (版面不留白、不捲動) */}
              <div style={{ flex: 1, minHeight: 60, border: "1px dashed #d9e2ee", borderRadius: 6, padding: "4px 8px", background: "#fbfcfe", overflow: "auto" }}>
                <div style={{ fontSize: 11.5, color: "#888", marginBottom: 4 }}>待執行變更({chips.length})</div>
                {chips.length === 0
                  ? <div style={{ fontSize: 11.5, color: "#bbb", lineHeight: 1.6 }}>尚未設定任何變更。於上方分頁設定後加入,此處可點標籤回到該分頁、按 × 移除。</div>
                  : <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                      {chips.map((c) => <Tag key={c.key} closable onClose={(e) => { e.preventDefault(); c.clear(); }} onClick={() => setPfTab(c.tab)}
                        color={c.tab === "der" ? "gold" : "blue"} style={{ margin: 0, cursor: "pointer", fontSize: 11.5 }}>{c.text}</Tag>)}
                    </div>}
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <Button type="primary" block loading={running} onClick={run}>執行模擬</Button>
                <Button onClick={reset}>重設</Button>
              </div>
            </div>
          );
        })()}
      </Card>

      {/* 中:地圖(過載標紅) */}
      <Card size="small" style={{ height: "100%" }}
        title={
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {mode === "sc" ? (scRes ? "低壓主斷路器 遮斷容量使用率" : "短路分析(尚未執行)")
              : mode === "n1" ? (n1Sel ? "停電範圍" : "N-1 事故掃描")
              : mode === "plan" ? (planCmp ? "加入規劃建物後負載分布" : "現況負載分布")
              : cmp ? "模擬後負載分布" : "現況負載分布"}
            {/* 電網切換 (南/北),與地圖頁一致;南電錶模型開發中就近標示 */}
            {netList.map((n) => (
              <Tag key={n.id} color={n.id === currentNet ? "geekblue" : "default"} style={{ cursor: "pointer", opacity: n.id === currentNet ? 1 : 0.7, fontWeight: 700 }}
                title={n.id === currentNet ? "目前檢視的電網" : `切換到${n.name}系統`}
                onClick={() => switchNet(n.id)}>
                {n.name}
              </Tag>
            ))}
          </span>
        }
        styles={{ body: { padding: 8, height: "calc(100% - 39px)", display: "flex", flexDirection: "column" } }}
        extra={
          mode === "n1" ? <span style={{ fontSize: 12, color: "#999" }}>點右側清單 → 紅色為停電建物</span> :
          mode === "sc" ? <span style={{ fontSize: 12, color: "#999" }}><Tag color="#52c41a">&lt;50%</Tag><Tag color="#fadb14">50–80%</Tag><Tag color="#fa8c16">80–100%</Tag><Tag color="#ff4d4f">不足 &gt;100%</Tag></span> :
          <span style={{ fontSize: 12, color: "#999" }}>
            <Tag color="#52c41a">正常</Tag><Tag color="#fadb14">中載</Tag><Tag color="#fa8c16">吃緊</Tag><Tag color="#ff4d4f">過載&gt;100%</Tag>
          </span>
        }>
        <div style={{ flex: 1, minHeight: 0, display: "flex", justifyContent: "center" }}>
          {shown && <CampusMapStatic markers={markers} fitHeight hideLegend
            highlight={mode === "n1" ? n1Outage : undefined} outage={mode === "n1" && !!n1Outage}
            focusLetter={mode === "sc" ? scFocus : undefined}
            planBuildings={plans}
            placingPlan={mode === "plan" && placing}
            selectedPlanId={selPlan}
            onPlacePlan={mode === "plan" ? placePlan : undefined}
            onSelectPlan={mode === "plan" ? (id) => editPlan(id) : undefined}
            onSelect={mode === "scenario" && pfTab === "der" ? (L) => {
              const t = buildings.find((b) => buildingLetter(b.id) === L)?.transformer_name;
              if (t) setDerTrafo(t);
            } : undefined}
            onMovePlan={mode === "plan" ? (id, poly) => updatePlan(id, { poly }) : undefined}
            planRatios={mode === "plan" ? planRatios : undefined} />}
        </div>
      </Card>

      {/* 右:規劃建物規格編輯 / 前後對比 */}
      <Card size="small" title={<span className="cmd-accentbar">{mode === "plan" ? "建物規格" : mode === "sc" ? "短路電流" : mode === "n1" ? "事故影響排名" : "修改前 / 後對比"}</span>} style={{ height: "100%", display: "flex", flexDirection: "column" }} styles={{ body: { flex: 1, minHeight: 0, overflow: "auto" } }}>
        {mode === "sc" ? (scRes ? <ShortCircuitResults data={scRes} netName={netName} selected={scSel} onSelect={setScSel} /> : <Empty description="設定左側參數後按「執行短路分析」" style={{ paddingTop: 50 }} />)
        : mode === "n1" ? (n1Res ? <N1Results data={n1Res} netName={netName} selected={n1Sel} onSelect={setN1Sel} /> : <Empty description="按左側「執行 N-1 掃描」" style={{ paddingTop: 50 }} />)
        : mode === "plan" ? (
          planCmp ? (
            <div style={{ fontSize: 13 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <b style={{ color: PLAN_COLOR }}>加入 {plans.length} 棟後</b>
                <Button size="small" onClick={() => setPlanCmp(null)}>繼續編輯</Button>
              </div>
              <CompareRow label="總負載" before={planCmp.base.total_load_kw} after={planCmp.scenario.total_load_kw} unit="kW" />
              <CompareRow label="系統損耗" before={planCmp.base.system_loss_kw} after={planCmp.scenario.system_loss_kw} unit="kW" />
              <CompareRow label="最低電壓" before={planCmp.base.min_voltage_pu} after={planCmp.scenario.min_voltage_pu} unit="pu" worseWhenUp={false} />
              <CompareRow label="最大變壓器" before={planCmp.base.max_transformer_load_ratio_percent} after={planCmp.scenario.max_transformer_load_ratio_percent} unit="%" />
              <CompareRow label="最大饋線" before={planCmp.base.max_feeder_load_ratio_percent} after={planCmp.scenario.max_feeder_load_ratio_percent} unit="%" />

              <Divider style={{ margin: "10px 0" }}>額定護欄（{planCmp.warnings.length}）</Divider>
              {planCmp.warnings.length === 0
                ? <div style={{ color: "#3f8600" }}>✓ 新增建物未造成過載或低壓</div>
                : planCmp.warnings.map((w, i) => (
                    <div key={i} style={{ color: w.startsWith("⚠") ? "#cf1322" : "#d46b08", padding: "2px 0", lineHeight: 1.5 }}>{w}</div>
                  ))}

              <Divider style={{ margin: "10px 0" }} orientation="left" plain>新增建物</Divider>
              {planCmp.building_loadings.map((b) => (
                <div key={b.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "2px 0" }}>
                  <span style={{ fontWeight: 600 }}>{b.name}</span>
                  <span style={{ display: "inline-flex", gap: 10 }}>
                    <span title="最大變壓器負載率" style={{ color: b.load_ratio_percent > 100 ? "#cf1322" : b.load_ratio_percent > 90 ? "#d46b08" : "#3f8600" }}>{b.load_ratio_percent.toFixed(0)}%</span>
                    <span title="最低低壓母線電壓" style={{ color: b.voltage_pu < 0.95 ? "#cf1322" : "#666" }}>{b.voltage_pu.toFixed(3)} pu</span>
                  </span>
                </div>
              ))}

              <Divider style={{ margin: "10px 0" }} orientation="left" plain>新增變壓器</Divider>
              {planCmp.added_transformers.map((t) => (
                <div key={t.transformer_id} style={{ display: "flex", justifyContent: "space-between", padding: "2px 0" }}>
                  <span>{t.transformer_name}（{t.capacity_kva}kVA）</span>
                  <span style={{ color: t.load_ratio_percent > 100 ? "#cf1322" : t.load_ratio_percent > 90 ? "#d46b08" : "#3f8600" }}>{t.load_ratio_percent.toFixed(0)}%</span>
                </div>
              ))}
              {planCmp.added_feeders.map((f) => (
                <div key={f.feeder_id} style={{ display: "flex", justifyContent: "space-between", padding: "2px 0", color: "#888" }}>
                  <span>{f.feeder_name}</span>
                  <span>{f.load_ratio_percent.toFixed(0)}%</span>
                </div>
              ))}
            </div>
          ) : !sel ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="點地圖上的規劃建物來編輯" style={{ paddingTop: 50 }} /> : (
            <div style={{ fontSize: 13 }}>
              <div style={{ color: "#888", marginBottom: 2 }}>名稱</div>
              <Input size="small" value={sel.name} onChange={(e) => updatePlan(sel.id, { name: e.target.value })} style={{ marginBottom: 8 }} />

              <div style={{ color: "#888", marginBottom: 2 }}>用途</div>
              <Select size="small" style={{ width: "100%", marginBottom: 8 }} value={sel.usage}
                onChange={(v) => updatePlan(sel.id, { usage: v })}
                options={USAGE_OPTIONS.map((u) => ({ value: u.value, label: `${u.label}（密度 ${u.density}）` }))} />

              <div style={{ color: "#888", marginBottom: 2 }}>接哪個 VCB</div>
              <Select size="small" style={{ width: "100%", marginBottom: 8 }} placeholder="選 VCB" allowClear showSearch optionFilterProp="label"
                value={sel.vcb ?? undefined} onChange={(v) => updatePlan(sel.id, { vcb: v ?? null })} options={vcbOptions} />

              <div style={{ color: "#888", marginBottom: 2 }}>電纜長度(饋線 tap → 本站)</div>
              <InputNumber size="small" style={{ width: "100%", marginBottom: 8 }} addonAfter="m" min={0}
                value={sel.cableLength_m} onChange={(v) => updatePlan(sel.id, { cableLength_m: v ?? 0 })} />

              <Divider style={{ margin: "8px 0" }} orientation="left" plain>變壓器（{sel.transformers.length}）</Divider>
              {sel.transformers.map((t, i) => (
                <div key={t.id} style={{ border: "1px solid #eee", borderRadius: 6, padding: 8, marginBottom: 6, background: "#fafafa" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                    <b style={{ color: PLAN_COLOR }}>TR{i + 1}</b>
                    <Button size="small" type="text" danger disabled={sel.transformers.length <= 1}
                      onClick={() => updatePlan(sel.id, { transformers: sel.transformers.filter((_, j) => j !== i) })}>移除</Button>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
                    <Select size="small" value={t.capacity_kva} onChange={(v) => updatePlan(sel.id, { transformers: sel.transformers.map((x, j) => j === i ? { ...x, capacity_kva: v } : x) })}
                      options={KVA_OPTIONS.map((k) => ({ value: k, label: `${k} kVA` }))} />
                    <Select size="small" value={t.lv_voltage} onChange={(v) => updatePlan(sel.id, { transformers: sel.transformers.map((x, j) => j === i ? { ...x, lv_voltage: v } : x) })}
                      options={LV_OPTIONS.map((k) => ({ value: k, label: `${k} kV` }))} />
                    <InputNumber size="small" style={{ width: "100%" }} addonAfter="kW" min={0} value={t.load_kw}
                      onChange={(v) => updatePlan(sel.id, { transformers: sel.transformers.map((x, j) => j === i ? { ...x, load_kw: v ?? 0 } : x) })} />
                    <InputNumber size="small" style={{ width: "100%" }} prefix="pf" min={0} max={1} step={0.01} value={t.pf}
                      onChange={(v) => updatePlan(sel.id, { transformers: sel.transformers.map((x, j) => j === i ? { ...x, pf: v ?? 0.9 } : x) })} />
                  </div>
                </div>
              ))}
              <Button size="small" block style={{ marginBottom: 12 }} onClick={() => updatePlan(sel.id, { transformers: appendTransformer(sel) })}>＋ 新增變壓器</Button>

              <div style={{ color: "#999", fontSize: 11.5, lineHeight: 1.6, marginBottom: 8 }}>
                填好規格後,按左側「加入模擬」把所有規劃建物一起疊入模型跑潮流。
              </div>
              <Button block danger onClick={() => { removePlan(sel.id); setSelPlan(null); }}>刪除此建物</Button>
            </div>
          )
        ) : !cmp ? <Empty description="設定左側參數後按「執行模擬」" style={{ paddingTop: 50 }} /> : (
          <>
            <CompareRow label="總負載" before={cmp.base.total_load_kw} after={cmp.scenario.total_load_kw} unit="kW" />
            <CompareRow label="台電購電" before={cmp.base.grid_import_kw} after={cmp.scenario.grid_import_kw} unit="kW" />
            {(cmp.scenario.der_generation_kw ?? 0) > 0 && <CompareRow label="分散式發電" before={cmp.base.der_generation_kw ?? 0} after={cmp.scenario.der_generation_kw ?? 0} unit="kW" worseWhenUp={false} />}
            <CompareRow label="系統損耗" before={cmp.base.system_loss_kw} after={cmp.scenario.system_loss_kw} unit="kW" />
            <CompareRow label="　鐵損(空載)" before={cmp.base.iron_loss_kw} after={cmp.scenario.iron_loss_kw} unit="kW" />
            <CompareRow label="　銅損(負載)" before={cmp.base.copper_loss_kw} after={cmp.scenario.copper_loss_kw} unit="kW" />
            <CompareRow label="最低電壓" before={cmp.base.min_voltage_pu} after={cmp.scenario.min_voltage_pu} unit="pu" worseWhenUp={false} />
            <CompareRow label="最大變壓器" before={cmp.base.max_transformer_load_ratio_percent} after={cmp.scenario.max_transformer_load_ratio_percent} unit="%" />
            <CompareRow label="最大饋線" before={cmp.base.max_feeder_load_ratio_percent} after={cmp.scenario.max_feeder_load_ratio_percent} unit="%" />
            <div style={{ display: "flex", justifyContent: "space-between", padding: "3px 0", fontSize: 13 }}>
              <span style={{ color: "#666" }}>狀態</span>
              <span><Tag>{cmp.base.status}</Tag>→<Tag color={cmp.scenario.status === "OK" ? "green" : cmp.scenario.status === "WARNING" ? "orange" : "red"}>{cmp.scenario.status}</Tag></span>
            </div>
            {cmp.scenario.transformer_loadings.some((t) => (t.power_kw ?? 0) < -0.5) && (
              <div style={{ background: "#fffbe6", border: "1px solid #ffe58f", borderRadius: 6, padding: "6px 8px", margin: "8px 0", fontSize: 12, lineHeight: 1.6 }}>
                <b style={{ color: "#d48806" }}>⚠ 逆送</b>(發電大於當地用電,電力經變壓器送回高壓側;併網需符合台電規定)
                {cmp.scenario.transformer_loadings.filter((t) => (t.power_kw ?? 0) < -0.5).map((t) => (
                  <div key={t.transformer_id}>{t.transformer_name}:逆送 {Math.abs(t.power_kw ?? 0).toFixed(0)} kW,負載率 {t.load_ratio_percent.toFixed(0)}%</div>
                ))}
              </div>
            )}
            <Divider style={{ margin: "10px 0" }}>過載變壓器（{newOverload.length}）</Divider>
            {newOverload.length === 0 ? <div style={{ color: "#3f8600", fontSize: 13 }}>無變壓器過載</div> :
              newOverload.map((o) => (
                <div key={o.name} style={{ display: "flex", justifyContent: "space-between", fontSize: 13, padding: "2px 0" }}>
                  <span>{o.name}</span>
                  <span style={{ color: "#cf1322" }}>{o.before.toFixed(0)}% → {o.after.toFixed(0)}%</span>
                </div>
              ))}
          </>
        )}
      </Card>
    </div>
  );
}
