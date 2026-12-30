// 後端 DTO 的 TS 鏡像。欄位皆為業務語意,無 pandapower 原始欄位名。

export interface DashboardSummary {
  building_count: number;       // 低壓負載點數(含合併負載)
  substation_count: number;     // 變電站母線數 = 實際供電建築數
  transformer_count: number;
  feeder_count: number;
  vcb_count: number;
  total_load_kw: number;
  total_load_kvar: number;
  system_loss_kw: number;
  system_loss_kvar: number;
  grid_import_kw: number;       // 市電進線實功率
  grid_import_kvar: number;     // 市電進線無功(進線端,含電容器補償後)
  min_voltage_pu: number;
  max_transformer_load_ratio_percent: number;
  max_feeder_load_ratio_percent: number;
  status: string; // OK / WARNING / ERROR
  load_basis?: string; // 負載基準(情境/時點)
}

export interface SupplyPathNode {
  kind: "source" | "vcb" | "feeder" | "transformer" | "building";
  id: string;
  name: string;
  load_ratio_percent?: number | null;
  length_m?: number | null;
  cross_section_mm2?: number | null;
  capacity_kva?: number | null;
}

export interface BuildingSummary {
  id: string;
  name: string;
  floor_area_m2?: number | null;   // 樓地板面積 m²(112年統計表)
  estimated_load_kw: number;
  feeder_name: string;
  transformer_name: string;
}

export interface BuildingDetail {
  id: string;
  name: string;
  estimated_load_kw: number;
  power_factor: number;
  floor_area_m2?: number | null;   // 樓地板面積 m²(112年統計表)

  vcb_id: string;
  vcb_name: string;
  feeder_id: string | null;
  feeder_name: string | null;
  transformer_id: string;
  transformer_name: string;
  transformer_capacity_kva: number;
  supply_path: SupplyPathNode[];
  // 微電網:所屬變壓器低壓母線上的本地電源 (無則空)
  local_bus?: string | null;
  local_bus_kv?: number | null;
  local_sources?: DerAsset[];
  transformer_export_kw?: number;   // 變壓器逆送功率 (>0 = 往台電送)
}

export interface TransformerDetail {
  id: string;
  name: string;
  capacity_kva: number;
  lv_kv: number;
  trafo_type: string;
  vcb_id: string;
  vcb_name: string;
  feeder_id: string | null;
  feeder_name: string | null;
  connected_building_count: number;
  connected_buildings: string[];
  total_connected_load_kw: number;
  load_ratio_percent: number | null;
  meter_source?: string | null;        // 對應 EMS 電錶 (南電錶)
}

// 變壓器規格明細(原始銘牌/實測資料,供營繕組核對)
export interface TransformerSpec {
  seq: string;
  building: string;
  tag: string;
  brand: string;
  year: string;
  capacity_kva: number | null;
  trafo_type: string;
  hv_kv: string;
  lv_v: string;
  circuit: string;
  load_desc: string;
  efficiency: number | null;
  temperature_c: number | null;
  hv_actual_kv: string;
  lv_actual_v: string;
  load_current_a: number | null;
  power_factor: number | null;
  avg_load_kw: number | null;
  load_ratio_percent: number | null;
  pf_regulator: string;
  capacitor_kvar: number | null;
}

// 設備汰換風險排序(營繕組資本門)
export interface RiskFactor {
  name: string;        // 屆齡/負載/溫度/效率
  detail: string;
  score: number;       // 0-100
  weight: number;
}

export interface TransformerRisk {
  tag: string;
  building: string;
  brand: string;
  year: string;
  age_years: number | null;
  capacity_kva: number | null;
  trafo_type: string;
  load_ratio_percent: number | null;
  temperature_c: number | null;
  efficiency: number | null;
  risk_score: number;       // 0-100
  risk_level: string;       // 高/中/低
  factors: RiskFactor[];
  reason: string;
}

// ---------- 設備汰換 投資回收 ----------
export interface ReplacementEconomics {
  tag: string;
  building: string;
  capacity_kva: number | null;
  trafo_type: string;
  age_years: number | null;
  load_ratio_percent: number | null;
  risk_level: string;          // 高/中/低
  risk_score: number;
  capex_nt: number;            // 換新成本
  annual_saving_kwh: number;
  annual_saving_nt: number;    // 年省電費
  payback_years: number | null; // 回收年限(節省≤0 時 null)
}

