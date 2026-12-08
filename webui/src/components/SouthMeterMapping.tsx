// 驗證中心:南電錶 單線圖 ⇄ EMS 電錶對應表 + 電錶層級驗證 + 資料清洗紀錄。
// 資料全來自後端 /api/south/assets/meters (networks/south/data/meter_map.py 為唯一真相來源)。
import { Button, Card, Table, Tag, Tooltip } from "antd";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { MeterMappingRow, MeterReport } from "../api/types";
import { downloadCSV, stamp } from "../lib/csv";

export const METHOD: Record<MeterMappingRow["method"], { label: string; color: string; tip: string }> = {
  direct: { label: "直接", color: "green", tip: "變壓器 = 對應電錶直接相加" },
  split: { label: "比例拆", color: "orange", tip: "多台變壓器共用一支總表,依 Excel 平均負載比例拆分 (假設)" },
  scaled: { label: "殘差分攤", color: "blue", tip: "分表 × (E01 總表 / Σ分表),把未設分表的殘差依比例分攤,使 E 棟 5 台加總 = E01" },
  fallback: { label: "實測+暫代", color: "gold", tip: "主電錶實測;主電錶缺值時段以替代估算暫代,該日標為經修正、不參與基準挑選" },
  calibrated: { label: "實測校正拆", color: "cyan", tip: "饋線實測依各棟實測用電比例拆分" },
  capacity: { label: "容量比例拆", color: "default", tip: "饋線實測依變壓器容量比例拆分 (估算,未經逐台量測)" },
};

export const kw = (v: number | null | undefined) => (v == null ? "—" : v.toLocaleString(undefined, { maximumFractionDigits: 1 }));

