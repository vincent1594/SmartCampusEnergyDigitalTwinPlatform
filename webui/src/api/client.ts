// 極簡 API client。開發時 /api 由 Vite proxy 轉到後端 (見 vite.config.ts)。
import type {
  AssistantContext,
  AssistantReply,
  AssistantStatus,
  BillRequest,
  BuildingDetail,
  BuildingSummary,
  ContractOptimization,
  DashboardSummary,
  DemandForecast,
  DemandStatus,
  DerAsset,
  EUIReport,
  FeedbackList,
  FeedbackResult,
  MyFeedback,
  FeederDetail,
  MonthlyBill,
  TariffInfo,
  PowerFlowResult,
  RecentVisit,
  ReplacementEconomicsReport,
  PlanSimulateRequest,
  PlanSimulateResult,
  ScenarioComparison,
  ScenarioRequest,
  TopologyGraph,
  TransformerDetail,
  TransformerRisk,
  TransformerSpec,
  TreeAnalysis,
  TreeTarget,
  VcbDetail,
  VisitStats, MeterReport, NorthMeterReport, N1Report, ShortCircuitParams, ShortCircuitReport, DayOption, DayOptions } from "./types";
import { asset } from "../lib/asset";
import { clearSession, getSession, type Session } from "../auth/session";
// 開發時用相對路徑 → 由 Vite proxy 轉到本機後端 (127.0.0.1:8126)。
// 正式版讀 VITE_API_BASE_URL:Render(.env.production)= Render 後端;
// Docker compose(.env.docker)= 空字串 → 相對路徑,由 nginx 反代 /api 到 api 容器。
// 未設 VITE_API_BASE_URL 時,fallback 跟著 Vite base(IIS 子路徑部署 → /MEN,
// 同站反代會打到 /MEN/api/...;根路徑部署 → 空字串 → 相對路徑)。
const API_BASE_URL = import.meta.env.DEV
  ? ""
  : (import.meta.env.VITE_API_BASE_URL ?? import.meta.env.BASE_URL.replace(/\/$/, ""));

// ── 多電網:當前選定的電網 (北/南),持久化於 localStorage ──
// 網路相關端點路徑為 /api/{network}/...;全域端點 (visit/feedback/settings/health/networks) 不帶網路。
let currentNetwork = (typeof localStorage !== "undefined" && localStorage.getItem("network")) || "north";

export function getNetwork(): string {
  return currentNetwork;
}

export function setNetwork(id: string): void {
  currentNetwork = id;
  if (typeof localStorage !== "undefined") localStorage.setItem("network", id);
}

// 網路範圍端點前綴:在呼叫當下取用 currentNetwork
const napi = (path: string) => `/api/${currentNetwork}${path}`;

