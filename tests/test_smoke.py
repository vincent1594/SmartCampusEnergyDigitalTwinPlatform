"""CI 煙霧/回歸測試:後端能啟動、API 回 200、各電網潮流收斂且數值不漂移。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from networks.registry import PROVIDERS
from webapi.main import app

NETWORK_IDS = list(PROVIDERS)


@pytest.fixture(scope="module")
def client():
    # with 區塊會觸發 lifespan → state.init_state() 建模型並跑 base 潮流
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_networks_listed(client):
    r = client.get("/api/networks")
    assert r.status_code == 200
    assert {n["id"] for n in r.json()} == set(NETWORK_IDS)


@pytest.mark.parametrize("nid", NETWORK_IDS)
@pytest.mark.parametrize("path", ["dashboard", "powerflow", "buildings", "topology"])
def test_core_endpoints(client, nid, path):
    r = client.get(f"/api/{nid}/{path}")
    assert r.status_code == 200, r.text[:500]


@pytest.mark.parametrize("nid", NETWORK_IDS)
def test_powerflow_sane(client, nid):
    """潮流必須收斂、電壓與負載率落在物理合理範圍。改壞拓撲/參數會在這裡被擋下。"""
    pf = client.get(f"/api/{nid}/powerflow").json()
    assert pf["converged"] is True
    assert pf["total_load_kw"] > 0
    assert 0.90 <= pf["min_voltage_pu"] <= 1.10
    assert pf["system_loss_kw"] >= 0
    assert pf["system_loss_kw"] < 0.1 * pf["total_load_kw"]
    assert pf["max_transformer_load_ratio_percent"] < 150


# 基準值 (2026-11-16 本機實測)。刻意修改模型後數字合理變動 → 更新這裡即可。
BASELINE = {
    # 北:2026-12-08 起 EMS 抄表抖動平滑 (原 4220.1 / 62.0 / 56.5)
    # 2026-12-08 起南北統一平台基準 = 全校合計尖峰 2023-05-30 14:00 (networks/campus.py);原北 3511.7 / 58.1 / 46.9、南 1700.2 / 20.0 / 35.0
    "north": {"total_load_kw": 3486.1, "system_loss_kw": 57.9, "max_transformer_load_ratio_percent": 40.9},
    # 南:2026-12-08 起改 EMS 電錶實測基準 (S3,全期系統尖峰 2022-09-15 19:00)
    # 南:2026-12-08 起 TR_H2 改用 H201 (H104 讀值含 MP1);原 1844.5 / 20.9 / 42.6
    "south": {"total_load_kw": 1543.6, "system_loss_kw": 19.1, "max_transformer_load_ratio_percent": 25.6},
}


def test_campus_base_timestamp(client):
    """平台基準時刻 = 全校合計尖峰:與 /api/campus/day-curve 一致;南北基準模型、meters、日曲線皆用同一時刻。"""
    from networks.campus import CAMPUS_BASE_DAY, CAMPUS_BASE_HOUR, CAMPUS_BASE_TIMESTAMP
    cd = client.get("/api/campus/day-curve").json()
    day = next(d for d in cd["days"] if d["date"] == cd["default"])
    assert (cd["default"], day["peak_hour"]) == (CAMPUS_BASE_DAY, CAMPUS_BASE_HOUR)
    total = 0.0
    for net in ("north", "south"):
        assert client.get(f"/api/{net}/assets/meters").json()["base_timestamp"] == CAMPUS_BASE_TIMESTAMP
        dash = client.get(f"/api/{net}/dashboard").json()
        f = client.get(f"/api/{net}/scenario/forecast-day").json()
        assert (f["date"], f["base_hour"]) == (CAMPUS_BASE_DAY, CAMPUS_BASE_HOUR)
        assert abs(f["snapshots"][CAMPUS_BASE_HOUR]["total_load_kw"] - dash["total_load_kw"]) < 0.5
        total += dash["total_load_kw"]
    assert abs(total - day["peak_kw"]) < 1.0


@pytest.mark.parametrize("nid", list(BASELINE))
def test_powerflow_regression(client, nid):
    """數值回歸:base 潮流結果偏離基準 >2% 即失敗,抓「沒報錯但數字悄悄變了」。"""
    pf = client.get(f"/api/{nid}/powerflow").json()
    for key, expected in BASELINE[nid].items():
        assert pf[key] == pytest.approx(expected, rel=0.02), f"{nid}.{key}: {pf[key]} vs 基準 {expected}"


def test_tree_analysis(client):
    """決策樹行事曆分析:北網可用、結構完整、決策樹優於「只分上課日」基準;南網未開放。"""
    r = client.get("/api/north/tree")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["n_days"] > 100
    assert d["tree"]["split"] and d["rules"]
    tree, base, _ = (m["r2"] for m in d["metrics"])
    assert tree > base
    assert sum(i["importance"] for i in d["importances"]) == pytest.approx(1.0, abs=1e-3)
    assert {e["event"] for e in d["effects"]} >= {"期中考週", "期末考週", "週日"}

    r = client.get("/api/north/tree", params={"target": "evening", "feeder": "VCB3", "depth": 2, "semweek": False})
    assert r.status_code == 200
    assert client.get("/api/north/tree", params={"feeder": "XX"}).status_code == 400
    assert client.get("/api/south/tree").status_code == 404


# ---------- 南電錶 單線圖 ⇄ EMS 電錶對應 ----------
def test_south_meter_mapping_consistent():
    """對應表與拓樸一致:每台變壓器恰有一組電錶、負載點名稱與 network_structure 相符。"""
    from networks.south.data.meter_map import TRAFO_LOAD, TRAFO_METERS
    from networks.south.data.network_structure import FEEDERS
    topo = {tr["name"]: tr["loads"] for v in FEEDERS.values() for s in v.get("substations", []) for tr in s["transformers"]}
    assert set(TRAFO_METERS) == set(topo) == set(TRAFO_LOAD)
    for t, loads in topo.items():
        assert loads == [TRAFO_LOAD[t]], t


def test_south_meter_conservation():
    """守恆:14 台加總 = 系統總量;E 棟 5 台 = E01;系統電錶 = H101 − H104 (原始資料)。"""
    import numpy as np
    from networks.south.data import meter_loads as ml
    from networks.south.data.meter_map import E_SUBMETERS, SYSTEM_METERS
    tf, tot = ml.trafo_frame(), ml.system_total()
    ok = tot.notna()
    assert np.allclose(tf[ok].sum(axis=1), tot[ok])
    sm = ml.smoothed_meters()
    e = tf[list(E_SUBMETERS)].sum(axis=1)
    m = sm["PM_E01"].notna() & e.notna()
    assert np.allclose(e[m], sm["PM_E01"][m])
    raw = ml.read_raw()
    assert np.allclose(raw["PM_H101"] - raw["PM_H104"], raw[SYSTEM_METERS].sum(axis=1), atol=0.6)
    # 清洗與平滑後總能量與原始相差 < 3% (守恆補值/補傳攤回不應憑空增減能量)
    assert abs(tot.sum() / raw[SYSTEM_METERS].sum().sum() - 1) < 0.03


def test_south_meter_api(client):
    r = client.get("/api/south/assets/meters")
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    assert len(j["rows"]) == 14
    assert sum(x["base_kw"] for x in j["rows"]) == pytest.approx(BASELINE["south"]["total_load_kw"], rel=0.001)
    assert client.get("/api/north/assets/meters").status_code == 200   # 北:饋線電錶對應 (見 test_north_meter_mapping)


@pytest.mark.parametrize("nid", NETWORK_IDS)
def test_day_curve(client, nid):
    r = client.get(f"/api/{nid}/scenario/forecast-day")
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    assert len(j["snapshots"]) == 24 and 0 <= j["peak_hour"] <= 23


def test_south_eui_measured(client):
    j = client.get("/api/south/eui").json()
    assert j["period"] and {b["letter"] for b in j["buildings"]} == {"E", "H1", "H2", "H6", "U", "O"}
    assert 6.0e6 < j["campus_annual_kwh"] < 7.5e6


def test_north_ems_smoothing_conserves_energy():
    """北電錶抄表抖動平滑:總能量守恆 (< 0.1%)、尖峰時刻不變、鋸齒度大幅下降。"""
    from networks.north.data.ems_loads import read_feeder_ems_all, read_feeder_ems_all_raw
    fc = [f"VCB{i}" for i in range(1, 12)]
    sm, raw = read_feeder_ems_all(), read_feeder_ems_all_raw()
    assert abs(sm[fc].sum().sum() / raw[fc].sum().sum() - 1) < 0.001
    tot = sm.set_index("dt")[fc].sum(axis=1)
    assert str(tot.idxmax()) == "2023-06-08 14:00:00"

    def rough(s):
        return ((s - (s.shift(1) + s.shift(-1)) / 2).abs().resample("D").mean() / s.resample("D").mean()).median()
    assert rough(tot) < 0.1 < rough(raw.set_index("dt")[fc].sum(axis=1))


@pytest.mark.parametrize("nid", ["north", "south"])
def test_day_curve_dates(client, nid):
    """日曲線可選日期:預設日在清單內;任選一個非預設日可算出 24 小時;清單外的日期回 400。"""
    r = client.get(f"/api/{nid}/scenario/forecast-day/dates")
    assert r.status_code == 200
    d = r.json()
    dates = [x["date"] for x in d["days"]]
    assert d["default"] in dates and len(dates) > 60
    other = dates[len(dates) // 3]
    r = client.get(f"/api/{nid}/scenario/forecast-day", params={"date": other})
    assert r.status_code == 200 and r.json()["date"] == other and len(r.json()["snapshots"]) == 24
    day = next(x for x in d["days"] if x["date"] == other)
    assert abs(max(s["total_load_kw"] for s in r.json()["snapshots"]) - day["peak_kw"]) < 2
    assert client.get(f"/api/{nid}/scenario/forecast-day", params={"date": "2019-01-01"}).status_code == 400


def test_south_h2_not_double_counted():
    """TR_H2 不得使用 H104 (讀值 ≈ H103,重複計入 MP1);H2 棟 EUI 應落在合理範圍。"""
    from networks.south.data import meter_loads as ml
    from networks.south.data.meter_map import BUILDING_METERS, SYSTEM_METERS, TRAFO_METERS
    assert "PM_H104" not in SYSTEM_METERS and "PM_H104" not in TRAFO_METERS["TR_H2"]["meters"]
    assert "PM_H104" not in BUILDING_METERS["H2"]
    q = ml.quality_report()["h201_offline"]
    assert q["live_from"].startswith("2022-09-20") and q["hours"] > 1000
    tf, sm = ml.trafo_frame(), ml.smoothed_meters()
    live = sm["PM_H201"].notna()
    assert (tf["TR_H2"][live] - sm["PM_H201"][live]).abs().max() < 1e-9
    assert ml.peak_day() not in ml.quality_report()["adjusted_days"]


def test_campus_day_curve(client):
    """全校日曲線:共同日子、預設 = 合計尖峰日 (與從哪個電網進入無關)。"""
    d = client.get("/api/campus/day-curve").json()
    days = {x["date"]: x for x in d["days"]}
    assert d["default"] in days and not days[d["default"]]["adjusted"]
    assert d["default"] == "2023-05-30" and days[d["default"]]["peak_hour"] == 14
    assert len(days) == 122


def test_north_pv_reduces_grid_purchase():
    """2023 EMS 未扣 PV:套用 PV 後饋線向台電購電應減少約 Σ PV 出力 (而非只在棟間挪移)。"""
    from networks.north.data.ems_loads import compute_ems_loads
    from networks.north.data.pv import pv_output_by_load
    ts = "2023-06-08 14:00"
    a, b = sum(compute_ems_loads(ts, 0.0).values()), sum(compute_ems_loads(ts, 0.8).values())
    pv = sum(pv_output_by_load(0.8).values())
    assert pv > 300 and abs((a - b) - pv) < 1e-6


def test_north_meter_mapping(client):
    """北電錶 饋線電錶對應:各台加總 = 平台基準;單台饋線 = 饋線實測;每條饋線各台加總 = 饋線實測。"""
    from networks.north.data.ems_loads import get_feeder_kw
    r = client.get("/api/north/assets/meters").json()
    rows = r["rows"]
    total = client.get("/api/north/dashboard").json()["total_load_kw"]
    assert abs(sum(x["base_kw"] for x in rows) - total) < 1.0
    fk = get_feeder_kw(r["base_timestamp"])
    by_vcb = {}
    for x in rows:
        by_vcb[x["vcb"]] = by_vcb.get(x["vcb"], 0.0) + x["base_kw"]
    for v, s in by_vcb.items():
        assert abs(s - fk[v]) < 0.5, v
    direct = {x["transformer"] for x in rows if x["method"] == "direct"}
    assert direct == {"TR_P", "TR_CD", "TR_J"}
    assert r["quality"]["method_counts"] == {"direct": 3, "calibrated": 8, "capacity": 26}


@pytest.mark.parametrize("nid", ["north", "south"])
def test_n1_contingency(client, nid):
    """N-1:VCB 跳脫的停電量 = 其下游變壓器負載合計;總停電 ≤ 全網;電容饋線停用不停電但無功增加;排序由重到輕。"""
    d = client.get(f"/api/{nid}/scenario/contingency").json()
    rows = d["rows"]
    assert rows and all(r["lost_kw"] <= d["base_total_kw"] + 0.1 for r in rows)
    pf = {t["transformer_id"]: t for t in client.get(f"/api/{nid}/powerflow").json()["transformer_loadings"]}
    vcb = [r for r in rows if r["kind"] == "vcb" and r["lost_kw"] > 0]
    assert vcb
    total_vcb = sum(r["lost_kw"] for r in vcb)
    assert total_vcb == pytest.approx(d["base_total_kw"], rel=0.001)   # 各 VCB 下游互斥且涵蓋全部負載
    cap = [r for r in rows if r["kind"] == "vcb" and "電容" in r["label"]]
    assert cap and cap[0]["lost_kw"] == 0 and cap[0]["grid_q_delta_kvar"] > 50
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    keys = [(rank[r["severity"]], -r["lost_kw"]) for r in rows]
    assert keys == sorted(keys)
    assert all(t in pf for r in rows for t in r["transformers"])


@pytest.mark.parametrize("nid", ["north", "south"])
def test_short_circuit(client, nid):
    """短路:電源側 I"k ≈ S"k/(√3·11.4);低壓母線皆對應變壓器;使用率 = I"k/額定;台電容量加大 → 短路電流不減。"""
    d = client.get(f"/api/{nid}/scenario/short-circuit").json()
    assert d["source_ik_ka"] == pytest.approx(250 / (3 ** 0.5 * 11.4), rel=0.01)
    hv = [r for r in d["rows"] if r["level"] == "HV"]
    lv = [r for r in d["rows"] if r["level"] == "LV"]
    assert hv and lv and all(r["transformer"] for r in lv)
    assert max(r["ikss_ka"] for r in hv) <= d["source_ik_ka"] * 1.02
    for r in d["rows"]:
        assert r["ip_ka"] > r["ikss_ka"] > 0
        assert r["usage_pct"] == pytest.approx(r["ikss_ka"] / r["rating_ka"] * 100, abs=0.1)
    big = client.get(f"/api/{nid}/scenario/short-circuit", params={"s_sc_mva": 500}).json()
    assert big["max_lv_ka"] >= d["max_lv_ka"] and big["max_hv_ka"] > d["max_hv_ka"]
    assert client.get(f"/api/{nid}/scenario/short-circuit", params={"s_sc_mva": 1}).status_code == 400


