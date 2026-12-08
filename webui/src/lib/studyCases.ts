// 方案管理 (仿商用軟體的 Study Case):把模擬結果存成命名方案,可並排比較、匯出。
// 存於瀏覽器 localStorage (每個電網各自一份);只存比較所需的指標與檢核摘要,不存完整潮流 (避免過大)。
import { useCallback, useEffect, useState } from "react";
import type { PowerFlowResult } from "../api/types";
import { buildChecks, checkSummary } from "./equipmentCheck";

export interface StudyMetrics {
  total_load_kw: number; grid_import_kw: number; system_loss_kw: number; min_voltage_pu: number;
  max_transformer_load_ratio_percent: number; max_feeder_load_ratio_percent: number; der_generation_kw: number;
  status: string; fail: number; warn: number;
}
export interface StudyCase {
  id: string; name: string; net: string; kind: string; desc: string; createdAt: string;
  base: StudyMetrics; result: StudyMetrics;
  issues: string[];          // 不合格/注意項目前幾名 (文字)
}

const KEY = (net: string) => `bg_study_cases_${net}`;

export function metricsOf(pf: PowerFlowResult): StudyMetrics {
  const s = checkSummary(buildChecks(pf));
  return {
    total_load_kw: pf.total_load_kw, grid_import_kw: pf.grid_import_kw, system_loss_kw: pf.system_loss_kw,
    min_voltage_pu: pf.min_voltage_pu, max_transformer_load_ratio_percent: pf.max_transformer_load_ratio_percent,
    max_feeder_load_ratio_percent: pf.max_feeder_load_ratio_percent, der_generation_kw: pf.der_generation_kw ?? 0,
    status: pf.status, fail: s.fail, warn: s.warn,
  };
}

export function useStudyCases(net: string) {
  const [items, setItems] = useState<StudyCase[]>([]);
  useEffect(() => {
    try { setItems(JSON.parse(localStorage.getItem(KEY(net)) ?? "[]") as StudyCase[]); } catch { setItems([]); }
  }, [net]);
  const persist = useCallback((next: StudyCase[]) => { setItems(next); localStorage.setItem(KEY(net), JSON.stringify(next)); }, [net]);
  const save = useCallback((name: string, kind: string, desc: string, base: PowerFlowResult, result: PowerFlowResult) => {
    const rows = buildChecks(result, base).filter((r) => r.status !== "ok").slice(0, 5);
    const c: StudyCase = {
      id: `${Date.now()}`, name, net, kind, desc, createdAt: new Date().toISOString(),
      base: metricsOf(base), result: metricsOf(result),
      issues: rows.map((r) => `${r.kind} ${r.name} ${r.unit === "%" ? `${r.value.toFixed(0)}%` : `${r.value.toFixed(3)} pu`}`),
    };
    persist([...items, c]);
    return c;
  }, [items, persist]);
  const remove = useCallback((id: string) => persist(items.filter((c) => c.id !== id)), [items, persist]);
  const rename = useCallback((id: string, name: string) => persist(items.map((c) => (c.id === id ? { ...c, name } : c))), [items, persist]);
  return { items, save, remove, rename };
}
