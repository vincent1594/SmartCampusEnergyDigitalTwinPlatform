"""N-1 事故掃描 —— 輪流讓單一設備停用 (VCB 跳脫 / 饋線電纜 / 變壓器),評估影響並排名。

本校兩個電網的模型皆為輻射狀 (無環路、無常開聯絡開關),故單一設備故障 = 其下游全部停電,
無法轉供。掃描結果回答「哪一個設備壞掉影響最大」:停電負載 kW、受影響建物/變壓器、受困微電網設備,
並對其餘仍供電的部分重跑潮流 (最低電壓、最大變壓器負載率),例如電容饋線停用後的電壓變化。

負載採平台基準時刻 (全校合計尖峰 2023-05-30 14:00,networks/campus.py),即「尖峰時段發生故障」的最壞情況。
結果依電網快取 (基準唯讀,不會變)。
"""
from __future__ import annotations

import copy
import logging

import pandapower as pp
import pandapower.topology as top

from webapi import state
from webapi.context import current_network

log = logging.getLogger(__name__)
_cache: dict[str, dict] = {}

V_MIN, V_MAX = 0.95, 1.05


def _apply_outage(net, kind: str, target: str) -> None:
    if kind == "vcb":
        pre = f"{target}_"
        net.line.loc[net.line["name"].astype(str).str.startswith(pre), "in_service"] = False
        sw = net.switch["name"].astype(str).str.startswith(pre)
        net.switch.loc[sw, "closed"] = False
    elif kind == "feeder":
        net.line.loc[net.line["name"] == target, "in_service"] = False
    elif kind == "trafo":
        net.trafo.loc[net.trafo["name"] == target, "in_service"] = False


def _evaluate(base_net, model, kind: str, target: str, label: str, base_total_kw: float) -> dict:
    net = copy.deepcopy(base_net)
    _apply_outage(net, kind, target)
    dead = set(top.unsupplied_buses(net))
    lost = net.load[net.load["bus"].isin(dead) & net.load["in_service"]]
    lost_kw = float(lost["p_mw"].sum() * 1000)
    lost_loads = set(lost["name"].astype(str))
    b_by_id = {b.id: b for b in model.buildings}
    buildings = sorted({b_by_id[n].name for n in lost_loads if n in b_by_id})
    trafo_dead = net.trafo[net.trafo["hv_bus"].isin(dead) | net.trafo["lv_bus"].isin(dead) | ~net.trafo["in_service"]]
    trafos = sorted(set(trafo_dead["name"].astype(str)))
    ders = []
    for tbl in ("sgen", "storage"):
        t = getattr(net, tbl)
        if len(t):
            ders += list(t[t["bus"].isin(dead)]["name"].astype(str))

    converged, min_v, min_v_bus, max_tr, max_tr_name, q_kvar = True, None, None, None, None, None
    try:
        pp.runpp(net, algorithm="nr", max_iteration=50)
        vm = net.res_bus["vm_pu"].dropna()
        vm = vm[~vm.index.isin(dead)]
        if len(vm):
            i = vm.idxmin(); min_v, min_v_bus = float(vm[i]), str(net.bus.at[i, "name"])
        lr = net.res_trafo["loading_percent"].dropna()
        if len(lr):
            j = lr.idxmax(); max_tr, max_tr_name = float(lr[j]), str(net.trafo.at[j, "name"])
        q_kvar = float(net.res_ext_grid["q_mvar"].sum() * 1000)
    except Exception as exc:  # noqa: BLE001
        converged = False
        log.warning("N-1 %s %s 潮流未收斂: %s", kind, target, exc)

    issues = []
    if min_v is not None and not (V_MIN <= min_v <= V_MAX):
        issues.append(f"電壓 {min_v:.3f} pu")
    if max_tr is not None and max_tr >= 100:
        issues.append(f"{max_tr_name} 負載率 {max_tr:.0f}%")
    if not converged:
        issues.append("潮流未收斂")
    share = lost_kw / base_total_kw * 100 if base_total_kw else 0.0
    severity = "critical" if share >= 20 or issues else "high" if share >= 5 else "medium" if lost_kw > 0 else "low"
    return {
        "kind": kind, "target": target, "label": label,
        "lost_kw": round(lost_kw, 1), "lost_share_pct": round(share, 1),
        "buildings": buildings, "transformers": trafos, "stranded_ders": sorted(ders),
        "converged": converged,
        "min_voltage_pu": None if min_v is None else round(min_v, 4), "min_voltage_bus": min_v_bus,
        "max_transformer_load_pct": None if max_tr is None else round(max_tr, 1), "max_transformer": max_tr_name,
        "grid_q_kvar": None if q_kvar is None else round(q_kvar, 1),
        "issues": issues, "severity": severity, "also": [],
    }


