"""
南電錶 — 單線圖 ⇄ EMS 電錶 對應表 (唯一真相來源)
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

# 預期的 Excel 欄位代碼 (缺任何一支即報錯,避免靜默錯對)
EXPECTED_METERS = [
    "PM_H101", "PM_E01", "PM_E02", "PM_E03", "PM_E04", "PM_E05", "PM_E06",
    "PM_H102", "PM_H103", "PM_H104", "PM_H105", "PM_H106", "PM_H107",
    "PM_H201", "PM_H601", "PM_U01", "PM_U02",
]

# 電錶角色:virtual=虛擬總表(不採用) / total=某範圍總表 / trafo=直接對應變壓器 / sub=分表(僅參考) / empty=空表
#          invalid=讀值與實體接線矛盾 (僅作缺值暫代)
METER_ROLE = {
    "PM_H101": "virtual", "PM_E01": "total", "PM_U01": "trafo",
    "PM_E02": "trafo", "PM_E03": "trafo", "PM_E04": "trafo", "PM_E05": "trafo", "PM_E06": "trafo",
    "PM_H102": "trafo", "PM_H103": "trafo", "PM_H105": "trafo",
    "PM_H107": "trafo", "PM_H601": "trafo", "PM_H201": "trafo",
    "PM_H104": "invalid", "PM_U02": "sub", "PM_H106": "empty",
}

# 實體電錶 (判定「全表停擺」時使用;排除虛擬總表與空表;H104 讀值雖不可用,仍是在線的實體表)
PHYSICAL_METERS = [m for m in EXPECTED_METERS if METER_ROLE[m] not in ("virtual", "empty")]

# 南側系統總量所用電錶 (互不重疊、涵蓋全部變壓器)
SYSTEM_METERS = ["PM_E01", "PM_H102", "PM_H103", "PM_H105", "PM_H107", "PM_H201", "PM_H601", "PM_U01"]

# H201 上線前 / 長時間離線 (連續 0 超過此時數) → 缺值
H201_DEAD_RUN_H = 24

# 六舍 4 台變壓器僅一支總表 (PM_H601) → 依「各站變壓器規格容量資料.xlsx」平均負載比例拆分 (假設)
H6_SPLIT = {"TR_H6_1": 358.4, "TR_H6_2": 193.5, "TR_H6_3": 225.7, "TR_H6_4": 260.6}

# E 棟:E02~E06 各對一台;E01 − ΣE02~06 的未設分表殘差,逐時依各分表當時用量比例分攤 (假設),
# 使 E 棟 5 台加總 = E01 總表。
E_SUBMETERS = {"TR_E_1": "PM_E02", "TR_E_2": "PM_E03", "TR_E_3": "PM_E04", "TR_E_4": "PM_E05", "TR_E_5": "PM_E06"}

# 變壓器 → 電錶與計算方式。method: direct=電錶直接相加 / split=總表依比例拆 / scaled=分表 × (E01/Σ分表)
TRAFO_METERS: dict[str, dict] = {
    # VCB1 — H1_BUS
    "TR_H2":   {"meters": ["PM_H201"], "method": "fallback",
                "note": "H2 棟 (育成中心) 實測;MP3 盤電錶 H104 讀值含 MP1 不可用。H201 缺值時段以 H104 − H103 暫代"},
    "TR_H1_2": {"meters": ["PM_H102", "PM_H103"], "method": "direct", "note": "MP 盤 + MP1 盤 (220V)"},
    "TR_H1_3": {"meters": ["PM_H105"], "method": "direct", "note": "ML 盤 (120/208V)"},
    # VCB2 — H6_BUS (一支總表拆 4 台)
    **{t: {"meters": ["PM_H601"], "method": "split",
           "note": f"六舍 MVCB 總表 × {w / sum(H6_SPLIT.values()):.1%} (依 Excel 平均負載比例拆分,4 台無分表)"}
       for t, w in H6_SPLIT.items()},
    # VCB3 — E_BUS
    "TR_E_1": {"meters": ["PM_E02"], "method": "scaled", "note": "MAC 南面;含 E01 未設分表殘差之比例分攤"},
    "TR_E_2": {"meters": ["PM_E03"], "method": "scaled", "note": "MAC 北面;含 E01 未設分表殘差之比例分攤"},
    "TR_E_3": {"meters": ["PM_E04"], "method": "scaled", "note": "ML 盤;含 E01 未設分表殘差之比例分攤"},
    "TR_E_4": {"meters": ["PM_E05"], "method": "scaled", "note": "MP1 盤;含 E01 未設分表殘差之比例分攤"},
    "TR_E_5": {"meters": ["PM_E06"], "method": "scaled", "note": "MR 盤 (750kVA);含 E01 未設分表殘差之比例分攤"},
    # VCB4 — U_BUS
    "TR_U_1": {"meters": ["PM_U01"], "method": "direct", "note": "優活館 VCB-A 總表 (MPA 盤 PM_U02 為其分表)"},
    # VCB6 — O_BUS
    "TR_O":   {"meters": ["PM_H107"], "method": "direct", "note": "VCB6 盤 (O 棟);PM_H106 全期為 0 不採用"},
}

# 變壓器 → 負載點 (與 network_structure 一致;單元測試檢查)
TRAFO_LOAD = {
    "TR_H2": "LOAD_H2", "TR_H1_2": "LOAD_H1_2", "TR_H1_3": "LOAD_H1_3",
    "TR_H6_1": "LOAD_H6_1", "TR_H6_2": "LOAD_H6_2", "TR_H6_3": "LOAD_H6_3", "TR_H6_4": "LOAD_H6_4",
    "TR_E_1": "LOAD_E_1", "TR_E_2": "LOAD_E_2", "TR_E_3": "LOAD_E_3", "TR_E_4": "LOAD_E_4", "TR_E_5": "LOAD_E_5",
    "TR_U_1": "LOAD_U_1", "TR_O": "LOAD_O",
}

# 建物 (棟別) → 電錶,供實測 EUI。H2 棟用 H201 (H104 讀值含 MP1,不可用)。
BUILDING_METERS = {
    "E":  ["PM_E01"],
    "H1": ["PM_H102", "PM_H103", "PM_H105"],
    "H2": ["PM_H201"],
    "H6": ["PM_H601"],
    "U":  ["PM_U01"],
    "O":  ["PM_H107"],
}
