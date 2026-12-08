import { Button, Empty, Space, Tag } from "antd";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, getNetwork } from "../api/client";
import type { BuildingDetail, BuildingSummary, DashboardSummary, DerAsset, FeederDetail, PowerFlowResult, SupplyPathNode, TransformerDetail, VcbDetail } from "../api/types";
import { type Focus, useFocus } from "../focus/FocusContext";
import { SOURCE_LETTER_BY_NET, buildingLetter } from "../lib/campusPositions";
import { lvLabel, lvRangeLabel, rangeKV } from "../lib/voltage";
import { useNetScenario } from "../scenario/ActiveScenarioContext";
import { loadScale } from "../lib/scenarioScale";

const kindStep: Record<string, string> = { source: "台電進線", vcb: "VCB", feeder: "饋線", transformer: "變壓器", building: "建築" };

// ───────── 焦點詳情共用元件 ─────────
// 版面:根節點 .fp 撐滿卡片高度 (卡片 body 為 size container),字級/間距用 index.css 的 --fp-* 變數
// 隨卡片高度縮放;清單 .fp-list 平均分攤剩餘高度,目標是任何螢幕都滿版、不出現捲動軸。
// 負載率色 (與地圖圖例一致):綠 <50 正常、黃 50–80 中載、橙 80–100 吃緊、紅 >100 過載
export function ratioBarColor(r: number | null | undefined): string {
  if (r == null) return "#d9d9d9";
  return r > 100 ? "#f5222d" : r >= 80 ? "#fa8c16" : r >= 50 ? "#faad14" : "#52c41a";
}

const rowBox = { display: "flex", alignItems: "center", gap: 10, padding: "0 10px", borderRadius: 8, background: "#fafafa", border: "1px solid #f0f0f0", overflow: "hidden" } as const;

function SectionTitle({ children, extra }: { children: ReactNode; extra?: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", fontSize: "var(--fp-body)", fontWeight: 600, color: "#333", margin: "var(--fp-sec) 0 var(--fp-gap)" }}>
      <span>{children}</span>{extra && <span className="fp-secondary" style={{ fontWeight: 400, fontSize: "var(--fp-small)", color: "#aaa" }}>{extra}</span>}
    </div>
  );
}

/** 卡片標題列:類型標籤 + 大標題 (+ 右側附註),下方可接一行副標。 */
function Header({ tags, title, right, sub, back, subTinyHide }: {
  tags: [string, string][]; title: ReactNode; right?: ReactNode; sub?: ReactNode; back?: ReactNode; subTinyHide?: boolean;
}) {
  return (
    <div>
      {back && <div style={{ fontSize: "var(--fp-small)", marginBottom: 4 }}>{back}</div>}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        {tags.map(([t, c]) => <Tag key={t} color={c} style={{ margin: 0, fontSize: "var(--fp-small)", lineHeight: 1.6, padding: "0 8px" }}>{t}</Tag>)}
        <b style={{ fontSize: "var(--fp-title)", color: "#1f1f1f", lineHeight: 1.3 }}>{title}</b>
        {right}
      </div>
      {sub && <div className={subTinyHide ? "fp-tiny-hide" : undefined} style={{ marginTop: 4, fontSize: "var(--fp-small)", color: "#888" }}>{sub}</div>}
    </div>
  );
}