def test_whatif_der(client):
    """what-if 新增儲能/太陽能:放電使該變壓器負載與台電購電下降;太陽能大於當地負載 → 逆送;錯誤輸入回 400。"""
    def run(body):
        r = client.post("/api/north/scenario/run", json=body)
        assert r.status_code == 200, r.text[:200]
        s = r.json()["scenario"]
        return s, {t["transformer_id"]: t for t in s["transformer_loadings"]}
    s0, t0 = run({})
    s1, t1 = run({"ders": [{"kind": "ess", "transformer_id": "TR_P", "p_kw": 100}]})
    assert t1["TR_P"]["load_ratio_percent"] < t0["TR_P"]["load_ratio_percent"]
    assert s0["grid_import_kw"] - s1["grid_import_kw"] == pytest.approx(100, abs=3)
    assert s1["der_generation_kw"] == pytest.approx(s0["der_generation_kw"] + 100, abs=0.2)
    s2, t2 = run({"ders": [{"kind": "pv", "transformer_id": "TR_P", "p_kw": 500}]})
    assert t2["TR_P"]["power_kw"] < 0                       # 逆送
    s3, _ = run({"ders": [{"kind": "ess", "transformer_id": "TR_P", "p_kw": -100}]})
    assert s3["grid_import_kw"] > s0["grid_import_kw"]      # 充電 = 多買電
    assert client.post("/api/north/scenario/run", json={"ders": [{"kind": "pv", "transformer_id": "XX", "p_kw": 10}]}).status_code == 400
    assert client.post("/api/north/scenario/run", json={"ders": [{"kind": "pv", "transformer_id": "TR_P", "p_kw": -5}]}).status_code == 400


