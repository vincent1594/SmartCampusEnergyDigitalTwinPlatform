// 驗證中心 —— 全平台數字的可信度透明揭露 + 驗證待辦 + 開發路線圖。
// 資料全來自 lib/provenance.ts(單一來源);本頁僅負責呈現,對外 demo 亦可展示。
import { useEffect, useState } from "react";
import { Card, Collapse, Tag, Tooltip } from "antd";
import { api, type MeasurementQuality } from "../api/client";
import { CheckCircleTwoTone, ClockCircleOutlined } from "@ant-design/icons";
import {
  LIMITATIONS, MODEL_RECON, PROVENANCE, ROADMAP, TIERS, VERIFY,
  type Tier,
} from "../lib/provenance";
import SouthMeterMapping from "../components/SouthMeterMapping";
import NorthMeterMapping from "../components/NorthMeterMapping";
import { ASSUMPTIONS, STATUS_META } from "../lib/assumptions";

const TIER_ORDER: Tier[] = ["measured", "model", "assumption", "placeholder"];
// 量測品質旗標 (networks/measurements.py);斷線 / 補傳為整小時事件 (所有實體電錶同時),其餘為單表
const FLAG_META: Record<string, { label: string; color: string; desc: string }> = {
  outage: { label: "斷線", color: "red", desc: "所有實體電錶同時為 0 (EMS 斷線)" },
  catchup: { label: "補傳累積", color: "volcano", desc: "斷線後第一筆為累積值,計算時平均攤回斷線時段" },
  missing: { label: "缺值", color: "red", desc: "EMS 無讀值" },
  negative: { label: "負值", color: "orange", desc: "電錶不應為負,計算時視為缺值" },
  outlier: { label: "離群", color: "orange", desc: "> 該表 99.5 百分位 × 3,計算時視為缺值" },
  stuck_zero: { label: "長時間零值", color: "gold", desc: "非斷線期間連續為 0 超過 24 小時 (未上線 / 離線)" },
};
const EVENT_FLAGS = ["outage", "catchup"];
const NET_LABEL: Record<string, string> = { north: "北電錶", south: "南電錶" };

const ROADMAP_COL = [
  { status: "done" as const, title: "已上線", color: "#52c41a" },
  { status: "doing" as const, title: "進行中", color: "#1677ff" },
  { status: "planned" as const, title: "規劃中", color: "#8c8c8c" },
];