/** 重點數字格 (一列 2–3 格);grow=true 時格子長高填滿空間 (內容少的畫面用)。 */
function StatGrid({ cells, grow }: { cells: { label: string; value: ReactNode; unit?: string; color?: string }[]; grow?: boolean }) {
  return (
    <div className={grow ? "fp-grow" : undefined} style={{ display: "grid", gridTemplateColumns: `repeat(${cells.length}, 1fr)`, gap: 8, marginTop: "var(--fp-sec)",
      ...(grow ? { maxHeight: "clamp(70px, 20cqh, 190px)" } : {}) }}>
      {cells.map((c) => (
        <div key={c.label} style={{ background: "#f7f9fc", border: "1px solid #eef1f5", borderRadius: 8, padding: "clamp(6px, 1.2cqh, 12px) 10px",
          display: "flex", flexDirection: "column", justifyContent: "center", minWidth: 0 }}>
          <div style={{ fontSize: "var(--fp-small)", color: "#8c8c8c", whiteSpace: "nowrap" }}>{c.label}</div>
          <div style={{ fontSize: "var(--fp-num)", fontWeight: 700, color: c.color ?? "#1f1f1f", lineHeight: 1.3, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {c.value}{c.unit && <span style={{ fontSize: "var(--fp-small)", fontWeight: 400, color: "#8c8c8c", marginLeft: 3 }}>{c.unit}</span>}
          </div>
        </div>
      ))}
    </div>
  );
}

/** 一列 = 名稱 + 規格 + 負載率橫條 + %,可點。 */
function RatioRow({ name, sub, ratio, onClick }: { name: ReactNode; sub?: ReactNode; ratio: number | null | undefined; onClick?: () => void }) {
  return (
    <div onClick={onClick} style={{ ...rowBox, display: "grid", gridTemplateColumns: "minmax(0, 1fr) clamp(60px, 26%, 110px) 46px", cursor: onClick ? "pointer" : undefined }}>
      <div style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        <span style={{ fontSize: "var(--fp-body)", color: "#1f1f1f" }}>{name}</span>
        {sub && <span style={{ fontSize: "var(--fp-small)", color: "#8c8c8c", marginLeft: 6 }}>{sub}</span>}
      </div>
      <div style={{ height: 8, borderRadius: 4, background: "#eef0f3", overflow: "hidden" }}>
        <div style={{ width: `${Math.min(100, Math.max(0, ratio ?? 0))}%`, height: "100%", borderRadius: 4, background: ratioBarColor(ratio) }} />
      </div>
      <div style={{ fontSize: "var(--fp-body)", fontWeight: 600, color: "#333", textAlign: "right" }}>{ratio != null ? `${ratio.toFixed(0)}%` : "—"}</div>
    </div>
  );
}

/** 標籤 / 值 資訊列 (取代 antd Descriptions);列高平均分攤剩餘空間。 */
function InfoRows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <div className="fp-list grow fp-info" style={{ gap: 0 }}>
      {rows.map(([k, v]) => (
        <div key={k} style={{ display: "flex", alignItems: "center", gap: 12, padding: "0 2px", borderBottom: "1px solid #f3f3f3", fontSize: "var(--fp-body)" }}>
          <span style={{ width: "6.5em", flex: "none", color: "#8c8c8c", fontSize: "var(--fp-small)" }}>{k}</span>
          <span style={{ color: "#1f1f1f", minWidth: 0 }}>{v}</span>
        </div>
      ))}
    </div>
  );
}

function ScenarioButton({ onClick }: { onClick: () => void }) {
  return <Button type="primary" ghost block style={{ marginTop: "var(--fp-sec)", fontSize: "var(--fp-body)", height: "auto", padding: "clamp(4px, 0.8cqh, 8px) 0" }} onClick={onClick}>規劃模擬</Button>;
}

/** 受電站摘要數字 (北 X 卡片用)。 */
function sourceCells(dash?: DashboardSummary) {
  const side = getNetwork() === "south" ? "南側" : "北側";
  return [
    { label: "VCB 匯集", value: dash?.vcb_count ?? "—", unit: "路" },
    { label: `${side}供電建築`, value: dash?.substation_count != null ? dash.substation_count + 1 : "—", unit: "棟" },
    { label: `${side}總負載`, value: dash ? Math.round(dash.total_load_kw).toLocaleString() : "—", unit: "kW" },
  ];
}

const outageNote = (text: ReactNode) => <div style={{ marginTop: "var(--fp-gap)", fontSize: "var(--fp-small)", color: "#cf1322" }}>{text}</div>;

/** 全校總覽用:單一電網的建物 + 變壓器 (南、北各一筆)。 */
export interface NetOverview { net: string; buildings: BuildingSummary[]; trafos: TransformerDetail[]; live?: PowerFlowResult }

