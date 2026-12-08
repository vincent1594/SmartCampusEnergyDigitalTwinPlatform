"""
南電錶 — 單線圖 ⇄ EMS 電錶 對應表 (資料:networks/south/assets/meters.csv、trafo_meters.csv)
=================================================

資料: networks/south/dataset/*.xlsx (EMS 逐時用電, 2022/08–2023/09, 17 支電錶)
每支電錶欄名形如「PM_E02 E棟MAC南面」,以前綴代碼 (PM_E02) 對應。

電錶層級 (以資料逐時驗證):
  • PM_H101 MVCB 總盤 = 其他 9 支表逐時加總 (10,224 小時 100% 相等) → EMS 計算出的「虛擬總表」,非實體量測。
    其加總含 PM_H104,而 H104 讀值已含 H103 (見下) → H101 重複計入 MP1 盤,故不採用。
  • PM_E01 圖資大樓 ≈ E02~E06 加總 + 約 14 kW (中位數;E02~06 佔 E01 的 93.8%) → E 棟有一路未設分表。
  • PM_U01 VCB-A = 優活館總表;PM_U02 MPA 為其下一盤 (約佔 70%)。
  • PM_H104 H1一舍B1F/MP3盤 讀值不可用:MP3 (300kVA→H2) 與 MP1 (1000kVA) 接在不同變壓器 (營繕組/使用者確認,
    2026-12-08),但資料上 H104 = 1.005×H103 + 小量 (R²=0.994;99.9% 小時 H104 ≥ H103;差值中位數 3.6 kW)
    → H104 實際量到 MP1 盤用電 (EMS 點位/CT 設定疑誤),若採用會把 MP1 重複計入、H2 棟 EUI 虛增至 187。
  • PM_H201 H2棟1F = H2 棟 (現為育成中心) 實測:日型態午間最高 (辦公型),年 EUI ≈ 35。
    2022-09-20 10:00 前全為 0 (尚未上線)、另有連續 383 小時 0 (離線) → 皆視為缺值;
    缺值時段 TR_H2 以 max(H104 − H103, 0) 暫代 (兩者扣除後殘差 ≈ H2 用電,中位數偏低約 2 kW),該日標為「經修正」不參與基準挑選。
  • PM_H106 VCB6盤(O) 全期為 0 (空表);VCB6 改用 PM_H107 VCB6盤(O棟)。

南側系統總用電 = Σ 14 台變壓器 = E01 + H102 + H103 + H105 + H107 + H201 + H601 + U01 (= H101 − H104)。
"""
from __future__ import annotations

from . import assets as _assets

# 對應資料存於 networks/south/assets/ (meters.csv / trafo_meters.csv / buildings.csv 的 meters 欄),要改請改 CSV。
_m = _assets.meter_map()

# 預期的 Excel 欄位代碼 (缺任何一支即報錯,避免靜默錯對) — meters.csv 列順序
EXPECTED_METERS = _m["EXPECTED_METERS"]

# 電錶角色:virtual=虛擬總表(不採用) / total=某範圍總表 / trafo=直接對應變壓器 / sub=分表(僅參考) / empty=空表
#          invalid=讀值與實體接線矛盾 (僅作缺值暫代)
METER_ROLE = _m["METER_ROLE"]

# 實體電錶 (判定「全表停擺」時使用;排除虛擬總表與空表;H104 讀值雖不可用,仍是在線的實體表)
PHYSICAL_METERS = [m for m in EXPECTED_METERS if METER_ROLE[m] not in ("virtual", "empty")]

# 南側系統總量所用電錶 (互不重疊、涵蓋全部變壓器) — meters.csv 的 system_total = Y
SYSTEM_METERS = _m["SYSTEM_METERS"]

# H201 上線前 / 長時間離線 (連續 0 超過此時數) → 缺值 (演算法參數,留在程式)
H201_DEAD_RUN_H = 24

# 六舍 4 台變壓器僅一支總表 (PM_H601) → 依 loads.csv 平均負載比例拆分 (假設);trafo_meters.csv method = split
H6_SPLIT = _m["H6_SPLIT"]

# E 棟:E02~E06 各對一台 (method = scaled);E01 − ΣE02~06 的未設分表殘差,逐時依各分表當時用量比例分攤 (假設),
# 使 E 棟 5 台加總 = E01 總表。
E_SUBMETERS = _m["E_SUBMETERS"]

# 變壓器 → 電錶與計算方式。method: direct=電錶直接相加 / split=總表依比例拆 / scaled=分表 × (E01/Σ分表) / fallback=有暫代
TRAFO_METERS: dict[str, dict] = _m["TRAFO_METERS"]

# 變壓器 → 負載點 (由 loads.csv 的 transformer 欄導出)
TRAFO_LOAD = _m["TRAFO_LOAD"]

# 建物 (棟別) → 電錶,供實測 EUI。H2 棟用 H201 (H104 讀值含 MP1,不可用)。
BUILDING_METERS = _m["BUILDING_METERS"]
