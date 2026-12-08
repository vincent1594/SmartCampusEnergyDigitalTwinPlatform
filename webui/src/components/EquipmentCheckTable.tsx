// 設備檢核表:變壓器 / 饋線負載率、母線電壓逐項判定;有模擬對比時顯示「前 → 後」。
import { Button, Segmented, Table, Tag, Tooltip } from "antd";
import { useMemo, useState } from "react";
import type { PowerFlowResult } from "../api/types";
import { downloadCSV, stamp } from "../lib/csv";
import { buildChecks, checkSummary, LOAD_FAIL, LOAD_WARN, STATUS_META, V_MAX, V_MIN, type CheckKind, type CheckRow } from "../lib/equipmentCheck";

const fmt = (r: CheckRow, v?: number) => (v == null ? "—" : r.unit === "%" ? `${v.toFixed(1)}%` : v.toFixed(4));

export default function EquipmentCheckTable({ pf, before, title }: { pf: PowerFlowResult; before?: PowerFlowResult; title: string }) {
  const [kind, setKind] = useState<CheckKind | "全部">("全部");
  const [onlyIssues, setOnlyIssues] = useState(true);
  const rows = useMemo(() => buildChecks(pf, before), [pf, before]);
  const sum = checkSummary(rows);
  const shown = rows.filter((r) => (kind === "全部" || r.kind === kind) && (!onlyIssues || r.status !== "ok"));
  const exportCsv = () => downloadCSV(`設備檢核_${title}_${stamp()}.csv`, rows, [
    { label: "類別", value: (r) => r.kind }, { label: "名稱", value: (r) => r.name }, { label: "規格", value: (r) => r.detail },
    { label: "模擬前", value: (r) => fmt(r, r.before) }, { label: "數值", value: (r) => fmt(r, r.value) },
    { label: "判定", value: (r) => STATUS_META[r.status].label }, { label: "說明", value: (r) => r.note },
  ]);
  return (
    <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <b style={{ fontSize: 13 }}>{title}</b>
        <Tag color="red" style={{ margin: 0 }}>不合格 {sum.fail}</Tag>
        <Tag color="orange" style={{ margin: 0 }}>注意 {sum.warn}</Tag>
        <Tag color="green" style={{ margin: 0 }}>合格 {sum.total - sum.fail - sum.warn}</Tag>
        <Tooltip title={`負載率 ≥${LOAD_FAIL}% 不合格、≥${LOAD_WARN}% 注意;電壓超出 ${V_MIN}–${V_MAX} pu 不合格、距界限 0.02 內注意`}>
          <span style={{ fontSize: 11, color: "#999", cursor: "help" }}>判定標準 ⓘ</span>
        </Tooltip>
        <span style={{ flex: 1 }} />
        <Segmented size="small" value={kind} onChange={(v) => setKind(v as CheckKind | "全部")} options={["全部", "變壓器", "饋線", "母線電壓"]} />
        <Segmented size="small" value={onlyIssues ? "issues" : "all"} onChange={(v) => setOnlyIssues(v === "issues")}
          options={[{ label: "只看問題", value: "issues" }, { label: "全部項目", value: "all" }]} />
        <Button size="small" onClick={exportCsv}>匯出 CSV</Button>
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: "auto" }}>
        {shown.length === 0
          ? <div style={{ color: "#3f8600", padding: 24, textAlign: "center" }}>✓ 此範圍內沒有不合格或注意項目(共 {rows.filter((r) => kind === "全部" || r.kind === kind).length} 項)</div>
          : <Table<CheckRow> size="small" rowKey="key" dataSource={shown} pagination={false} sticky
              columns={[
                { title: "判定", dataIndex: "status", width: 70, render: (s: CheckRow["status"]) => <Tag color={STATUS_META[s].color} style={{ margin: 0 }}>{STATUS_META[s].label}</Tag> },
                { title: "類別", dataIndex: "kind", width: 80 },
                { title: "名稱", dataIndex: "name", render: (v, r) => <><b>{v}</b> <span style={{ color: "#999", fontSize: 11 }}>{r.detail}</span></> },
                ...(before ? [{ title: "模擬前", key: "before", width: 90, align: "right" as const, render: (_: unknown, r: CheckRow) => <span style={{ color: "#999" }}>{fmt(r, r.before)}</span> }] : []),
                { title: before ? "模擬後" : "數值", dataIndex: "value", width: 90, align: "right", render: (_: unknown, r: CheckRow) => {
                  const d = r.before != null ? r.value - r.before : 0;
                  const worse = r.unit === "%" ? d > 0.05 : Math.abs(1 - r.value) > Math.abs(1 - (r.before ?? r.value)) + 0.0001;
                  return <b style={{ color: worse ? "#cf1322" : undefined }}>{fmt(r, r.value)}</b>;
                } },
                { title: "說明", dataIndex: "note", render: (v) => <span style={{ color: "#666", fontSize: 12 }}>{v}</span> },
              ]} />}
      </div>
    </div>
  );
}
