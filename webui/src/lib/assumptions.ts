// 平台參數與假設值:由 config/assumptions.toml 自動產生 (python -m tools.build_assumptions),勿手改 JSON。
// 前端預設值一律由此取,不再各頁寫死數字;驗證中心「參數與假設值」亦由此列出。
import data from "../generated/assumptions.json";

export type AssumptionStatus = "confirmed" | "assumption" | "setting";
export interface Assumption {
  key: string; value: number; unit: string; label: string; status: AssumptionStatus;
  source: string; page: string; group: string; note?: string;
}

export const ASSUMPTIONS = data as Assumption[];
const BY_KEY = new Map(ASSUMPTIONS.map((a) => [a.key, a]));

/** 取參數值;key 不存在即丟錯 (避免靜默用錯預設)。 */
export function assume(key: string): number {
  const a = BY_KEY.get(key);
  if (!a) throw new Error(`assumptions: 找不到參數 ${key}`);
  return a.value;
}

export const STATUS_META: Record<AssumptionStatus, { label: string; color: string }> = {
  confirmed: { label: "已確認", color: "green" },
  assumption: { label: "假設·待校正", color: "orange" },
  setting: { label: "平台設定", color: "blue" },
};