export interface ReplacementEconomicsReport {
  unit_price_nt_per_kva: number;
  energy_price_nt_per_kwh: number;
  loss_note: string;
  items: ReplacementEconomics[];
  high_risk_count: number;
  high_risk_capex_nt: number;
  high_risk_annual_saving_nt: number;
  high_risk_blended_payback_years: number | null;
}

export interface VcbDetail {
  id: string;
  name: string;
  feeder_count: number;
  transformer_count: number;
  transformers: string[];
  connected_building_count: number;
  total_connected_load_kw: number;
}

export interface FeederDetail {
  id: string;
  name: string;
  vcb_id: string;
  vcb_name: string;
  length_m: number;
  length_estimated: boolean;
  cross_section_mm2?: number | null;
  resistance_ohm?: number | null;   // 整段 R (Ω)
  reactance_ohm?: number | null;    // 整段 X (Ω)
  overloaded: boolean;
  transformer_count: number;
  transformers: string[];
  connected_building_count: number;
  connected_buildings: string[];
  total_connected_load_kw: number;
  load_ratio_percent: number | null;
}

export interface TransformerLoading {
  transformer_id: string;
  transformer_name: string;
  capacity_kva: number;
  actual_load_kva: number;
  load_ratio_percent: number;
  power_kw?: number;   // 高壓側實功;負值 = 逆送 (低壓側微電網往台電送)
}

export interface FeederLoading {
  feeder_id: string;
  feeder_name: string;
  load_ratio_percent: number;
}

export interface BuildingVoltage {
  building_id: string;
  building_name: string;
  voltage_pu: number;
}

export interface BusFlow {
  bus_name: string;
  bus_type: string;   // Slack / PV / PQ
  vn_kv: number;
  vm_pu: number;
  va_degree: number;
  p_kw: number;
  q_kvar: number;         // 淨無功 (= load_q_kvar + shunt_q_kvar)
  load_q_kvar?: number;   // 該母線負載吃掉的無功 (正=消耗)
  shunt_q_kvar?: number;  // 該母線電容器無功 (負=電容供給)
}

export interface PowerFlowResult {
  converged: boolean;
  status: string;
  total_load_kw: number;
  total_load_kvar: number;
  system_loss_kw: number;
  system_loss_kvar: number;
  iron_loss_kw: number;     // 鐵損(變壓器空載損,與負載無關)
  copper_loss_kw: number;   // 銅損(線損+變壓器負載損,隨負載變化)
  grid_import_kw: number;
  grid_import_kvar: number;
  min_voltage_pu: number;
  min_voltage_building_id: string | null;
  min_voltage_building_name: string | null;
  max_transformer_load_ratio_percent: number;
  max_feeder_load_ratio_percent: number;
  transformer_loadings: TransformerLoading[];
  feeder_loadings: FeederLoading[];
  building_voltages: BuildingVoltage[];
  bus_flows?: BusFlow[];   // 全母線潮流表 (供電地圖母線潮流分頁;靜態快照可能無此欄)
  der_outputs?: DerOutput[];      // 微電網設備出力 (發電/放電為正)
  der_generation_kw?: number;     // 微電網發電合計
}

// ---------- 微電網 (太陽能 / 儲能 / 發電機) ----------
export type DerKind = "pv" | "ess" | "gen";
export interface DerOutput { der_id: string; kind: DerKind; power_kw: number; in_service: boolean }
export interface DerAsset {
  der_id: string;
  name: string;
  kind: DerKind;
  site: string;
  building: string;
  transformer_id: string;
  rating_kw: number;
  kwp: number | null;
  energy_kwh: number | null;
  interface: string;
  note: string;
  source: string;
  power_kw: number;      // 基準情境出力
  in_service: boolean;
}

export interface TopologyNode {
  id: string;
  kind: SupplyPathNode["kind"] | "der";   // der = 微電網設備 (接在變壓器下)
  label: string;
}
export interface TopologyEdge {
  id: string;
  source: string;
  target: string;
}
export interface TopologyGraph {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
}

