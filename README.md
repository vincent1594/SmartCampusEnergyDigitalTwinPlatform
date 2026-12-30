# 校園 11.4kV 配電分析系統 + 數位孿生平台

[![CI](https://github.com/vincent1594/SmartCampusEnergyDigitalTwinPlatform/actions/workflows/ci.yml/badge.svg)](https://github.com/vincent1594/SmartCampusEnergyDigitalTwinPlatform/actions/workflows/ci.yml)

使用 **PandaPower** 對校園 11.4kV 配電系統建模(**北電錶** X 棟受電 12 VCB + **南電錶** H1 棟受電 6 VCB,兩網獨立建模、平台可切換/合併總覽)並進行多情境潮流分析,並在其上包覆一層 **FastAPI + React** 數位孿生平台供營繕組查詢/模擬。採分層、模組化設計,負載與變壓器參數取自校園實際變壓器細部資料與 **EMS 逐時實測**(北:各饋線 2023/03–06;南:17 支電錶 2022/08–2023/09)。

---

## 專案結構

```
SmartCampusEnergyDigitalTwinPlatform/
├── requirements.txt  runtime.txt
├── Dockerfile  docker-compose.yml  DEPLOY.md   # Docker 自架部署 (web+api+db)
│
├── networks/                  # ⚡ 電網模型 (每網一個獨立套件,單一來源)
│   ├── registry.py            # 電網註冊表:webapi 依 network_id 取 provider
│   ├── asset_register.py      # 設備主檔 CSV 共用載入器 + 一致性檢查 (南北共用)
│   ├── measurements.py        # 逐時量測長格式 (time|meter_id|kw|quality) 讀寫 + 品質旗標規則 (南北共用)
│   ├── north/                 # 北電錶 (X棟受電,12 VCB)
│   │   ├── provider.py        # 對外介面:FEEDERS / build_net() / run_power_flow()
│   │   ├── assets/            # 🗂️ 設備主檔 CSV (饋線/變電站/變壓器/負載/電容/建物/微電網,可用 Excel 編輯;欄位說明見 assets/README.md)
│   │   ├── data/              # 📊 數據層
│   │   │   ├── assets.py              # 讀 assets/*.csv + 一致性檢查 → FEEDERS / 負載 / 建物 / 微電網
│   │   │   ├── network_structure.py   # 系統常數 + FEEDERS (由 assets 組回;拓撲源自 docs/SLD/north_X/integrated.txt)
│   │   │   ├── load_data.py           # DEFAULT_BUILDING_LOADS (由 assets/loads.csv 載入)
│   │   │   ├── parameters.py          # 系統參數、損耗表、電壓規範、情境 SCENARIOS
│   │   │   ├── ems_loads.py           # EMS 實測各饋線負載分配 (含 VCB3 各棟實測校正)
│   │   │   ├── der.py                 # 微電網設備 (C/D、Z 棟太陽能/儲能/發電機;竣工圖 ESS-2.1)
│   │   │   └── area_loads.py (樓地板面積/負載點→建物)  pv.py  academic_calendar.py
│   │   ├── models/            # 🔨 建模層:network_builder.py + XGBoost 模型 (*.pkl)
│   │   ├── analysis/          # 📈 分析層:power_flow (潮流) / xgb_forecast (饋線負載預測)
│   │   └── dataset/           # readings_hourly.csv (+ .meta.json):EMS 總盤 + 各饋線逐時原始值,長格式含品質旗標 (2023/03–06)
│   └── south/                 # 南電錶 (H1 MVCB 受電,6 VCB / 14 台變壓器)
│       ├── provider.py  models/  analysis/
│       ├── assets/            # 🗂️ 設備主檔 + 電錶對應 CSV (meters / trafo_meters;欄位說明見 assets/README.md)
│       ├── data/meter_map.py  # 單線圖 ⇄ EMS 電錶對應 (由 assets/meters.csv、trafo_meters.csv 載入)
│       ├── data/meter_loads.py # 電錶讀取 + 清洗 (斷線/補傳/離群/H201 離線暫代) + 抖動平滑
│       └── dataset/           # readings_hourly.csv (+ .meta.json):17 支電錶逐時原始值,長格式含品質旗標 (2022/08–2023/09)
│
├── webapi/                    # 🌐 數位孿生平台 — FastAPI 後端 (包覆上述電網模型)
│   ├── main.py  config.py  state.py  engine.py  db.py
│   ├── domain.py  schemas.py  # 業務實體 / 對外 DTO
│   ├── data/transformer_specs.json # 變壓器銘牌/實測資料 (供規格明細;由校方 Excel 轉出的靜態檔)
│   ├── mappers/result_mapper.py    # ★ 翻譯層 (唯一碰 pandapower 欄位)
│   ├── services/  routes/     # 查詢彙總 / HTTP 端點
│
├── webui/                     # 💻 前端 (React + Vite + TypeScript + Ant Design)
│   └── src/  (pages/ components/ api/ auth/ focus/ scenario/ theme/ lib/)
│
├── tools/build_dataset.py     # 原始 EMS Excel → 精簡資料檔 dataset/*.csv (Excel 不進 git)
├── tools/build_forecast_day.py  # 重建前端日曲線靜態檔 webui/public/forecast-day.json
├── config/assumptions.toml  # ⚙️ 平台參數與假設值 (電價/契約/EUI 基準/汰換/短路/排碳係數),前後端共用唯一一份
├── tests/test_smoke.py        # 🧪 CI 測試:API 煙霧測試 + 潮流回歸 (不進部署映像)
├── .github/workflows/ci.yml   # GitHub Actions CI 設定
└── docs/SLD/          # 記事本 ASCII 單線圖 (拓撲原始依據,含 C/D、Z 微電網;網站不讀)
```

---

## 快速開始 (研究模型)

```powershell
# 1. 建立虛擬環境並安裝相依套件 (務必照 requirements.txt 釘選版本)
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. (選用) 重訓 XGBoost 模型
python -m networks.north.analysis.xgb_forecast
```

> ⚠️ **務必照 `requirements.txt` 釘選版本安裝**(尤其 `xgboost` / `numpy` / `pandapower`)。
> XGBoost 不同大版本載入同一份模型會給出不同預測,導致**本地與部署(Render)結果不一致**
> (例:同情境最大變壓器負載率 21.1% vs 16.8%)。部署端 Render 依此檔重建,本地請用同版本。

---

## 用電小助手 (本機展示版)

右下角對話按鈕 (平時貼右緣,滑過會滑出;對話框可拖標題列移開),用中文問網站上的各種功能 (現況、設備、增設模擬、故障、短路、契約與電費、用電強度、行事曆、名詞與操作說明)。**預設關閉**,線上部署不設環境變數就不會出現。
地端模型只負責判斷問題類別;數字、結論與門檻 (80% / 100% / 0.95 pu,暫定) 都由程式決定:`assistant_parse.py` 取出建物 / kW / 日期,`assistant_answers.py` 呼叫既有服務並組句。
新增一類問題:在 `assistant_answers.HANDLERS` 加 handler,並在 `assistant_service._PROMPT` 加一行說明。

```powershell
ollama pull qwen3:8b                 # 首次:先安裝 Ollama 再下載模型 (約 5 GB)
$env:ASSISTANT_ENABLED = "1"
python -m uvicorn webapi.main:app --port 8126
cd webui; npm run dev                # 另開一個視窗 → http://localhost:5173
```

Docker 版 (Docker Desktop):`.env` 加一行 `ASSISTANT_ENABLED=1`,再 `docker compose up -d` → http://localhost:10600。
同網段的人若連得到 10600 也能使用小助手,不展示時請移除該行。

---

## 平台基準電網 (SCENARIOS)

網站開啟時建立的基準電網(首頁、設備查詢、潮流等皆依此):

| 電網 | 情境 | 負載來源 | 基準時刻 | 系統負載 |
|------|------|----------|----------|----------|
| 北網 | **S0** | `ems` 各饋線實測 | 2023/05/30 14:00(全校合計尖峰) | 3,486.1 kW |
| 南網 | **S3** | `meter` 各電錶實測 | 2023/05/30 14:00(全校合計尖峰) | 1,543.6 kW |
| 全校 | — | 北+南同一時刻合計 | 2023/05/30 14:00(合計尖峰) | 5,030 kW(北 3,486 + 南 1,544) |

> 南北共用同一基準時刻 (`networks/campus.py`),校園總覽、規劃模擬、短路分析、N-1 皆由此起算。各網單獨尖峰在不同天
> (北 2023/06/08 14:00 3,512 kW、南 2023/06/07 15:00 1,700 kW),統一後切換電網日期不跳、全校合計為同一時刻。
> 能源管理(需量/契約)看的是北電錶契約超約,仍以北單網尖峰日 2023/06/08 為預設日。

- 尖峰只從「未經清洗修正」的日子挑選;數值皆為抄表抖動平滑後(見〈資料來源與清洗〉)。
- 全校基準日 = 兩網皆有完整 24h 實測的共同日子(122 天)中合計尖峰最高者,與從哪個電網進入無關(`GET /api/campus/day-curve`)。
- 定義於 `networks/<north|south>/data/parameters.py` 的 `SCENARIOS`(平台只保留這兩個)。論文用的北網 S1~S2 情境與占比/面積/分散係數負載法已移至獨立的 `論文素材/程式/`,不在平台 repo。
網站上的「情境模擬」是依畫面輸入即時計算,不讀這張表。

---

## 負載分配方法

`network_builder` 依情境 `method` 決定各負載點有功 P,Q 由功因推算。

| method | 來源 | 說明 |
|--------|------|------|
| `ems`(北基準) | EMS 實測各饋線 | 取某時刻實測 kW,按變壓器容量分配到負載點;**VCB3 用各棟實測校正** |
| `meter`(南基準) | EMS 電錶實測 | 各變壓器 = 對應電錶 (直接 / 比例拆 / 殘差分攤 / 實測+暫代) |

```
各棟淨台電 P_i = 饋線用電 × 權重_i − 該棟 PV 出力     ← 2023 EMS 讀值未受 PV 影響 (= 實際用電)
Q_i = P_i × tan(arccos(pf_i))                         ← pf 為各台運轉功因
```

> **2023 年的 EMS 實測 = 全部向台電購電**:假日中午讀數不低於半夜(P 棟 VCB4 假日 中午/半夜 = 1.16、全期最低 19.6 kW;
> 95 kWp 若自發自用應壓到近 0)→ 當年太陽能未影響校內電錶(未建置或全額躉售);儲能/微電網 2025-10-31 才竣工。
> 故實測情境(S0、日曲線)PV 係數一律 0;太陽能/儲能只在「規劃模擬 · 潮流分析 · 電源」以 what-if 加入
> (任一變壓器二次側、帶正負號 kW),會**減少**台電購電。開關見 `pv.EMS_NET_OF_PV`。
>
> **虛功 Q 非實測**:EMS 只有 kW,各負載點 Q 由 Excel 運轉功因推算(含部分棟「自然功因」如 R 棟 0.59 + 現場電容);
> 字卡「台電購入虛功」= 進線端電容補償後的 Q,與「系統總功因」同一計費點。

- 負載原值(各台平均負載、功因)存於 `networks/<north|south>/assets/loads.csv`,不被縮放覆寫。
- 已對應變壓器之並聯電容折入運轉功因;少數未對應/歧義負載沿用估計值(報告會標註)。
- **微電網棟 (D、Z)**:照上式扣完 PV 後,`network_builder` 再把 PV 加回負載(= 實際用電),
  改由太陽能發電設備 (sgen) 供給 → 母線淨功率 = 用電 − PV,且看得到發電量。L/M/P 的 PV 從負載淨扣。

---

## 微電網 (C/D、Z 棟)

依技師用印竣工圖 ESS-2.1(2025-10-31 竣工)建模,設備資料單一來源為 `networks/north/data/der.py`,
拓撲草稿見 `docs/SLD/north_X/VCB7.txt`、`VCB2.txt`。

| 站別 | 掛接 | 太陽能 | 儲能 | 發電機 |
|------|------|--------|------|--------|
| C/D 棟 | `TR_CD` 300kVA 的 220V 母線 (VCB7) | PV_D1/D2/D3 合計 98.01 kWp | BESS_D1/D2 200 kW / 430 kWh | — |
| Z 棟 (西淮館) | `TR_Z_MAIN` 200kVA 的 220V 母線 (VCB2) | PV_Z 29.4 kWp | BESS_Z 25 kW / 105 kWh | GEN_Z LPG 14 kW |

- pandapower 元件:太陽能 = `sgen`(出力 = kWp × 日照係數,逆變器額定封頂);儲能 = `storage`;發電機 = `sgen(type="LPG")`。
- 基準情境:儲能待機、發電機停用;2023 實測基準日照係數為 0(當年太陽能未影響電錶、微電網尚未竣工),故太陽能出力顯示 0。
- 母線潮流表:太陽能/儲能皆為跟隨電網的逆變器(固定功率),潮流分類屬 **PQ**;全網僅台電進線為 Slack,無 PV(電壓控制)母線。
- 介接變壓器 (200 / 75 / 50 kVA) 未建成潮流元件,設備直接掛 220V 母線(其損耗與壓降未計)。ACB 暫不建模。

---

## 資料來源與清洗

| | 北電錶 | 南電錶 |
|---|---|---|
| 原始資料 | EMS 匯出 11203-04、11205-06(北)各 VCB 饋線逐時 | EMS 匯出 7 檔(11108–11209),17 支電錶逐時 |
| 期間 | 2023/03/01–06/30(2,928 小時,無缺漏) | 2022/08/01–2023/09/30(10,224 小時) |
| 版控檔 | `networks/north/dataset/readings_hourly.csv` | `networks/south/dataset/readings_hourly.csv` |
| 電錶清單 | `networks/north/assets/meters.csv`(總盤 + VCB1–12) | `networks/south/assets/meters.csv`(17 支) |
| 清洗 | 無需(無缺漏/停擺/負值) | 全表停擺 161h(補傳累積值攤回、短斷線守恆補值)、離群→缺值、≤3h 內插;經修正的 104 天不參與尖峰挑選 |
| 電錶層級 | 饋線 VCB1–11 直接對應(VCB12 為電容) | H101 為虛擬總表不用;**H104(MP3)讀值 ≈ MP1 不可用**;H2 用 H201,其離線 1,593h 以 H104−H103 暫代 |
| 平滑 | 抄表時點抖動(相鄰小時一高一低)→ [¼,½,¼] 中心加權,總能量守恆;北尖峰原始 4,220 → 平滑 3,512 kW | 同左 |

- **原始 Excel 不進 git**(`.gitignore` 已排除 `*.xlsx` / `*.xls`)。後端讀精簡資料檔 `dataset/readings_hourly.csv`(原始讀值原封不動,清洗與平滑仍在程式中進行)。
- **長格式**:每列一筆讀值 `time,meter_id,kw,quality`,可直接匯入資料庫(如 TimescaleDB)。`meter_id` 須登錄於該網路 `assets/meters.csv`;
  `quality` 由 `networks/measurements.py` 依規則自動判定(`ok` / `missing` 缺值 / `negative` 負值 / `outage` 全表斷線 / `catchup` 斷線後補傳累積 /
  `outlier` 離群 / `stuck_zero` 非斷線連續為 0 超過 24h),**只標示、不改值**;測試會重算旗標確認未被手改。統計見驗證中心「量測資料品質」與 `GET /api/measurements/quality`。
- 拿到新的 EMS Excel 時:放進 `networks/<north|south>/dataset/` → `python tools/build_dataset.py`(轉檔後自動讀回與 Excel 逐值比對)→ 提交 CSV。
- 設 `BAYESGRID_FROM_EXCEL=1` 可強制改讀原始 Excel(除錯用)。

---

## 主要參數

| 項目 | 數值 | 位置 |
|------|------|------|
| 主系統電壓 | 11.4 kV | `network_structure.py` |
| 低壓電壓 | 0.11 / 0.19 / 0.22 / 0.38 kV 等 | 各變壓器 |
| 系統頻率 | **60 Hz** | `parameters.py SYSTEM_PARAMS` |
| 電壓規範 | **0.95 – 1.05 pu** | `parameters.py VOLTAGE_LIMIT_MIN/MAX` |
| 電纜規格 | 38 / 60 / 250 mm² | `parameters.py CABLE_PARAMS` |
| 變壓器損耗 | 油式/乾式 × 容量查表 | `parameters.py TRANSFORMER_LOSS_TABLE` |
| 預設功率因數 | 0.9 (各台另有實測值) | `parameters.py LOAD_PARAMS` |

---

## 系統規模

**北電錶 (X 棟受電)**

- 12 條 VCB 饋線(VCB12 為純電容補償饋線,已建模為 CB_BUS + 600kVAr@13.8kV 並聯電容)
- 39 台變壓器(28 油式 / 11 乾式;含 2 台乾式停用備援)
- 40 個負載接入點
- 台電進線主纜 250mm²×3 顯式建模(長度未知,以假設值計算)
- R 棟並聯於 K_BUS 下游(電纜 + 600kVA + 150kVAr 電容)
- 微電網 8 台設備:太陽能 4、儲能 3、LPG 發電機 1(見上節)

**南電錶 (H1 棟 MVCB 受電)**

- 6 條 VCB 饋線(VCB5 為獨立電容饋線)
- 14 台變壓器,合計 11,000 kVA
- 14 個負載接入點:E 圖書資訊館、H1/H2/H6 宿舍(H2 現為育成中心)、U 優活館、O 高齡福祉館(即北電錶模型未含的建物)
- 負載 = EMS 17 支電錶逐時實測(對應見 `meter_map.py`、驗證中心「南電錶 電錶對應」);日負載曲線、EUI 已開放,需量預測/決策樹待後續

南北合計 51 台變壓器,與校方 Excel 規格表 52 台僅差 1 台(北電 N 棟少計)。

---

## 常見操作

| 操作 | 命令 / 位置 |
|------|------|
| 重訓 XGBoost | `python -m networks.north.analysis.xgb_forecast` |
| 更新 EMS 資料 | Excel 放進 `networks/<north\|south>/dataset/` → `python tools/build_dataset.py` → 提交 `dataset/*.csv` |
| 重建日曲線靜態檔 | `python -m tools.build_forecast_day`(改模型/負載/拓撲後必跑;`--check` 只檢查) |
| 改情境/負載目標 | 編輯 `networks/<north\|south>/data/parameters.py` 的 `SCENARIOS` |
| 改電壓規範 | 改 `VOLTAGE_LIMIT_MIN/MAX` |
| 改變壓器損耗 | 改 `TRANSFORMER_LOSS_TABLE` |
| 改負載/功因 | 改 `networks/<north\|south>/assets/loads.csv`(Excel 可開) |
| 改電網拓撲 / 設備 / 電錶對應 | 改 `networks/<north\|south>/assets/*.csv`(欄位見各 `assets/README.md`,跑測試會做一致性檢查;共用載入器 `networks/asset_register.py`),並同步 `docs/SLD/` |
| 改微電網設備 | 改 `networks/north/data/der.py`(網站、地圖徽章、供電路徑自動跟著變) |
| 改參數 / 假設值(電價、契約、EUI 基準、汰換、短路、排碳係數) | 改 `config/assumptions.toml` → `python -m tools.build_assumptions`(重產前端 JSON)→ 跑測試;驗證中心「參數與假設值」自動更新 |
| 跑測試 | `python -m pytest tests -q`(與 CI 相同) |
| 刻意改模型後更新基準 | 改 `tests/test_smoke.py` 的 `BASELINE` 數值 |

---

## 程式化呼叫

```python
from networks.north.models.network_builder import build_network_s1_baseline
from networks.north.analysis.power_flow import run_s1_baseline_powerflow

net = build_network_s1_baseline()
net, results = run_s1_baseline_powerflow(net=net)   # results["system_stats"] 等
```

> 南網同理,改 import `networks.south...`;或經 `networks.registry.get_provider("south")` 取得統一介面。
> 基準情境固定:北網 S0(EMS 實測尖峰日)、南網 S3(EMS 電錶實測系統尖峰;單線圖⇄電錶對應見 `networks/south/data/meter_map.py`)。

---

## 數位孿生平台 (Campus Digital Twin V1)

`webapi/` 是給營繕組使用的 Web 平台後端,**包覆**上述研究模型當底層計算引擎,
對外只暴露業務語意欄位(看不到 pandapower 原始欄位)。研究碼 0 改動,僅被 import。

### 後端

```powershell
# 從 repo 根啟動 (原生 import networks.*,無 sys.path hack)
python -m uvicorn webapi.main:app --reload --port 8126
# API 文件:http://127.0.0.1:8126/docs
```

**登入**:除 `/api/health`、`/api/login`、造訪計數外,所有 API 都要登入 (`webapi/auth.py`)。
密碼只放環境變數 `AUTH_ADMIN_PASSWORD` (admin)、`AUTH_GA_PASSWORD` (ga),各至少 12 字;沒設就無法登入。
本機開發先執行 `$env:AUTH_ADMIN_PASSWORD = "自訂密碼"`;Docker 寫在 `.env`;Render 寫在後端服務的 Environment。改密碼後所有人需重新登入。

啟動時 `engine.build_base()` 建網 + 跑潮流一次,結果快取於 `state`(唯讀),由各 route 共用。

> 電網相關端點皆帶電網代號前綴 `/api/{north|south}/...`(下表省略);`GET /api/networks` 列出可切換電網。

| 端點 | 說明 |
|------|------|
| `GET /api/dashboard` | KPI 摘要 + 系統狀態 |
| `GET /api/buildings[/{id}]` | 建築搜尋 / 詳情 + 供電路徑(微電網棟另帶本地電源與逆送功率) |
| `GET /api/assets/{transformers\|vcbs\|feeders}` | 設備清單 (容量←model、負載率←result);變壓器、饋線另可 `/{id}` 取單筆 |
| `GET /api/assets/transformer-specs` | 變壓器銘牌/實測資料 (供營繕核對) |
| `GET /api/assets/der` | 微電網設備清單 + 基準出力 (無微電網的網回空清單) |
| `GET /api/topology` | 拓樸 (台電→VCB→饋線→變壓器→建築 / 微電網設備) |
| `GET /api/powerflow` | base 潮流結果(含微電網設備出力 `der_outputs`) |
| `POST /api/scenario/run` | 情境 what-if 模擬 (改負載/容量/線長) before/after |
| `GET /api/scenario/forecast-day[?date=]` | 某日 24h 實測潮流快照(日負載曲線;預設為該網尖峰日) |
| `GET /api/scenario/forecast-day/dates` | 日負載曲線可選日期(24h 皆有實測;標示尖峰日、經修正日) |
| `GET /api/assets/meters` | 單線圖 ⇄ EMS 電錶對應表 + 資料品質(南:逐台電錶;北:饋線電錶 × 拆分比例,標直接/校正/容量估算) |
| `GET /api/campus/day-curve`(無電網前綴) | 全校:兩網共同日子 + 合計尖峰;`default` = 全校基準日 |

分層:`routes → services → mappers(翻譯)→ engine(橋接既有 builder/power_flow)`。
Scenario 一律 `deepcopy(base_net)` 後改 clone 再 runpp,base 永不被汙染。

### 前端

```powershell
cd webui
npm install
npm run dev          # http://localhost:5173 (dev 透過 vite proxy 轉 127.0.0.1:8126)
```

- 導覽列:校園總覽(`/`)、設備查詢、規劃模擬、能源管理、決策樹分析(`/tree`,行事曆用電分析)、告警紀錄、報表匯出、驗證中心。
- 規劃模擬左側「分析功能」選單(中間地圖疊加結果、右側顯示結果):**潮流分析**(手動 what-if,分頁:負載 / 變壓器容量 / 饋線長度 / 分散式電源 —— 在任一變壓器二次側加一個帶正負號的功率 kW (正 = 發電/放電、負 = 充電),單一時刻只看功率,太陽能與儲能的差別待 24 小時潮流;逆送會標示)/ **新增建物** / **短路分析**(pandapower IEC 60909 三相最大短路電流,各母線 I″k、ip、Ith 對照高壓 VCB / 低壓主斷路器遮斷容量;台電短路容量預設 250 MVA 與遮斷容量皆為可調假設值)/ **N-1 事故**(輪流停用每個 VCB / 饋線電纜 / 變壓器,依停電 kW 排名、地圖紅色標出停電範圍;模型為輻射狀,視為下游全停)。馬達啟動、功因改善、24 小時潮流規劃中。
- 校園地圖:C/D/Z 棟標再生能源徽章(位置避開建物與文字);供電路徑在變壓器與建築間顯示低壓母線與本地電源。
- **日負載曲線**:可選任一有完整實測的日期(紅點 = 平台基準日、橘點 = 經修正日);預設 2023/05/30、標記「基準 14:00」(全校、北、南相同);拖曳基準點,KPI/地圖/焦點即時連動;Y 軸固定刻度(兩網一致)。
- **全校供電總覽**(未選焦點時):北/南兩條曲線同圖(北藍、南橘)、共用基準點;KPI 為南北同一時刻合計。
- **KPI 字卡(6 張)**:標題標範圍(「· 全校」或「· 北電錶 / 南電錶」),數值下方一行附註 —— 總負載:台電購入虛功(補償後);系統損耗:虛功損耗;最低電壓 / 最大變壓器:發生在 X 棟;系統總功因:台電進線端(計費點);碳排放:排放係數。
- 三大全站 Context:
  - **FocusContext** — 目前關注對象(建築/變壓器/VCB/饋線/電源),連動地圖聚光燈、詳情面板、模擬預填。
  - **ActiveScenarioContext** — 模擬結果疊加,**每個電網各一格**:規劃模擬(whatif)與日曲線時段(time)分開存、同網 whatif 優先。
    北/南可同時各有模擬;全校總覽各網用各自結果再合計,頂部每網一個「模擬 · 還原現況」標籤,曲線上以 ◆ 標模擬點(單一時間點)。
  - **ThemeContext** — 深/淺色主題。

---

## 持續整合 (CI)

每次 push 到 `main` 或開 PR,GitHub Actions 會在乾淨的 Ubuntu 環境從零安裝並驗證整個專案,結果顯示在 commit 旁(✓ 通過 / ✗ 失敗)與上方徽章。目的:**在部署前抓出「這次修改把東西弄壞了」**,而不是上線後才發現。

| Job | 檢查內容 | 擋下的問題 |
|------|------|------|
| 後端 (API + 潮流回歸) | 後端啟動;南北網 `dashboard` / `powerflow` / `buildings` / `topology` 回 200 | 語法錯、漏寫 `requirements.txt`、import 失敗 |
| | 潮流收斂、電壓 0.90–1.10 pu、損失 < 10% 負載、變壓器負載率 < 150% | 改壞拓撲/參數導致不收斂或物理不合理 |
| | 總負載、系統損失、最大變壓器負載率與基準相差 ≤ 2% | 沒報錯但數字悄悄變了 (套件版本漂移、誤改資料) |
| 前端 (型別檢查 + build) | `npm ci` → `npm run build`(含 `tsc`) | TypeScript 型別錯、import 打錯導致網站 build 失敗 |

- 本機先跑:`python -m pytest tests -q`(需 `pip install pytest httpx`)
- **刻意**修改模型使數字合理變動時,CI 回歸測試會失敗 → 確認新數值正確後更新 `tests/test_smoke.py` 的 `BASELINE`
- `tests/`、`.github/` 已列入 `.dockerignore`,不進部署映像

---

## 後續工作 (Roadmap)

**研究模型**
- [x] 短路電流分析:IEC 60909 `calc_sc` 對照 VCB / 低壓主斷路器遮斷容量(台電短路容量、遮斷容量為可調假設值)
- [x] N-1 事故掃描:輪流停用 VCB / 饋線 / 變壓器,依停電 kW 排名(輻射狀,視為下游全停)
- [x] 南北統一平台基準時刻 = 全校合計尖峰 2023/05/30 14:00
- [ ] 馬達啟動壓降(需冰水主機 kW / 啟動方式)
- [ ] 功因改善 / 電容配置(需台電電費單功因與無效電力;現虛功為功因推算)
- [x] 南電錶負載改接 EMS 電錶實測(單線圖 ⇄ 電錶對應、清洗、H104/H201 處理)
- [ ] 南電錶需量預測 / 決策樹分析

**數位孿生平台**
- [x] 微電網建模 + 地圖徽章 + 供電路徑本地電源 (獨立微電網頁已移除)
- [x] 日負載曲線日期選擇 + 全校雙曲線 + 全校 KPI 合計
- [x] 規劃模擬北/南分別連動(全校總覽合計)
- [x] 規劃模擬左側「分析功能」選單:潮流分析(負載/變壓器/饋線/分散式電源 what-if)、新增建物、短路分析、N-1 事故
- [x] 北電錶 單線圖 ⇄ EMS 饋線電錶對應表(驗證中心)
- [ ] 24 小時潮流:規劃模擬延伸成整天(太陽能依日射量、儲能依電量 kWh 與充放電時段;曲線多一條虛線)
- [ ] 規劃模擬:發電機啟停控制
- [ ] 停電孤島供電標示與續航時間(待確認 D 棟自動孤島範圍)
- [ ] 即時監控(需接 EMS 即時資料)
- [x] CI:GitHub Actions 自動測試 (API + 潮流回歸 + 前端 build)

---

## 技術棧

- **計算引擎**: PandaPower 3.x｜**數據處理**: Pandas, NumPy, NetworkX｜**預測**: XGBoost, scikit-learn
- **平台後端**: FastAPI + Uvicorn｜**前端**: React + Vite + TypeScript, Ant Design, React Flow, ECharts
- **測試 / CI**: pytest + FastAPI TestClient｜GitHub Actions
- **語言**: Python 3.11 / TypeScript

---

## 授權

本專案採用 [BSD 3-Clause License](LICENSE) 授權。

---

**最後更新**: 2026-12-09 ｜ **版本**: v1.4.0 (資料與程式分離:南北設備主檔與電錶對應改 CSV、平台參數與假設值集中 config/assumptions.toml、EMS 量測改長格式 time|meter_id|kw|quality 含品質旗標,驗證中心新增「參數與假設值」「量測資料品質」;全部切換前後數字 0 差異。前版 v1.3.0 規劃模擬分析功能選單:短路分析 / N-1 事故 / 分散式電源 what-if + 南北統一平台基準 2023/05/30 14:00)
