// 全站「目前套用的情境結果」,每個電網各自一格 (分別連動):
//   whatif[net] = 規劃模擬 (改負載/容量/新增建物/預測…,標「模擬情境」),北/南可同時存在、互不覆蓋;
//   time[net]   = 日曲線時段檢視 (拖曳基準點,非模擬)。
// 同一電網兩者並存時以 whatif 優先 (模擬是使用者刻意設定的;拖曳曲線不會洗掉它)。
// 校園總覽:單網看該網的結果;全校模式各網各用自己的結果再合計 (KPI/地圖著色)。
import { createContext, useContext, useState, type ReactNode } from "react";
import { getNetwork } from "../api/client";
import type { PowerFlowResult } from "../api/types";

export type ScenarioKind = "whatif" | "time" | null;
export type WhatifSlot = { result: PowerFlowResult; label?: string };

const Ctx = createContext<{
  whatif: Record<string, WhatifSlot>;
  time: Record<string, PowerFlowResult>;
  setScenario: (r: PowerFlowResult | null, kind?: Exclude<ScenarioKind, null>, net?: string, label?: string) => void;
  clearTime: () => void;
}>({ whatif: {}, time: {}, setScenario: () => {}, clearTime: () => {} });

export function ActiveScenarioProvider({ children }: { children: ReactNode }) {
  const [whatif, setWhatif] = useState<Record<string, WhatifSlot>>({});
  const [time, setTime] = useState<Record<string, PowerFlowResult>>({});
  // r = null → 清除該電網該類情境。net 預設為目前電網。
  const setScenario = (r: PowerFlowResult | null, kind: "whatif" | "time" = "whatif", net: string = getNetwork(), label?: string) => {
    if (kind === "whatif") setWhatif((m) => { const n = { ...m }; if (r) n[net] = { result: r, label }; else delete n[net]; return n; });
    else setTime((m) => { const n = { ...m }; if (r) n[net] = r; else delete n[net]; return n; });
  };
  const clearTime = () => setTime({});
  return <Ctx.Provider value={{ whatif, time, setScenario, clearTime }}>{children}</Ctx.Provider>;
}

export function useActiveScenario() {
  return useContext(Ctx);
}

// 指定電網 (預設目前電網) 的有效情境:whatif 優先,其次時段檢視;皆無 = 現況 (null)。
export function useNetScenario(net: string = getNetwork()) {
  const ctx = useContext(Ctx);
  const w = ctx.whatif[net];
  const t = ctx.time[net];
  return {
    ...ctx,
    scenario: w?.result ?? t ?? null,
    scenarioKind: (w ? "whatif" : t ? "time" : null) as ScenarioKind,
    whatifLabel: w?.label,
  };
}
