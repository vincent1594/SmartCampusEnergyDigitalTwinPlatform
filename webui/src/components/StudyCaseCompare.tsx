// 方案比較:已存方案並排 (現況 + 各方案),指標逐列;可刪除、改名、匯出。
import { Button, Checkbox, Empty, Input, Popconfirm, Table, Tag, Tooltip } from "antd";
import { useMemo, useState } from "react";
import { downloadCSV, stamp } from "../lib/csv";
import type { StudyCase, StudyMetrics } from "../lib/studyCases";

type Metric = { key: keyof StudyMetrics; label: string; unit: string; digits: number; worseWhenUp: boolean };
const METRICS: Metric[] = [
  { key: "total_load_kw", label: "總負載", unit: "kW", digits: 0, worseWhenUp: true },
  { key: "grid_import_kw", label: "台電購電", unit: "kW", digits: 0, worseWhenUp: true },
  { key: "system_loss_kw", label: "系統損耗", unit: "kW", digits: 1, worseWhenUp: true },
  { key: "der_generation_kw", label: "微電網發電", unit: "kW", digits: 1, worseWhenUp: false },
  { key: "min_voltage_pu", label: "最低電壓", unit: "pu", digits: 4, worseWhenUp: false },
  { key: "max_transformer_load_ratio_percent", label: "最大變壓器負載率", unit: "%", digits: 1, worseWhenUp: true },
  { key: "max_feeder_load_ratio_percent", label: "最大饋線負載率", unit: "%", digits: 1, worseWhenUp: true },
  { key: "fail", label: "檢核不合格", unit: "項", digits: 0, worseWhenUp: true },
  { key: "warn", label: "檢核注意", unit: "項", digits: 0, worseWhenUp: true },
];

export default function StudyCaseCompare({ cases, onRemove, onRename, netName }: {
  cases: StudyCase[]; onRemove: (id: string) => void; onRename: (id: string, name: string) => void; netName: string;
}) {
  const [picked, setPicked] = useState<string[] | null>(null);   // null = 全選
  const sel = cases.filter((c) => picked == null || picked.includes(c.id));
  const base = cases[0]?.base;
  const data = useMemo(() => METRICS.map((m) => ({ m })), []);
  if (!cases.length) return <Empty style={{ paddingTop: 60 }} description={<span>還沒有方案<br /><span style={{ fontSize: 12, color: "#999" }}>執行模擬後,在右側按「儲存為方案」</span></span>} />;
  const cell = (m: Metric, v: number, ref?: number) => {
    const txt = `${v.toLocaleString(undefined, { maximumFractionDigits: m.digits, minimumFractionDigits: m.unit === "pu" ? m.digits : 0 })}`;
    if (ref == null || Math.abs(v - ref) < 10 ** -(m.digits + 1)) return <span>{txt}</span>;
    const worse = m.worseWhenUp ? v > ref : v < ref;
    return <span style={{ color: worse ? "#cf1322" : "#389e0d", fontWeight: 600 }}>{txt}</span>;
  };
  const exportCsv = () => downloadCSV(`方案比較_${netName}_${stamp()}.csv`, METRICS, [
    { label: "指標", value: (m) => `${m.label} (${m.unit})` },
    { label: "現況", value: (m) => (base ? base[m.key] : "") as string | number },
    ...sel.map((c) => ({ label: c.name, value: (m: Metric) => c.result[m.key] as string | number })),
  ]);
  return (
    <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <b style={{ fontSize: 13 }}>方案比較 · {netName}</b>
        <span style={{ fontSize: 12, color: "#999" }}>綠 = 比現況好、紅 = 比現況差</span>
        <span style={{ flex: 1 }} />
        <Checkbox.Group value={picked ?? cases.map((c) => c.id)} onChange={(v) => setPicked(v as string[])}
          options={cases.map((c) => ({ label: c.name, value: c.id }))} />
        <Button size="small" onClick={exportCsv}>匯出 CSV</Button>
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: "auto" }}>
        <Table size="small" pagination={false} rowKey={(r) => r.m.key} dataSource={data} scroll={{ x: 200 + 150 * (sel.length + 1) }}
          columns={[
            { title: "指標", key: "label", fixed: "left", width: 170, render: (_, r) => <span>{r.m.label} <span style={{ color: "#aaa", fontSize: 11 }}>{r.m.unit}</span></span> },
            { title: "現況", key: "base", width: 120, align: "right", render: (_, r) => base && cell(r.m, base[r.m.key] as number) },
            ...sel.map((c) => ({
              key: c.id, width: 150, align: "right" as const,
              title: (
                <div style={{ textAlign: "left" }}>
                  <Input size="small" variant="borderless" defaultValue={c.name} style={{ fontWeight: 700, padding: 0 }}
                    onBlur={(e) => e.target.value.trim() && e.target.value !== c.name && onRename(c.id, e.target.value.trim())} />
                  <div style={{ fontSize: 11, color: "#999", fontWeight: 400 }}>
                    <Tag style={{ fontSize: 10, margin: 0 }}>{c.kind}</Tag> {new Date(c.createdAt).toLocaleString(undefined, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                    <Popconfirm title="刪除此方案?" onConfirm={() => onRemove(c.id)}><a style={{ marginInlineStart: 6, color: "#cf1322" }}>刪除</a></Popconfirm>
                  </div>
                  <Tooltip title={c.desc}><div style={{ fontSize: 11, color: "#666", fontWeight: 400, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 140 }}>{c.desc}</div></Tooltip>
                </div>
              ),
              render: (_: unknown, r: { m: Metric }) => cell(r.m, c.result[r.m.key] as number, c.base[r.m.key] as number),
            })),
          ]} />
        {sel.some((c) => c.issues.length) && (
          <div style={{ marginTop: 10, fontSize: 12 }}>
            <b>各方案主要問題</b>
            {sel.map((c) => (
              <div key={c.id} style={{ marginTop: 4 }}><b>{c.name}:</b> <span style={{ color: "#666" }}>{c.issues.length ? c.issues.join("、") : "無"}</span></div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
