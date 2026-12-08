# 北電錶設備主檔 (Asset Register)

北電錶 (X 棟受電,VCB1–VCB12) 的設備資料。建模程式 (`networks/north/data/assets.py`) 讀這些表組成 pandapower 網路;
**要新增 / 修改設備請改這裡的 CSV,不要改程式碼**。

- 可直接用 Excel 開啟編輯,存檔格式選「CSV UTF-8 (逗號分隔)」。
- **列順序 = 建模順序**,請勿任意排序(不影響計算結果,但會影響元件編號與畫面列表順序)。
- 空白 = 無此屬性;數字不寫單位。
- 每次修改後跑 `python -m pytest tests -q`:一致性檢查 (`test_north_asset_register`) 會指出哪張表哪一列有誤;
  數值變動屬刻意時,依 CI 提示更新 `tests/test_smoke.py` 的 `BASELINE`。

## 表與欄位

### feeders.csv — VCB 饋線(12 列)
| 欄位 | 說明 |
|---|---|
| vcb | 饋線代號(主鍵),如 VCB1 |
| name | 顯示名稱 |
| bus_id | 上游母線(皆為 CU_BUS 受電母線) |
| kind | `normal` 一般饋線;`shunt` 純電容補償饋線(細節見 shunt_feeders.csv) |
| cable_mm2 / cable_length_m / length_factor / r_ohm_per_km / x_ohm_per_km | 有填 = VCB 直接以一段電纜接到單一變電站(VCB4/7/9);長度 = cable_length_m × length_factor |

### substations.csv — 變電站母線與進線電纜(22 列)
| 欄位 | 說明 |
|---|---|
| vcb | 所屬饋線 |
| bus | 高壓母線代號(主鍵),如 N_BUS |
| parent_bus | 有填 = 接在該母線下游(如 R_BUS 接 K_BUS);空白 = 接在 VCB |
| cable_mm2 | 進線電纜線徑 mm²;空白 = 無獨立電纜(與上游共母線) |
| cable_length_m | 圖面量測長度 m |
| length_factor | 推估係數(如 1.2 為佈線繞行經驗係數);空白 = 不乘。**實際佈線長度皆未量測** |
| note | 備註 |

### transformers.csv — 變壓器(39 列,含 2 台停用)
| 欄位 | 說明 |
|---|---|
| name | 變壓器代號(主鍵),如 TR_P |
| vcb / bus | 所屬饋線 / 高壓母線(需存在於 substations.csv) |
| capacity_kva | 額定容量 kVA |
| voltage_hv_kv / voltage_lv_kv | 一次 / 二次電壓 kV |
| lv_bus | 低壓母線代號(全表不可重複) |
| type | `乾` = 乾式;空白 = 油浸式 |
| status / reason | `disabled` = 停用(不建入潮流),reason 寫原因 |
| excel_ref | 對應校方「變壓器細部資料」編號(TR-xx) |

### loads.csv — 負載接入點(40 列)
| 欄位 | 說明 |
|---|---|
| name | 負載點代號(主鍵),如 LOAD_P |
| transformer | 供電變壓器(需為在線變壓器) |
| building | 棟別代號(需存在於 buildings.csv) |
| p_kw / pf | 平均負載 kW / 補償後運轉功因(基準情境的 kW 會被 EMS 實測取代;**pf 決定虛功 Q,非實測**) |
| excel_ref / source | 資料出處(TR 編號;查無對應者標「舊估值」) |
| note | 棟名等備註 |

### capacitors.csv — 低壓電容(9 列)
`rating_kvar` = 建模容量;**0 = 實裝電容已折入該台運轉功因**(note 記實裝值),避免重複計入。

### shunt_feeders.csv — 純電容補償饋線(VCB12,1 列)
CB_BUS 經 250mm²×3 電纜接 600 kVAr @ 13.8kV 電容;電纜長度未知,`length_unknown = Y` 表示假設值。

### buildings.csv — 建物樓地板面積(21 列)
`floor_area_m2` = 112 年樓地板面積統計表(EUI 分母)。

### ders.csv — 微電網設備(8 列)
依竣工圖 ESS-2.1(2025-10-31)。`kind`:`pv` 太陽能(`kwp` 模組容量、`rating_kw` 逆變器額定)/
`ess` 儲能(`energy_kwh`)/ `gen` 發電機;`lv_bus` 必須等於所屬變壓器的 lv_bus。

### meters.csv — EMS 電錶(13 列)
逐時量測長格式 `dataset/readings_hourly.csv` 的 `meter_id` 必須登錄於此;列順序 = 還原寬表時的欄位順序。
| 欄位 | 說明 |
|---|---|
| code | 電錶代碼(與 EMS 匯出欄名相同):`總` 總盤、`VCB1`–`VCB12` 饋線 |
| role | `total` 總盤 / `feeder` 饋線電錶 / `shunt` 電容補償饋線(有功恆為 0,不做斷線與零值檢查) |
| feeder | 對應 feeders.csv 的 vcb |
| note | 說明 |
