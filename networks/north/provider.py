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


# ── 單線圖 ⇄ EMS 饋線電錶對應 (驗證中心) ─────────────────────────────────────
# 北電錶 EMS 只有 VCB 饋線層級電錶 (VCB1~12 + 總表),沒有逐台電錶 → 每台變壓器負載 = 饋線實測 × 拆分比例:
#   direct     — 饋線上只有這一台,饋線實測 = 變壓器負載
#   calibrated — VCB3:依各棟實測 (L,Q,R用電.xlsx 2023/5 平日 08–18 平均) 比例拆
#   capacity   — 依變壓器容量比例拆 (估算,未經逐台量測)
_NORTH_METHOD_NOTE = {
    "direct": "饋線上僅此一台:饋線實測 = 變壓器負載",
    "calibrated": "VCB3 依各棟實測比例拆 (K 191.3 / L 114.3 / Q 42.1 / R 16.6 kW,2023/5 平日 08–18 平均)",
    "capacity": "饋線實測依變壓器容量比例拆給 {n} 台 (估算)",
}


def _trafo_shares() -> dict:
    """{transformer: (vcb, vcb_name, capacity, 占饋線比例, method, n_active, [loads])}。
    比例取自潮流建模同一套分配 (ems_loads._distribute),確保表格與基準潮流一致。"""
    from networks.north.data.ems_loads import _calib_weights, _distribute
    shares_by_load = _distribute({v: 1.0 for v in FEEDERS}, None, _calib_weights())
    calib = set(_calib_weights())
    out = {}
    for vcb, d in FEEDERS.items():
        trs = [tr for s in d.get("substations", []) for tr in s.get("transformers", []) if tr.get("status") != "disabled"]
        for tr in trs:
            loads = tr.get("loads", [])
            share = sum(shares_by_load.get(ln, 0.0) for ln in loads)
            method = "direct" if len(trs) == 1 else ("calibrated" if loads and all(ln in calib for ln in loads) else "capacity")
            out[tr["name"]] = (vcb, d["name"], tr.get("capacity", 0), share, method, len(trs), loads)
    return out


def meter_report() -> dict:
    """單線圖 ⇄ EMS 饋線電錶對應表 + 資料品質。統計值皆為平滑後逐時 kW (PV 係數 0)。"""
    import pandas as pd
    from networks.north.data.ems_loads import (ems_meta, read_feeder_ems_all, read_feeder_ems_all_raw,
                                               DEFAULT_TIMESTAMP)
    from networks.north.data.load_data import DEFAULT_BUILDING_LOADS
    t = read_feeder_ems_all().set_index("dt")
    raw = read_feeder_ems_all_raw().set_index("dt")
    base = pd.Timestamp(DEFAULT_TIMESTAMP)
    rows = []
    for name, (vcb, vname, cap, share, method, n, loads) in _trafo_shares().items():
        s = t[vcb] * share
        excel = sum(DEFAULT_BUILDING_LOADS.get(ln, {}).get("p_kw", 0.0) for ln in loads) or None
        rows.append({
            "vcb": vcb, "vcb_name": vname, "transformer": name, "capacity_kva": cap,
            "meters": [f"{vcb} 饋線電錶"] + ([] if method == "direct" else [f"占饋線 {share * 100:.1f}%"]),
            "method": method, "note": _NORTH_METHOD_NOTE[method].format(n=n),
            "excel_kw": round(excel, 1) if excel else None,
            "base_kw": round(float(s.loc[base]), 1),
            "mean_kw": round(float(s.mean()), 1),
            "p95_kw": round(float(s.quantile(0.95)), 1),
            "max_kw": round(float(s.max()), 1),
            "coverage_pct": round(float(t[vcb].notna().mean()) * 100, 1),
        })
    fc = [f"VCB{i}" for i in range(1, 12)]
    full = pd.date_range(raw.index.min(), raw.index.max(), freq="h")
    counts = {m: sum(1 for r in rows if r["method"] == m) for m in ("direct", "calibrated", "capacity")}
    return {
        "base_timestamp": f"{base:%Y-%m-%d %H:00}",
        "rows": rows,
        "quality": {
            "files": ems_meta()["files"],
            "start": str(raw.index.min()), "end": str(raw.index.max()), "hours": len(raw),
            "missing_hours": int(len(full) - len(raw.index.intersection(full))),
            "nan_values": int(raw[fc].isna().sum().sum()),
            "negatives": int((raw[fc] < 0).sum().sum()),
            "raw_peak_kw": round(float(raw[fc].sum(axis=1).max()), 1),
            "smoothed_peak_kw": round(float(t[fc].sum(axis=1).max()), 1),
            "method_counts": counts,
        },
    }