async function request<T>(path: string, method = "GET", payload?: unknown): Promise<T> {
  const token = getSession()?.token;
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API_BASE_URL}${path}`, { method, headers, body: payload === undefined ? undefined : JSON.stringify(payload) });
  if (!res.ok) {
    // 憑證過期 / 密碼已改 → 回登入畫面 (期間若已重新登入則不清掉新的)
    if (res.status === 401 && token && getSession()?.token === token) { clearSession(); window.location.reload(); }
    const body = await res.json().catch(() => ({}));
    const detail = (body as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}
const get = <T,>(path: string) => request<T>(path);
const post = <T,>(path: string, payload: unknown) => request<T>(path, "POST", payload);
const put = <T,>(path: string, payload: unknown) => request<T>(path, "PUT", payload);

export interface MeasurementQuality {
  start: string; end: string; hours: number; gap_hours: number; meters: number; readings: number;
  flags: Record<string, number>; ok_pct: number; events: Record<string, number>;
  issues: { meter_id: string; role: string; note: string; flags: Record<string, number>; ok_pct: number }[];
}

export const api = {
  login: (user: string, password: string) => post<Session>("/api/login", { user, password }),
  // 可切換的電網清單 (全域;供南/北切換器)
  networks: () => get<{ id: string; name: string }[]>("/api/networks"),
  // ── 以下為「網路範圍」端點:路徑帶 /api/{network}/... ──
  dashboard: () => get<DashboardSummary>(napi("/dashboard")),
  buildings: (query?: string) =>
    get<BuildingSummary[]>(napi(`/buildings${query ? `?query=${encodeURIComponent(query)}` : ""}`)),
  // 指定電網版 (不依當前 currentNetwork):供「全校園」總覽同時抓南北兩網
  buildingsOf: (net: string) => get<BuildingSummary[]>(`/api/${net}/buildings`),
  powerflowOf: (net: string) => get<PowerFlowResult>(`/api/${net}/powerflow`),
  transformersOf: (net: string) => get<TransformerDetail[]>(`/api/${net}/assets/transformers`),
  vcbsOf: (net: string) => get<VcbDetail[]>(`/api/${net}/assets/vcbs`),
  metersOf: (net: string) => get<MeterReport>(`/api/${net}/assets/meters`),   // 單線圖 ⇄ EMS 電錶對應 (南)
  shortCircuit: (p: ShortCircuitParams) => get<ShortCircuitReport>(napi(`/scenario/short-circuit?s_sc_mva=${p.s_sc_mva}&rx=${p.rx}&hv_rating_ka=${p.hv_rating_ka}&lv_rating_ka=${p.lv_rating_ka}`)),
  contingency: () => get<N1Report>(napi("/scenario/contingency")),            // N-1 事故掃描
  northMeters: () => get<NorthMeterReport>("/api/north/assets/meters"),        // 單線圖 ⇄ EMS 饋線電錶對應 (北)
  building: (id: string) => get<BuildingDetail>(napi(`/buildings/${encodeURIComponent(id)}`)),
  transformers: () => get<TransformerDetail[]>(napi("/assets/transformers")),
  transformer: (id: string) => get<TransformerDetail>(napi(`/assets/transformers/${encodeURIComponent(id)}`)),
  transformerSpecs: () => get<TransformerSpec[]>(napi("/assets/transformer-specs")),
  replacementPriority: () => get<TransformerRisk[]>(napi("/assets/replacement-priority")),
  replacementEconomics: (unitPrice?: number, energyPrice?: number) => {
    const q = new URLSearchParams();
    if (unitPrice != null) q.set("unit_price", String(unitPrice));
    if (energyPrice != null) q.set("energy_price", String(energyPrice));
    const s = q.toString();
    return get<ReplacementEconomicsReport>(napi(`/assets/replacement-economics${s ? `?${s}` : ""}`));
  },
  vcbs: () => get<VcbDetail[]>(napi("/assets/vcbs")),
  der: () => get<DerAsset[]>(napi("/assets/der")),
  derOf: (net: string) => get<DerAsset[]>(`/api/${net}/assets/der`),
  feeders: () => get<FeederDetail[]>(napi("/assets/feeders")),
  feeder: (id: string) => get<FeederDetail>(napi(`/assets/feeders/${encodeURIComponent(id)}`)),
  topology: () => get<TopologyGraph>(napi("/topology")),
  powerflow: () => get<PowerFlowResult>(napi("/powerflow")),
  runScenario: (req: ScenarioRequest) => post<ScenarioComparison>(napi("/scenario/run"), req),
  planSimulate: (req: PlanSimulateRequest) => post<PlanSimulateResult>(napi("/scenario/plan-simulate"), req),
  // 日曲線 24h 快照:未指定日期 = 尖峰日 (北網有預算好的靜態檔,瞬間);指定日期或其餘網走 API
  forecastDay: async (date?: string): Promise<{ date: string; peak_hour: number; base_hour?: number | null; snapshots: PowerFlowResult[] }> => {
    type FD = { date: string; peak_hour: number; base_hour?: number | null; snapshots: PowerFlowResult[] };
    if (date) return get<FD>(napi(`/scenario/forecast-day?date=${encodeURIComponent(date)}`));
    if (currentNetwork === "north") {
      try {
        // no-store:強制跳過瀏覽器快取,避免沿用舊版靜態檔(否則日曲線母線潮流吃到無 bus_flows 的舊資料)
        const r = await fetch(asset("forecast-day.json"), { cache: "no-store" });
        if (r.ok) return (await r.json()) as FD;
      } catch { /* 靜態檔讀取失敗 → 退回 API */ }
    }
    return get<FD>(napi("/scenario/forecast-day"));
  },
  forecastDayDates: () => get<DayOptions>(napi("/scenario/forecast-day/dates")),
  // 全校日曲線:兩網共同日子 + 合計尖峰;default = 全校合計尖峰日 (全校總覽的固定基準,與目前電網無關)
  // EMS 逐時量測品質 (長格式檔的品質旗標統計)
  measurementQuality: () => get<Record<string, MeasurementQuality>>("/api/measurements/quality"),
  campusDayCurve: () => get<{ default: string; days: DayOption[]; networks: string[] }>("/api/campus/day-curve"),
  forecastDayDatesOf: (net: string) => get<DayOptions>(`/api/${net}/scenario/forecast-day/dates`),
  // 指定電網某日 24h 快照 (全校雙曲線用);北網且為靜態檔那天 → 用靜態檔 (瞬間)
  forecastDayOf: async (net: string, date: string): Promise<{ date: string; peak_hour: number; base_hour?: number | null; snapshots: PowerFlowResult[] }> => {
    type FD = { date: string; peak_hour: number; base_hour?: number | null; snapshots: PowerFlowResult[] };
    if (net === "north") {
      try {
        const r = await fetch(asset("forecast-day.json"), { cache: "no-store" });
        if (r.ok) { const j = (await r.json()) as FD; if (j.date === date) return j; }
      } catch { /* 退回 API */ }
    }
    return get<FD>(`/api/${net}/scenario/forecast-day?date=${encodeURIComponent(date)}`);
  },
  demand: (contractKw?: number, rate?: number) => {
    const q = new URLSearchParams();
    if (contractKw != null) q.set("contract_kw", String(contractKw));
    if (rate != null) q.set("rate", String(rate));
    const s = q.toString();
    return get<DemandStatus>(napi(`/demand/${s ? `?${s}` : ""}`));
  },
  demandForecast: (date: string, contractKw?: number, rate?: number) => {
    const q = new URLSearchParams({ date });
    if (contractKw != null) q.set("contract_kw", String(contractKw));
    if (rate != null) q.set("rate", String(rate));
    return get<DemandForecast>(napi(`/demand/forecast?${q.toString()}`));
  },
  contractOptimize: (contractKw?: number, rate?: number, highMonths?: number, offseasonRatio?: number) => {
    const q = new URLSearchParams();
    if (contractKw != null) q.set("contract_kw", String(contractKw));
    if (rate != null) q.set("rate", String(rate));
    if (highMonths != null) q.set("high_months", String(highMonths));
    if (offseasonRatio != null) q.set("offseason_ratio", String(offseasonRatio));
    const s = q.toString();
    return get<ContractOptimization>(napi(`/demand/optimize${s ? `?${s}` : ""}`));
  },
  eui: (year?: number) => get<EUIReport>(napi(`/eui${year ? `?year=${year}` : ""}`)),
  tree: (target: TreeTarget, feeder: string, depth: number, semweek: boolean) => {
    const q = new URLSearchParams({ target, feeder, depth: String(depth), semweek: String(semweek) });
    return get<TreeAnalysis>(napi(`/tree?${q.toString()}`));
  },
  tariff: () => get<TariffInfo>(napi("/demand/tariff")),
  bill: (req: BillRequest) => post<MonthlyBill>(napi("/demand/bill"), req),
  // ── 以下為全域端點 (不帶網路) ──
  recordVisit: (visitorId: string) => post<VisitStats>("/api/visit", { visitor_id: visitorId }),
  visitStats: () => get<VisitStats>("/api/visit/stats"),
  recentVisits: (limit = 30) => get<RecentVisit[]>(`/api/visit/recent?limit=${limit}`),
  submitFeedback: (visitorId: string, rating: number, comment: string, role: string) =>
    post<FeedbackResult>("/api/feedback", { visitor_id: visitorId, rating, comment, role }),
  myFeedback: (visitorId: string) => get<MyFeedback | null>(`/api/feedback/mine?visitor_id=${encodeURIComponent(visitorId)}`),
  feedbackList: (limit = 100) => get<FeedbackList>(`/api/feedback?limit=${limit}`),
  assistantStatus: () => get<AssistantStatus>("/api/assistant/status"),
  assistantChat: (message: string, context: AssistantContext | null) =>
    post<AssistantReply>("/api/assistant/chat", { message, context }),
  health: () => get<{ status: string }>("/api/health"),
  putSettings: (values: Record<string, unknown>, by = "") => put<Record<string, unknown>>("/api/settings", { values, by }),
};
