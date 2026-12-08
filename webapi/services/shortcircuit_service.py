"""短路分析 (IEC 60909,pandapower.shortcircuit) —— 各母線三相短路電流,對照斷路器遮斷容量。

輸入 (皆可調,預設值為工程假設,頁面會標示):
- 台電 11.4 kV 受電點短路容量 S"k (MVA) 與 R/X:向台電/營繕組取得前,預設 250 MVA (≈ 12.7 kA,教科書常用假設;台電未公開統一值,應向台電索取該饋線實際值)、R/X 0.1
- 高壓 VCB / 低壓主斷路器 遮斷容量 (kA):預設 25 kA / 50 kA
輸出:每條母線 I"k (初始對稱短路電流)、ip (峰值,對照投入容量)、Ith (1 s 熱等效)、S"k;
低壓母線對應所屬變壓器與建物,遮斷容量使用率 = I"k ÷ 額定,>100% 不足、≥80% 注意。
太陽能逆變器以 k = 1.2 (I"k = 1.2 × 額定電流,IEC 60909 對全換流器型電源之典型值) 計入貢獻;儲能未計。
"""
from __future__ import annotations

import copy
import logging
import warnings

import pandapower.shortcircuit as sc

from webapi import state
from webapi.context import current_network

log = logging.getLogger(__name__)

from webapi.assumptions import value as _v   # config/assumptions.toml
DEFAULTS = {"s_sc_mva": _v("sc_tpc_mva"), "rx": _v("sc_rx"), "hv_rating_ka": _v("sc_hv_rating_ka"),
            "lv_rating_ka": _v("sc_lv_rating_ka")}
_cache: dict[tuple, dict] = {}


def run_short_circuit(s_sc_mva: float, rx: float, hv_rating_ka: float, lv_rating_ka: float) -> dict:
    nid = current_network.get()
    key = (nid, round(s_sc_mva, 3), round(rx, 4), round(hv_rating_ka, 3), round(lv_rating_ka, 3))
    if key in _cache:
        return _cache[key]
    base = state.get_base(nid)
    net, model = copy.deepcopy(base.net), base.model
    net.ext_grid["s_sc_max_mva"] = s_sc_mva
    net.ext_grid["rx_max"] = rx
    if len(net.sgen):
        net.sgen["k"] = 1.2
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sc.calc_sc(net, case="max", ip=True, ith=True)
    res = net.res_bus_sc

    lv_owner: dict[int, dict] = {}
    t_by_id = {t.id: t for t in model.transformers}
    for i, tr in net.trafo.iterrows():
        tid = str(tr["name"])
        t = t_by_id.get(tid)
        lv_owner[int(tr["lv_bus"])] = {
            "transformer": tid, "capacity_kva": float(tr["sn_mva"] * 1000), "vk_percent": float(tr["vk_percent"]),
            "buildings": [b.id for b in model.buildings if b.transformer_id == tid],
            "building_names": [b.name for b in model.buildings if b.transformer_id == tid],
            "vcb": t.vcb_id if t else None,
        }
    rows = []
    for bi, r in res.iterrows():
        if bi not in net.bus.index:
            continue
        vn = float(net.bus.at[bi, "vn_kv"])
        hv = vn >= 1.0
        name = str(net.bus.at[bi, "name"])
        owner = lv_owner.get(int(bi))
        if not hv and owner is None:
            continue   # 非變壓器二次側的低壓母線 (例:微電網設備匯流) 不列
        if hv and name.endswith("_BUS1"):
            pass
        rating = hv_rating_ka if hv else lv_rating_ka
        ik = float(r["ikss_ka"])
        usage = ik / rating * 100 if rating > 0 else 0.0
        rows.append({
            "bus": name, "vn_kv": vn, "level": "HV" if hv else "LV",
            "ikss_ka": round(ik, 2), "ip_ka": round(float(r["ip_ka"]), 2), "ith_ka": round(float(r["ith_ka"]), 2),
            "skss_mva": round(float(r["skss_mw"]), 2),
            "rating_ka": rating, "usage_pct": round(usage, 1),
            "status": "fail" if usage > 100 else "warn" if usage >= 80 else "ok",
            **(owner or {"transformer": None, "capacity_kva": None, "vk_percent": None, "buildings": [], "building_names": [], "vcb": None}),
        })
    rows.sort(key=lambda x: (x["level"] != "HV", -x["usage_pct"]))
    hv_rows = [x for x in rows if x["level"] == "HV"]
    lv_rows = [x for x in rows if x["level"] == "LV"]
    out = {
        "network": nid,
        "inputs": {"s_sc_mva": s_sc_mva, "rx": rx, "hv_rating_ka": hv_rating_ka, "lv_rating_ka": lv_rating_ka},
        "defaults": DEFAULTS,
        "source_ik_ka": round(s_sc_mva / (3 ** 0.5 * 11.4), 2),
        "max_hv_ka": max((x["ikss_ka"] for x in hv_rows), default=0.0),
        "max_lv_ka": max((x["ikss_ka"] for x in lv_rows), default=0.0),
        "counts": {s: sum(x["status"] == s for x in rows) for s in ("fail", "warn", "ok")},
        "der_note": "太陽能逆變器以 1.2 倍額定電流計入;儲能、發電機未計" if len(net.sgen) else "",
        "rows": rows,
    }
    if len(_cache) > 50:
        _cache.clear()
    _cache[key] = out
    return out