// 未選取時的右欄總覽:全校 (南+北電錶合計) 負載率最高設備 + 用電最高建築 + 需留意數 (皆可點跳焦點;
// 點他系統項目由 onPick 切換電網)。模擬情境只屬於作用中電網,故只套到該網設備。
function OverviewSummary({ nets, onPick }: {
  nets: NetOverview[];
  onPick: (net: string, f: Focus) => void;
}) {
  // 套用作用中模擬情境的變壓器負載率(無情境則用 base)
  const { scenario, scenarioKind } = useNetScenario();
  const curNet = getNetwork();
  // 各網負載率來源:全校日曲線時段 (n.live,他網) > 作用中電網情境 > base
  const liveMaps = useMemo(() => {
    const m = new Map<string, Map<string, number>>();
    for (const n of nets) {
      const src = n.live ?? (scenario && n.net === curNet ? scenario : null);
      if (src) m.set(n.net, new Map(src.transformer_loadings.map((t) => [t.transformer_id, t.load_ratio_percent])));
    }
    return m;
  }, [nets, scenario, curNet]);
  const effR = (net: string, t: TransformerDetail) => liveMaps.get(net)?.get(t.id) ?? t.load_ratio_percent ?? 0;

  const allTrafos = useMemo(() => nets.flatMap((n) => n.trafos.map((t) => ({ net: n.net, t }))), [nets]);
  const topTrafos = useMemo(
    () => allTrafos.filter(({ t }) => t.load_ratio_percent != null)
      .sort((a, b) => effR(b.net, b.t) - effR(a.net, a.t)).slice(0, 5),
    [allTrafos, liveMaps],   // eslint-disable-line react-hooks/exhaustive-deps
  );
  // 建築在情境下的用電:依其變壓器負載率變化等比例縮放(情境率/基準率),使「用電最高建築」隨拖曳連動
  const trByName = useMemo(() => new Map(allTrafos.map(({ net, t }) => [`${net}:${t.name}`, t])), [allTrafos]);
  const topZones = useMemo(() => {
    const m = new Map<string, { net: string; letter: string; name: string; load: number; repId: string }>();
    for (const { net, buildings } of nets) for (const b of buildings) {
      const L = buildingLetter(b.id);
      const t = trByName.get(`${net}:${b.transformer_name}`);
      let f = 1;
      const lm = liveMaps.get(net);
      if (lm && t) {
        const baseR = t.load_ratio_percent ?? 0;
        f = baseR > 0 ? (lm.get(t.id) ?? baseR) / baseR : 1;
      }
      const z = m.get(L) ?? { net, letter: L, name: b.name.replace(/\s*\(.*\)/, ""), load: 0, repId: b.id };
      z.load += b.estimated_load_kw * f; m.set(L, z);
    }
    return [...m.values()].sort((a, b) => b.load - a.load).slice(0, 5);
  }, [nets, trByName, liveMaps]);
  const watch = useMemo(() => allTrafos.filter(({ net, t }) => effR(net, t) >= 80).length, [allTrafos, liveMaps]);   // eslint-disable-line react-hooks/exhaustive-deps
  // 供電建築 = 兩系統建物字母聯集 + 受電站 (北 X 非負載建物需另計;南 H1 本身即建物,聯集自動去重)
  const buildingCount = useMemo(() => {
    const letters = new Set<string>();
    for (const { net, buildings } of nets) {
      for (const b of buildings) letters.add(buildingLetter(b.id));
      if (buildings.length && SOURCE_LETTER_BY_NET[net]) letters.add(SOURCE_LETTER_BY_NET[net]);
    }
    return letters.size;
  }, [nets]);
  const netLabel = (net: string) => (net === "south" ? "南" : "北");
  const maxZone = topZones[0]?.load || 1;

  return (
    <div className="fp">
      <Header tags={[["全校", "blue"]]} title="校園供電總覽"
        right={scenario && scenarioKind === "whatif" ? <Tag color="orange" style={{ margin: 0 }}>模擬情境</Tag> : undefined}
        sub={nets.length > 1 ? "北電錶 + 南電錶合計 · 點地圖或清單看細節" : "點地圖或清單看細節"} />
      <StatGrid cells={[
        { label: "供電建築", value: buildingCount || "—", unit: "棟" },
        { label: "變壓器", value: allTrafos.length, unit: "台" },
        { label: "負載 ≥80%", value: watch, unit: "台", color: watch > 0 ? "#fa8c16" : undefined },
      ]} />

      <SectionTitle extra="點擊看細節">負載率最高變壓器</SectionTitle>
      <div className="fp-list grow">
        {topTrafos.map(({ net, t }) => (
          <RatioRow key={`${net}:${t.id}`} ratio={effR(net, t)} onClick={() => onPick(net, { kind: "transformer", id: t.id, label: t.name })}
            name={<>{nets.length > 1 && <span style={{ color: "#999", fontSize: "var(--fp-small)" }}>{netLabel(net)} · </span>}{t.name}</>} sub={`${t.capacity_kva} kVA`} />
        ))}
      </div>

      <SectionTitle extra="點擊看細節">用電最高建築</SectionTitle>
      <div className="fp-list grow">
        {topZones.map((z) => (
          <div key={z.letter} onClick={() => onPick(z.net, { kind: "building", id: z.repId, label: `${z.letter}棟` })}
            style={{ ...rowBox, display: "grid", gridTemplateColumns: "minmax(0, 1fr) clamp(60px, 26%, 110px) 64px", cursor: "pointer" }}>
            <div style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: "var(--fp-body)" }}>
              <b>{z.letter}</b> <span style={{ color: "#555" }}>{z.name}</span>
            </div>
            <div style={{ height: 8, borderRadius: 4, background: "#eef0f3", overflow: "hidden" }}>
              <div style={{ width: `${(z.load / maxZone) * 100}%`, height: "100%", borderRadius: 4, background: "#1677ff" }} />
            </div>
            <div style={{ fontSize: "var(--fp-body)", fontWeight: 600, color: "#333", textAlign: "right" }}>{Math.round(z.load)} kW</div>
          </div>
        ))}
      </div>
    </div>
  );
}

