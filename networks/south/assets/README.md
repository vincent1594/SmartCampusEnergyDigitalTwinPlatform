# 南電錶設備主檔 (Asset Register)

南電錶 (H1 棟 MVCB 受電,VCB1–VCB6) 的設備與 EMS 電錶對應。共用載入器 `networks/asset_register.py`,
南電錶專屬的電錶對應在 `networks/south/data/assets.py`。**要新增 / 修改設備或電錶對應請改這裡的 CSV,不要改程式碼**。

編輯規則與北電錶相同(見 `networks/north/assets/README.md`):Excel 存「CSV UTF-8」、列順序勿排序、空白 = 無此屬性、
改完跑 `python -m pytest tests -q`(`test_south_asset_register` 做一致性檢查)。

## 與北電錶相同結構的表
| 表 | 列數 | 南電錶差異 |
|---|---|---|
| feeders.csv | 6 | 每條 VCB 以一段電纜直接接到饋線母線;`length_unknown = Y` = 長度未知假設值(VCB1);無 R/X 欄(依線徑查表) |
| substations.csv | 5 | 只有 vcb / bus(無下游母線、無站內電纜) |
| transformers.csv | 14 | 多 `lv_cable_note`(低壓電纜僅記錄、不建模)與 `note`(如 TR_O 容量以單線圖為準) |
| loads.csv | 14 | 一台變壓器一個負載點;p_kw / pf 為 Excel 平均負載 / 補償後功因(基準情境 kW 會被 EMS 實測取代) |
| capacitors.csv | 14 | 皆 0 kVAr = 實裝電容已折入功因,note 記實裝值 |
| shunt_feeders.csv | 1 | VCB5 電容饋線,無進線電纜(CB_BUS 直接耦合),200 kVAr @ 11.95 kV |
| buildings.csv | 6 | 多 `name`(棟名)與 `meters`(實測 EUI 所用電錶,分號分隔) |

## 電錶對應
### meters.csv — EMS 電錶(17 列)
| 欄位 | 說明 |
|---|---|
| code | 電錶代碼(主鍵),與 EMS 匯出欄名前綴相同,如 PM_E02;**列順序 = 讀檔時檢查的欄位順序**,缺任何一支即報錯;逐時量測長格式 `dataset/readings_hourly.csv` 的 `meter_id` 必須登錄於此 |
| role | `trafo` 直接對應變壓器 / `total` 某範圍總表 / `sub` 分表(僅參考)/ `virtual` 虛擬總表(不採用)/ `empty` 空表 / `invalid` 讀值與接線矛盾(僅作缺值暫代);`virtual` / `empty` 不參與斷線判定,`empty` 不做零值檢查 |
| system_total | `Y` = 計入南側系統總用電(互不重疊、涵蓋全部變壓器) |
| note | 判讀依據 |

### trafo_meters.csv — 變壓器 → 電錶(14 列,每台一列)
| 欄位 | 說明 |
|---|---|
| transformer | 變壓器(需存在於 transformers.csv) |
| meters | 所用電錶,分號分隔 |
| method | `direct` 電錶直接相加 / `split` 總表依 loads.csv 平均負載比例拆 / `scaled` 分表 × (總表 / Σ分表) / `fallback` 有缺值暫代 |
| note | 說明;`{share}` 會自動代入拆分比例 |
