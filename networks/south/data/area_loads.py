"""
南電錶 — 樓地板面積 (顯示用)
----------------------------
比照北電錶 area_loads 的 BUILDING_AREA / LOAD_BUILDING,供「設備查詢 → 建築」
顯示各棟樓地板面積。

★ 與北電錶不同:南電錶的負載指派採實測值 (見 load_data.DEFAULT_BUILDING_LOADS),
  非面積法,故本檔不含 BUILDING_DENSITY / compute_area_loads,只保留面積對照。

資料來源: 112年樓地板面積統計表 (所有權狀面積,含各樓層總和),與北電錶同一份。
"""

from . import assets as _assets

# 樓地板面積 (m²) — networks/south/assets/buildings.csv
BUILDING_AREA = _assets.building_area()

# 負載點 → 建物 — networks/south/assets/loads.csv 的 building 欄
LOAD_BUILDING = _assets.load_building()
