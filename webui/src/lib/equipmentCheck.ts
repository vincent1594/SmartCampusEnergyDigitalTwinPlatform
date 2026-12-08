// 設備檢核 (仿商用軟體的 equipment / alert 報表):逐項列出變壓器、饋線負載率與母線電壓,依門檻判定合格/注意/不合格。
// 門檻與平台其他頁一致:負載率 ≥100% 不合格、≥80% 注意;電壓超出 0.95–1.05 pu 不合格、距界限 0.02 內注意。
import type { PowerFlowResult } from "../api/types";

export type CheckStatus = "fail" | "warn" | "ok";
export type CheckKind = "變壓器" | "饋線" | "母線電壓";

export interface CheckRow {
  key: string;
  kind: CheckKind;
  name: string;
  detail: string;          // 容量 / 電壓等級
  value: number;           // 負載率 % 或 電壓 pu
  before?: number;         // 模擬前 (有對比時)
  unit: "%" | "pu";
  status: CheckStatus;
  note: string;            // 判定說明 (含壓降)
}

export const LOAD_WARN = 80;
export const LOAD_FAIL = 100;
export const V_MIN = 0.95;
export const V_MAX = 1.05;
const V_MARGIN = 0.02;

const loadStatus = (p: number): CheckStatus => (p >= LOAD_FAIL ? "fail" : p >= LOAD_WARN ? "warn" : "ok");
const voltStatus = (v: number): CheckStatus =>
  v < V_MIN || v > V_MAX ? "fail" : v < V_MIN + V_MARGIN || v > V_MAX - V_MARGIN ? "warn" : "ok";

export const STATUS_META: Record<CheckStatus, { label: string; color: string; rank: number }> = {
  fail: { label: "不合格", color: "red", rank: 0 },
  warn: { label: "注意", color: "orange", rank: 1 },
  ok: { label: "合格", color: "green", rank: 2 },
};

export function buildChecks(pf: PowerFlowResult, before?: PowerFlowResult): CheckRow[] {
  const bT = new Map(before?.transformer_loadings.map((t) => [t.transformer_id, t.load_ratio_percent]) ?? []);
  const bF = new Map(before?.feeder_loadings.map((f) => [f.feeder_id, f.load_ratio_percent]) ?? []);
  const bV = new Map(before?.bus_flows?.map((b) => [b.bus_name, b.vm_pu]) ?? []);
  const rows: CheckRow[] = [];
  for (const t of pf.transformer_loadings) {
    const st = loadStatus(t.load_ratio_percent);
    rows.push({
      key: `T:${t.transformer_id}`, kind: "變壓器", name: t.transformer_name, detail: `${t.capacity_kva} kVA`,
      value: t.load_ratio_percent, before: bT.get(t.transformer_id), unit: "%", status: st,
      note: `${t.actual_load_kva.toFixed(0)} / ${t.capacity_kva} kVA` + (st === "fail" ? ",超過額定" : st === "warn" ? ",接近額定" : ""),
    });
  }
  for (const f of pf.feeder_loadings) {
    const st = loadStatus(f.load_ratio_percent);
    rows.push({
      key: `F:${f.feeder_id}`, kind: "饋線", name: f.feeder_name, detail: "電纜載流",
      value: f.load_ratio_percent, before: bF.get(f.feeder_id), unit: "%", status: st,
      note: st === "fail" ? "電流超過電纜額定" : st === "warn" ? "電流接近電纜額定" : "",
    });
  }
  for (const b of pf.bus_flows ?? []) {
    if (b.bus_type === "Slack") continue;
    const st = voltStatus(b.vm_pu);
    const drop = (1 - b.vm_pu) * 100;
    rows.push({
      key: `B:${b.bus_name}`, kind: "母線電壓", name: b.bus_name, detail: `${b.vn_kv} kV`,
      value: b.vm_pu, before: bV.get(b.bus_name), unit: "pu", status: st,
      note: `壓降 ${drop.toFixed(2)}%` + (st === "fail" ? (b.vm_pu < V_MIN ? ",低於 0.95" : ",高於 1.05") : st === "warn" ? ",接近界限" : ""),
    });
  }
  // 最差的排前面:狀態 → 負載率高 / 電壓偏離大
  const sev = (r: CheckRow) => (r.unit === "%" ? r.value : Math.abs(1 - r.value) * 1000);
  return rows.sort((a, b) => STATUS_META[a.status].rank - STATUS_META[b.status].rank || sev(b) - sev(a));
}

export function checkSummary(rows: CheckRow[]) {
  return { fail: rows.filter((r) => r.status === "fail").length, warn: rows.filter((r) => r.status === "warn").length, total: rows.length };
}
