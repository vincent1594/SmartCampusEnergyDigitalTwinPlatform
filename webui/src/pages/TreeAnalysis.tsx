// 決策樹分析:以可解釋決策樹 (CART) 找出學期行事曆 (上課日/考試週/假日/暑假) 對校園用電的影響。
// 資料:EMS 北電錶實測逐時 (2023/03–06) 彙總為每日;後端 /api/{net}/tree。
import { Alert, Card, Segmented, Select, Spin, Switch, Tag, Tooltip, message } from "antd";
import { InfoCircleOutlined } from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import ReactECharts from "echarts-for-react";
import { api } from "../api/client";
import type { TreeAnalysis as TA, TreeNode, TreeTarget } from "../api/types";

const kw = (v: number) => `${Math.round(v).toLocaleString()} kW`;
const pct = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;

// 發散色:藍 (低於平均) ← 灰 (持平) → 紅 (高於平均)
const BLUE = [22, 119, 255], MID = [239, 239, 239], RED = [207, 19, 34];
function diverge(v: number, span = 50): string {
  const t = Math.max(-1, Math.min(1, v / span));
  const to = t < 0 ? BLUE : RED, a = Math.abs(t);
  const c = MID.map((m, i) => Math.round(m + (to[i] - m) * a));
  return `rgb(${c.join(",")})`;
}

const TARGETS: { value: TreeTarget; label: string }[] = [
  { value: "peak", label: "日尖峰需量" },
  { value: "avg", label: "日平均需量" },
  { value: "daytime", label: "日間 (8–17 時) 平均" },
  { value: "evening", label: "晚間 (18–23 時) 平均" },
];

// compact (深度 ≥4):節點只標分支 + kW,天數/增減/判斷問題留給 tooltip,避免文字互疊
function toEchartsTree(n: TreeNode, compact: boolean): object {
  const head = n.edge ? `{edge|${n.edge}}\n` : "";
  const root = !n.edge;   // 根節點 = 全期平均 (增減恆為 0,改標「全期平均」)
  const body = compact ? `{val|${kw(n.value_kw)}}` : `{val|${kw(n.value_kw)}}\n{sub|${n.samples} 天 · ${root ? "全期平均" : pct(n.diff_pct)}}`;
  const q = n.split && !compact ? `\n{q|${n.split}}` : "";
  return {
    name: String(n.id),
    value: n.value_kw,
    raw: n,
    itemStyle: { color: root ? "#8c8c8c" : diverge(n.diff_pct), borderColor: "#fff", borderWidth: 2 },
    symbolSize: n.children.length ? 12 : 16,
    label: { formatter: head + body + q },
    children: n.children.map((c) => toEchartsTree(c, compact)),
  };
}

