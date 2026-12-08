"""EMS 實測逐時資料 (北電錶各饋線 2023/03–06) 的共用讀取快取。

原「歷史趨勢」頁已由「決策樹分析」(tree_service) 取代;此模組只保留 _df()
供 contract_service (契約容量最佳化) 使用。
"""
from __future__ import annotations

from functools import lru_cache

_FEEDERS = [f"VCB{i}" for i in range(1, 12)]   # VCB12=電容,排除


@lru_cache(maxsize=1)
def _df():
    from networks.north.data.ems_loads import read_feeder_ems_all
    t = read_feeder_ems_all().copy()      # 所有各饋線月份 (2023/03–06)
    t["total"] = t[_FEEDERS].sum(axis=1)
    return t
