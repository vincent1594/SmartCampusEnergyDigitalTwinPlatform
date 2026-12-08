// 驗證中心的單一資料來源 —— 全平台數字的可信度、限制、驗證待辦與路線圖都集中於此。
// 之後新增/修改功能時,只改這個檔,清單就不會說謊。對外 demo 也敢給人看。

export type Tier = "measured" | "model" | "assumption" | "placeholder";

export const TIERS: Record<Tier, { label: string; color: string; badge: string; desc: string }> = {
  measured: { label: "實測", color: "#52c41a", badge: "🟢", desc: "真實量測 / 原始銘牌 / 官方統計" },
  model: { label: "模型推算", color: "#1677ff", badge: "🔵", desc: "物理潮流或 ML 由實測資料算出" },
  assumption: { label: "假設·待校正", color: "#fa8c16", badge: "🟡", desc: "預設參數,需依自家資料校正" },
  placeholder: { label: "示範·未接", color: "#cf1322", badge: "🔴", desc: "示範情境或尚未接真實資料源" },
};

export interface ProvenanceItem {
  feature: string;   // 功能 / 數字
  tier: Tier;
  source: string;    // 來源
  note?: string;     // 限制 / 備註
  page: string;      // 對應分頁
}

export const PROVENANCE: ProvenanceItem[] = [
  // 🟢 實測
  { feature: "逐時負載(11 饋線)", tier: "measured", source: "校內 EMS 北電錶實測 2023/03–06(各饋線)、9–10(僅總量)", note: "決策樹分析、契約尖峰錨點、預測訓練皆源此;各饋線約 4 個月,缺 7–8 月暑假與整年", page: "決策樹分析" },
  { feature: "變壓器銘牌規格", tier: "measured", source: "各站變壓器規格容量表 (Excel)", note: "設備查詢「規格明細」忠實呈現,不對應潮流模型", page: "設備查詢" },
  { feature: "樓地板面積", tier: "measured", source: "112 年校舍統計表", note: "建築查詢 / EUI 分母", page: "設備查詢 · 用電強度" },
  { feature: "契約容量 3,250 kW", tier: "measured", source: "營繕組確認", note: "北電錶經常契約;影響全部需量/罰款計算", page: "能源管理" },
  { feature: "微電網設備(C/D、Z 棟太陽能/儲能/發電機)", tier: "measured", source: "技師用印竣工圖 ESS-2.1(大同智能,竣工 2025-10-31)", note: "C/D:PV 98.01kWp、儲能 200kW/430kWh;Z:PV 29.4kWp、儲能 25kW/105kWh、LPG 14kW。D 棟 PV 由原 112.86 改竣工值", page: "校園總覽" },
  { feature: "2023 年用電 = 全部向台電購電(無自發電)", tier: "measured", source: "EMS 實測判讀:假日中午 vs 半夜", note: "有太陽能的饋線假日中午皆不低於半夜(P 棟 VCB4 中午/半夜 1.16、全期最低 19.6 kW;95 kWp 若自發自用應壓到近 0)→ 2023 年太陽能未影響校內電錶;儲能 2025-10-31 才竣工。日負載曲線無需拆分自發電", page: "校園總覽" },
  { feature: "電網拓樸(線徑/容量/VCB 接線)", tier: "measured", source: "校內單線圖 / 設備清冊", note: "pandapower 建模基礎(饋線長度除外,見下方)", page: "校園總覽 · 設備查詢" },

  // 🔵 模型推算
  { feature: "電壓 / 負載率 / 系統損耗 / 市電進線", tier: "model", source: "pandapower Newton-Raphson 潮流", note: "基準=全校合計尖峰 2023/05/30 14:00(南北共用同一時刻,北 3,486 + 南 1,544 ≈ 5,030kW;北單網尖峰為 2023/06/08 3,512kW;已做抄表抖動平滑);校園總覽可拖曳日曲線看各時段,規劃模擬另做 what-if(含地圖新增建物疊入潮流)", page: "校園總覽 · 規劃模擬" },
  { feature: "北電錶各台變壓器負載", tier: "model", source: "EMS 饋線實測 × 拆分比例(北電錶無逐台電錶)", note: "直接實測 3 台(P、C/D、J,饋線上只有一台);VCB3 依各棟實測比例拆 8 台;其餘 26 台依容量比例拆屬估算。饋線總量為實測。對應表見本頁「北電錶 饋線電錶對應」", page: "校園總覽 · 設備查詢" },
  { feature: "逐時負載預測", tier: "model", source: "XGBoost(11 饋線各一模型)", note: "需量預測加學期行事曆+近期負載(lag)特徵 → 逐週不同、含假日(3–5月訓/6月驗,MAPE~20%);電費 / EUI 年用電用純時間版。規劃模擬的「時間點預測」因資料太少已移除", page: "能源管理 · 用電強度" },
  { feature: "N-1 事故掃描", tier: "model", source: "pandapower 拓樸 + 潮流:輪流停用每個 VCB / 饋線電纜 / 變壓器", note: "負載採平台基準時刻(尖峰);模型為輻射狀、無聯絡開關 → 視為故障點下游全停,未算轉供", page: "規劃模擬" },

  { feature: "全校日負載曲線(北+南雙曲線)與全校 KPI", tier: "model", source: "兩網 EMS 實測同一時刻合計", note: "固定採全校基準日 2023/05/30 14:00(合計尖峰 5,030 kW = 北 3,486 + 南 1,544;兩網共同完整日 122 天中挑選,與從哪個電網進入無關);最低電壓取兩網較低、最大變壓器取兩網較高", page: "校園總覽" },
  { feature: "規劃模擬(北/南分別連動)", tier: "model", source: "pandapower what-if,每個電網各保留一份結果", note: "全校總覽:有模擬的電網用模擬值、其餘用同一時刻實測,再合計;模擬為單一時間點,曲線以 ◆ 標示", page: "規劃模擬 · 校園總覽" },

  // 🟡 假設·待校正
  { feature: "台電三段式時間電價費率", tier: "assumption", source: "預設範例值", note: "請依台電最新電價表 / 自家合約校正", page: "能源管理 · 時間電價" },
  { feature: "基本電費單價 223.6 / 166.9", tier: "assumption", source: "台電高壓參考值", note: "前端可編輯", page: "能源管理" },
  { feature: "契約最佳化全年外推", tier: "assumption", source: "規劃假設(高需量月數=4、離峰×0.70)", note: "尖峰錨點為實測,僅季節外推屬假設;可調", page: "能源管理 · 契約最佳化" },
  { feature: "EUI 參考基準 120", tier: "assumption", source: "全國大專參考區間", note: "建議填學校歷史值;前端可編輯", page: "用電強度" },
  { feature: "汰換風險權重", tier: "assumption", source: "工程判斷(屆齡.40/負載.25/溫度.20/效率.15)", note: "相對排序,非絕對壽命", page: "設備查詢 · 汰換優先序" },
  { feature: "饋線長度 / R / X", tier: "assumption", source: "長度推估(×1.2 經驗係數)、R/X = 線徑單位阻抗 × 長度", note: "實際佈線長度未量測;影響潮流壓降/損耗精度,設備查詢已標「估」", page: "設備查詢 · 饋線" },
  { feature: "微電網運轉狀態(儲能待機、發電機備用)", tier: "assumption", source: "基準情境假設", note: "尚未接 EMS 即時 SOC/充放電;太陽能出力 = kWp × 日照係數;2023 實測未受太陽能影響(假日中午不低於半夜)、儲能 2025-10-31 竣工 → 實測基準係數 0;規劃模擬目前亦不計(待確認後改依日射量)", page: "校園總覽" },
  { feature: "各棟年用電量(北電錶)", tier: "assumption", source: "現況負載占比 × 全校年預測", note: "近似分配,非各棟獨立電錶", page: "用電強度" },
  { feature: "汰換投資回收(成本/年省/回收年限)", tier: "assumption", source: "標準變壓器損耗模型 + 換新單價假設", note: "節能用銘牌典型損耗(非 spec.efficiency,其值域不合理);單價/電價前端可編輯", page: "設備查詢 · 汰換投資回收" },
  { feature: "虛功 / 功因(負載點)", tier: "assumption", source: "Excel 各台運轉功因推算 Q = P·tan(arccos pf)", note: "EMS 只有 kW,虛功非實測;部分棟為自然功因(如 R 棟 0.59)+ 現場電容。字卡「台電購入虛功」與系統總功因為進線端補償後值;待電費單功因 / 無效電力校正", page: "校園總覽 · 規劃模擬" },
  { feature: "短路分析參數", tier: "assumption", source: "IEC 60909 計算為模型;輸入為教科書假設值", note: "台電 11.4kV 短路容量 250 MVA、R/X 0.1、高壓 VCB 25 kA、低壓主斷路器 50 kA 皆為預設假設(前端可調);台電短路容量未公開,需向台電 / 營繕組索取", page: "規劃模擬 · 短路分析" },
  { feature: "分散式電源 what-if(太陽能 / 儲能)", tier: "assumption", source: "使用者輸入帶正負號 kW,接在變壓器二次側", note: "單一時刻只看功率(正 = 發電/放電、負 = 充電);不計日照、儲能電量 kWh,待 24 小時潮流", page: "規劃模擬 · 潮流分析" },
  { feature: "規劃新增建物模擬", tier: "assumption", source: "接法 A:自受電匯流排新拉獨立饋線;電纜線徑預設 60mm²", note: "疊入 pandapower 重跑潮流 + 額定護欄(過載/低壓);連接方式與線徑為規劃假設,可再細化", page: "規劃模擬" },

  { feature: "南電錶區域(潮流) · 各變壓器負載", tier: "measured", source: "EMS 電錶逐時實測 2022/08–2023/09(14 個月、17 支電錶)", note: "單線圖⇄電錶對應見本頁「南電錶 電錶對應」;六舍 4 台共用一支總表依比例拆、E 棟 E01 殘差比例分攤;基準 = 全校合計尖峰 2023/05/30 14:00(南北共用;南單網尖峰為 2023/06/07 15:00 1,700 kW;清洗+抖動平滑)", page: "校園總覽(南)" },
  { feature: "南電錶日負載曲線 / 各棟年用電量(EUI)", tier: "measured", source: "EMS 電錶逐時實測(各棟獨立電錶,最近 12 個完整月)", note: "EUI 不經負載占比近似;H2 棟以 H201(H2棟1F)計 — MP3 盤電錶 H104 讀值含 MP1,不可用", page: "校園總覽(南) · 用電強度" },

  // 🔴 示範·未接
  { feature: "告警紀錄", tier: "placeholder", source: "示範情境(連動真實負載觸發)", note: "用以演示告警邏輯;尚未接即時告警源 / 歷史告警庫", page: "告警紀錄" },
];

