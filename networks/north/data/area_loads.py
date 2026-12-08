"""
北電錶建物對照:樓地板面積 (EUI 分母、建築查詢) 與 負載點 → 建物。

資料來源: 112年樓地板面積統計表 (所有權狀面積,已含各樓層總和)。
(原「面積 × 用途密度」負載法屬論文情境,已移至 論文素材/程式)
"""

from . import assets as _assets

# 樓地板面積 (m²) — networks/north/assets/buildings.csv
BUILDING_AREA = _assets.building_area()

# 負載點 → 建物 — networks/north/assets/loads.csv 的 building 欄
LOAD_BUILDING = _assets.load_building()
