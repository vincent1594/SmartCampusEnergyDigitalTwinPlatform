// 短路分析 (IEC 60909):左側參數 + 右側結果。結果另交給地圖以「遮斷容量使用率」上色。
import { Alert, Button, InputNumber, Segmented, Tag, Tooltip } from "antd";
import { useState } from "react";
import type { ShortCircuitParams, ShortCircuitReport, ShortCircuitRow } from "../../api/types";
import { downloadCSV, stamp } from "../../lib/csv";
import { assume } from "../../lib/assumptions";

export const SC_DEFAULTS: ShortCircuitParams = {   // config/assumptions.toml
  s_sc_mva: assume("sc_tpc_mva"), rx: assume("sc_rx"), hv_rating_ka: assume("sc_hv_rating_ka"), lv_rating_ka: assume("sc_lv_rating_ka"),
};
const ST = { fail: { label: "不足", color: "red" }, warn: { label: "注意", color: "orange" }, ok: { label: "合格", color: "green" } } as const;

const Field = ({ label, tip, children }: { label: string; tip: string; children: React.ReactNode }) => (
  <div style={{ marginBottom: 8 }}>
    <Tooltip title={tip}><div style={{ color: "#888", fontSize: 12, marginBottom: 2, cursor: "help" }}>{label} ⓘ</div></Tooltip>
    {children}
  </div>
);

export function ShortCircuitParamsPanel({ value, onChange, onRun, running }: {
  value: ShortCircuitParams; onChange: (v: ShortCircuitParams) => void; onRun: () => void; running: boolean;
}) {
  const set = (k: keyof ShortCircuitParams) => (v: number | null) => v != null && onChange({ ...value, [k]: v });
  const ik = value.s_sc_mva / (Math.sqrt(3) * 11.4);
  return (
    <>
      <div style={{ color: "#666", fontSize: 12, lineHeight: 1.6, marginBottom: 8 }}>
        IEC 60909 三相最大短路電流:算出每條母線故障時的電流,對照斷路器遮斷容量,找出<b>斷路器啟斷不了</b>的地方。
      </div>
      <Field label="台電受電點短路容量" tip="台電 11.4 kV 受電點的三相短路容量。台電未公開統一值,預設 250 MVA 為教科書常用假設;請向台電索取該饋線實際值">
        <InputNumber size="small" style={{ width: "100%" }} min={10} max={5000} step={50} value={value.s_sc_mva} onChange={set("s_sc_mva")} addonAfter="MVA" />
        <div style={{ fontSize: 11, color: "#999", marginTop: 2 }}>≈ {ik.toFixed(1)} kA @ 11.4 kV <Tag color="gold" style={{ fontSize: 10, marginInlineStart: 4 }}>假設值</Tag></div>
      </Field>
      <Field label="電源 R/X" tip="台電系統阻抗的電阻/電抗比,影響峰值電流 ip;一般 0.1">
        <InputNumber size="small" style={{ width: "100%" }} min={0.01} max={1} step={0.05} value={value.rx} onChange={set("rx")} />
      </Field>
      <Field label="高壓 VCB 遮斷容量" tip="11.4 kV 真空斷路器額定短路啟斷電流,常見 12.5 / 20 / 25 kA;請依銘牌">
        <InputNumber size="small" style={{ width: "100%" }} min={1} max={100} value={value.hv_rating_ka} onChange={set("hv_rating_ka")} addonAfter="kA" />
      </Field>
      <Field label="低壓主斷路器遮斷容量" tip="各變壓器二次側主斷路器 (ACB/MCCB) 額定極限短路啟斷容量 Icu;請依銘牌。目前所有低壓主斷路器共用此值">
        <InputNumber size="small" style={{ width: "100%" }} min={1} max={200} value={value.lv_rating_ka} onChange={set("lv_rating_ka")} addonAfter="kA" />
      </Field>
      <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
        <Button type="primary" block loading={running} onClick={onRun}>執行短路分析</Button>
        <Button onClick={() => onChange(SC_DEFAULTS)}>預設</Button>
      </div>
    </>
  );
}