export const LIMITATIONS: string[] = [
  "需量預測已加學期行事曆+近期負載特徵(逐週不同、含假日);但電費/EUI 年預測仍為純時間版,無季節 → 夏季可能偏低。實測氣溫對本校負載預測力弱(已驗證),真正驅動為學期行事曆。",
  "需量預測為 holdout(3–5月訓練、6月驗證);無 7–8 月暑假資料,故無法預測暑假等未見過的狀態。",
  "逐時 kW 以 1 小時積分為度數;台電以 15 分鐘需量計,屬規劃估算。",
  "EMS 逐時值有抄表時點抖動(相鄰小時一高一低,南北電錶皆然),全平台改用 [¼,½,¼] 平滑值(總能量守恆)。平滑後為小時平均需量,低於台電 15 分鐘最高需量 → 尖峰與超約罰款為下界,宜以電費單最高需量校正。",
  "超約罰款簡化為單一經常契約 vs 全月最高需量。",
  "EUI 各棟以負載占比近似;樓地板 < 2,000 m² 易受分母放大失真,僅供參考。",
  "設備汰換為相對風險排序,需現場檢測(油測 / 紅外線)佐證。",
  "校園總覽可拖曳尖峰日 24h 各時段,但全平台仍為情境快照、無長期時序資料庫(EMS 各饋線約 4 個月〔3–6月〕、另 9–10 月僅總量;缺 7–8 月暑假與整年)。",
  "登入為展示用前端驗證(帳密寫死於前端、兩組帳號),非真實安全;正式後端帳密 / 權限角色為 V2。訪客人數以裝置(visitor_id)計;IP 於反向代理後可能顯示為單一出口位址。",
  "微電網設備直接掛在 TR_CD / TR_Z_MAIN 的 220V 母線;中間的介接變壓器(200/75/50kVA)未建成潮流元件,其損耗與壓降未計。C/D、Z 的太陽能以發電設備呈現(負載為實際用電),L/M/P 的太陽能仍從負載淨扣。",
  "平台基準時刻南北統一為全校合計尖峰 2023/05/30 14:00(北 3,486 / 南 1,544 kW),非各網自身尖峰(北 06/08 3,512、南 06/07 1,700);能源管理的契約超約仍看北單網尖峰。",
  "短路分析的台電短路容量與遮斷容量為假設值,結果「不足 / 注意」僅供篩選,需以實際台電資料與斷路器銘牌 Icu 確認。",
  "N-1 掃描假設輻射狀供電、無轉供;若現場有聯絡開關,實際停電範圍會較小。",
  "規劃模擬為單一時間點快照:全校總覽與日曲線以 ◆ 標示,拖曳曲線不會套到有模擬的電網;尚未把模擬變化量延伸成整天曲線。",
  "太陽能建置年份與併聯方式(自發自用 / 全額躉售)尚未向校方確認;2023 年資料已實證未受太陽能影響,但 2024 年後的 EMS 資料若有自發自用,需改為「淨值」處理(pv.EMS_NET_OF_PV)。",
  "規劃模擬「新增建物」為 what-if 疊加:採接法 A(自受電匯流排新拉一路獨立饋線)、電纜線徑預設 60mm²,屬規劃假設;疊入 pandapower 重跑潮流並做額定護欄,尚未接經濟(電池/回收)最佳化。",
];