@pytest.mark.parametrize("nid,tr", [("north", "TR_P"), ("south", "TR_O")])
def test_whatif_der_status_ok(client, nid, tr):
    """加入分散式電源後不得誤判為未供電 (供電量需計入太陽能/儲能出力)。"""
    for d in ({"kind": "pv", "transformer_id": tr, "p_kw": 100}, {"kind": "ess", "transformer_id": tr, "p_kw": -50}):
        s = client.post(f"/api/{nid}/scenario/run", json={"ders": [d]}).json()["scenario"]
        assert s["status"] == "OK" and s["converged"] is True, (nid, d, s["status"])


def test_north_asset_register():
    """北電錶設備主檔 (networks/north/assets/*.csv):一致性檢查通過,且故意弄錯時會被擋下。"""
    import copy
    import pytest
    from networks.north.data import assets as A
    t = A.tables()                                   # 載入即執行 validate
    assert len(t["transformers"]) == 39 and len(t["loads"]) == 40
    assert sum(int(r["capacity_kva"]) for r in t["transformers"] if r["status"] != "disabled") == 22000
    bad_cases = [
        ("loads", 0, "transformer", "TR_NOT_EXIST"),   # 參照不存在的變壓器
        ("loads", 0, "pf", "1.2"),                     # 功因超出 0–1
        ("transformers", 1, "name", t["transformers"][0]["name"]),   # 名稱重複
        ("ders", 0, "lv_bus", "WRONG_LV_BUS"),         # 微電網 lv_bus 與變壓器不符
    ]
    for table, i, col, val in bad_cases:
        bad = copy.deepcopy(t)
        bad[table][i][col] = val
        with pytest.raises(A.AssetError):
            A.validate(bad)


