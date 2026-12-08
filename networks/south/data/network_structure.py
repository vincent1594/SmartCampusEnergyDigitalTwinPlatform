"""
南電錶 — 校園 11.4kV 配電系統 (南半部) 網路拓樸定義
資料來源: VCB1~VCB6 單線圖 + 各站變壓器規格容量資料.xlsx (實測校正)

南電錶涵蓋之建物正是北電錶報告中「模型未含」者:
  E 圖書資訊館 (含原污水處理廠 = E棟-5)、H1 第一宿舍、H6 第六宿舍、U 優活館、O 高齡福祉館

校正 (比照北電錶):
  • 變壓器容量「以單線圖為準」(excel 規格表有些有誤);型式/電壓取自規格表。
    O 高齡福祉 = 400kVA (單線圖;excel TR-52 誤標 300)。
  • E棟-5 = E 第 5 台 (TR_E_5 750kVA@110V) 底下的負載點 (LOAD_E_5),歸入 E 圖書資訊館。
    此台原供污水處理廠,依使用者指定改歸 E 棟 (與其他 E_x 一樣是 load 葉節點)。
  • 電容: 各 LV 母線實裝電容「折入補償後 pf」(見 load_data.py),故下方 capacitors rating 皆設 0
    (builder 在 rating>0 才建 shunt),實裝 kVAr 記於 capacitors.csv 的 note。唯 VCB5 CB_BUS 為獨立電容饋線仍顯式建模。
設備資料已移至 networks/south/assets/*.csv;此檔保留系統常數。
"""
from . import assets as _assets

# ============================================================================
# 主網路: 台電進線 → 校內 CU_BUS (銅母線, 各 VCB 由此分出)
# ============================================================================
MAIN_NETWORK = {
    "name": "Campus 11.4kV Distribution (South)",
    "source": {
        "name": "TPC_11.4kV",
        "voltage": 11.4,
        "frequency": 60,
    },
    "main_cable": {
        "conductor": "XLPE",
        "cross_section": 250,  # mm²
        "quantity": 3,
        "resistance": 0.09,    # Ω/km
        "reactance": 0.07,     # Ω/km
        "length": 100,         # m — 台電端實際長度未知，此為計算用假設值
        "length_unknown": True,
    }
}

# ============================================================================
# 6 個 VCB 饋線定義 (CU_BUS = 共同受電母線)
# 每條 substations[*] 由 CU_BUS 經電纜接至饋線母線，其下掛變壓器。
# 變壓器 voltage_lv 採各 LV 母線實際標稱電壓 (kV)。
# capacitors[*].rating = 0 表示實裝電容已折入 load_data 的補償後 pf,不另建顯式 shunt。
# ============================================================================
# 設備資料存於 networks/south/assets/*.csv (feeders / substations / transformers / loads / capacitors / shunt_feeders),
# 由 assets.feeders() 組回原結構。要改設備請改 CSV,不要改這裡。
FEEDERS = _assets.feeders()

# ============================================================================
# 變壓器標準短路阻抗 (Z%) — 容量 → 小數
# ============================================================================
TRANSFORMER_IMPEDANCE = {
    300:  0.045,
    400:  0.045,
    750:  0.060,
    1000: 0.060,
}
