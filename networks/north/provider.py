"""北電錶 network provider —— 對外露出統一介面 (FEEDERS / build_net / run_power_flow)。

webapi 不再直接 import 根目錄的 data/models/analysis,而是透過各網 provider 取得模型,
使單一後端可同時載入南、北兩套獨立電網 (模組命名空間以 networks.<net>.* 隔離)。
"""
from __future__ import annotations

from networks.north.data.network_structure import FEEDERS
from networks.north.models.network_builder import build_network_s1_baseline
from networks.north.analysis.power_flow import run_s1_baseline_powerflow
from networks.north.data.der import MICROGRID_SITES, SOURCE_DOC as DER_SOURCE_DOC  # 微電網 (webapi.engine 讀取)

NETWORK_ID = "north"
DISPLAY_NAME = "北電錶"

# 本網對外開放的功能 (路由層以 require_capability 把關)。北電錶資料齊全,全開。
CAPABILITIES = {
    "dashboard", "topology", "powerflow", "assets", "buildings", "scenario",
    "demand", "eui", "tree", "forecast", "daycurve",
}


def build_net():
    """建構北電錶 PandaPower 網路 (尚未跑潮流)。"""
    return build_network_s1_baseline()


def run_power_flow(net) -> dict:
    """在 (可能已修改的) net 上重跑潮流,回傳既有 power_flow 的 results dict。"""
    _, results = run_s1_baseline_powerflow(net=net, verbose=False)
    return results


def load_basis() -> str:
    """總覽「負載基準」說明。"""
    from networks.north.data.parameters import ACTIVE_SCENARIO, SYSTEM_LOAD_TIMESTAMP, SYSTEM_PEAK_PERIOD
    return " · ".join(x for x in (ACTIVE_SCENARIO, SYSTEM_LOAD_TIMESTAMP, SYSTEM_PEAK_PERIOD) if x)


def peak_day() -> str:
    """日負載曲線預設日 = EMS 全期(各饋線實測)總負載最高的那一天。"""
    import pandas as pd
    from networks.north.data.ems_loads import read_feeder_ems_all
    t = read_feeder_ems_all().copy()
    fc = [f"VCB{i}" for i in range(1, 12)]            # 排除 VCB12 電容
    t["__tot"] = t[fc].sum(axis=1)
    return pd.Timestamp(t.loc[t["__tot"].idxmax(), "dt"]).strftime("%Y-%m-%d")


def loads_at(timestamp: str, pv_factor: float = 0.0) -> dict[str, float]:
    """該時刻各負載點 kW (EMS 饋線實測按權重分配,含 PV 還原)。"""
    from networks.north.data.ems_loads import compute_ems_loads
    return compute_ems_loads(timestamp, pv_factor)


def hourly_total():
    """逐時系統總負載 kW (EMS 饋線實測,平滑後;排除 VCB12 電容)。"""
    from networks.north.data.ems_loads import read_feeder_ems_all
    fc = [f"VCB{i}" for i in range(1, 12)]
    return read_feeder_ems_all().set_index("dt")[fc].sum(axis=1, min_count=len(fc))


def adjusted_days() -> set:
    """資料經清洗修正的日子 (北電錶無,僅做抄表抖動平滑)。"""
    return set()


def day_options() -> list[dict]:
    """日負載曲線可選日期:24 小時皆有實測的日子 → [{date, peak_kw, peak_hour, adjusted}]。"""
    return _day_options(hourly_total(), adjusted_days())


def _day_options(tot, adjusted: set) -> list[dict]:
    out = []
    for day, s in tot.groupby(tot.index.normalize()):
        if len(s) != 24 or s.isna().any():
            continue
        d = day.strftime("%Y-%m-%d")
        out.append({"date": d, "peak_kw": round(float(s.max()), 1), "peak_hour": int(s.idxmax().hour),
                    "adjusted": d in adjusted})
    return out