export default function TreeAnalysis() {
  const [target, setTarget] = useState<TreeTarget>("peak");
  const [feeder, setFeeder] = useState("total");
  const [depth, setDepth] = useState(3);
  const [semweek, setSemweek] = useState(true);
  const [d, setD] = useState<TA>();
  const [treeKey, setTreeKey] = useState(0);   // 每份新樹資料 +1 → 圖表整張重建
  const [loading, setLoading] = useState(true);
  const [leaf, setLeaf] = useState<number | null>(null);

  useEffect(() => {
    setLoading(true);
    setLeaf(null);
    api.tree(target, feeder, depth, semweek)
      .then((r) => { setD(r); setTreeKey((k) => k + 1); })
      .catch((e) => message.error(String(e.message ?? e)))
      .finally(() => setLoading(false));
  }, [target, feeder, depth, semweek]);

  const treeOption = useMemo(() => d && ({
    tooltip: {
      trigger: "item",
      formatter: (p: { data: { raw: TreeNode } }) => {
        const n = p.data.raw;
        return `${n.edge ? `<b>${n.edge}</b><br/>` : ""}平均 ${kw(n.value_kw)}(${pct(n.diff_pct)} vs 全期)<br/>${n.samples} 天`
          + (n.split ? `<br/>下一步判斷:${n.split}` : "<br/>(葉節點 = 一條規則)");
      },
    },
    series: [{
      type: "tree",
      orient: "TB",
      data: [toEchartsTree(d.tree, d.max_depth >= 4)],
      top: 84, bottom: 70, left: 50, right: 50,
      expandAndCollapse: false,
      initialTreeDepth: -1,
      roam: true,
      edgeShape: "polyline",
      lineStyle: { color: "#c8c8c8", width: 1.5 },
      label: {
        position: "top", distance: 6, align: "center", verticalAlign: "bottom", lineHeight: 16,
        backgroundColor: "rgba(255,255,255,0.92)", padding: [3, 6], borderRadius: 4,
        rich: {
          edge: { fontSize: 11, fontWeight: "bold", color: "#262626" },
          val: { fontSize: 12, fontWeight: "bold", color: "#262626" },
          sub: { fontSize: 10, color: "#8c8c8c" },
          q: { fontSize: 11, color: "#0958d9" },
        },
      },
      leaves: { label: { position: "bottom", verticalAlign: "top", distance: 6 } },
    }],
  }), [d]);

  const dailyOption = useMemo(() => {
    if (!d) return undefined;
    const c = d.calendar;
    const dates = d.days.map((x) => x.date);
    const band = (name: string, a: string, b: string) => [{ name, xAxis: a }, { xAxis: b }];
    const lastDate = dates[dates.length - 1];
    return {
      grid: { left: 54, right: 16, top: 34, bottom: 28 },
      legend: { right: 8, top: 0, itemWidth: 16, textStyle: { fontSize: 11 } },
      tooltip: {
        trigger: "axis",
        formatter: (ps: { dataIndex: number }[]) => {
          const x = d.days[ps[0].dataIndex];
          return `<b>${x.date}</b> ${x.tags.join("、")}<br/>實測 ${kw(x.actual_kw)}<br/>規則值 ${kw(x.fitted_kw)}`;
        },
      },
      xAxis: { type: "category", data: dates.map((s) => s.slice(5)), axisLabel: { fontSize: 9, interval: 6 } },
      yAxis: { type: "value", name: "kW", nameTextStyle: { fontSize: 10 }, axisLabel: { fontSize: 10 }, splitLine: { lineStyle: { color: "#f0f0f0" } } },
      series: [
        {
          name: "實測", type: "line", symbol: "circle", symbolSize: 4, showSymbol: true,
          data: d.days.map((x) => x.actual_kw), lineStyle: { color: "#1677ff", width: 1.5 }, itemStyle: { color: "#1677ff" },
          markArea: {
            silent: true,
            itemStyle: { color: "rgba(0,0,0,0.05)" },
            label: { fontSize: 10, color: "#595959", position: "insideTop" },
            data: [
              c.midterm_week.length === 2 ? band("期中考", c.midterm_week[0].slice(5), c.midterm_week[1].slice(5)) : null,
              c.final_week.length === 2 ? band("期末考", c.final_week[0].slice(5), c.final_week[1].slice(5)) : null,
              c.semester_end < lastDate ? band("暑假", dates.find((s) => s > c.semester_end)!.slice(5), lastDate.slice(5)) : null,
            ].filter(Boolean),
          },
        },
        {
          name: "決策樹規則值", type: "line", step: "middle", symbol: "none",
          data: d.days.map((x) => x.fitted_kw), lineStyle: { color: "#d46b08", width: 2 }, itemStyle: { color: "#d46b08" },
        },
        {
          name: "選取規則的日子", type: "scatter", symbolSize: 11, z: 5,
          data: d.days.map((x) => (leaf != null && x.leaf_id === leaf ? x.actual_kw : null)),
          itemStyle: { color: "rgba(0,0,0,0)", borderColor: "#262626", borderWidth: 2 },
          tooltip: { show: false },
        },
      ],
    };
  }, [d, leaf]);

  const heatOption = useMemo(() => {
    if (!d) return undefined;
    const cols = ["total", ...d.feeders.filter((f) => f.feeder !== "total").map((f) => f.feeder)];
    const nameOf = Object.fromEntries(d.feeders.map((f) => [f.feeder, f.name]));
    const events = d.effects.map((e) => e.event);
    // 深色格 (|效應| 大) 用白字,其餘深灰字,維持對比
    const data: { value: [number, number, number | null]; label: { color: string } }[] = [];
    d.effects.forEach((e, yi) => cols.forEach((c, xi) => {
      const v = c === "total" ? e.total_pct : e.feeder_pct[c] ?? null;
      data.push({ value: [xi, yi, v], label: { color: v != null && Math.abs(v) >= 35 ? "#fff" : "#262626" } });
    }));
    return {
      grid: { left: 112, right: 10, top: 6, bottom: 40 },
      tooltip: {
        formatter: (p: { value: [number, number, number | null] }) => {
          const [xi, yi, v] = p.value, e = d.effects[yi];
          return `<b>${e.event}</b> · ${nameOf[cols[xi]] ?? cols[xi]}<br/>${v == null ? "無資料" : pct(v)}(vs 前後 14 天一般上課日)<br/>事件 ${e.n_days} 天 / 對照 ${e.n_reference_days} 天`;
        },
      },
      xAxis: { type: "category", data: cols.map((c) => (c === "total" ? "全校" : c)), axisLabel: { fontSize: 10, interval: 0, rotate: 30 }, splitArea: { show: false } },
      yAxis: { type: "category", data: events, inverse: true, axisLabel: { fontSize: 11 } },
      visualMap: { show: false, min: -60, max: 60, inRange: { color: ["rgb(22,119,255)", "rgb(239,239,239)", "rgb(207,19,34)"] } },
      series: [{
        type: "heatmap", data,
        label: { show: true, fontSize: 10, formatter: (p: { value: [number, number, number | null] }) => (p.value[2] == null ? "–" : `${Math.round(p.value[2])}%`) },
        itemStyle: { borderColor: "#fff", borderWidth: 2 },
      }],
    };
  }, [d]);

  if (!d) return <Spin size="large" style={{ display: "block", marginTop: 120 }} />;

  const maxImp = d.importances[0]?.importance || 1;
  const cardBody = { body: { overflow: "auto", height: "calc(100% - 39px)" } };

  return (
    <Spin spinning={loading} wrapperClassName="tree-spin" style={{ height: "100%" }}>
      <div className="cmd-stagger" style={{ height: "100%", display: "grid", gridTemplateColumns: "330px 1fr", gridTemplateRows: "minmax(0, 1fr)", gap: 10 }}>
        {/* 左:設定 + 指標 + 重要度 + 規則 */}
        <Card size="small" title={<span className="cmd-accentbar">行事曆決策樹分析</span>} style={{ height: "100%" }} styles={cardBody}>
          <div style={{ display: "grid", gridTemplateColumns: "72px 1fr", gap: "8px 8px", alignItems: "center", fontSize: 12 }}>
            <span style={{ color: "#666" }}>用電指標</span>
            <Select size="small" value={target} onChange={setTarget} options={TARGETS} />
            <span style={{ color: "#666" }}>分析對象</span>
            <Select size="small" value={feeder} onChange={setFeeder} showSearch optionFilterProp="label"
              options={d.feeders.map((f) => ({ value: f.feeder, label: f.name }))} />
            <span style={{ color: "#666" }}>樹深度</span>
            <Segmented size="small" value={depth} onChange={(v) => setDepth(Number(v))} options={[2, 3, 4, 5]} />
            <span style={{ color: "#666" }}>學期週次</span>
            <span>
              <Switch size="small" checked={semweek} onChange={setSemweek} />
              <Tooltip title="3→6 月氣溫上升、冷氣負載增加。納入「學期週次」可吸收季節趨勢,讓其他行事曆因素的效果更清楚;關閉可看純行事曆能解釋多少。">
                <InfoCircleOutlined style={{ marginLeft: 8, color: "#999" }} />
              </Tooltip>
            </span>
          </div>

          {!d.calendar.confirmed && (
            <Alert type="warning" showIcon style={{ marginTop: 10, fontSize: 12, padding: "4px 8px" }}
              message={`考試週日期為暫定:期中 ${d.calendar.midterm_week.join("~")}、期末 ${d.calendar.final_week.join("~")},待校方 111-2 行事曆確認。`} />
          )}

          <div style={{ borderTop: "1px solid #f0f0f0", margin: "12px 0 8px" }} />
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>模型比較(時間切塊 5 折交叉驗證)</div>
          <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
            <thead><tr style={{ color: "#888", textAlign: "right" }}><th style={{ textAlign: "left", fontWeight: 400 }}>模型</th><th style={{ fontWeight: 400 }}>R²</th><th style={{ fontWeight: 400 }}>MAE</th></tr></thead>
            <tbody>
              {d.metrics.map((m, i) => (
                <tr key={m.model} style={{ textAlign: "right", fontWeight: i === 0 ? 600 : 400, borderTop: "1px solid #f5f5f5" }}>
                  <td style={{ textAlign: "left", padding: "3px 0" }}>{m.model}</td><td>{m.r2.toFixed(2)}</td><td>{kw(m.mae_kw)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div style={{ borderTop: "1px solid #f0f0f0", margin: "12px 0 8px" }} />
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>特徵重要度</div>
          {d.importances.filter((x) => x.importance > 0).map((x) => (
            <div key={x.feature} style={{ position: "relative", display: "flex", justifyContent: "space-between", fontSize: 12, padding: "2px 6px", marginBottom: 2, borderRadius: 3, overflow: "hidden", background: "#fafafa" }}>
              <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${(x.importance / maxImp) * 100}%`, background: "rgba(22,119,255,0.15)" }} />
              <span style={{ position: "relative", color: "#555" }}>{x.label}</span>
              <span style={{ position: "relative", color: "#333" }}>{(x.importance * 100).toFixed(1)}%</span>
            </div>
          ))}
          <div style={{ color: "#aaa", fontSize: 11 }}>
            未入樹:{d.importances.filter((x) => x.importance === 0).map((x) => x.label).join("、") || "無"}
          </div>

          <div style={{ borderTop: "1px solid #f0f0f0", margin: "12px 0 8px" }} />
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>
            規則({d.rules.length} 條,點選可在下方圖中標出日子)
          </div>
          {d.rules.map((r) => (
            <div key={r.leaf_id} onClick={() => setLeaf(leaf === r.leaf_id ? null : r.leaf_id)}
              style={{ cursor: "pointer", padding: "6px 8px", marginBottom: 6, borderRadius: 4, border: `1px solid ${leaf === r.leaf_id ? "#1677ff" : "#f0f0f0"}`, background: leaf === r.leaf_id ? "#e6f4ff" : "#fff" }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                {r.conditions.map((c) => <Tag key={c} style={{ margin: 0, fontSize: 11 }}>{c}</Tag>)}
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 4, fontSize: 12 }}>
                <span style={{ width: 10, height: 10, borderRadius: 2, background: diverge(r.diff_pct), display: "inline-block" }} />
                <b>{kw(r.value_kw)}</b>
                <span style={{ color: "#595959" }}>{r.diff_pct >= 0 ? "▲" : "▼"} {pct(r.diff_pct)}</span>
                <span style={{ color: "#999", marginLeft: "auto" }}>{r.samples} 天</span>
              </div>
            </div>
          ))}

          <div style={{ color: "#bbb", fontSize: 11, marginTop: 6, lineHeight: 1.5 }}>
            {d.period_start} ~ {d.period_end}({d.n_days} 天),全期平均 {kw(d.overall_kw)}。{d.source}
          </div>
        </Card>

        {/* 右:樹狀圖 + 日別圖 + 行事曆效應熱圖 */}
        <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 10, minHeight: 0 }}>
          <Card size="small" style={{ flex: 1.25, minHeight: 0 }} styles={{ body: { padding: 6, height: "calc(100% - 39px)" } }}
            title={<span className="cmd-accentbar">決策樹:{d.series_name} · {d.target_label}</span>}
            extra={<span style={{ fontSize: 11, color: "#999" }}>節點色:<span style={{ color: "#0958d9" }}>藍</span>=低於全期平均、<span style={{ color: "#cf1322" }}>紅</span>=高於;可拖曳縮放</span>}>
            {/* key 隨參數變 → 換樹時整張重建:ECharts tree 原地換資料會殘留舊樹的連線 (如深度 3→2 留下懸空線段) */}
            {treeOption && <ReactECharts key={treeKey} theme="bg" option={treeOption} style={{ height: "100%" }} notMerge />}
          </Card>
          <div style={{ flex: 1, minHeight: 0, display: "grid", gridTemplateColumns: "1.3fr 1fr", gap: 10 }}>
            <Card size="small" title={<span className="cmd-accentbar">每日實測 vs 決策樹規則值</span>} style={{ minHeight: 0 }} styles={{ body: { padding: 6, height: "calc(100% - 39px)" } }}>
              {dailyOption && <ReactECharts theme="bg" option={dailyOption} style={{ height: "100%" }} notMerge />}
            </Card>
            <Card size="small" style={{ minHeight: 0 }} styles={{ body: { padding: 6, height: "calc(100% - 39px)" } }}
              title={<span className="cmd-accentbar">行事曆效應(vs 前後 14 天一般上課日)</span>}>
              {heatOption && <ReactECharts theme="bg" option={heatOption} style={{ height: "100%" }} notMerge />}
            </Card>
          </div>
        </div>
      </div>
    </Spin>
  );
}
