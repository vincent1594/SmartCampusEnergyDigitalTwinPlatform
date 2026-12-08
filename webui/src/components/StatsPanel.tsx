// 系統狀態 + KPI + 日負載曲線 + 環境監測 的左欄面板 (告警統計已移除,告警見「告警紀錄」頁)。
// 主題自適應:dark = 戰情室發光版;light = 工作台白卡版。
// 環境監測:Open-Meteo 免費即時資料(南臺科大座標),失敗回退示意值。
import { CloudOutlined, DashboardOutlined, DeploymentUnitOutlined, FireOutlined, PercentageOutlined, ThunderboltOutlined } from "@ant-design/icons";
import { DatePicker, Tag, Tooltip } from "antd";
import dayjs from "dayjs";
import ReactECharts from "echarts-for-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { DashboardSummary, DayOption, PowerFlowResult } from "../api/types";
import { buildingLetter } from "../lib/campusPositions";

// 示意日負載曲線(形狀),於基準時點縮放對齊真實總負載
const TREND_SHAPE = [1900, 1500, 1300, 1400, 2600, 3800, 4200, 4300, 4100, 3600, 2800, 2100, 1700];

// KPI 數字「從 0 跳數到真實值」—— 本次 session 只跳一次(進場時),之後值變動直接顯示。
// 進場動畫只在 mount 跑一次、追最新值,不被 value 變動(點/拖曳曲線)打斷。
let kpiCounted = false;
function CountUp({ value, decimals = 0, format }: { value: number; decimals?: number; format?: (n: number) => string }) {
  const [disp, setDisp] = useState(kpiCounted ? value : 0);
  const latest = useRef(value);
  latest.current = value;
  // 已跳過進場動畫 → value 變動直接顯示
  useEffect(() => { if (kpiCounted) setDisp(value); }, [value]);
  // 進場動畫:mount 只跑一次(空 deps),不會被 value 變動 cancel/重啟
  useEffect(() => {
    if (kpiCounted) return;
    let raf = 0, t0 = 0;
    const step = (ts: number) => {
      if (!t0) t0 = ts;
      const p = Math.min(1, (ts - t0) / 1000);
      setDisp(latest.current * (1 - Math.pow(1 - p, 3)));   // 追最新值,跑滿 1 秒
      if (p < 1) raf = requestAnimationFrame(step);
      else { setDisp(latest.current); kpiCounted = true; }
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <>{format ? format(disp) : disp.toFixed(decimals)}</>;
}

// 南臺科技大學(台南永康)
const LAT = 22.9925, LON = 120.2255;

// 台灣電力排碳係數(經濟部能源署 2023 年公告)kg CO₂e/kWh
const CO2_EF = 0.494;

// PV 導向環境:即時氣溫、雲量、日照(GHI),並估算模組溫度
// KPI 後綴統一「[英文代號]棟」(南北一致):最低電壓建物 LOAD_C → C棟、LOAD_H1_2 → H1棟
const bldCode = (pf: PowerFlowResult) => {
  const n = pf.min_voltage_building_name;
  if (!n) return undefined;
  const b = pf.building_voltages.find((x) => x.building_name === n);
  return b ? `${buildingLetter(b.building_id)}棟` : n;
};

// 圖例色塊 (雙曲線):色塊表身分,數字仍用文字色
// 規劃模擬點:菱形、白框,畫在基準點時刻 (模擬為單一時間點,不隨小時變化)
const simPt = (x: number, kw: number, color: string) => ({
  coord: [x, Math.round(kw)], symbol: "diamond", symbolSize: 13, value: Math.round(kw),
  label: { show: false }, itemStyle: { color, borderColor: "#fff", borderWidth: 2 },
  tooltip: { formatter: `規劃模擬 ${Math.round(kw).toLocaleString()} kW` },
});
const Swatch = ({ c }: { c: string }) => <span style={{ display: "inline-block", width: 10, height: 3, borderRadius: 2, background: c, marginInlineStart: 4 }} />;

interface EnvData { temp?: number; cloud?: number; ghi?: number; live: boolean; failed?: boolean }

// 模組溫度估算(NOCT 法):T_module ≈ T_ambient + (NOCT-20)/800 × GHI,NOCT≈45°C
function moduleTemp(temp?: number, ghi?: number): number | undefined {
  if (temp == null || ghi == null) return undefined;
  return temp + ((45 - 20) / 800) * ghi;
}

function useEnv(): EnvData {
  const [env, setEnv] = useState<EnvData>({ live: false });
  useEffect(() => {
    let alive = true;
    // 8 秒逾時:Open-Meteo 掛住不回應時,fetch 不會自己 settle → 用 AbortController 逼它進 catch,
    // 否則會永久卡在「連線中」。逾時/失敗後標記 failed → UI 改顯示「離線」而非一直轉圈。
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 8000);
    fetch(`https://api.open-meteo.com/v1/forecast?latitude=${LAT}&longitude=${LON}&current=temperature_2m,cloud_cover,shortwave_radiation&timezone=auto`, { signal: ctrl.signal })
      .then((r) => r.json())
      .then((wd) => {
        if (!alive) return;
        const c = wd?.current ?? {};
        setEnv({ temp: c.temperature_2m, cloud: c.cloud_cover, ghi: c.shortwave_radiation, live: true });
      })
      .catch(() => { if (alive) setEnv({ live: false, failed: true }); })
      .finally(() => clearTimeout(timer));
    return () => { alive = false; clearTimeout(timer); ctrl.abort(); };
  }, []);
  return env;
}

export default function StatsPanel({ dash, pf, dark = false, daySnapshots, curveDate, peakHour, selectedHour, onScrubHour,
  dayOptions, defaultDate, onPickDate, dayLoading = false, dual, kpiScope, trafoBldg, simKw, kpiSplit, kpiNetTag, netLabel }: {
  dash: DashboardSummary; pf: PowerFlowResult; dark?: boolean;
  daySnapshots?: PowerFlowResult[];            // 歷史尖峰日 24h 實測快照(供拖曳基準點)
  curveDate?: string;                          // 曲線所屬日期(歷史尖峰最高日)
  peakHour?: number | null;                    // 該日尖峰小時(marker 預設位置)
  selectedHour?: number | null;
  onScrubHour?: (hour: number) => void;
  dayOptions?: DayOption[];                    // 可選日期 (24h 皆有實測);未提供 → 不顯示日期選擇
  defaultDate?: string;                        // 平台基準日 (全期尖峰日)
  onPickDate?: (date: string) => void;
  dayLoading?: boolean;                        // 切換日期後 24h 潮流計算中
  kpiScope?: string;                           // KPI 範圍標示 (全校模式:「全校 北+南」)
  kpiSplit?: { label: string; color: string; load?: number; loss?: number; missing?: string }[];   // 全校:總負載/損耗的南北分項
  kpiNetTag?: { minV?: string; maxTr?: string };  // 全校:最低電壓 / 最大變壓器所在電網 (北/南)
  netLabel?: string;                           // 單一電網模式:總負載/損耗標題後標電網名
  trafoBldg?: Record<string, string>;          // 變壓器 → 供電棟別代號 (TR_P → P、TR_CD → C/D、TR_H6_1 → H6)
  simKw?: { primary?: number; second?: number }; // 規劃模擬總負載 (單一時間點) → 曲線上標「◆ 模擬點」於基準點位置
  // 全校雙曲線:另一電網同一天曲線疊上 (共用基準點);yOptions = 他網可選日 (Y 軸固定刻度取兩網最大)
  dual?: {
    primary: { label: string; color: string };
    second: { label: string; color: string; snapshots?: PowerFlowResult[]; loading?: boolean; missing?: boolean };
    yOptions?: DayOption[];                    // Y 軸刻度依據:兩網各自的可選日 (單網尖峰)
  };
}) {
  const dayMap = useMemo(() => new Map((dayOptions ?? []).map((d) => [d.date, d])), [dayOptions]);
  const C = dark
    ? { bg: "rgba(13,27,42,.55)", border: "#1b3a5b", text: "#cfe9ff", muted: "#5f86a8", accent: "#00e5ff" }
    : { bg: "#fff", border: "#eef1f5", text: "#2a2a2a", muted: "#8c8c8c", accent: "#1677ff" };
  const panel: React.CSSProperties = {
    background: C.bg, border: `1px solid ${C.border}`, borderRadius: 12,
    boxShadow: dark ? "0 0 14px rgba(0,229,255,.12), inset 0 0 24px rgba(0,229,255,.03)" : "0 1px 4px rgba(20,40,80,.05)",
    padding: 12,
  };
  const Demo = <Tag style={{ marginInlineStart: 4, color: C.muted, borderColor: C.border, background: "transparent", fontSize: 10 }}>示意</Tag>;
  const env = useEnv();

  const Kpi = ({ label, value, unit, accent, demo, extra, icon, sub, tip }: { label: React.ReactNode; value: React.ReactNode; unit?: string; accent: string; demo?: boolean; extra?: string; icon?: React.ReactNode; sub?: React.ReactNode; tip?: string }) => (
    <Tooltip title={tip}>
    <div style={{ ...panel, padding: "8px 10px 8px 12px", flex: 1, minWidth: 0, borderLeft: `3px solid ${accent}`, position: "relative", overflow: "hidden" }}>
      {icon && <span style={{ position: "absolute", top: 8, right: 10, color: accent, opacity: dark ? 0.5 : 0.26, fontSize: 16 }}>{icon}</span>}
      <div style={{ color: C.muted, fontSize: 12 }}>{label}{demo && Demo}</div>
      <div style={{ color: accent, fontSize: 20, fontWeight: 700, textShadow: dark ? `0 0 10px ${accent}66` : "none", lineHeight: 1.3, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
        {value}<span style={{ fontSize: 11, color: C.text, marginInlineStart: 3 }}>{unit}</span>
        {extra && <span style={{ fontSize: 10, color: C.muted, marginInlineStart: 4 }}>/ {extra}</span>}
      </div>
      {sub}
    </div>
    </Tooltip>
  );
  // 全校:南北分項 (色點與日負載曲線一致);缺資料者標示原因,避免把單網誤當全校
  const splitRows = (k: "load" | "loss", dec: number) => kpiSplit && (
    <div style={{ marginTop: 1 }}>
      {kpiSplit.map((s) => (
        <div key={s.label} style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 11, lineHeight: 1.4, color: C.muted, whiteSpace: "nowrap" }}>
          <span style={{ width: 6, height: 6, borderRadius: "50%", background: s.color, flex: "0 0 auto" }} />
          <span>{s.label}</span>
          <span style={{ marginInlineStart: "auto", color: C.text, fontVariantNumeric: "tabular-nums" }}>
            {s[k] != null ? s[k]!.toLocaleString(undefined, { maximumFractionDigits: dec, minimumFractionDigits: dec }) : `—(${s.missing})`}
          </span>
        </div>
      ))}
    </div>
  );
  const netTitle = (t: string) => (netLabel ? <>{t} <span style={{ fontSize: 10.5, opacity: 0.85 }}>· {netLabel}</span></> : t);
  const tagNet = (net: string | undefined, txt: string | undefined) => (txt && net ? `${net}·${txt}` : txt);

  // 日負載曲線:有 daySnapshots(當日 24h 錨定快照)→ 真實逐時、可拖曳基準點;否則退回示意形狀。
  const basisHour = Math.min(23, Math.max(0, Number(dash.load_basis?.match(/(\d{1,2}):\d{2}/)?.[1] ?? 14)));
  const dayDate = curveDate ?? dash.load_basis?.match(/\d{4}[-/]\d{1,2}[-/]\d{1,2}/)?.[0]?.replace(/\//g, "-");   // 日曲線所屬日期
  const { trendX, trendY, markIdx, real } = useMemo(() => {
    if (daySnapshots && daySnapshots.length === 24) {
      return {
        trendX: daySnapshots.map((_, h) => String(h).padStart(2, "0")),
        trendY: daySnapshots.map((s) => Math.round(s.total_load_kw)),
        markIdx: selectedHour ?? peakHour ?? basisHour, real: true,
      };
    }
    const idx = Math.min(TREND_SHAPE.length - 1, Math.round(basisHour / 2));
    const scale = (pf.total_load_kw || TREND_SHAPE[idx]) / (TREND_SHAPE[idx] || 1);
    return { trendX: TREND_SHAPE.map((_, i) => String(i * 2).padStart(2, "0")), trendY: TREND_SHAPE.map((v) => Math.round(v * scale)), markIdx: idx, real: false };
  }, [daySnapshots, selectedHour, peakHour, basisHour, pf.total_load_kw]);

  // 連續拖曳基準點:改在「容器 div」上用 DOM 滑鼠事件處理,完全不碰 echarts 實例。
  // 之前綁 zrender 會踩 echarts-for-react v3 的雷:開場動畫('finished')播完後它會 dispose 暫時實例、
  // 重建最終實例(換掉 zrender),綁在舊 zr 上的 listener 全失效 → 「動畫跑完拖不動」。
  // div 自身生命週期穩定;座標用 getBoundingClientRect + clientX 換算(grid 左右 = 36/10,
  // x 軸 boundaryGap:false → 邊到邊線性),clientX 必有值,不會像 zrX/offsetX 偶爾 undefined。
  const chartBoxRef = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const lastHour = useRef<number | null>(null);
  const scrubRef = useRef(onScrubHour);
  scrubRef.current = onScrubHour;
  const gridRight = dual ? 22 : 10;            // 雙曲線右側留位給線尾標籤「北/南」
  const gridRightRef = useRef(gridRight);
  gridRightRef.current = gridRight;
  const fireFromClientX = (clientX: number) => {
    const el = chartBoxRef.current, cb = scrubRef.current;
    if (!el || !cb) return;
    const rect = el.getBoundingClientRect();
    const plot = rect.width - 36 - gridRightRef.current;
    if (plot <= 0) return;
    const h = Math.max(0, Math.min(23, ((clientX - rect.left - 36) / plot) * 23));
    if (lastHour.current == null || Math.abs(h - lastHour.current) >= 0.04) { lastHour.current = h; cb(h); }
  };
  const onChartMouseDown = (e: React.MouseEvent) => {
    if (!real || !scrubRef.current) return;
    dragging.current = true; lastHour.current = null;
    fireFromClientX(e.clientX);
    const move = (ev: MouseEvent) => { if (dragging.current) fireFromClientX(ev.clientX); };
    const up = () => { dragging.current = false; window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };

  // 基準 pin 位置與標籤:markIdx 可為小數 → 線性內插出 y 值,標籤顯示 HH:MM
  const mFloor = Math.floor(markIdx);
  const markVal = trendY.length ? trendY[mFloor] + ((trendY[Math.min(trendY.length - 1, mFloor + 1)] ?? trendY[mFloor]) - trendY[mFloor]) * (markIdx - mFloor) : 0;
  const pinLabel = real
    ? (selectedHour != null && !(peakHour != null && Math.abs(selectedHour - peakHour) < 0.01)
        ? `${String(Math.round(selectedHour)).padStart(2, "0")}:00`
        : (peakHour != null ? `尖峰 ${String(peakHour).padStart(2, "0")}:00` : "基準"))
    : "基準";

  // ECharts option 固定 identity:只在曲線資料/marker/主題變動時重算,
  // 不被 KPI 進場動畫每幀重渲染 churn(否則 setOption 連發會打斷曲線進場動畫)。
  // Y 軸固定刻度:以該電網全期可選日中的最高尖峰取整 (北 4,000 / 南 2,000 kW),切換日期時刻度不變,各日高低可直接比較。
  const yFixed = useMemo(() => {
    // 雙曲線:刻度取「各網」單日最大 (dual.yOptions = 兩網各自清單);勿用全校合計尖峰 (曲線不畫合計)
    // 規劃模擬點 (◆) 超出時一併納入,避免被切在上緣
    const mx = Math.max(0, ...(dual?.yOptions ?? dayOptions ?? []).map((d) => d.peak_kw), (simKw?.primary ?? 0) * 1.04, (simKw?.second ?? 0) * 1.04);
    if (!mx) return undefined;
    const step = 10 ** Math.floor(Math.log10(mx)) / 2;
    const max = Math.ceil(mx / step) * step;
    return { min: 0, max, interval: max / 4 };
  }, [dayOptions, dual?.yOptions, simKw?.primary, simKw?.second]);   // eslint-disable-line react-hooks/exhaustive-deps

  // 雙曲線:第二條 (他網同日) 的逐時值與基準點內插值
  const secY = useMemo(() => (real && dual?.second.snapshots?.length === 24
    ? dual.second.snapshots.map((s) => Math.round(s.total_load_kw)) : null), [real, dual?.second.snapshots]);   // eslint-disable-line react-hooks/exhaustive-deps
  const secVal = secY ? secY[mFloor] + ((secY[Math.min(23, mFloor + 1)] ?? secY[mFloor]) - secY[mFloor]) * (markIdx - mFloor) : 0;
  const pColor = dual ? dual.primary.color : C.accent;

  const chartOption = useMemo(() => ({
    animationDuration: 900,
    grid: { left: 36, right: gridRight, top: 14, bottom: 18 },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => `${v} kW` },
    xAxis: { type: "category", data: trendX, boundaryGap: false, axisLabel: { color: C.muted, fontSize: 9 }, axisLine: { lineStyle: { color: C.border } } },
    yAxis: { type: "value", ...(real && yFixed ? yFixed : {}), axisLabel: { color: C.muted, fontSize: 9 }, splitLine: { lineStyle: { color: dark ? "#12283f" : "#f0f0f0" } } },
    // 固定輸出兩條 series:ECharts 預設合併 option,若單曲線時直接拿掉第二條,舊線/線尾標籤會殘留 → 改以空資料清除。
    series: [{
      name: dual ? `${dual.primary.label}電錶` : "總負載",
      type: "line", smooth: true, data: trendY, showSymbol: false, cursor: "ew-resize",
      lineStyle: { color: pColor, width: 2 }, itemStyle: { color: pColor },
      areaStyle: { color: dark ? "rgba(0,229,255,.18)" : "rgba(22,119,255,.12)", opacity: dual ? 0 : 1 },
      endLabel: { show: !!dual, formatter: dual?.primary.label ?? "", color: C.text, fontSize: 10, distance: 4 },
      labelLayout: { moveOverlap: "shiftY" },
      markPoint: { symbol: "pin", symbolSize: 30, data: [{ coord: [markIdx, markVal], value: Math.round(markVal) },
        ...(real && simKw?.primary != null ? [simPt(markIdx, simKw.primary, pColor)] : [])], label: { show: true, fontSize: 9, color: "#fff", formatter: "基準" }, itemStyle: { color: pColor } },
    }, {
      name: dual ? `${dual.second.label}電錶` : "—",
      type: "line", smooth: true, data: dual && secY ? secY : [], showSymbol: false, cursor: "ew-resize",
      lineStyle: { color: dual?.second.color ?? C.accent, width: 2 }, itemStyle: { color: dual?.second.color ?? C.accent },
      endLabel: { show: !!(dual && secY), formatter: dual?.second.label ?? "", color: C.text, fontSize: 10, distance: 4 },
      labelLayout: { moveOverlap: "shiftY" },
      markPoint: { symbol: "circle", symbolSize: 9, data: dual && secY ? [{ coord: [markIdx, secVal] },
        ...(simKw?.second != null ? [simPt(markIdx, simKw.second, dual.second.color)] : [])] : [], label: { show: false },
        itemStyle: { color: dual?.second.color ?? C.accent, borderColor: dark ? "#0d1b2a" : "#fff", borderWidth: 2 } },
    }],
  }), [trendX, trendY, markIdx, markVal, dark, C.muted, C.border, C.accent, C.text, real, yFixed, dual, secY, secVal, pColor, gridRight, simKw?.primary, simKw?.second]);   // eslint-disable-line react-hooks/exhaustive-deps

  // 負載率最高的變壓器(顯示在「最大變壓器」KPI 後)
  const maxTr = useMemo(() => pf.transformer_loadings.reduce<typeof pf.transformer_loadings[number] | null>(
    (a, b) => (a == null || b.load_ratio_percent > a.load_ratio_percent ? b : a), null), [pf]);

  const statusColor = dash.status === "OK" ? "#52c41a" : dash.status === "WARNING" ? "#faad14" : "#ff4d4f";
  const statusDesc = dash.status === "OK" ? "正常運轉" : dash.status === "WARNING" ? "需注意" : "異常";

  // 系統總功因:取「進線端」P/√(P²+Q²)(台電計費點,含電容器補償);台電 ≥0.8 不罰、≥0.95 有折扣
  const gP = Math.abs(dash.grid_import_kw);
  const gQ = Math.abs(dash.grid_import_kvar);
  const sysPf = gP > 0 ? gP / Math.sqrt(gP ** 2 + gQ ** 2) : 0;
  const pfColor = sysPf >= 0.95 ? "#52c41a" : sysPf >= 0.8 ? "#faad14" : "#ff4d4f";

  // 環境監測單格
  const Env = ({ icon, value, label }: { icon: string; value: React.ReactNode; label: string }) => (
    <div style={{ textAlign: "center", flex: 1 }}>
      <div style={{ fontSize: 15 }}>{icon}</div>
      <div style={{ fontSize: 14, fontWeight: 600, color: C.text, lineHeight: 1.4 }}>{value}</div>
      <div style={{ fontSize: 10, color: C.muted }}>{label}</div>
    </div>
  );
  const n1 = (v?: number, f = 0) => (v == null ? null : v.toFixed(f));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, height: "100%" }}>
      <style>{"@keyframes bgPulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.4;transform:scale(.78)}}"}</style>
      {/* 系統狀態英雄條:脈動點 + 漸層底 + 一句描述 */}
      <div style={{ ...panel, display: "flex", alignItems: "center", justifyContent: "space-between", padding: "7px 14px",
        background: dark ? C.bg : `linear-gradient(90deg, ${statusColor}1f, ${statusColor}08)`, borderColor: dark ? C.border : `${statusColor}55` }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 9 }}>
          <span style={{ width: 10, height: 10, borderRadius: "50%", background: statusColor, animation: "bgPulse 1.8s ease-in-out infinite", boxShadow: `0 0 8px ${statusColor}` }} />
          <span style={{ color: C.muted, fontSize: 12, letterSpacing: 0.5 }}>系統狀態</span>
          <span style={{ fontSize: 21, fontWeight: 800, textShadow: dark ? `0 0 14px ${statusColor}99` : "none", color: statusColor, lineHeight: 1 }}>{dash.status}</span>
          {kpiScope && <Tag color={kpiScope.startsWith("全校") ? "blue" : "default"} style={{ margin: 0, fontSize: 10, lineHeight: "16px", padding: "0 5px" }}>{kpiScope}</Tag>}
        </span>
        <span style={{ fontSize: 12, fontWeight: 600, color: statusColor }}>{statusDesc}</span>
      </div>

      <div style={{ display: "flex", gap: 8 }}>
        <Kpi label={kpiSplit ? "總負載 · 全校" : netTitle("總負載")} value={<CountUp value={dash.total_load_kw} decimals={0} />} unit="kW" accent={C.accent}
          extra={kpiSplit ? undefined : `${Math.round(dash.total_load_kvar)} kVAR`} tip={kpiSplit ? `無效功率 ${Math.round(dash.total_load_kvar)} kVAR` : undefined}
          icon={<ThunderboltOutlined />} sub={splitRows("load", 0)} />
        <Kpi label={kpiSplit ? "系統損耗 · 全校" : netTitle("系統損耗")} value={<CountUp value={dash.system_loss_kw} decimals={1} />} unit="kW" accent="#fa8c16"
          extra={kpiSplit ? undefined : `${Math.round(dash.system_loss_kvar)} kVAR`} tip={kpiSplit ? `無效損耗 ${Math.round(dash.system_loss_kvar)} kVAR` : undefined}
          icon={<FireOutlined />} sub={splitRows("loss", 1)} />
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <Kpi label="最低電壓" value={<CountUp value={dash.min_voltage_pu} decimals={4} />} unit="pu" accent={dash.min_voltage_pu < 0.95 ? "#ff4d4f" : "#52c41a"} extra={tagNet(kpiNetTag?.minV, bldCode(pf))} icon={<DashboardOutlined />} />
        <Kpi label="最大變壓器" value={<CountUp value={dash.max_transformer_load_ratio_percent} decimals={1} />} unit="%" accent="#faad14" extra={tagNet(kpiNetTag?.maxTr, maxTr ? (trafoBldg?.[maxTr.transformer_name] ? `${trafoBldg[maxTr.transformer_name]}棟` : maxTr.transformer_name) : undefined)} icon={<DeploymentUnitOutlined />} />
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <Kpi label="系統總功因" value={<CountUp value={sysPf} decimals={2} />} accent={pfColor} icon={<PercentageOutlined />} />
        <Kpi label="目前碳排放" value={<CountUp value={(dash.grid_import_kw || 0) * CO2_EF} format={(n) => Math.round(n).toLocaleString()} />} unit="kg/h" accent="#9e7d4e" icon={<CloudOutlined />} />
      </div>

      {/* 日負載曲線 */}
      <div style={{ ...panel, flex: 1, minHeight: 90, display: "flex", flexDirection: "column" }}>
        <div style={{ marginBottom: 4, display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", columnGap: 6 }}>
          <div style={{ color: C.muted, fontSize: 12, display: "flex", alignItems: "center", gap: 2, whiteSpace: "nowrap" }}>日負載曲線
            {dayDate && (dayOptions && onPickDate
              ? <DatePicker size="small" variant="borderless" allowClear={false} inputReadOnly
                  value={dayjs(dayDate)} format="YYYY-MM-DD" showNow={false}
                  style={{ width: 112, padding: "0 4px" }}
                  minDate={dayjs(dayOptions[0]?.date)} maxDate={dayjs(dayOptions[dayOptions.length - 1]?.date)}
                  disabledDate={(d) => !dayMap.has(d.format("YYYY-MM-DD"))}
                  onChange={(d) => d && onPickDate(d.format("YYYY-MM-DD"))}
                  cellRender={(cur, info) => {
                    if (info.type !== "date") return info.originNode;
                    const o = dayMap.get(dayjs(cur).format("YYYY-MM-DD"));
                    if (!o) return info.originNode;
                    const tip = `尖峰 ${String(o.peak_hour).padStart(2, "0")}:00 · ${Math.round(o.peak_kw).toLocaleString()} kW${o.adjusted ? " · 資料經清洗修正" : ""}${o.date === defaultDate ? " · 全期尖峰日(平台基準)" : ""}`;
                    return <Tooltip title={tip} mouseEnterDelay={0.3}><div style={{ position: "relative" }}>{info.originNode}
                      {(o.adjusted || o.date === defaultDate) && <span style={{ position: "absolute", top: 1, right: 2, width: 5, height: 5, borderRadius: "50%", background: o.date === defaultDate ? "#f5222d" : "#fa8c16" }} />}
                    </div></Tooltip>;
                  }}
                  renderExtraFooter={() => (
                    <div style={{ fontSize: 11, color: "#888", lineHeight: 1.7, padding: "2px 0" }}>
                      僅 24 小時皆有實測的日子可選 ({dayOptions.length} 天)
                      <span style={{ marginInlineStart: 8 }}><span style={{ color: "#f5222d" }}>●</span> 全期尖峰日</span>
                      {dayOptions.some((o) => o.adjusted) && <span style={{ marginInlineStart: 8 }}><span style={{ color: "#fa8c16" }}>●</span> 資料經清洗修正</span>}
                      {defaultDate && dayDate !== defaultDate && <a style={{ marginInlineStart: 8 }} onClick={() => onPickDate(defaultDate)}>回尖峰日</a>}
                    </div>)} />
              : <span style={{ marginInlineStart: 4, opacity: 0.85 }}>· {dayDate}</span>)}
            {dayLoading && <span style={{ fontSize: 10, color: C.accent }}>計算中…</span>}
            {dayDate && dayMap.get(dayDate)?.adjusted && !dayLoading && <Tooltip title="此日 EMS 資料經清洗修正(補傳攤回/短斷線補值/內插),逐時形狀可信度較低"><Tag color="orange" style={{ fontSize: 10, margin: 0, lineHeight: "16px" }}>修正</Tag></Tooltip>}
          </div>
          {real && dual
            ? <div style={{ color: C.muted, fontSize: 10, whiteSpace: "nowrap", marginInlineStart: "auto", display: "flex", alignItems: "center", gap: 3 }}>
                <span style={{ color: C.text }}>{pinLabel}</span>
                <Swatch c={dual.primary.color} /><span style={{ color: C.text }}>{dual.primary.label} {simKw?.primary != null ? `◆${Math.round(simKw.primary).toLocaleString()}` : Math.round(markVal).toLocaleString()}</span>
                <Swatch c={dual.second.color} />
                <span style={{ color: C.text }}>{dual.second.label} {simKw?.second != null ? `◆${Math.round(simKw.second).toLocaleString()}` : secY ? Math.round(secVal).toLocaleString() : dual.second.loading ? "載入中…" : dual.second.missing ? "此日無資料" : "—"}</span>
                <span>kW</span>
              </div>
            : real
            ? <div style={{ color: C.accent, fontSize: 10, whiteSpace: "nowrap", marginInlineStart: "auto" }}>{pinLabel} · {Math.round(markVal)} kW{simKw?.primary != null ? ` · ◆模擬 ${Math.round(simKw.primary).toLocaleString()} kW` : " · 拖曳切換"}</div>
            : onScrubHour
              ? <div style={{ color: C.muted, fontSize: 10, opacity: 0.9 }}>時段資料載入中…(約 10 秒,載好可拖曳)</div>
              : dash.load_basis && <div style={{ color: C.muted, fontSize: 10, opacity: 0.9 }}>基準:{dash.load_basis}</div>}
        </div>
        <div ref={chartBoxRef} data-focus-keep onMouseDown={onChartMouseDown} style={{ flex: 1, minHeight: 0, cursor: real ? "ew-resize" : "default" }}>
          {real
            ? <ReactECharts theme="bg" style={{ height: "100%", width: "100%" }} option={chartOption} />
            : <div style={{ height: "100%", display: "flex", alignItems: "center", justifyContent: "center", color: C.muted, fontSize: 11 }}>載入中…</div>}
        </div>
      </div>

      {/* 環境監測:PV 導向(Open-Meteo 即時日照/氣溫/雲量 + 估算模組溫度) */}
      <div style={{ ...panel, padding: "10px 12px" }}>
        <div style={{ color: C.muted, fontSize: 12, marginBottom: 6 }}>環境監測
          {env.live
            ? <Tag color="green" style={{ marginInlineStart: 4, fontSize: 10 }}>即時</Tag>
            : <Tag style={{ marginInlineStart: 4, fontSize: 10, color: C.muted, borderColor: C.border, background: "transparent" }}>{env.failed ? "離線" : "連線中"}</Tag>}
          <span style={{ color: C.muted, fontSize: 10, marginInlineStart: 2 }}>· Open-Meteo</span>
        </div>
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <Env icon="☀️" value={`${n1(env.ghi) ?? "—"} W/m²`} label="日照" />
          <Env icon="🌡" value={`${n1(env.temp, 1) ?? "—"}°C`} label="氣溫" />
          <Env icon="☁️" value={`${n1(env.cloud) ?? "—"}%`} label="雲量" />
          <Env icon="🔆" value={`${n1(moduleTemp(env.temp, env.ghi), 1) ?? "—"}°C`} label="模組溫度" />
        </div>
      </div>
    </div>
  );
}
