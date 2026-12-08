// N-1 事故掃描:輪流停用每個 VCB / 饋線電纜 / 變壓器,依停電影響排名 (基準尖峰時刻)。
import { Alert, Button, Segmented, Spin, Table, Tag, Tooltip } from "antd";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { N1Report, N1Row, N1Severity } from "../api/types";
import { downloadCSV, stamp } from "../lib/csv";

const SEV: Record<N1Severity, { label: string; color: string; tip: string }> = {
  critical: { label: "嚴重", color: "red", tip: "停電 ≥ 全網 20%,或其餘網路出現電壓/過載問題" },
  high: { label: "高", color: "volcano", tip: "停電 ≥ 全網 5%" },
  medium: { label: "中", color: "gold", tip: "有停電但 < 5%,或功因明顯變差" },
  low: { label: "低", color: "green", tip: "無停電、無其他影響" },
};
const KIND = { vcb: "VCB", feeder: "電纜", trafo: "變壓器" } as const;

export default function N1ContingencyTable({ net, netName }: { net: string; netName: string }) {
  const [data, setData] = useState<N1Report>();
  const [err, setErr] = useState<string>();
  const [kind, setKind] = useState<"all" | N1Row["kind"]>("all");
  useEffect(() => {
    setData(undefined); setErr(undefined);
    api.contingency().then(setData).catch((e) => setErr(String(e.message ?? e)));
  }, [net]);
  const rows = useMemo(() => (data?.rows ?? []).filter((r) => kind === "all" || r.kind === kind), [data, kind]);

  if (err) return <Alert type="error" message={`N-1 掃描失敗:${err}`} />;
  if (!data) return <Spin tip="逐一停用設備並重算潮流…" style={{ display: "block", marginTop: 80 }}><div /></Spin>;
  const maxKw = Math.max(1, ...data.rows.map((r) => r.lost_kw));
  const exportCsv = () => downloadCSV(`N-1事故掃描_${netName}_${stamp()}.csv`, data.rows, [
    { label: "嚴重度", value: (r) => SEV[r.severity].label }, { label: "類別", value: (r) => KIND[r.kind] },
    { label: "故障設備", value: (r) => r.label }, { label: "同等情況", value: (r) => r.also.join(" / ") },
    { label: "停電負載(kW)", value: (r) => r.lost_kw }, { label: "占全網(%)", value: (r) => r.lost_share_pct },
    { label: "停電建物", value: (r) => r.buildings.join(" / ") }, { label: "停電變壓器", value: (r) => r.transformers.join(" / ") },
    { label: "受困微電網設備", value: (r) => r.stranded_ders.join(" / ") },
    { label: "台電無功變化(kvar)", value: (r) => r.grid_q_delta_kvar ?? "" }, { label: "其他影響", value: (r) => r.issues.join(" / ") },
  ]);
  return (
    <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <b style={{ fontSize: 13 }}>N-1 事故掃描 · {netName}</b>
        {(Object.keys(SEV) as N1Severity[]).filter((s) => data.counts[s]).map((s) => (
          <Tooltip key={s} title={SEV[s].tip}><Tag color={SEV[s].color} style={{ margin: 0 }}>{SEV[s].label} {data.counts[s]}</Tag></Tooltip>
        ))}
        <span style={{ flex: 1 }} />
        <Segmented size="small" value={kind} onChange={(v) => setKind(v as typeof kind)}
          options={[{ label: "全部", value: "all" }, { label: "VCB 跳脫", value: "vcb" }, { label: "電纜", value: "feeder" }, { label: "變壓器", value: "trafo" }]} />
        <Button size="small" onClick={exportCsv}>匯出 CSV</Button>
      </div>
      <div style={{ fontSize: 12, color: "#666", lineHeight: 1.6 }}>
        輪流讓單一設備停用({data.rows.length} 種情況),負載用平台基準尖峰 {data.base_total_kw.toLocaleString()} kW(最壞情況)。
        <b>目前模型為輻射狀、沒有聯絡開關</b> → 故障點下游全部停電、無法轉供;實際若有備援聯絡開關,停電範圍會更小。
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: "auto" }}>
        <Table<N1Row> size="small" rowKey={(r) => `${r.kind}:${r.target}`} dataSource={rows} pagination={false} sticky
          columns={[
            { title: "嚴重度", dataIndex: "severity", width: 66, render: (s: N1Severity) => <Tooltip title={SEV[s].tip}><Tag color={SEV[s].color} style={{ margin: 0 }}>{SEV[s].label}</Tag></Tooltip> },
            { title: "故障設備", dataIndex: "label", width: 280, render: (v, r) => (
              <><Tag style={{ fontSize: 10, marginInlineEnd: 4 }}>{KIND[r.kind]}</Tag><b>{v}</b>
                {r.also.length > 0 && <div style={{ fontSize: 11, color: "#999" }}>同:{r.also.join("、")}</div>}</>) },
            { title: "停電負載", dataIndex: "lost_kw", width: 170, render: (v: number, r) => (
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <div style={{ flex: 1, height: 8, background: "#f0f0f0", borderRadius: 4 }}>
                  <div style={{ width: `${(v / maxKw) * 100}%`, height: "100%", borderRadius: 4, background: r.severity === "critical" ? "#ff4d4f" : r.severity === "high" ? "#fa8c16" : "#fadb14" }} />
                </div>
                <span style={{ width: 92, textAlign: "right", fontSize: 12 }}><b>{v.toFixed(0)}</b> kW <span style={{ color: "#999" }}>{r.lost_share_pct.toFixed(1)}%</span></span>
              </div>) },
            { title: "停電範圍", key: "scope", render: (_, r) => r.buildings.length === 0 ? <span style={{ color: "#999" }}>—</span> : (
              <Tooltip title={<div>變壓器:{r.transformers.join("、")}</div>}>
                <span style={{ fontSize: 12 }}>{r.buildings.length} 處:{r.buildings.slice(0, 4).join("、")}{r.buildings.length > 4 ? ` 等` : ""}</span>
              </Tooltip>) },
            { title: <Tooltip title="故障後與台電斷開的太陽能/儲能/發電機;目前不模擬孤島運轉">受困微電網</Tooltip>, dataIndex: "stranded_ders", width: 150,
              render: (d: string[]) => d.length ? <span style={{ fontSize: 12, color: "#d46b08" }}>{d.join("、")}</span> : <span style={{ color: "#ccc" }}>—</span> },
            { title: "其他影響", dataIndex: "issues", width: 200, render: (i: string[]) => i.length ? <span style={{ fontSize: 12, color: "#cf1322" }}>{i.join("、")}</span> : <span style={{ color: "#ccc" }}>—</span> },
          ]} />
      </div>
    </div>
  );
}