// 模型(pandapower 拓樸)⇄ Excel 規格表 涵蓋度核對 —— 兩者為獨立來源
export interface ReconRow { label: string; model: string; excel: string; gap: boolean }
export const MODEL_RECON: {
  summary: string;
  rows: ReconRow[];
  missing: { name: string; detail: string }[];
  verifyNote: string;
} = {
  summary:
    "潮流模型(pandapower)的拓樸/容量是手刻定義,Excel 規格表是另一份獨立來源。北電錶區已校正;南電錶區已建模,負載已接 EMS 電錶實測。北+南合計 51 台 / 33,000 kVA,與 Excel 52 台 / 34,250 kVA 僅差 1 台(北電 N 棟少計);各區負載率/電壓仍以各自電錶區解讀。",
  rows: [
    { label: "變壓器台數", model: "51 台(北37+南14,另北2停用)", excel: "52 台", gap: true },
    { label: "裝置總容量", model: "33,000 kVA", excel: "34,250 kVA", gap: true },
    { label: "1000 kVA 機組", model: "8 台(南 E/H6/H1)", excel: "8 台", gap: false },
    { label: "200/250/500/600/1500 kVA 級距", model: "相符", excel: "相符", gap: false },
  ],
  missing: [
    { name: "N 棟(北電)", detail: "Excel 2 台、模型 1 台;北電少計 1 台(~1,250 kVA),待補容量/接線" },
    { name: "E/H6/H1/H2/O/U(南電)", detail: "原未建模,現已在南電錶模型(6 VCB / 14 台 / 11,000 kVA,負載為 EMS 電錶實測)" },
  ],
  verifyNote:
    "E/H6/H1/H2/O/U 已確認屬南電錶並完成建模(負載為 EMS 電錶實測);剩北電 N 棟 Excel 2 台 vs 模型 1 台待補(需 Excel/單線圖的容量與接線)。南電錶負載已改為 EMS 電錶實測(對應表見下方)。",
};

