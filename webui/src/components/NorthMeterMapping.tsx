// 驗證中心:北電錶 單線圖 ⇄ EMS 饋線電錶對應。北電錶 EMS 只有 VCB 饋線層級電錶,
// 每台變壓器負載 = 饋線實測 × 拆分比例 (與基準潮流同一套分配:networks/north/provider.meter_report)。
import { Button, Card, Table, Tag, Tooltip } from "antd";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { MeterMappingRow, NorthMeterReport } from "../api/types";
import { downloadCSV, stamp } from "../lib/csv";
import { METHOD, kw } from "./SouthMeterMapping";

export default function NorthMeterMapping() {
  const [data, setData] = useState<NorthMeterReport>();
  const [err, setErr] = useState<string>();
  useEffect(() => { api.northMeters().then(setData).catch((e) => setErr(String(e.message ?? e))); }, []);

  const exportCsv = () => data && downloadCSV(`北電錶_單線圖饋線電錶對應_${stamp()}.csv`, data.rows, [
    { label: "VCB", value: (r) => r.vcb_name },
    { label: "變壓器", value: (r) => r.transformer },
    { label: "容量(kVA)", value: (r) => r.capacity_kva },
    { label: "對應電錶", value: (r) => r.meters.join(" / ") },
    { label: "計算方式", value: (r) => METHOD[r.method].label },
    { label: "說明", value: (r) => r.note },
    { label: "Excel平均負載(kW)", value: (r) => r.excel_kw ?? "" },
    { label: `基準 ${data.base_timestamp} (kW)`, value: (r) => r.base_kw },
    { label: "平均(kW)", value: (r) => r.mean_kw },
    { label: "P95(kW)", value: (r) => r.p95_kw },
    { label: "最大(kW)", value: (r) => r.max_kw },
    { label: "最大負載率(%,pf0.9)", value: (r) => Math.round(r.max_kw / (r.capacity_kva * 0.9) * 100) },
  ]);

  const q = data?.quality;
  return (
    <Card size="small" style={{ marginBottom: 10, borderColor: "#91caff" }}
      title={<span><span style={{ color: "#1677ff" }}>北電錶 單線圖 ⇄ EMS 饋線電錶對應</span> <span style={{ color: "#aaa", fontSize: 11, fontWeight: 400 }}>每台變壓器的負載從哪支電錶來</span></span>}
      extra={data && <Button size="small" onClick={exportCsv}>匯出 CSV</Button>}
      styles={{ body: { padding: "10px 14px" } }}>
      {err && <div style={{ color: "#cf1322", fontSize: 12 }}>載入失敗:{err}</div>}
      {data && q && (
        <>
          <div style={{ fontSize: 12, color: "#666", marginBottom: 8, lineHeight: 1.6 }}>
            北電錶 EMS <b>只有 VCB 饋線層級電錶</b>(VCB1~11 + 總表),沒有逐台電錶 → 每台變壓器 = 饋線實測 × 拆分比例。
            直接實測 <b>{q.method_counts.direct}</b> 台、實測校正拆 <b>{q.method_counts.calibrated}</b> 台、
            容量比例拆(估算)<b style={{ color: "#fa8c16" }}>{q.method_counts.capacity}</b> 台。
            資料 {q.start.slice(0, 10)} ~ {q.end.slice(0, 10)}({q.hours.toLocaleString()} 小時、{q.files.length} 檔);
            平台基準 <b>{data.base_timestamp}</b>,數值為逐時 kW、已做抄表抖動平滑。
          </div>
          <Table<MeterMappingRow> size="small" pagination={false} rowKey="transformer" dataSource={data.rows}
            scroll={{ x: 1000 }}
            columns={[
              { title: "VCB", dataIndex: "vcb", width: 64, onCell: (r, i) => {
                const rows = data.rows; const first = i === 0 || rows[i! - 1].vcb !== r.vcb;
                return { rowSpan: first ? rows.filter((x) => x.vcb === r.vcb).length : 0 };
              } },
              { title: "變壓器", dataIndex: "transformer", width: 110, render: (v, r) => <><b>{v}</b><div style={{ color: "#999", fontSize: 11 }}>{r.capacity_kva} kVA</div></> },
              { title: "對應電錶", dataIndex: "meters", width: 200, render: (ms: string[], r) => (
                <Tooltip title={r.note}><div>{ms.map((m) => <div key={m} style={{ fontSize: 12 }}>{m}</div>)}</div></Tooltip>) },
              { title: "方式", dataIndex: "method", width: 92, render: (m: MeterMappingRow["method"], r) => <Tooltip title={r.note}><Tag color={METHOD[m].color} style={{ margin: 0 }}>{METHOD[m].label}</Tag></Tooltip> },
              { title: <Tooltip title="校園變壓器細部資料「平均負載」—— 原模型使用值">Excel 估值</Tooltip>, dataIndex: "excel_kw", width: 80, align: "right", render: (v) => <span style={{ color: "#999" }}>{kw(v)}</span> },
              { title: "基準時刻", dataIndex: "base_kw", width: 80, align: "right", render: (v) => <b>{kw(v)}</b> },
              { title: "平均", dataIndex: "mean_kw", width: 70, align: "right", render: kw },
              { title: "P95", dataIndex: "p95_kw", width: 70, align: "right", render: kw },
              { title: "最大", dataIndex: "max_kw", width: 70, align: "right", render: kw },
              { title: <Tooltip title="最大 ÷ (容量 × pf 0.9)">最大負載率</Tooltip>, key: "ratio", width: 84, align: "right",
                render: (_, r) => { const p = r.max_kw / (r.capacity_kva * 0.9) * 100; return <span style={{ color: p >= 80 ? "#fa8c16" : "#333" }}>{p.toFixed(0)}%</span>; } },
            ]} />

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 12, fontSize: 12, lineHeight: 1.65 }}>
            <div>
              <div style={{ fontWeight: 600, color: "#1677ff", marginBottom: 2 }}>拆分方式</div>
              <div>• <Tag color="green" style={{ margin: 0 }}>直接</Tag> 饋線上只有這一台(VCB4 P、VCB7 C/D、VCB9 J):饋線實測 = 變壓器負載。</div>
              <div>• <Tag color="cyan" style={{ margin: 0 }}>實測校正拆</Tag> VCB3:依各棟實測用電比例(L,Q,R 用電 2023/5 平日 08–18 平均)拆給 K/L/Q/R。</div>
              <div>• <Tag style={{ margin: 0 }}>容量比例拆</Tag> 其餘饋線:依變壓器容量比例拆 → <b>逐台數值為估算</b>,饋線總量為實測。</div>
              <div>• 守恆:每條饋線各台加總 = 饋線實測;基準時刻全部加總 = 平台基準 {kw(data.rows.reduce((a, r) => a + r.base_kw, 0))} kW。</div>
            </div>
            <div>
              <div style={{ fontWeight: 600, color: "#389e0d", marginBottom: 2 }}>資料品質</div>
              <div>• 缺漏 {q.missing_hours} 小時、空值 {q.nan_values} 筆、負值 {q.negatives} 筆 → 無需清洗(與南電錶不同)。</div>
              <div>• 抄表時點抖動(相鄰小時一高一低)→ [¼,½,¼] 平滑,總能量守恆:全期尖峰 原始 {kw(q.raw_peak_kw)} → 平滑 {kw(q.smoothed_peak_kw)} kW。</div>
              <div>• VCB12 為純電容補償饋線,不對應負載。</div>
              <div>• 要得到逐台實測,需在各變壓器二次側加裝電錶(或向 EMS 廠商確認是否已有點位)。</div>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}
