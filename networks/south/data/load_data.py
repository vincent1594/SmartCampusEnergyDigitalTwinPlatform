"""
南電錶 — 各變壓器負載資料 (實測校正版)

資料來源: 各站變壓器規格容量資料.xlsx (學校各站變壓器系統資料)
          逐台「平均負載 (kW)」與「功因」實測運轉值。比照北電錶建模做法。

慣例 (比照北電錶):
  • p_kw — 實測平均有功負載 (kW)。
  • pf   — 實測「補償後」功率因數 (已含併聯電容修正)。各 LV 母線實裝電容已折入此 pf,
           故 network_structure 的 capacitors rating 皆設 0 (不另建顯式 shunt),避免重複補償。
           唯 VCB5 CB_BUS 為獨立電容補償饋線 (非折入單一負載),仍顯式建模。
  建模時無功 Q = p_kw × tan(arccos(pf))。
"""

from . import assets as _assets

# 資料存於 networks/south/assets/loads.csv (excel_ref = 對應 Excel 變壓器編號)
DEFAULT_BUILDING_LOADS = _assets.building_loads()