export default function VerificationCenter() {
  const countOf = (t: Tier) => PROVENANCE.filter((p) => p.tier === t).length;
  const pending = VERIFY.filter((v) => !v.done);
  const [mq, setMq] = useState<Record<string, MeasurementQuality> | null>(null);
  useEffect(() => { api.measurementQuality().then(setMq).catch(() => setMq(null)); }, []);

  return (
    <div style={{ height: "100%", overflow: "auto", paddingRight: 4 }}>
      {/* 標題 + 圖例 */}
      <Card size="small" style={{ marginBottom: 10 }} styles={{ body: { padding: "12px 16px" } }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
          <div>
            <div style={{ fontSize: 16, fontWeight: 700 }}>驗證中心 · 資料可信度透明揭露</div>
            <div style={{ color: "#888", fontSize: 12, marginTop: 2 }}>
              每個數字都標明來源(實測 / 模型 / 假設 / 未接);下方只列重點,細節點開各區塊查看。
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {TIER_ORDER.map((t) => (
              <Tooltip key={t} title={TIERS[t].desc}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12, color: "#555", border: `1px solid ${TIERS[t].color}`, borderRadius: 14, padding: "2px 10px" }}>
                  <span style={{ width: 8, height: 8, borderRadius: "50%", background: TIERS[t].color }} />
                  {TIERS[t].label}<b style={{ color: TIERS[t].color }}>{countOf(t)}</b>
                </span>
              </Tooltip>
            ))}
          </div>
        </div>
      </Card>

      {/* 重點:可信度分級(每項一行,來源/備註滑過才顯示)+ 待辦(只列未完成) */}
      <div style={{ display: "grid", gridTemplateColumns: "1.3fr 1fr", gap: 10, alignItems: "start" }}>
        <Card size="small" title={<span className="cmd-accentbar">資料可信度 <span style={{ color: "#aaa", fontSize: 11, fontWeight: 400 }}>滑過項目看來源與說明</span></span>}
          styles={{ body: { padding: "6px 12px 10px" } }}>
          {TIER_ORDER.map((t) => {
            const items = PROVENANCE.filter((p) => p.tier === t);
            if (!items.length) return null;
            return (
              <div key={t} style={{ marginTop: 6 }}>
                <div style={{ fontSize: 12, fontWeight: 700, color: TIERS[t].color, marginBottom: 2 }}>{TIERS[t].label} · {items.length}</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                  {items.map((it) => (
                    <Tooltip key={it.feature} title={<div style={{ fontSize: 12 }}><div>來源:{it.source}</div>{it.note && <div style={{ opacity: 0.8, marginTop: 4 }}>{it.note}</div>}<div style={{ opacity: 0.6, marginTop: 4 }}>頁面:{it.page}</div></div>}>
                      <span style={{ fontSize: 12, padding: "2px 8px", borderRadius: 4, background: "#fafafa", borderLeft: `3px solid ${TIERS[t].color}`, cursor: "help" }}>{it.feature}</span>
                    </Tooltip>
                  ))}
                </div>
              </div>
            );
          })}
        </Card>

        <Card size="small" title={<span className="cmd-accentbar">待確認事項 <span style={{ color: "#aaa", fontSize: 11, fontWeight: 400 }}>需與營繕組 / 現場對答案</span></span>}
          extra={<span style={{ fontSize: 11, color: "#999" }}>已完成 {VERIFY.filter((v) => v.done).length} / {VERIFY.length}</span>}
          styles={{ body: { padding: "4px 12px 8px" } }}>
          {pending.map((v) => (
            <Tooltip key={v.item} title={v.impact} placement="left">
              <div style={{ display: "flex", gap: 8, alignItems: "baseline", padding: "5px 0", borderBottom: "1px solid #f5f5f5", fontSize: 12.5 }}>
                <ClockCircleOutlined style={{ color: "#bbb" }} />
                <span style={{ flex: 1, color: "#333" }}>{v.item}</span>
                <Tag style={{ margin: 0, fontSize: 11 }}>{v.owner}</Tag>
              </div>
            </Tooltip>
          ))}
        </Card>
      </div>

      {/* 細節:預設收合 */}
      <Collapse size="small" style={{ marginTop: 10, background: "#fff" }} items={[
        ...(mq ? [{
          key: "mq",
          label: <span>量測資料品質 <span style={{ color: "#999", fontSize: 12 }}>· {Object.entries(mq).map(([n, q]) => `${NET_LABEL[n] ?? n} ${q.ok_pct}% 正常`).join("、")}(長格式 time|meter_id|kw|quality,旗標只標示、不改值)</span></span>,
          children: (
            <>
              {Object.entries(mq).map(([n, q]) => {
                const events = EVENT_FLAGS.filter((f) => q.events[f]);
                const perMeter = q.issues
                  .map((i) => ({ ...i, own: Object.entries(i.flags).filter(([f]) => !EVENT_FLAGS.includes(f)) }))
                  .filter((i) => i.own.length);
                return (
                  <div key={n} style={{ marginBottom: 10 }}>
                    <div style={{ fontSize: 12.5, display: "flex", gap: 10, flexWrap: "wrap", alignItems: "baseline" }}>
                      <b>{NET_LABEL[n] ?? n}</b>
                      <span style={{ color: "#888" }}>{q.start.slice(0, 10)} ~ {q.end.slice(0, 10)} · {q.hours.toLocaleString()} 小時 × {q.meters} 表 = {q.readings.toLocaleString()} 筆{q.gap_hours ? ` · 缺 ${q.gap_hours} 小時` : ""}</span>
                      <span style={{ color: q.ok_pct >= 99.9 ? "#389e0d" : "#333" }}>正常 <b>{q.ok_pct}%</b></span>
                      {events.map((f) => (
                        <Tooltip key={f} title={FLAG_META[f].desc}>
                          <Tag color={FLAG_META[f].color} style={{ margin: 0, fontSize: 11, cursor: "help" }}>{FLAG_META[f].label} {q.events[f]} {f === "outage" ? "小時" : "次"}</Tag>
                        </Tooltip>
                      ))}
                      {!events.length && !perMeter.length && <span style={{ color: "#389e0d", fontSize: 12 }}>✓ 無缺值、斷線、負值或異常</span>}
                    </div>
                    {perMeter.length > 0 && (
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 14px", padding: "6px 0 0 12px", fontSize: 12.5 }}>
                        {perMeter.map((i) => (
                          <Tooltip key={i.meter_id} title={i.note || undefined}>
                            <span style={{ whiteSpace: "nowrap", cursor: i.note ? "help" : undefined }}>
                              <span style={{ color: "#555", marginRight: 4 }}>{i.meter_id}</span>
                              {i.own.map(([f, c]) => (
                                <Tag key={f} color={FLAG_META[f]?.color} style={{ fontSize: 11, marginRight: 2 }}>{FLAG_META[f]?.label ?? f} {c.toLocaleString()}{f === "stuck_zero" ? " h" : ""}</Tag>
                              ))}
                            </span>
                          </Tooltip>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </>
          ),
        }] : []),
        {
          key: "params",
          label: <span>參數與假設值 <span style={{ color: "#999", fontSize: 12 }}>· {ASSUMPTIONS.length} 項,其中假設·待校正 {ASSUMPTIONS.filter((a) => a.status === "assumption").length} 項(來源:config/assumptions.toml,前後端共用)</span></span>,
          children: (
            <>
              {[...new Set(ASSUMPTIONS.map((a) => a.group))].map((g) => (
                <div key={g} style={{ marginBottom: 8 }}>
                  <div style={{ fontSize: 12, fontWeight: 700, color: "#555", margin: "2px 0" }}>{g}</div>
                  {ASSUMPTIONS.filter((a) => a.group === g).map((a) => (
                    <Tooltip key={a.key} placement="left" title={<div style={{ fontSize: 12 }}><div>頁面:{a.page}</div>{a.note && <div style={{ opacity: 0.85, marginTop: 4 }}>{a.note}</div>}<div style={{ opacity: 0.6, marginTop: 4 }}>key:{a.key}</div></div>}>
                      <div style={{ display: "grid", gridTemplateColumns: "1.6fr 1fr 92px 1.6fr", gap: 8, alignItems: "baseline", fontSize: 12.5, padding: "3px 0", borderBottom: "1px solid #f5f5f5", cursor: "help" }}>
                        <span style={{ color: "#333" }}>{a.label}</span>
                        <span style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}><b>{a.value.toLocaleString()}</b> <span style={{ color: "#999", fontSize: 11 }}>{a.unit}</span></span>
                        <span><Tag color={STATUS_META[a.status].color} style={{ margin: 0, fontSize: 11 }}>{STATUS_META[a.status].label}</Tag></span>
                        <span style={{ color: "#888", fontSize: 12 }}>{a.source}</span>
                      </div>
                    </Tooltip>
                  ))}
                </div>
              ))}
            </>
          ),
        },
        {
          key: "recon",
          label: <span>模型 ⇄ Excel 規格核對 <span style={{ color: "#999", fontSize: 12 }}>· {MODEL_RECON.rows.filter((r) => r.gap).length} 項有差異(北電 N 棟少 1 台)</span></span>,
          children: (
            <>
              <div style={{ fontSize: 12, color: "#666", marginBottom: 8, lineHeight: 1.6 }}>{MODEL_RECON.summary}</div>
              {MODEL_RECON.rows.map((r) => (
                <div key={r.label} style={{ display: "grid", gridTemplateColumns: "1.3fr 1fr 1fr 16px", gap: 6, fontSize: 12.5, padding: "4px 0", borderBottom: "1px solid #f5f5f5" }}>
                  <span style={{ color: "#555" }}>{r.label}</span>
                  <span style={{ textAlign: "right", color: r.gap ? "#cf1322" : "#333" }}>模型 {r.model}</span>
                  <span style={{ textAlign: "right" }}>Excel {r.excel}</span>
                  <span>{r.gap ? <span style={{ color: "#cf1322" }}>✕</span> : <span style={{ color: "#52c41a" }}>✓</span>}</span>
                </div>
              ))}
              {MODEL_RECON.missing.map((m) => <div key={m.name} style={{ fontSize: 12, padding: "3px 0" }}><b>{m.name}</b> <span style={{ color: "#999" }}>{m.detail}</span></div>)}
            </>
          ),
        },
        {
          key: "north",
          label: <span>北電錶 單線圖 ⇄ EMS 饋線電錶對應 <span style={{ color: "#999", fontSize: 12 }}>· 只有饋線電錶:3 台直接實測、VCB3 實測校正、其餘依容量拆(估算)</span></span>,
          children: <NorthMeterMapping />,
        },
        {
          key: "south",
          label: <span>南電錶 單線圖 ⇄ EMS 電錶對應 <span style={{ color: "#999", fontSize: 12 }}>· 每台變壓器的負載從哪支電錶來、資料清洗紀錄</span></span>,
          children: <SouthMeterMapping />,
        },
        {
          key: "limits",
          label: <span>已知限制 <span style={{ color: "#999", fontSize: 12 }}>· {LIMITATIONS.length} 項</span></span>,
          children: LIMITATIONS.map((l, i) => (
            <div key={i} style={{ display: "flex", gap: 6, fontSize: 12, color: "#666", padding: "3px 0", lineHeight: 1.5 }}>
              <span style={{ color: "#fa8c16" }}>•</span><span>{l}</span>
            </div>
          )),
        },
        {
          key: "done",
          label: <span>已完成的驗證 <span style={{ color: "#999", fontSize: 12 }}>· {VERIFY.filter((v) => v.done).length} 項</span></span>,
          children: VERIFY.filter((v) => v.done).map((v) => (
            <div key={v.item} style={{ display: "flex", gap: 8, fontSize: 12, padding: "3px 0", color: "#666" }}>
              <CheckCircleTwoTone twoToneColor="#52c41a" /><span>{v.item}<span style={{ color: "#aaa" }}> — {v.impact}</span></span>
            </div>
          )),
        },
        {
          key: "roadmap",
          label: <span>開發路線圖 <span style={{ color: "#999", fontSize: 12 }}>· 已上線 {ROADMAP.filter((r) => r.status === "done").length}、規劃中 {ROADMAP.filter((r) => r.status !== "done").length}</span></span>,
          children: (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              {ROADMAP_COL.filter((c) => ROADMAP.some((r) => r.status === c.status)).map((col) => (
                <div key={col.status}>
                  <b style={{ fontSize: 12.5, color: col.color }}>{col.title}</b>
                  {ROADMAP.filter((r) => r.status === col.status).map((r) => (
                    <Tooltip key={r.title} title={r.note}>
                      <div style={{ fontSize: 12, color: "#444", padding: "2px 0 2px 8px", borderLeft: `2px solid ${col.color}`, margin: "3px 0" }}>{r.title}</div>
                    </Tooltip>
                  ))}
                </div>
              ))}
            </div>
          ),
        },
      ]} />
    </div>
  );
}
