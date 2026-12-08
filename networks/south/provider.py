"""南電錶 network provider —— 對外露出統一介面 (FEEDERS / build_net / run_power_flow)。

與 networks.north.provider 對稱;模組命名空間以 networks.south.* 隔離,
故可與北電錶於同一 Python 程序並存。
"""
from __future__ import annotations

from networks.south.data.network_structure import FEEDERS
from networks.south.models.network_builder import build_network_s1_baseline
from networks.south.analysis.power_flow import run_s1_baseline_powerflow

NETWORK_ID = "south"
DISPLAY_NAME = "南電錶"

# 南電錶負載 = EMS 電錶實測 (dataset/ 2022/08–2023/09 逐時,對應見 data/meter_map.py)。
# 日負載曲線 (daycurve) 與實測 EUI 已開放;需量預警/電費 (需預測模型) 與決策樹分析待後續加入。
CAPABILITIES = {
    "dashboard", "topology", "powerflow", "assets", "buildings", "scenario",
    "daycurve", "eui",
}


def build_net():
    """建構南電錶 PandaPower 網路 (尚未跑潮流)。"""
    return build_network_s1_baseline()


def run_power_flow(net) -> dict:
    """在 (可能已修改的) net 上重跑潮流,回傳既有 power_flow 的 results dict。"""
    _, results = run_s1_baseline_powerflow(net=net, verbose=False)
    return results


def load_basis() -> str:
    """總覽「負載基準」說明。"""
    from networks.south.data.parameters import ACTIVE_SCENARIO, SYSTEM_LOAD_METHOD, SYSTEM_PEAK_PERIOD
    if SYSTEM_LOAD_METHOD == "meter":
        from networks.south.data.meter_loads import base_timestamp
        return f"{ACTIVE_SCENARIO} · {base_timestamp():%Y-%m-%d %H:00} · {SYSTEM_PEAK_PERIOD}"
    return f"{ACTIVE_SCENARIO} · {SYSTEM_PEAK_PERIOD}"


def peak_day() -> str:
    """日負載曲線預設日 = 平台基準日 (全校合計尖峰,networks/campus.py)。"""
    from networks.campus import CAMPUS_BASE_DAY
    return CAMPUS_BASE_DAY


def loads_at(timestamp: str, pv_factor: float = 0.0) -> dict[str, float]:
    """該時刻各負載點實測 kW (pv_factor 不適用,南電錶無 PV)。"""
    from networks.south.data.meter_loads import loads_at as _la
    return _la(timestamp)


def building_annual_kwh():
    """各棟最近 12 個完整月實測用電 → ({棟別: kWh}, 起日, 迄日)。"""
    from networks.south.data.meter_loads import building_annual_kwh as _b
    return _b()


def building_area() -> dict[str, float]:
    from networks.south.data.area_loads import BUILDING_AREA
    return BUILDING_AREA


def load_building() -> dict[str, str]:
    from networks.south.data.area_loads import LOAD_BUILDING
    return LOAD_BUILDING


def meter_report() -> dict:
    """單線圖 ⇄ 電錶對應表 + 資料品質報告。"""
    from networks.south.data.meter_loads import base_timestamp, meter_table, quality_report
    q = quality_report()
    return {
        "base_timestamp": f"{base_timestamp():%Y-%m-%d %H:00}",
        "rows": meter_table(),
        "quality": {k: q[k] for k in ("files", "start", "end", "hours", "h101_equals_sum9_pct", "outage_hours",
                                      "absorbed_gaps", "absorbed_hours", "lost_gaps", "lost_hours", "negatives",
                                      "outliers", "interpolated_hours", "excluded_hours")}
                   | {"catchup_spread": q["catchup_spread"], "absorbed_regions": q["absorbed_regions"],
                      "adjusted_day_count": len(q["adjusted_days"]), "h201_offline": q["h201_offline"]},
    }


def meter_label_of(trafo: str) -> str | None:
    from networks.south.data.meter_loads import meter_label_of as _m
    return _m(trafo)


def hourly_total():
    """逐時系統總負載 kW (= Σ14 台變壓器,EMS 電錶實測,清洗+平滑後)。"""
    from networks.south.data.meter_loads import system_total
    return system_total()


def adjusted_days() -> set:
    """資料經清洗修正的日子 (補傳攤回/短斷線補值/內插/H2 暫代)。"""
    from networks.south.data.meter_loads import quality_report
    return set(quality_report()["adjusted_days"])


def day_options() -> list[dict]:
    """日負載曲線可選日期:24 小時皆有實測的日子。adjusted=該日資料經清洗修正。"""
    from networks.north.provider import _day_options
    return _day_options(hourly_total(), adjusted_days())