export function ShortCircuitResults({ data, netName, selected, onSelect }: {
  data: ShortCircuitReport; netName: string; selected: string | null; onSelect: (bus: string | null) => void;
}) {
  const [level, setLevel] = useState<"all" | "HV" | "LV">("LV");
  const rows = data.rows.filter((r) => level === "all" || r.level === level);
  const exportCsv = () => downloadCSV(`短路分析_${netName}_${stamp()}.csv`, data.rows, [
    { label: "母線", value: (r) => r.bus }, { label: "電壓(kV)", value: (r) => r.vn_kv },
    { label: "變壓器", value: (r) => r.transformer ?? "" }, { label: "容量(kVA)", value: (r) => r.capacity_kva ?? "" },
    { label: "建物", value: (r) => r.building_names.join(" / ") },
    { label: "I\"k(kA)", value: (r) => r.ikss_ka }, { label: "ip(kA)", value: (r) => r.ip_ka }, { label: "Ith(kA)", value: (r) => r.ith_ka },
    { label: "遮斷容量(kA)", value: (r) => r.rating_ka }, { label: "使用率(%)", value: (r) => r.usage_pct }, { label: "判定", value: (r) => ST[r.status].label },
  ]);
  const sel = data.rows.find((r) => r.bus === selected);
  return (
    <div style={{ fontSize: 13 }}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 8 }}>
        <Kpi label="高壓最大 I″k" value={`${data.max_hv_ka.toFixed(1)} kA`} />
        <Kpi label="低壓最大 I″k" value={`${data.max_lv_ka.toFixed(1)} kA`} />
      </div>
      <div style={{ display: "flex", gap: 4, alignItems: "center", marginBottom: 6 }}>
        <Tag color="red" style={{ margin: 0 }}>不足 {data.counts.fail}</Tag>
        <Tag color="orange" style={{ margin: 0 }}>注意 {data.counts.warn}</Tag>
        <Tag color="green" style={{ margin: 0 }}>合格 {data.counts.ok}</Tag>
        <span style={{ flex: 1 }} />
        <Button size="small" type="link" style={{ padding: 0 }} onClick={exportCsv}>匯出</Button>
      </div>
      {sel && (
        <div style={{ background: "#f6f8fc", border: "1px solid #e3e8f2", borderRadius: 6, padding: 8, marginBottom: 8, fontSize: 12, lineHeight: 1.7 }}>
          <b>{sel.bus}</b> <span style={{ color: "#999" }}>{sel.vn_kv} kV</span>
          {sel.transformer && <div>變壓器 {sel.transformer}({sel.capacity_kva} kVA,%Z {sel.vk_percent})</div>}
          {sel.building_names.length > 0 && <div>建物:{sel.building_names.join("、")}</div>}
          <div>I″k <b>{sel.ikss_ka} kA</b>、峰值 ip {sel.ip_ka} kA、1 秒熱等效 Ith {sel.ith_ka} kA</div>
          <div>遮斷容量 {sel.rating_ka} kA → 使用率 <b style={{ color: sel.status === "fail" ? "#cf1322" : sel.status === "warn" ? "#d46b08" : "#389e0d" }}>{sel.usage_pct}%</b></div>
        </div>
      )}
      {(() => {
        const hv = data.rows.filter((r) => r.level === "HV");
        const bad = hv.filter((r) => r.status !== "ok").length;
        return (
          <div style={{ fontSize: 12, color: "#666", marginBottom: 6 }}>
            高壓 11.4 kV 母線 {hv.length} 條:I″k {Math.min(...hv.map((r) => r.ikss_ka)).toFixed(1)}–{data.max_hv_ka.toFixed(1)} kA,
            {bad ? <b style={{ color: "#cf1322" }}> {bad} 條超過 VCB {data.inputs.hv_rating_ka} kA</b> : <span style={{ color: "#389e0d" }}> 全部在 VCB {data.inputs.hv_rating_ka} kA 以內</span>}
          </div>
        );
      })()}
      <Segmented block size="small" value={level} onChange={(v) => setLevel(v as typeof level)} style={{ marginBottom: 6 }}
        options={[{ label: "低壓主斷路器", value: "LV" }, { label: "高壓 11.4kV", value: "HV" }, { label: "全部", value: "all" }]} />
      {rows.map((r) => (
        <div key={r.bus} onClick={() => onSelect(r.bus === selected ? null : r.bus)}
          style={{ display: "grid", gridTemplateColumns: "44px 1fr auto", gap: 6, alignItems: "center", padding: "4px 6px", cursor: "pointer", borderRadius: 4,
            background: r.bus === selected ? "#e6f4ff" : undefined }}>
          <Tag color={ST[r.status].color} style={{ margin: 0, fontSize: 11, textAlign: "center" }}>{ST[r.status].label}</Tag>
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {r.transformer ?? r.bus} <span style={{ color: "#aaa", fontSize: 11 }}>{r.vn_kv < 1 ? `${Math.round(r.vn_kv * 1000)}V` : `${r.vn_kv}kV`}</span>
          </span>
          <span style={{ fontSize: 12, textAlign: "right" }}><b>{r.ikss_ka.toFixed(1)}</b> kA <span style={{ color: "#999" }}>{r.usage_pct.toFixed(0)}%</span></span>
        </div>
      ))}
      <Alert type="info" showIcon style={{ marginTop: 10, fontSize: 11.5 }} message={
        <span>台電短路容量與遮斷容量為<b>假設值</b>,取得台電資料與斷路器銘牌後填入即為正式檢核。{data.der_note && `${data.der_note}。`}未含單相接地故障。</span>} />
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ background: "#fafafa", border: "1px solid #f0f0f0", borderRadius: 6, padding: "6px 8px" }}>
      <div style={{ fontSize: 11, color: "#999" }}>{label}</div>
      <div style={{ fontSize: 16, fontWeight: 700 }}>{value}</div>
    </div>
  );
}

/** 地圖上色:每棟取其低壓母線最高的遮斷容量使用率 */
export function scRatioByBuildingId(data: ShortCircuitReport): Map<string, number> {
  const m = new Map<string, number>();
  for (const r of data.rows) for (const b of r.buildings) m.set(b, Math.max(m.get(b) ?? 0, r.usage_pct));
  return m;
}
export type { ShortCircuitRow };