export interface ScenarioRequest {
  ders?: { kind: "pv" | "ess"; transformer_id: string; p_kw: number }[];   // 新增太陽能 / 儲能 (ess:正放電、負充電)
  building_loads?: { building_id: string; load_kw: number }[];
  total_load_kw?: number;
  transformer_capacities?: Record<string, number>;
  feeder_lengths?: Record<string, number>;
}

export interface ScenarioComparison {
  base: PowerFlowResult;
  scenario: PowerFlowResult;
}

// 規劃模擬「新增建物」加入模擬(接法 A:自受電匯流排新拉一路獨立饋線)
export interface PlanSimulateRequest {
  buildings: {
    id: string;
    name: string;
    cable_length_m: number;
    cross_section_mm2?: number | null;
    transformers: { capacity_kva: number; lv_voltage: number; load_kw: number; pf: number }[];
  }[];
}

export interface PlanBuildingLoading {
  id: string;
  name: string;
  load_ratio_percent: number;
  voltage_pu: number;
}

export interface PlanSimulateResult {
  base: PowerFlowResult;
  scenario: PowerFlowResult;
  added_transformers: TransformerLoading[];
  added_feeders: FeederLoading[];
  building_loadings: PlanBuildingLoading[];
  warnings: string[];
}


// ---------- 需量 / 契約容量 (營繕組) ----------
export interface DemandStatus {
  current_demand_kw: number;
  contract_capacity_kw: number;
  demand_charge_nt_per_kw: number;
  utilization_percent: number;
  headroom_kw: number;
  status: string;          // OK / WARNING / EXCEED
  load_basis: string;
}

export interface HourlyDemand {
  hour: number;
  demand_kw: number;
  actual_kw?: number | null;   // EMS 實測 (資料期內才有)
  feeders?: FeederDemand[];    // 該小時各饋線需量 (降冪),供逐時查詢
}

export interface FeederDemand {
  feeder_id: string;
  feeder_name: string;
  demand_kw: number;
}

export interface ShedSuggestion {
  feeder_id: string;
  feeder_name: string;
  shed_kw: number;
  cumulative_kw: number;
}

export interface DemandForecast {
  date: string;
  contract_capacity_kw: number;
  demand_charge_nt_per_kw: number;
  hourly: HourlyDemand[];
  peak_kw: number;
  peak_hour: number;
  overshoot_kw: number;
  penalty_nt: number;
  status: string;          // OK / WARNING / EXCEED
  peak_feeders: FeederDemand[];
  shed_suggestions: ShedSuggestion[];
  actual_peak_kw?: number | null;
  mae_kw?: number | null;
  mape_pct?: number | null;
}

// ---------- 決策樹行事曆用電分析 ----------
export type TreeTarget = "avg" | "peak" | "daytime" | "evening";
export interface TreeNode {
  id: number;
  edge: string;             // 父節點到此的分支文字
  split: string | null;     // 判斷問題;葉節點為 null
  value_kw: number;
  samples: number;          // 天數
  diff_pct: number;         // 相對全期平均 (%)
  children: TreeNode[];
}
export interface TreeRule { leaf_id: number; conditions: string[]; value_kw: number; samples: number; diff_pct: number; }
export interface TreeImportance { feature: string; label: string; importance: number; }
export interface TreeMetric { model: string; r2: number; mae_kw: number; mape_pct: number; }
export interface TreeDay { date: string; actual_kw: number; fitted_kw: number; cv_pred_kw: number; leaf_id: number; tags: string[]; }
export interface CalendarEffect {
  event: string;
  n_days: number;
  n_reference_days: number;
  event_kw: number;
  reference_kw: number;
  total_pct: number | null;
  feeder_pct: Record<string, number | null>;
}
export interface TreeAnalysis {
  target: TreeTarget;
  target_label: string;
  series: string;
  series_name: string;
  max_depth: number;
  use_semweek: boolean;
  period_start: string;
  period_end: string;
  n_days: number;
  overall_kw: number;
  tree: TreeNode;
  rules: TreeRule[];
  importances: TreeImportance[];
  metrics: TreeMetric[];
  days: TreeDay[];
  effects: CalendarEffect[];
  calendar: { confirmed: boolean; semester_start: string; midterm_week: string[]; final_week: string[]; semester_end: string };
  feeders: { feeder: string; name: string }[];
  source: string;
}