def test_south_asset_register():
    """南電錶設備主檔 + 電錶對應 (networks/south/assets/*.csv):檢查通過,故意填錯會被擋下。"""
    import copy
    import pytest
    from networks.south.data import assets as A
    t = A.tables()
    meters, tm = A.meter_tables()
    assert len(t["transformers"]) == 14 and len(meters) == 17 and len(tm) == 14
    assert sum(int(r["capacity_kva"]) for r in t["transformers"]) == 11000
    for table, i, col, val in [("loads", 0, "transformer", "TR_NOT_EXIST"), ("loads", 0, "pf", "0")]:
        bad = copy.deepcopy(t)
        bad[table][i][col] = val
        with pytest.raises(A.AssetError):
            A.validate(bad)
    for which, i, col, val in [("tm", 0, "meters", "PM_NOPE"), ("tm", 0, "method", "guess"),
                               ("meters", 0, "role", "maybe"), ("tm", 1, "transformer", tm[0]["transformer"])]:
        m2, tm2 = copy.deepcopy(meters), copy.deepcopy(tm)
        (tm2 if which == "tm" else m2)[i][col] = val
        with pytest.raises(A.AssetError):
            A.validate_meters(t, m2, tm2)


def test_assumptions_config(client):
    """平台參數集中於 config/assumptions.toml:前端 JSON 已同步、程式引用的每個 key 都存在、API 可取。"""
    import re
    from pathlib import Path
    from tools.build_assumptions import OUT, render
    from webapi.assumptions import load
    assert OUT.read_text(encoding="utf-8") == render(), "前端 JSON 過時:請執行 python -m tools.build_assumptions"
    keys = set(load())
    root = Path(__file__).resolve().parents[1]
    used = set()
    for p in [*root.glob("webapi/**/*.py"), *root.glob("webui/src/**/*.ts*")]:
        used |= set(re.findall(r'\b(?:assume|_v)\("([a-z0-9_]+)"\)', p.read_text(encoding="utf-8")))
    assert used and used <= keys, f"程式引用了不存在的參數:{sorted(used - keys)}"
    w = sum(load()[k]["value"] for k in ("replace_weight_age", "replace_weight_load", "replace_weight_temp", "replace_weight_eff"))
    assert abs(w - 1.0) < 1e-9
    api = client.get("/api/assumptions").json()
    assert {a["key"] for a in api} == keys


