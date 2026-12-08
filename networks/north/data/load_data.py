"""
建築負載數據 —— DEFAULT_BUILDING_LOADS (各台變壓器平均負載 + 運轉功因)

資料存於 networks/north/assets/loads.csv (p_kw / pf / excel_ref / source / note),要改請改 CSV。
數值來源: 校園變壓器細部資料 (TR-1~TR-52) 的「平均負載」與「運轉功因」(excel_ref = TR 編號)。
pf 為補償後運轉功因;建模時 Q = P*tan(acos(pf)),已對應變壓器的獨立電容歸 0 以免重複計入 (見 capacitors.csv)。
source 為「舊估值」者真實資料中查無對應,沿用舊估值 (pf=0.9)。
R 汽車工程館 (TR-14, 108.6kW) 三筆均分 36.2kW,自然 pf≈0.59,由 R_LV_BUS 上 150kVAr 電容補償後淨 pf≈1.0;
TR_CD (TR-3) 一台供 C/D 兩棟,均分 17kW。
"""
from . import assets as _assets

DEFAULT_BUILDING_LOADS = _assets.building_loads()