// ---------- EUI 用電強度 ----------
export interface BuildingEUI {
  letter: string;
  name: string;
  floor_area_m2: number;
  load_kw: number;
  annual_kwh: number;
  eui: number;
  area_reliable: boolean;   // false=面積偏小,EUI 僅供參考
}

export interface EUIReport {
  year: number;
  campus_eui: number;
  campus_annual_kwh: number;
  total_floor_area_m2: number;
  benchmark: number;
  buildings: BuildingEUI[];
  period?: string | null;        // 統計期間
  method_note?: string | null;   // 計算方式說明
}

// ---------- 契約容量最佳化 (殺手功能) ----------
export interface MeasuredMonthPeak {
  month: string;            // "2023-06"
  peak_kw: number;
  overshoot_kw: number;     // max(0, 實測尖峰 - 現況契約)
  penalty_nt: number;       // 該月實測超約罰款
}

export interface ContractCurvePoint {
  contract_kw: number;
  basic_nt: number;         // 基本電費 (整年 12 月)
  penalty_nt: number;       // 全年超約罰款
  total_nt: number;         // 年總成本
}

export interface ContractOptimization {
  rate_nt_per_kw: number;
  high_months: number;      // 假設:全年高需量月數
  offseason_ratio: number;  // 假設:離峰季尖峰 / 夏季尖峰
  summer_peak_kw: number;   // 尖峰錨點 (EMS 實測)
  measured: MeasuredMonthPeak[];
  current_contract_kw: number;
  current_annual_nt: number;
  current_penalty_nt: number;
  recommended_contract_kw: number;
  recommended_annual_nt: number;
  recommended_penalty_nt: number;
  annual_savings_nt: number;     // 純調契約估省
  peakshave_savings_nt: number;  // 削峰至契約內可省 (= 現況全年罰款)
  curve: ContractCurvePoint[];
  note: string;
}

// ---------- 訪客統計 ----------
export interface DailyVisit { day: string; visits: number; people: number; }
export interface RecentVisit { ts: string; ip: string | null; visitor_id: string; }
export interface VisitStats {
  today_visits: number;
  today_people: number;
  total_visits: number;
  total_people: number;
  since: string | null;
  daily: DailyVisit[];
}

// ---------- 使用者回饋(評分 + 留言)----------
export interface MyFeedback { rating: number; comment: string; role: string; }
export interface FeedbackItem { rating: number; comment: string; role: string; ts: string; visitor_id: string; ip: string | null; }
export interface FeedbackList { count: number; average: number; items: FeedbackItem[]; }
export interface FeedbackResult { ok: boolean; average: number; count: number; }

// ---------- 時間電價 月電費試算 ----------
export interface TariffRates {
  summer_peak_kwh: number;
  summer_midpeak_kwh: number;
  summer_offpeak_kwh: number;
  nonsummer_midpeak_kwh: number;
  nonsummer_offpeak_kwh: number;
  basic_summer_kw: number;
  basic_nonsummer_kw: number;
}

export interface TariffInfo {
  rates: TariffRates;
  window_note: string;
}

export interface BillRequest {
  month: string;                  // "YYYY-MM"
  contract_capacity_kw: number;
  rates?: TariffRates;
}

export interface BillPeriodLine {
  period: string;                 // 尖峰/半尖峰/離峰
  kwh: number;
  rate: number;
  charge: number;
  peak_kw: number;
}

export interface MonthlyBill {
  month: string;
  season: string;                 // 夏月 / 非夏月
  contract_capacity_kw: number;
  energy_lines: BillPeriodLine[];
  energy_charge: number;
  basic_rate: number;
  basic_charge: number;
  peak_kw: number;
  overshoot_kw: number;
  overshoot_penalty: number;
  total: number;
  window_note: string;
}