export interface VerifyItem { item: string; done: boolean; owner: string; impact: string; }

export const VERIFY: VerifyItem[] = [
  { item: "契約容量 3,250 kW", done: true, owner: "營繕組", impact: "全部需量 / 罰款計算的基準" },
  { item: "台電實際費率與合約條件", done: false, owner: "營繕組", impact: "校正電費與超約罰款" },
  { item: "實際超約罰款帳單", done: false, owner: "營繕組", impact: "對照估算超約罰款 ~NT$ 47 萬/年(下界;平滑前為 231 萬)準不準" },
  { item: "台電電費單「最高需量」(15 分鐘)", done: false, owner: "營繕組", impact: "校正北電錶尖峰:平滑後小時平均 3,512 kW vs 原始逐時 4,220 kW,真實 15 分鐘需量介於其間或更高" },
  { item: "變壓器實際屆齡 / 廠牌年份", done: false, owner: "現場 / 財產清冊", impact: "核對汰換優先序" },
  { item: "學校 EUI 歷史申報值", done: false, owner: "營繕組", impact: "校正節能基準" },
  { item: "學期行事曆考試週 / 學期末確切日期", done: false, owner: "教務 / 營繕組", impact: "校正需量預測學期末降載(現僅含端午/清明連假)" },
  { item: "是否功因不足被罰 / 電費單功因與無效電力(kvarh)", done: false, owner: "營繕組", impact: "決定是否新增功因防線;並校正目前由 Excel 功因推算的虛功" },
  { item: "台電 11.4 kV 進線短路容量(MVA)與 R/X", done: false, owner: "營繕組 / 台電", impact: "短路分析目前假設 250 MVA;實際值決定 VCB 是否足夠" },
  { item: "低壓主斷路器(ACB/MCCB)遮斷容量 Icu", done: false, owner: "現場銘牌", impact: "短路分析低壓側目前假設 50 kA;北 TR_I_3/I_4/W_4、南 TR_E_5 計算值超過假設" },
  { item: "冰水主機 kW 與啟動方式", done: false, owner: "營繕組", impact: "馬達啟動壓降分析所需" },
  { item: "E圖書資訊館 / H1·H6 宿舍等屬南電錶 → 已確認並完成建模", done: true, owner: "營繕組", impact: "南電錶拓樸/容量已入模型(14台/11,000kVA)" },
  { item: "北電 N 棟第 2 台變壓器(Excel 2 / 模型 1)補建", done: false, owner: "營繕組 / 單線圖", impact: "補上後北+南 = 52 台,與 Excel 完全對齊" },
  { item: "南電錶逐時負載 / 校正 → 已接 EMS 電錶實測(單線圖⇄電錶對應已建)", done: true, owner: "營繕組", impact: "南區負載率/電壓改為實測基準" },
  { item: "南電錶:六舍 4 台變壓器各自負載(目前 1 支總表依 Excel 比例拆)", done: false, owner: "營繕組", impact: "六舍各台負載率才精確" },
  { item: "南電錶:E 棟 E01 與分表差約 14 kW 的未設分表迴路屬哪台變壓器", done: false, owner: "營繕組 / 單線圖", impact: "目前依比例分攤到 5 台" },
  { item: "南電錶:H2 棟 EUI 偏高(187)→ 已查明:MP3/MP1 接不同變壓器,但 EMS 的 H104 讀值 ≈ H103(含 MP1),改用 H201;基準 1,844 → 1,700 kW、H2 EUI 187 → 36", done: true, owner: "營繕組", impact: "消除 MP1 重複計入" },
  { item: "高壓側是否有聯絡開關 / 備援饋線(環路、常開點)", done: false, owner: "營繕組(單線圖)", impact: "目前模型為輻射狀,N-1 掃描視為故障點下游全停;若有聯絡開關,可改算轉供後是否過載" },
  { item: "北電錶:EMS 是否有逐台變壓器(二次側)電錶點位", done: false, owner: "營繕組 / EMS 廠商", impact: "目前 26 台依容量比例拆屬估算;有逐台點位即可改為實測" },
  { item: "屋頂太陽能(6 棟約 737 kW)建置/併聯年份與方式:自發自用或全額躉售", done: false, owner: "總務處 / 營繕組", impact: "2023 資料已實證未受影響;2024 年後資料若自發自用,需改為淨值處理並拆出自發電" },
  { item: "2023 年是否有太陽能 / 儲能影響日負載曲線 → 已用 EMS 實測判讀:無(儲能 2025-10-31 竣工)", done: true, owner: "平台", impact: "日負載曲線 = 全部向台電購電,無需拆分;PV 改為只在規劃模擬中減少購電" },
  { item: "南電錶:EMS 點位 PM_H104(MP3 盤)CT/設定檢查 — 讀值為何 ≈ MP1", done: false, owner: "營繕組 / EMS 廠商", impact: "修好後 TR_H2 可改回 MP3 盤直接量測;H201 上線前(2022/09/20 前)的 H2 用電目前以 H104−H103 暫代" },
];

