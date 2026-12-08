"""
微電網分散式電源 (DER):太陽能 / 儲能 / 發電機 —— 依技師用印竣工圖建模。

來源:南臺科技大學-ESS-ALL_(技師用印).pdf 系統單線圖 ESS-2.1(大同智能,竣工 2025-10-31)。
拓撲草稿:docs/SLD/north_X/VCB7.txt (C/D 棟)、VCB2.txt (Z 棟)。

建模方式 (network_builder):
  - 設備直接掛在所屬變壓器的 220V 低壓母線 (lv_bus)。中間的介接變壓器 (200/75/50kVA)
    為用戶端低壓設備,第一版不建成 pandapower 元件,只記在 interface 欄供顯示。
  - pv  → pp.create_sgen,出力 = kWp × SYSTEM_PV_FACTOR
  - ess → pp.create_storage,基準情境待機 (p=0)
  - gen → pp.create_sgen(type="LPG"),基準情境停用 (備用)
  - 微電網所在棟 (MICROGRID_BUILDINGS) 的太陽能改由 sgen 供給:負載加回太陽能出力 (= 實際用電),
    母線淨功率 = 用電 − PV。其他棟 (L/M/P) 的太陽能於 pv.py 從負載扣除。
  - 2023 實測情境 pv_factor = 0 (當年 PV 未影響校內電錶,儲能 2025-10-31 才竣工);PV/儲能出力只出現在規劃模擬。
"""

SOURCE_DOC = "竣工圖 ESS-2.1 (2025-10-31)"

from . import assets as _assets

# 各站設備:networks/north/assets/ders.csv (lv_bus 必須與 transformers.csv 的 lv_bus 相同,載入時檢查)
MICROGRID_SITES = _assets.microgrid_sites()

# 微電網所在棟 (棟別字母,與 loads.csv 的 building 一致)
MICROGRID_BUILDINGS = {s["building"] for s in MICROGRID_SITES}


def pv_device_kw(device: dict, factor: float) -> float:
    """單一太陽能設備出力 = kWp × 日照係數,以逆變器額定封頂。"""
    return min(device["kwp"] * factor, device["rating_kw"])


def microgrid_pv_kw(building: str, factor: float) -> float:
    """某微電網棟的太陽能總出力 (各設備封頂後加總);pv.py 淨扣與 builder sgen 共用,確保兩邊一致。"""
    return sum(pv_device_kw(d, factor) for s in MICROGRID_SITES if s["building"] == building
               for d in s["devices"] if d["kind"] == "pv")


def pv_kwp_by_building() -> dict:
    """微電網各棟太陽能 kWp 合計 (供 pv.py 的 PV_CAPACITY_KW 對照)。"""
    out: dict = {}
    for s in MICROGRID_SITES:
        for d in s["devices"]:
            if d["kind"] == "pv":
                out[s["building"]] = round(out.get(s["building"], 0.0) + d["kwp"], 2)
    return out
