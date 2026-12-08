// N-1 事故掃描:左側說明 + 執行;右側依嚴重度排名的清單,點選後地圖以紅色標出停電範圍。
import { Alert, Button, Segmented, Tag, Tooltip } from "antd";
import { useState } from "react";
import type { N1Report, N1Row, N1Severity } from "../../api/types";
import { downloadCSV, stamp } from "../../lib/csv";

const SEV: Record<N1Severity, { label: string; color: string; tip: string }> = {
  critical: { label: "嚴重", color: "red", tip: "停電 ≥ 全網 20%,或其餘網路出現電壓/過載問題" },
  high: { label: "高", color: "volcano", tip: "停電 ≥ 全網 5%" },
  medium: { label: "中", color: "gold", tip: "有停電但 < 5%,或功因明顯變差" },
  low: { label: "低", color: "green", tip: "無停電、無其他影響" },
};
const KIND = { vcb: "VCB", feeder: "電纜", trafo: "變壓器" } as const;
export const n1Key = (r: N1Row) => `${r.kind}:${r.target}`;

export function N1ParamsPanel({ onRun, running }: { onRun: () => void; running: boolean }) {
  return (
    <>
      <div style={{ color: "#666", fontSize: 12, lineHeight: 1.7, marginBottom: 10 }}>
        輪流讓<b>單一設備</b>故障停用(每個 VCB 跳脫、每條饋線電纜、每台變壓器),
        以平台基準尖峰負載評估:停電多少 kW、哪些建物停電、哪些微電網設備被切離,其餘網路電壓與功因是否受影響,並依嚴重度排名。
      </div>
      <Button type="primary" block loading={running} onClick={onRun}>執行 N-1 掃描</Button>
      <Alert type="warning" showIcon style={{ marginTop: 10, fontSize: 11.5 }}
        message={<span>目前模型為<b>輻射狀、沒有聯絡開關</b>:故障點下游全部停電、無法轉供。若現場有備援聯絡開關,實際停電範圍會更小。</span>} />
    </>
  );
}

export function N1Results({ data, netName, selected, onSelect }: {
  data: N1Report; netName: string; selected: string | null; onSelect: (k: string | null) => void;
}) {
  const [kind, setKind] = useState<"all" | N1Row["kind"]>("all");
  const rows = data.rows.filter((r) => kind === "all" || r.kind === kind);
  const maxKw = Math.max(1, ...data.rows.map((r) => r.lost_kw));
  const sel = data.rows.find((r) => n1Key(r) === selected);
  const exportCsv = () => downloadCSV(`N-1事故掃描_${netName}_${stamp()}.csv`, data.rows, [
    { label: "嚴重度", value: (r) => SEV[r.severity].label }, { label: "類別", value: (r) => KIND[r.kind] },
    { label: "故障設備", value: (r) => r.label }, { label: "同等情況", value: (r) => r.also.join(" / ") },
    { label: "停電負載(kW)", value: (r) => r.lost_kw }, { label: "占全網(%)", value: (r) => r.lost_share_pct },
    { label: "停電建物", value: (r) => r.buildings.join(" / ") }, { label: "停電變壓器", value: (r) => r.transformers.join(" / ") },
    { label: "受困微電網設備", value: (r) => r.stranded_ders.join(" / ") },
    { label: "台電無功變化(kvar)", value: (r) => r.grid_q_delta_kvar ?? "" }, { label: "其他影響", value: (r) => r.issues.join(" / ") },
  ]);
  return (
    <div style={{ fontSize: 13 }}>
      <div style={{ display: "flex", gap: 4, alignItems: "center", marginBottom: 6, flexWrap: "wrap" }}>
        {(Object.keys(SEV) as N1Severity[]).filter((s) => data.counts[s]).map((s) => (
          <Tooltip key={s} title={SEV[s].tip}><Tag color={SEV[s].color} style={{ margin: 0 }}>{SEV[s].label} {data.counts[s]}</Tag></Tooltip>
        ))}
        <span style={{ flex: 1 }} />
        <Button size="small" type="link" style={{ padding: 0 }} onClick={exportCsv}>匯出</Button>
      </div>
      {sel && (
        <div style={{ background: "#fff1f0", border: "1px solid #ffccc7", borderRadius: 6, padding: 8, marginBottom: 8, fontSize: 12, lineHeight: 1.7 }}>
          <b>{sel.label}</b>
          {sel.also.length > 0 && <div style={{ color: "#999" }}>同:{sel.also.join("、")}</div>}
          <div>停電 <b style={{ color: "#cf1322" }}>{sel.lost_kw.toFixed(0)} kW</b>(全網 {sel.lost_share_pct}%)</div>
          {sel.buildings.length > 0 && <div>建物:{sel.buildings.join("、")}</div>}
          {sel.stranded_ders.length > 0 && <div style={{ color: "#d46b08" }}>切離微電網:{sel.stranded_ders.join("、")}</div>}
          {sel.issues.length > 0 && <div style={{ color: "#cf1322" }}>{sel.issues.join("、")}</div>}
        </div>
      )}
      <Segmented block size="small" value={kind} onChange={(v) => setKind(v as typeof kind)} style={{ marginBottom: 6 }}
        options={[{ label: "全部", value: "all" }, { label: "VCB", value: "vcb" }, { label: "電纜", value: "feeder" }, { label: "變壓器", value: "trafo" }]} />
      {rows.map((r) => {
        const k = n1Key(r);
        return (
          <div key={k} onClick={() => onSelect(k === selected ? null : k)}
            style={{ padding: "4px 6px", cursor: "pointer", borderRadius: 4, background: k === selected ? "#fff1f0" : undefined }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <Tag color={SEV[r.severity].color} style={{ margin: 0, fontSize: 11 }}>{SEV[r.severity].label}</Tag>
              <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.label}</span>
              <span style={{ fontSize: 12 }}><b>{r.lost_kw.toFixed(0)}</b> kW</span>
            </div>
            <div style={{ height: 4, background: "#f5f5f5", borderRadius: 2, marginTop: 3 }}>
              <div style={{ width: `${(r.lost_kw / maxKw) * 100}%`, height: "100%", borderRadius: 2, background: r.severity === "critical" ? "#ff4d4f" : r.severity === "high" ? "#fa8c16" : "#fadb14" }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