/** 建築詳細資料 → 本地電源 (情境連動:有套用情境時出力/逆送改取情境潮流結果);無微電網回 null。 */
export function localSupplyOf(bd: BuildingDetail, scenario: PowerFlowResult | null): LocalSupply | null {
  if (!bd.local_sources?.length || !bd.local_bus) return null;
  const out = new Map(scenario?.der_outputs?.map((o) => [o.der_id, o]) ?? []);
  const tl = scenario?.transformer_loadings.find((t) => t.transformer_id === bd.transformer_id);
  return {
    bus: bd.local_bus,
    busKv: bd.local_bus_kv ?? null,
    exportKw: tl?.power_kw != null ? Math.max(0, -tl.power_kw) : (bd.transformer_export_kw ?? 0),
    sources: bd.local_sources.map((d) => {
      const o = out.get(d.der_id);
      return {
        id: d.der_id, kind: d.kind,
        size: d.kind === "pv" ? `${d.kwp}kWp` : d.kind === "ess" ? `${d.rating_kw}kW/${d.energy_kwh}kWh` : `${d.rating_kw}kW`,
        kwp: d.kwp ?? 0, ratingKw: d.rating_kw, energyKwh: d.energy_kwh ?? 0,
        powerKw: o ? o.power_kw : d.power_kw, inService: o ? o.in_service : d.in_service,
      };
    }),
  };
}

// 微電網本地電源:在變壓器與建築之間插入「低壓母線匯流點 + 本地電源」
export interface LocalSupply {
  bus: string;
  busKv: number | null;
  sources: { id: string; kind: "pv" | "ess" | "gen"; size: string; kwp: number; ratingKw: number; energyKwh: number; powerKw: number; inService: boolean }[];
  exportKw: number;   // 變壓器逆送 (>0 = 往台電送)
}

