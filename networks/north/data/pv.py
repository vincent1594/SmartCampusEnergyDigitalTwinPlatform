"""
頂樓太陽能 (PV) 裝置容量與出力假設
-----------------------------------
資料來源: 頂樓太陽能發電場域建置容量 (修正後容量)。

2023 年 EMS 實測「未受太陽能影響」= 各棟實際用電 (全部來自台電):
  假日中午讀數不低於半夜 (P 棟 VCB4 假日 中午/半夜 = 1.16、最低 19.6 kW;95 kWp 若自發自用應壓到近 0),
  即 2023 年 PV 尚未併入校內電錶 (未建置或全額躉售);儲能/微電網於 2025-10-31 竣工。
故 EMS 法分配時:各棟淨台電 = 容量占比 × EMS − 該棟 PV 出力 (PV 會「減少」向台電購電)。
2023 實測情境 pv_factor 一律 0;PV/儲能只用於規劃模擬 (2025 後設備)。
"""

# EMS 讀數是否已扣除 PV (True = 淨值,需先加回 gross 再拆)。2023 資料實證為 False,見上。
EMS_NET_OF_PV = False

from .network_structure import FEEDERS
from .area_loads import LOAD_BUILDING
from .der import MICROGRID_BUILDINGS, microgrid_pv_kw, pv_kwp_by_building

# 各棟 PV 裝置容量 (kW, 修正後)。E/K 為避難空間不施作=0;H1(199.98)模型未含,略。
# D、Z 為微電網站,容量以竣工圖 ESS-2.1 為準 (der.py 單一來源:D 98.01、Z 29.4;
# 原值 D 112.86、Z 29.7)。這兩棟仍照此分配 EMS 淨值,network_builder 再把 PV 加回負載、建成 sgen 供給。
PV_CAPACITY_KW = {
    "L": 178.2,
    "M": 121.77,
    "P": 95.04,
    **pv_kwp_by_building(),
}
PV_OUTPUT_FACTOR = 0.8   # 預設出力係數 (夏季尖峰);各情境可於 SCENARIOS.pv_factor 覆寫


def pv_output_by_load(factor=PV_OUTPUT_FACTOR):
    """各棟 PV 出力 (容量×factor) 依變壓器容量分到負載點 → {load_name: pv_kw}。"""
    # 反查每棟的負載點與權重 (= 變壓器容量 / 該台負載數)
    bld_loads = {}
    for vcb, d in FEEDERS.items():
        for sub in d.get("substations", []):
            for tr in sub.get("transformers", []):
                if tr.get("status") == "disabled":
                    continue
                cap = tr.get("capacity", 0) or 0
                lst = tr.get("loads", [])
                for ln in lst:
                    b = LOAD_BUILDING.get(ln)
                    if b:
                        bld_loads.setdefault(b, []).append((ln, cap / len(lst) if lst else 0))
    out = {}
    for b, cap_kw in PV_CAPACITY_KW.items():
        # 微電網棟:各逆變器出力封頂後加總 (與 network_builder 的 sgen 同一算法)
        pv = microgrid_pv_kw(b, factor) if b in MICROGRID_BUILDINGS else cap_kw * factor
        lst = bld_loads.get(b, [])
        totw = sum(w for _, w in lst)
        for ln, w in lst:
            out[ln] = out.get(ln, 0.0) + (pv * w / totw if totw else 0.0)
    return out