// 單線圖 ⇄ EMS 電錶對應 (南電錶)
export interface MeterMappingRow {
  vcb: string; vcb_name: string; transformer: string; capacity_kva: number;
  meters: string[]; method: "direct" | "split" | "scaled" | "fallback" | "calibrated" | "capacity"; note: string;
  excel_kw: number | null; base_kw: number; mean_kw: number; p95_kw: number; max_kw: number; coverage_pct: number;
}
export interface MeterReport {
  base_timestamp: string;
  rows: MeterMappingRow[];
  quality: {
    files: string[]; start: string; end: string; hours: number; h101_equals_sum9_pct: number;
    outage_hours: number; absorbed_gaps: number; absorbed_hours: number; lost_gaps: number; lost_hours: number;
    negatives: Record<string, number>; outliers: Record<string, number>; interpolated_hours: number; excluded_hours: number;
    h201_offline: { live_from: string; hours: number; runs: { start: string; hours: number }[] };
    catchup_spread: { start: string; hours: number; catchup_kw: number }[];
    absorbed_regions: { start: string; end: string; scale: number }[];
    adjusted_day_count: number;
  };
}

// 短路分析 (GET /api/{net}/scenario/short-circuit,IEC 60909 三相最大)
export interface ShortCircuitParams { s_sc_mva: number; rx: number; hv_rating_ka: number; lv_rating_ka: number }
export interface ShortCircuitRow {
  bus: string; vn_kv: number; level: "HV" | "LV";
  ikss_ka: number; ip_ka: number; ith_ka: number; skss_mva: number;
  rating_ka: number; usage_pct: number; status: "fail" | "warn" | "ok";
  transformer: string | null; capacity_kva: number | null; vk_percent: number | null;
  buildings: string[]; building_names: string[]; vcb: string | null;
}
export interface ShortCircuitReport {
  network: string; inputs: ShortCircuitParams; defaults: ShortCircuitParams;
  source_ik_ka: number; max_hv_ka: number; max_lv_ka: number;
  counts: { fail: number; warn: number; ok: number }; der_note: string; rows: ShortCircuitRow[];
}

// N-1 事故掃描 (GET /api/{net}/scenario/contingency)
export type N1Severity = "critical" | "high" | "medium" | "low";
export interface N1Row {
  kind: "vcb" | "feeder" | "trafo"; target: string; label: string;
  lost_kw: number; lost_share_pct: number; buildings: string[]; transformers: string[]; stranded_ders: string[];
  converged: boolean; min_voltage_pu: number | null; min_voltage_bus: string | null;
  max_transformer_load_pct: number | null; max_transformer: string | null;
  grid_q_kvar: number | null; grid_q_delta_kvar: number | null;
  issues: string[]; severity: N1Severity; also: string[];
}
export interface N1Report {
  network: string; base_total_kw: number; base_min_voltage_pu: number; base_max_transformer_load_pct: number;
  base_grid_q_kvar: number | null; radial: boolean; counts: Record<N1Severity, number>; rows: N1Row[];
}

// 北電錶:單線圖 ⇄ EMS 饋線電錶對應 (GET /api/north/assets/meters)。北 EMS 只有饋線層級電錶。
export interface NorthMeterReport {
  base_timestamp: string;
  rows: MeterMappingRow[];
  quality: {
    files: string[]; start: string; end: string; hours: number; missing_hours: number; nan_values: number; negatives: number;
    raw_peak_kw: number; smoothed_peak_kw: number; method_counts: { direct: number; calibrated: number; capacity: number };
  };
}

// 日負載曲線可選日期 (GET /api/{net}/scenario/forecast-day/dates)
export interface DayOption { date: string; peak_kw: number; peak_hour: number; adjusted: boolean }
export interface DayOptions { default: string; days: DayOption[] }

// ---------- 用電小助手 (本機展示版) ----------
export interface AssistantContext {
  pending?: string | null; awaiting?: "building" | "kw" | "kva" | null; building?: string | null;
}
export interface AssistantReply {
  kind: "result" | "info" | "ask" | "help";
  level?: "ok" | "warn" | "bad" | "info" | null;
  understood?: string | null;
  title: string;
  text: string;
  rows: { label: string; value: string }[];
  notes: string[];
  options: { label: string; message: string }[];
  link?: { path: string; label: string } | null;
  context?: AssistantContext | null;
}
export interface AssistantStatus { enabled: boolean; online: boolean }