export interface RoadmapItem { title: string; status: "done" | "doing" | "planned"; note?: string; }

export const ROADMAP: RoadmapItem[] = [
  { title: "需量契約預警 + 卸載建議", status: "done" },
  { title: "契約容量最佳化", status: "done", note: "抖動平滑後:尖峰 3,512 kW,超約約 8%、罰款 ~47 萬/年(下界)" },
  { title: "時間電價電費試算", status: "done" },
  { title: "用電強度 EUI", status: "done" },
  { title: "設備汰換風險排序", status: "done" },
  { title: "歷史趨勢 + 互動單線圖", status: "done" },
  { title: "校園總覽日負載曲線:拖曳基準點看尖峰日各時段", status: "done", note: "基準 = 全校合計尖峰日(2023/05/30 14:00,南北共用);拖曳即時連動 KPI/地圖/焦點" },
  { title: "日負載曲線選日期(紅點平台基準日 / 橘點經修正日)+ 兩網固定 Y 軸", status: "done" },
  { title: "全校供電總覽:北/南雙曲線 + KPI 南北合計 + 固定全校基準日", status: "done", note: "2023/05/30 14:00 合計 5,030 kW;從北或南進入結果一致" },
  { title: "規劃模擬北/南分別連動(全校合計)", status: "done", note: "每網各一份模擬、可分別還原;曲線 ◆ 標模擬點" },
  { title: "EMS 原始 Excel 改存精簡資料檔(Excel 不進 git)", status: "done", note: "tools/build_dataset.py 轉檔並逐值比對" },
  { title: "24 小時潮流:規劃模擬延伸成整天曲線", status: "planned", note: "太陽能依日射量、儲能依電量 kWh 與充放電時段;曲線多一條虛線" },
  { title: "規劃模擬左側「分析功能」選單", status: "done", note: "潮流分析(負載/變壓器/饋線/分散式電源)、新增建物、短路分析、N-1 事故;面板內呈現不捲動" },
  { title: "短路分析(IEC 60909)", status: "done", note: "各母線 I″k / ip / Ith 對照遮斷容量;台電短路容量等為可調假設值" },
  { title: "N-1 事故掃描", status: "done", note: "依停電 kW 排名,地圖紅色標停電範圍;輻射狀、未算轉供" },
  { title: "南北統一平台基準時刻(全校合計尖峰 2023/05/30 14:00)", status: "done", note: "校園總覽、規劃模擬、短路、N-1 同一時刻;networks/campus.py" },
  { title: "北電錶 單線圖 ⇄ EMS 饋線電錶對應", status: "done", note: "直接實測 3 台、VCB3 校正 8 台、其餘依容量拆" },
  { title: "馬達啟動壓降", status: "planned", note: "需冰水主機 kW / 啟動方式" },
  { title: "微電網孤島運轉情境", status: "planned", note: "台電停電時儲能 PCS 建立電壓,估 C/D、Z 棟續航時間" },
  { title: "驗證中心", status: "done" },
  { title: "微電網建模(C/D、Z 竣工圖):單線圖節點 + 地圖徽章 + 供電路徑本地電源", status: "done", note: "規劃模擬已可在任一變壓器加太陽能 / 儲能 kW;下一步:24h 儲能排程、發電機控制" },
  { title: "設備汰換投資回收(NT$/回收年限)", status: "done", note: "高風險群換新總額/年省/回收年限" },
  { title: "需量預測升級:行事曆 + 近期負載(逐週不同)", status: "done", note: "3–5月訓/6月驗 MAPE~20%;預測vs實際對照、點圖查逐時各饋線" },
  { title: "規劃模擬:地圖新增建物 → 疊入潮流 + 額定護欄", status: "done", note: "接法A(自受電匯流排新拉獨立饋線);變壓器/電纜過載、低壓白話警告" },
  { title: "登入權限(展示版,兩組帳號)", status: "done", note: "管理者 admin / 總務處使用者 ga;前端驗證,非真實安全" },
  { title: "擴充 EMS 月份(9–10月總量 / 7–8月暑假)", status: "planned", note: "9–10 僅總量需另建總量模型;補暑假才能預測整年" },
  { title: "功因改善 / 功因罰款防線", status: "planned", note: "需電費單功因;現虛功為 Excel 功因推算、進線功因約 0.99" },
  { title: "南電錶建模(全校覆蓋)", status: "done", note: "拓樸 6 VCB / 14 台 / 11,000 kVA;負載已接 EMS 電錶實測(14 個月)" },
  { title: "南電錶:需量預警 / 電費 / 決策樹分析", status: "planned", note: "需另建南電錶預測模型;決策樹可用整學年資料" },
  { title: "即時 EMS 串接", status: "planned" },
  { title: "告警 LINE 推播", status: "planned" },
  { title: "V2 太陽能 + 儲能(綠能管理)", status: "planned" },
  { title: "規劃沙盒經濟層:電池 sizing / 契約可降 / 回收年限(PyPSA)", status: "planned", note: "接在新增建物/資產疊加之上,算投資回收" },
  { title: "正式後端帳密 / 權限角色(V2)", status: "planned", note: "取代現行展示版前端登入" },
];