def test_measurements_long_format(client):
    """量測長格式:旗標與規則重算一致、可無損還原寬表、錯誤資料會被擋下、品質 API 可取。"""
    import io
    import pandas as pd
    import pytest
    from networks import measurements as M
    from networks.north.data import ems_loads as n
    from networks.south.data import meter_loads as s
    for path, meters_csv, tc in ((n.EMS_CSV, n.METERS_CSV, "dt"), (s.METERS_CSV, s.METER_LIST, "t")):
        meters = M.read_meters(meters_csv)
        long = M.read_long(path, meters)
        wide = M.to_wide(long, tc, meters)
        text = wide.astype(object).where(wide.notna(), "")
        text[tc] = long["time"].drop_duplicates().to_numpy()
        # 品質旗標必須與規則重算結果一致 (不可手改旗標)
        assert (M.to_long(text.astype(str), tc, meters)["quality"].to_numpy() == long["quality"].to_numpy()).all()
    nm = M.read_meters(n.METERS_CSV)
    from networks.north.data import assets as north_assets
    vcbs = [r["vcb"] for r in north_assets.tables()["feeders"]]
    assert [m["feeder"] for m in nm if m["role"] != "total"] == vcbs   # 北電錶清單與饋線主檔一致
    q = client.get("/api/measurements/quality").json()
    assert q["north"]["hours"] == 2928 and q["north"]["flags"]["ok"] == 2928 * 13
    sf = q["south"]["flags"]
    assert q["south"]["events"] == {"outage": 161, "catchup": 5}
    assert q["south"]["hours"] == 10224 and sf["outage"] == 161 * 15 and sf["catchup"] == 5 * 15 and sf["negative"] == 26
    meters = M.read_meters(s.METER_LIST)
    good = pd.read_csv(s.METERS_CSV, dtype=str, keep_default_na=False).head(17 * 3)
    for bad in (good.assign(quality=good["quality"].where(good.index != 0, "bogus")),
                good.assign(meter_id=good["meter_id"].where(good.index != 0, "PM_X99")),
                good.drop(index=5),
                pd.concat([good, good.head(1)])):
        f = io.StringIO(bad.to_csv(index=False))
        with pytest.raises(M.MeasurementError):
            M.read_long(f, meters)