export default function SouthMeterMapping() {
  const [data, setData] = useState<MeterReport>();
  const [err, setErr] = useState<string>();
  useEffect(() => { api.metersOf("south").then(setData).catch((e) => setErr(String(e.message ?? e))); }, []);

  const exportCsv = () => data && downloadCSV(`南電錶_單線圖電錶對應_${stamp()}.csv`, data.rows, [
    { label: "VCB", value: (r) => r.vcb_name },
    { label: "變壓器", value: (r) => r.transformer },
    { label: "容量(kVA)", value: (r) => r.capacity_kva },
    { label: "對應電錶", value: (r) => r.meters.join(" + ") },
    { label: "計算方式", value: (r) => METHOD[r.method].label },
    { label: "說明", value: (r) => r.note },
    { label: "Excel平均負載(kW)", value: (r) => r.excel_kw ?? "" },
    { label: `基準 ${data.base_timestamp} (kW)`, value: (r) => r.base_kw },
    { label: "實測平均(kW)", value: (r) => r.mean_kw },
    { label: "實測P95(kW)", value: (r) => r.p95_kw },
    { label: "實測最大(kW)", value: (r) => r.max_kw },
    { label: "最大負載率(%,pf0.9)", value: (r) => Math.round(r.max_kw / (r.capacity_kva * 0.9) * 100) },
    { label: "資料完整度(%)", value: (r) => r.coverage_pct },
  ]);

  const q = data?.quality;
  return (
    <Card size="small" style={{ marginBottom: 10, borderColor: "#b7eb8f" }}
      title={<span><span style={{ color: "#389e0d" }}>✓ 南電錶 單線圖 ⇄ EMS 電錶對應</span> <span style={{ color: "#aaa", fontSize: 11, fontWeight: 400 }}>每台變壓器的負載從哪支電錶來</span></span>}
      extra={data && <Button size="small" onClick={exportCsv}>匯出 CSV</Button>}
      styles={{ body: { padding: "10px 14px" } }}>
      {err && <div style={{ color: "#cf1322", fontSize: 12 }}>載入失敗:{err}</div>}
      {data && q && (
        <>
          <div style={{ fontSize: 12, color: "#666", marginBottom: 8, lineHeight: 1.6 }}>
            資料:EMS 逐時電錶 {q.start.slice(0, 10)} ~ {q.end.slice(0, 10)}({q.hours.toLocaleString()} 小時、{q.files.length} 檔)。
            平台基準 = 全期系統尖峰 <b>{data.base_timestamp}</b>(只從未經清洗修正的日子挑選)。
            數值為逐時 kW,已做抄表抖動平滑。
          </div>
          <Table<MeterMappingRow> size="small" pagination={false} rowKey="transformer" dataSource={data.rows}
            scroll={{ x: 1100 }}
            columns={[
              { title: "VCB", dataIndex: "vcb", width: 64, onCell: (r, i) => {
                const rows = data.rows; const first = i === 0 || rows[i! - 1].vcb !== r.vcb;
                return { rowSpan: first ? rows.filter((x) => x.vcb === r.vcb).length : 0 };
              } },
              { title: "變壓器", dataIndex: "transformer", width: 92, render: (v, r) => <><b>{v}</b><div style={{ color: "#999", fontSize: 11 }}>{r.capacity_kva} kVA</div></> },
              { title: "對應電錶 (Excel 欄名)", dataIndex: "meters", width: 260, render: (ms: string[], r) => (
                <Tooltip title={r.note}><div>{ms.map((m) => <div key={m} style={{ fontSize: 12 }}>{m}</div>)}
                  <div style={{ color: "#999", fontSize: 11 }}>{r.note}</div></div></Tooltip>) },
              { title: "方式", dataIndex: "method", width: 80, render: (m: MeterMappingRow["method"]) => <Tooltip title={METHOD[m].tip}><Tag color={METHOD[m].color} style={{ margin: 0 }}>{METHOD[m].label}</Tag></Tooltip> },
              { title: <Tooltip title="各站變壓器規格容量資料.xlsx「平均負載」—— 原模型使用值">Excel 估值</Tooltip>, dataIndex: "excel_kw", width: 80, align: "right", render: (v) => <span style={{ color: "#999" }}>{kw(v)}</span> },
              { title: "基準時刻", dataIndex: "base_kw", width: 80, align: "right", render: (v) => <b>{kw(v)}</b> },
              { title: "實測平均", dataIndex: "mean_kw", width: 80, align: "right", render: kw },
              { title: "P95", dataIndex: "p95_kw", width: 70, align: "right", render: kw },
              { title: "最大", dataIndex: "max_kw", width: 70, align: "right", render: kw },
              { title: <Tooltip title="實測最大 ÷ (容量 × pf 0.9)">最大負載率</Tooltip>, key: "ratio", width: 84, align: "right",
                render: (_, r) => { const p = r.max_kw / (r.capacity_kva * 0.9) * 100; return <span style={{ color: p >= 80 ? "#fa8c16" : "#333" }}>{p.toFixed(0)}%</span>; } },
              { title: "完整度", dataIndex: "coverage_pct", width: 70, align: "right", render: (v) => `${v}%` },
            ]} />

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 12, fontSize: 12, lineHeight: 1.65 }}>
            <div>
              <div style={{ fontWeight: 600, color: "#389e0d", marginBottom: 2 }}>電錶層級驗證</div>
              <div>• <b>PM_H101 MVCB 總盤</b> 為 EMS 計算的虛擬總表:逐時 = 其他 9 支表加總({q.h101_equals_sum9_pct}% 小時一致),非實體量測,不採用。</div>
              <div>• <b style={{ color: "#cf1322" }}>PM_H104 MP3 盤讀值不可用</b>:MP3(300kVA→H2)與 MP1(1000kVA)接在不同變壓器,但 H104 = 1.005 × H103 + 小量(R² 0.994)→ 實際量到 MP1,採用會重複計入。南側總量 = H101 − H104。</div>
              <div>• <b>PM_H201 H2棟1F</b> 代表 H2 棟(育成中心):{q.h201_offline.live_from.slice(0, 10)} 才上線,另離線 {q.h201_offline.runs.filter((r) => r.start > q.h201_offline.live_from).map((r) => `${r.start.slice(0, 10)} ${r.hours}h`).join("、")};缺值共 {q.h201_offline.hours.toLocaleString()} 小時以 H104 − H103 暫代。</div>
              <div>• <b>PM_E01</b> ≈ E02~E06 + 約 14 kW 未設分表迴路 → 依比例分攤到 E 棟 5 台。</div>
              <div>• <b>PM_U01 VCB-A</b> 為優活館總表(MPA 盤 U02 約佔 70%,為其分表)。</div>
              <div>• <b>PM_H106</b> 全期為 0(空表);VCB6 用 PM_H107。</div>
              <div>• 守恆檢查:14 台變壓器加總 = 系統總量;E 棟 5 台加總 = E01(誤差 &lt; 10⁻⁹ kW)。</div>
            </div>
            <div>
              <div style={{ fontWeight: 600, color: "#1677ff", marginBottom: 2 }}>資料清洗紀錄</div>
              <div>• 全表停擺 {q.outage_hours} 小時:</div>
              <div style={{ paddingLeft: 12 }}>
                補傳累積值攤回 {q.catchup_spread.length} 段({q.catchup_spread.map((e) => `${e.start.slice(0, 10)} ${e.hours}h`).join("、")})
              </div>
              <div style={{ paddingLeft: 12 }}>
                短斷線 {q.absorbed_gaps} 次(2022/11/24–12/09 每 4 小時缺 1 筆):讀值已含缺漏時段能量 → 補形狀後等比例縮回原能量
                (縮放 {q.absorbed_regions.map((r) => r.scale).join("、")})
              </div>
              <div style={{ paddingLeft: 12 }}>長斷線遺失 {q.lost_gaps} 段 {q.lost_hours} 小時</div>
              <div>• 負值 {Object.entries(q.negatives).map(([k, v]) => `${k} ${v} 筆`).join("、") || "無"};單表離群 {Object.values(q.outliers).reduce((a, b) => a + b, 0)} 筆 → 缺值</div>
              <div>• 內插 {q.interpolated_hours} 小時(≤ 3h);仍缺 {q.excluded_hours} 小時排除</div>
              <div>• 抄表時點抖動(相鄰小時一高一低)→ [¼,½,¼] 平滑,總能量守恆</div>
              <div>• 經修正的 {q.adjusted_day_count} 天不參與基準尖峰挑選</div>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}