def run_n1() -> dict:
    nid = current_network.get()
    if nid in _cache:
        return _cache[nid]
    base = state.get_base(nid)
    net, model = base.net, base.model
    base_total_kw = float(net.load["p_mw"].sum() * 1000)
    vcb_name = {v.id: v.name for v in model.vcbs}
    cases: list[tuple[str, str, str]] = []
    for v in model.vcbs:
        cases.append(("vcb", v.id, f"{v.name} 跳脫"))
    for f in model.feeders:
        if f.line_name in base.index.line_by_name and not f.line_name.startswith("TPC"):
            cases.append(("feeder", f.line_name, f"饋線電纜 {f.name}({vcb_name.get(f.vcb_id, f.vcb_id)})"))
    for t in model.transformers:
        cases.append(("trafo", t.id, f"變壓器 {t.name}({t.capacity_kva:.0f} kVA)"))
    rows = [_evaluate(net, model, k, tgt, lab, base_total_kw) for k, tgt, lab in cases]
    # VCB 只接一條電纜 → 「VCB 跳脫」與「該電纜故障」影響相同:併成一列 (保留 VCB 列,註明含哪條電纜)
    vcb_rows = {r["target"]: r for r in rows if r["kind"] == "vcb"}
    feeder_vcb = {f.line_name: f.vcb_id for f in model.feeders}
    merged = []
    for r in rows:
        v = vcb_rows.get(feeder_vcb.get(r["target"], "")) if r["kind"] == "feeder" else None
        if v and v["lost_kw"] == r["lost_kw"] and v["transformers"] == r["transformers"]:
            v["also"].append(r["label"])
            continue
        merged.append(r)
    rows = merged
    base_q = float(net.res_ext_grid["q_mvar"].sum() * 1000) if len(getattr(net, "res_ext_grid", [])) else None
    for r in rows:   # 無功購電增加 (例:電容饋線停用 → 功因變差)
        r["grid_q_delta_kvar"] = None if (base_q is None or r["grid_q_kvar"] is None) else round(r["grid_q_kvar"] - base_q, 1)
        if r["grid_q_delta_kvar"] is not None and r["grid_q_delta_kvar"] > 50 and r["lost_kw"] == 0:
            r["issues"].append(f"台電無功 +{r['grid_q_delta_kvar']:.0f} kvar (功因變差)")
            r["severity"] = "medium"
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    rows.sort(key=lambda r: (rank[r["severity"]], -r["lost_kw"]))
    base_res = state.get_base_result(nid)
    out = {
        "network": nid,
        "base_total_kw": round(base_total_kw, 1),
        "base_min_voltage_pu": base_res.min_voltage_pu,
        "base_max_transformer_load_pct": base_res.max_transformer_load_ratio_percent,
        "radial": True,
        "base_grid_q_kvar": None if base_q is None else round(base_q, 1),
        "counts": {s: sum(r["severity"] == s for r in rows) for s in rank},
        "rows": rows,
    }
    _cache[nid] = out
    return out
