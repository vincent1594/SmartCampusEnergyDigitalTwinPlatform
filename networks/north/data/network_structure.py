"""
Campus 11.4kV Distribution Network Structure Definition
設備資料 (饋線/變壓器/負載/電容) 已移至 networks/north/assets/*.csv;此檔保留系統常數
"""
from . import assets as _assets

# 主網路參數
MAIN_NETWORK = {
    "name": "Campus 11.4kV Distribution",
    "source": {
        "name": "TPC_11.4kV",
        "voltage": 11.4,
        "frequency": 60,
    },
    "main_cable": {
        "conductor": "XLPE",
        "cross_section": 250,  # mm²
        "quantity": 3,
        "resistance": 0.09,  # Ω/km
        "reactance": 0.07,   # Ω/km
        "length": 100,         # m — 台電端實際長度未知，此為計算用假設值
        "length_unknown": True,
    }
}

# 12 個 VCB 饋線:設備資料存於 networks/north/assets/*.csv (feeders / substations / transformers / loads / capacitors /
# shunt_feeders),由 assets.feeders() 組回原結構。要改設備請改 CSV,不要改這裡。
FEEDERS = _assets.feeders()

# 變壓器標準參數
TRANSFORMER_IMPEDANCE = {
    200: 0.045,   # Z% for 200kVA
    250: 0.045,
    300: 0.045,
    400: 0.045,
    500: 0.045,
    600: 0.045,
    750: 0.045,
    1250: 0.06,
    1500: 0.06,
}