// 供電路徑:電纜/變壓器/VCB 可點 → 切焦點;有微電網時插入匯流母線與本地電源
function PathView({ nodes, onPick, local }: {
  nodes: SupplyPathNode[]; onPick: (f: Focus) => void; local?: LocalSupply | null;
}) {
  type Row = { t: "node"; n: SupplyPathNode } | { t: "bus" };
  const rows: Row[] = [];
  nodes.forEach((n) => {
    if (n.kind === "building" && local) rows.push({ t: "bus" });
    rows.push({ t: "node", n });
  });
  // 本地電源依類型合併成一列 (例:☀98kWp 0kW · 🔋200kW/430kWh 待機),維持焦點面板一頁不捲動
  const kindSummary = (k: "pv" | "ess" | "gen") => {
    const ss = local?.sources.filter((s) => s.kind === k) ?? [];
    if (!ss.length) return null;
    const p = ss.reduce((a, s) => a + (s.inService ? s.powerKw : 0), 0);
    const tot = (f: (s: (typeof ss)[number]) => number) => +ss.reduce((a, s) => a + f(s), 0).toFixed(2);
    const size = k === "pv" ? `${tot((s) => s.kwp)}kWp`
      : k === "ess" ? `${tot((s) => s.ratingKw)}kW/${tot((s) => s.energyKwh)}kWh` : `${tot((s) => s.ratingKw)}kW`;
    const state = ss.every((s) => !s.inService) ? "備用" : k === "ess" && Math.abs(p) < 0.05 ? "待機"
      : p < 0 ? `充電${(-p).toFixed(0)}kW` : `${p.toFixed(0)}kW`;
    return { icon: { pv: "☀", ess: "🔋", gen: "⚡" }[k], size, state, live: p > 0.05 };
  };
  const dot = (color: string) => <span style={{ width: 12, height: 12, borderRadius: "50%", border: `3px solid ${color}`, background: "#fff", flex: "none", zIndex: 1 }} />;
  const KIND_COLOR: Record<string, string> = { source: "#722ed1", vcb: "#13c2c2", feeder: "#2f54eb", transformer: "#9254de", building: "#1677ff" };
  // 每一步 flex 平均撐開 → 路徑填滿剩餘高度;左側連線跟著拉長
  return (
    <div className="fp-grow" style={{ display: "flex", flexDirection: "column", minHeight: "auto" }}>
      {rows.map((r, i) => {
        const last = i === rows.length - 1;
        // 步驟最矮 = 文字高度 (不可被壓到重疊);空間有餘才撐開
        const step = { display: "flex", gap: 12, flex: last ? "0 0 auto" : "1 1 auto" } as const;
        const rail = (color: string) => (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", width: 14, flex: "none", paddingTop: 4 }}>
            {dot(color)}
            {!last && <span style={{ flex: 1, width: 2, background: "#e8e8e8", marginTop: 2 }} />}
          </div>
        );
        if (r.t === "bus") return (
          <div key="bus" style={step}>
            {rail("#52c41a")}
            <div style={{ paddingBottom: 6, minWidth: 0 }}>
              <div className="fp-tiny-hide" style={{ fontSize: "var(--fp-small)", color: "#8c8c8c" }}>低壓母線 + 本地電源</div>
              <div style={{ fontSize: "var(--fp-body)", color: "#1f1f1f" }}>{local!.bus}{local!.busKv ? ` ${Math.round(local!.busKv * 1000)}V` : ""}</div>
              <div style={{ fontSize: "var(--fp-small)", color: "#666" }}>
                {(["pv", "ess", "gen"] as const).map((k) => kindSummary(k)).filter(Boolean).map((s, j) => (
                  <span key={j} style={{ marginRight: 10, whiteSpace: "nowrap" }}>
                    {s!.icon} {s!.size} <span style={{ color: s!.live ? "#389e0d" : "#999" }}>{s!.state}</span>
                  </span>
                ))}
              </div>
            </div>
          </div>
        );
        const n = r.n;
        const clickable = n.kind === "vcb" || n.kind === "feeder" || n.kind === "transformer";
        const extra = n.kind === "feeder"
          ? `${n.length_m?.toFixed(0) ?? "?"} m · ${n.cross_section_mm2 ?? "?"} mm² · 負載率 ${n.load_ratio_percent?.toFixed(0) ?? "?"}%`
          : n.kind === "transformer"
          ? `${n.capacity_kva ?? "?"} kVA · 負載率 ${n.load_ratio_percent?.toFixed(0) ?? "?"}%`
          : "";
        return (
          <div key={`${n.kind}:${n.id}`} style={{ ...step, cursor: clickable ? "pointer" : undefined }}
            onClick={clickable ? () => onPick({ kind: n.kind as Focus["kind"], id: n.id, label: n.name }) : undefined}>
            {rail(KIND_COLOR[n.kind] ?? "#bfbfbf")}
            <div style={{ paddingBottom: last ? 0 : 6, minWidth: 0 }}>
              <div className="fp-tiny-hide" style={{ fontSize: "var(--fp-small)", color: "#8c8c8c", lineHeight: 1.4 }}>{kindStep[n.kind]}</div>
              <div style={{ fontSize: "var(--fp-body)", color: clickable ? "#1677ff" : "#1f1f1f", lineHeight: 1.4 }}>
                {n.name}
                {n.kind === "transformer" && local && local.exportKw > 0.5 && <Tag color="orange" style={{ marginLeft: 6 }}>逆送 {local.exportKw.toFixed(1)} kW</Tag>}
              </div>
              {extra && <div className="fp-secondary" style={{ fontSize: "var(--fp-small)", color: "#999", lineHeight: 1.4 }}>{extra}</div>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function FocusPanel({ buildings, trafos, dash, overview, onPickOverview }: {
  buildings: BuildingSummary[]; trafos: TransformerDetail[]; dash?: DashboardSummary;
  overview?: NetOverview[];                              // 全校總覽 (南+北);未給則只用作用中電網
  onPickOverview?: (net: string, f: Focus) => void;      // 總覽點到他系統項目 → 由頁面切換電網
}) {
  const { focus, setFocus } = useFocus();
  const navigate = useNavigate();
  const [bd, setBd] = useState<BuildingDetail | null>(null);
  const [tr, setTr] = useState<TransformerDetail | null>(null);
  const [fd, setFd] = useState<FeederDetail | null>(null);
  const [vcb, setVcb] = useState<VcbDetail | null>(null);
  const [trDers, setTrDers] = useState<DerAsset[]>([]);   // 焦點變壓器低壓側的微電網設備
  const [allVcbs, setAllVcbs] = useState<VcbDetail[]>([]); // 作用中電網全部 VCB (含無變壓器的電容補償饋線)
  useEffect(() => { api.vcbs().then(setAllVcbs).catch(() => setAllVcbs([])); }, [trafos]);

  const { scenario } = useNetScenario();
  const sTrafo = useMemo(() => new Map(scenario?.transformer_loadings.map((t) => [t.transformer_id, t.load_ratio_percent]) ?? []), [scenario]);
  const sFeeder = useMemo(() => new Map(scenario?.feeder_loadings.map((f) => [f.feeder_id, f.load_ratio_percent]) ?? []), [scenario]);
  const trRatio = (id: string, base: number | null) => (scenario ? sTrafo.get(id) ?? base : base);
  const fdRatio = (id: string, base: number | null) => (scenario ? sFeeder.get(id) ?? base : base);
  // 情境連動:連接負載 = base × (情境率/基準率);結構/容量維持 base。
  const effTrLoad = (t: TransformerDetail) => t.total_connected_load_kw * (scenario ? loadScale(sTrafo.get(t.id), t.load_ratio_percent) : 1);

  const trafoByName = useMemo(() => new Map(trafos.map((t) => [t.name, t])), [trafos]);
  const letterOfTrafo = (name: string) => {
    const b = buildings.find((x) => x.transformer_name === name);
    return b ? buildingLetter(b.id) : "";
  };

  useEffect(() => {
    setBd(null); setTr(null); setFd(null); setVcb(null); setTrDers([]);
    if (!focus) return;
    if (focus.kind === "building") api.building(focus.id).then(setBd).catch(() => {});
    else if (focus.kind === "transformer") {
      api.transformer(focus.id).then(setTr).catch(() => {});
      api.der().then((ds) => setTrDers(ds.filter((d) => d.transformer_id === focus.id))).catch(() => setTrDers([]));
    }
    else if (focus.kind === "feeder") api.feeder(focus.id).then(setFd).catch(() => {});
    else if (focus.kind === "vcb") api.vcbs().then((vs) => setVcb(vs.find((v) => v.id === focus.id) ?? null));
  }, [focus]);

  if (!focus) {
    const nets = overview?.length ? overview : [{ net: getNetwork(), buildings, trafos }];
    return <OverviewSummary nets={nets} onPick={onPickOverview ?? ((_net, f) => setFocus(f))} />;
  }

  // 受電站的「各 VCB 供電」(配電盤總覽):全部 VCB 一格一路 (含無變壓器的電容補償饋線,總數與「VCB 匯集」一致);
  // 棟數與負載由建物 → 變壓器 → VCB 彙整。北 X、南 H1 共用。
  const vcbOverview = (cols: number, grow: boolean) => {
    const m = new Map<string, { id: string; name: string; letters: Set<string>; kw: number }>();
    for (const v of allVcbs) m.set(v.id, { id: v.id, name: v.name, letters: new Set(), kw: 0 });
    for (const t of trafos) {
      if (!t.vcb_id) continue;
      const r = m.get(t.vcb_id) ?? { id: t.vcb_id, name: t.vcb_name ?? t.vcb_id, letters: new Set<string>(), kw: 0 };
      buildings.filter((b) => b.transformer_name === t.name).forEach((b) => r.letters.add(buildingLetter(b.id)));
      r.kw += effTrLoad(t);
      m.set(t.vcb_id, r);
    }
    const rows = [...m.values()].sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true }));
    return (
      <>
        <SectionTitle extra="點擊看該 VCB">各 VCB 供電 {rows.length} 路</SectionTitle>
        <div className={grow ? "fp-grid2" : undefined} style={{ display: "grid", gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: "var(--fp-gap)",
          ...(grow ? {} : { gridAutoRows: "clamp(var(--fp-tile-min), 6.4cqh, 60px)" }) }}>
          {rows.map((v) => {
            const [code, ...rest] = v.name.split(/\s+[·-]\s+/);   // 北 "VCB1 · N Y" / 南 "VCB1 - H1_BUS"
            const cap = v.letters.size === 0;                        // 電容補償饋線:不供電建築
            return (
              <div key={v.id} onClick={() => setFocus({ kind: "vcb", id: v.id, label: v.name })}
                style={{ ...rowBox, flexDirection: "column", alignItems: "flex-start", justifyContent: "center", gap: 0, lineHeight: 1.3, cursor: "pointer", padding: "0 10px" }}>
                <div style={{ fontSize: "var(--fp-body)", color: "#1f1f1f", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: "100%" }}>
                  <b>{code}</b>{rest.length > 0 && <span className="fp-secondary" style={{ color: "#888", fontSize: "var(--fp-small)" }}> · {rest.join(" · ")}</span>}
                </div>
                <div style={{ fontSize: "var(--fp-small)", color: "#8c8c8c", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: "100%" }}>
                  {cap ? "電容補償" : <>{v.letters.size} 棟 · <b style={{ color: "#333" }}>{Math.round(v.kw)}</b> kW</>}
                </div>
              </div>
            );
          })}
        </div>
      </>
    );
  };

  // ---- 受電站(依當前系統:北 X / 南 H1)----
  if (focus.kind === "source") {
    const sl = SOURCE_LETTER_BY_NET[getNetwork()] ?? "X";
    const side = getNetwork() === "south" ? "南側" : "北側";
    return (
      <div className="fp">
        <Header tags={[["受電站", "purple"]]} title={`${sl} 棟`} sub="台電 11.4kV 進線" />
        <StatGrid cells={sourceCells(dash)} />
        {outageNote(<>此處停電 → 整個{side}系統停電</>)}
        {/* VCB 多 (北 11 路) → 兩欄方塊,平均撐滿剩餘高度 */}
        {vcbOverview(2, true)}
      </div>
    );
  }

  // ---- 建築(棟層級總覽 + 變壓器清單切換)----
  if (focus.kind === "building") {
    const letter = buildingLetter(focus.id);
    const zoneBuildings = buildings.filter((b) => buildingLetter(b.id) === letter);
    const trafoNames = [...new Set(zoneBuildings.map((b) => b.transformer_name))];
    const zoneTrafos = trafoNames.map((n) => trafoByName.get(n)).filter(Boolean) as TransformerDetail[];
    const totalLoad = zoneBuildings.reduce((s, b) => {
      const t = trafoByName.get(b.transformer_name);
      const f = scenario && t ? loadScale(sTrafo.get(t.id), t.load_ratio_percent) : 1;
      return s + b.estimated_load_kw * f;
    }, 0);
    const maxRatio = Math.max(0, ...zoneTrafos.map((t) => trRatio(t.id, t.load_ratio_percent) ?? 0));
    const totalKva = zoneTrafos.reduce((s, t) => s + (t.capacity_kva ?? 0), 0);
    const vcbName = zoneTrafos[0]?.vcb_name ?? "—";
    const fullName = (zoneBuildings[0]?.name ?? "").replace(/\s*\(.*\)/, "");
    // 此棟即為該系統受電站 (南 H1 兼宿舍) → 受電站身分併入標題 + 一行摘要,不另開區塊 (維持一頁放完)
    const isSource = letter === (SOURCE_LETTER_BY_NET[getNetwork()] ?? "");
    const side = getNetwork() === "south" ? "南側" : "北側";
    return (
      <div className="fp">
        <Header tags={isSource ? [["受電站", "purple"], ["建築", "blue"]] : [["建築", "blue"]]}
          title={<>{letter} 棟{fullName && <span style={{ fontWeight: 500 }}> · {fullName}</span>}</>} subTinyHide={isSource}
          sub={isSource
            ? <>台電 11.4kV 進線 · {dash?.vcb_count ?? "—"} 路 VCB 匯集 · {side} {dash?.substation_count != null ? dash.substation_count + 1 : "—"} 棟 / {dash ? Math.round(dash.total_load_kw).toLocaleString() : "—"} kW</>
            : <>供電來自 {vcbName}</>} />
        {isSource && outageNote(<>此處停電 → 整個{side}系統停電</>)}
        <StatGrid cells={[
          { label: "區域負載", value: Math.round(totalLoad).toLocaleString(), unit: "kW" },
          { label: "最高負載率", value: maxRatio.toFixed(0), unit: "%", color: maxRatio >= 80 ? ratioBarColor(maxRatio) : undefined },
          { label: "變壓器總容量", value: totalKva.toLocaleString(), unit: "kVA" },
        ]} />
        {isSource && vcbOverview(3, false)}
        <SectionTitle extra="點擊看細節">變壓器 {zoneTrafos.length} 台</SectionTitle>
        {/* 空間不足時清單列先縮 (最矮 28px),讓供電路徑保有完整文字 */}
        <div className="fp-list" style={{ flex: "0 1 auto", minHeight: `calc(${zoneTrafos.length} * var(--fp-row-min) + ${Math.max(0, zoneTrafos.length - 1)} * var(--fp-gap))` }}>
          {zoneTrafos.map((t) => (
            <RatioRow key={t.id} name={t.name} sub={`${t.capacity_kva} kVA`} ratio={trRatio(t.id, t.load_ratio_percent)}
              onClick={() => setFocus({ kind: "transformer", id: t.id, label: t.name })} />
          ))}
        </div>
        <SectionTitle>供電路徑</SectionTitle>
        <PathView nodes={(bd?.supply_path ?? []).map((n) => n.kind === "transformer" ? { ...n, load_ratio_percent: trRatio(n.id, n.load_ratio_percent ?? null) } : n.kind === "feeder" ? { ...n, load_ratio_percent: fdRatio(n.id, n.load_ratio_percent ?? null) } : n)} onPick={setFocus}
          local={bd ? localSupplyOf(bd, scenario) : null} />
        <ScenarioButton onClick={() => navigate("/scenario")} />
      </div>
    );
  }

  // ---- 變壓器 ----
  if (focus.kind === "transformer" && tr) {
    const letter = letterOfTrafo(tr.name);
    const r = trRatio(tr.id, tr.load_ratio_percent);
    return (
      <div className="fp">
        <Header tags={[["變壓器", "purple"]]} title={tr.name} sub={`${tr.trafo_type}式 · ${tr.vcb_name}`}
          back={letter ? <a onClick={() => setFocus({ kind: "building", id: buildings.find((b) => buildingLetter(b.id) === letter)!.id, label: `${letter}棟` })}>← 回 {letter} 棟</a> : undefined}
          right={(r ?? 0) > 100 ? <Tag color="red" style={{ margin: 0 }}>過載</Tag> : <Tag color="green" style={{ margin: 0 }}>正常</Tag>} />
        <StatGrid grow cells={[
          { label: "容量", value: tr.capacity_kva.toLocaleString(), unit: "kVA" },
          { label: "負載率", value: r != null ? r.toFixed(1) : "—", unit: "%", color: (r ?? 0) >= 80 ? ratioBarColor(r) : undefined },
          { label: "連接負載", value: effTrLoad(tr).toFixed(0), unit: "kW" },
        ]} />
        <SectionTitle>規格與連接</SectionTitle>
        <InfoRows rows={[
          ["一次側額定", <>11.4 kV <span className="fp-secondary" style={{ color: "#999", fontSize: "var(--fp-small)" }}>(允許 {rangeKV(11.4)} kV)</span></>],
          ["二次側額定", <>{lvLabel(tr.lv_kv)} <span className="fp-secondary" style={{ color: "#999", fontSize: "var(--fp-small)" }}>(允許 {lvRangeLabel(tr.lv_kv)})</span></>],
          ["所屬饋線", tr.feeder_id ? <a onClick={() => setFocus({ kind: "feeder", id: tr.feeder_id!, label: tr.feeder_name ?? tr.feeder_id! })}>{tr.feeder_name}</a> : <Tag>開關耦合</Tag>],
          ["所屬 VCB", tr.vcb_name],
          ["連接負載點", `${tr.connected_building_count} 個`],
          ...(tr.meter_source ? [["對應電錶", <span style={{ fontSize: "var(--fp-small)" }}>{tr.meter_source}</span>] as [string, ReactNode]] : []),
          ...(trDers.length > 0 ? [["微電網", (
            <Space size={[4, 4]} wrap>
              {trDers.map((d) => {
                const o = scenario?.der_outputs?.find((x) => x.der_id === d.der_id);
                const on = o ? o.in_service : d.in_service;
                const p = o ? o.power_kw : d.power_kw;
                const icon = d.kind === "pv" ? "☀" : d.kind === "ess" ? "🔋" : "⚡";
                const size = d.kind === "pv" ? `${d.kwp}kWp` : d.kind === "ess" ? `${d.rating_kw}kW/${d.energy_kwh}kWh` : `${d.rating_kw}kW`;
                return <Tag key={d.der_id} color={d.kind === "pv" ? "green" : d.kind === "ess" ? "cyan" : "orange"}>
                  {icon} {d.der_id} {size} · {on ? `${p.toFixed(0)}kW` : "備用"}
                </Tag>;
              })}
            </Space>
          )] as [string, ReactNode]] : []),
        ]} />
        <ScenarioButton onClick={() => navigate("/scenario")} />
      </div>
    );
  }

  // ---- 饋線(電纜)----
  if (focus.kind === "feeder" && fd) {
    const r = fdRatio(fd.id, fd.load_ratio_percent);
    return (
      <div className="fp">
        <Header tags={[["饋線/電纜", "geekblue"]]} title={fd.name} sub={fd.vcb_name}
          right={(r ?? 0) > 100 ? <Tag color="red" style={{ margin: 0 }}>過載</Tag> : <Tag color="green" style={{ margin: 0 }}>正常</Tag>} />
        <StatGrid grow cells={[
          { label: "負載率", value: r != null ? r.toFixed(1) : "—", unit: "%", color: (r ?? 0) >= 80 ? ratioBarColor(r) : undefined },
          { label: "長度", value: fd.length_m.toFixed(0), unit: "m" },
          { label: "線徑", value: fd.cross_section_mm2 ?? "—", unit: "mm²" },
        ]} />
        <SectionTitle>供電範圍</SectionTitle>
        <InfoRows rows={[
          ["所屬 VCB", fd.vcb_name],
          ["變壓器", `${fd.transformer_count} 台`],
          ["供電建築", `${fd.connected_building_count} 棟`],
          ["合計負載", `${(fd.total_connected_load_kw * (scenario ? loadScale(sFeeder.get(fd.id), fd.load_ratio_percent) : 1)).toFixed(1)} kW`],
        ]} />
      </div>
    );
  }

  // ---- VCB ----
  if (focus.kind === "vcb" && vcb) {
    // 受影響棟別 = 此 VCB 供電的不重複實體棟(以棟別代號去重),= 地圖紅色亮起的那些
    const affected = new Set(buildings.filter((b) => trafoByName.get(b.transformer_name)?.vcb_id === vcb.id).map((b) => buildingLetter(b.id)));
    // 情境連動:合計負載 = 旗下各變壓器 base 連接負載 × (情境率/基準率) 加總。
    const vcbTrafos = trafos.filter((t) => t.vcb_id === vcb.id);
    const vcbLoad = scenario ? vcbTrafos.reduce((s, t) => s + effTrLoad(t), 0) : vcb.total_connected_load_kw;
    return (
      <div className="fp">
        <Header tags={[["VCB", "cyan"]]} title={vcb.name} sub={`${vcb.feeder_count} 條饋線`} />
        <StatGrid grow={vcbTrafos.length <= 3} cells={[
          { label: "供電建築", value: affected.size, unit: "棟" },
          { label: "變壓器", value: vcb.transformer_count, unit: "台" },
          { label: "合計負載", value: vcbLoad.toFixed(0), unit: "kW" },
        ]} />
        {affected.size > 0
          ? outageNote(<>此 VCB 跳脫 → {[...affected].sort().join("、")} 共 {affected.size} 棟停電(地圖紅標)</>)
          : <div style={{ marginTop: "var(--fp-gap)", fontSize: "var(--fp-small)", color: "#888" }}>電容補償饋線(功因改善),跳脫不造成建築停電</div>}
        <SectionTitle extra="點擊看細節">變壓器 {vcbTrafos.length} 台</SectionTitle>
        <div className={`fp-list${vcbTrafos.length > 3 ? " grow" : ""}`}>
          {vcbTrafos.map((t) => (
            <RatioRow key={t.id} name={t.name} sub={`${t.capacity_kva} kVA`} ratio={trRatio(t.id, t.load_ratio_percent)}
              onClick={() => setFocus({ kind: "transformer", id: t.id, label: t.name })} />
          ))}
        </div>
      </div>
    );
  }

  return <Empty description="載入中…" style={{ paddingTop: 60 }} />;
}
