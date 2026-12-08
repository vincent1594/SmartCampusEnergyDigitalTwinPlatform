"""設備主檔載入器 (南北共用):networks/<north|south>/assets/*.csv → 建模用的 Python 結構。

設備資料 (饋線、變電站/電纜、變壓器、負載、電容、建物、微電網) 存於 CSV,可用 Excel 直接編輯;
AssetRegister 把它們組回原本的 FEEDERS / DEFAULT_BUILDING_LOADS / BUILDING_AREA / LOAD_BUILDING / MICROGRID_SITES,
建模程式 (network_builder 等) 不需改動。欄位定義見 networks/<north|south>/assets/README.md。
選用表 (capacitors / shunt_feeders / ders) 與選用欄 (length_unknown、lv_cable_note、r/x…) 不存在時視為空白。

規則:
- 同一張表內的「列順序」即建模順序 (影響 pandapower 元件編號,不影響計算結果)。
- 空白欄 = 無此屬性 (例:無 cable 欄 → 該站無獨立電纜)。
- 電纜長度 = cable_length_m × length_factor (factor 空白 = 1,不相乘)。
- 數字欄:無小數點寫整數 (192),有小數點寫浮點 (114.0),讀回型別與原始定義一致。
"""
from __future__ import annotations

import csv
from pathlib import Path

TABLES = ("feeders", "substations", "transformers", "loads", "capacitors", "shunt_feeders", "buildings", "ders")
OPTIONAL = {"capacitors", "shunt_feeders", "ders"}


class AssetError(ValueError):
    """設備主檔內容不一致 (重複 ID、參照不存在、數值不合理)。"""


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:   # utf-8-sig:相容 Excel 存檔的 BOM
        return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def num(s: str):
    """'192' → 192、'114.0' → 114.0、'' → None。"""
    if s == "":
        return None
    return float(s) if any(c in s for c in ".eE") else int(s)


def _length(r: dict) -> float | int:
    L, k = num(r["cable_length_m"]), num(r.get("length_factor", ""))
    return L if k is None else L * k


def _unique(rows: list[dict], key: str, table: str) -> None:
    seen: set[str] = set()
    for r in rows:
        if not r[key]:
            raise AssetError(f"{table}: {key} 不可空白")
        if r[key] in seen:
            raise AssetError(f"{table}: {key}={r[key]} 重複")
        seen.add(r[key])


def read_tables(asset_dir: Path) -> dict[str, list[dict[str, str]]]:
    t = {}
    for n in TABLES:
        p = asset_dir / f"{n}.csv"
        t[n] = read_csv(p) if (p.exists() or n not in OPTIONAL) else []
    return t


def validate(t: dict[str, list[dict[str, str]]]) -> None:
    """一致性檢查 (載入時與 CI 皆執行)。有誤即拋 AssetError,訊息指出哪張表哪一列。"""
    for table, key in (("feeders", "vcb"), ("substations", "bus"), ("transformers", "name"), ("loads", "name"),
                       ("capacitors", "name"), ("buildings", "building"), ("ders", "name")):
        _unique(t[table], key, table)
    vcbs = {r["vcb"] for r in t["feeders"]}
    buses = {r["bus"] for r in t["substations"]}
    trs = {r["name"]: r for r in t["transformers"]}
    blds = {r["building"] for r in t["buildings"]}
    for r in t["substations"]:
        if r["vcb"] not in vcbs:
            raise AssetError(f"substations: {r['bus']} 的 vcb={r['vcb']} 不在 feeders")
        if r.get("parent_bus") and r["parent_bus"] not in buses:
            raise AssetError(f"substations: {r['bus']} 的 parent_bus={r['parent_bus']} 不存在")
    lv = set()
    for r in t["transformers"]:
        if r["bus"] not in buses:
            raise AssetError(f"transformers: {r['name']} 的 bus={r['bus']} 不在 substations")
        if (num(r["capacity_kva"]) or 0) <= 0:
            raise AssetError(f"transformers: {r['name']} 容量需 > 0")
        if r.get("status") != "disabled":
            if not r["lv_bus"] or not r["voltage_hv_kv"] or not r["voltage_lv_kv"]:
                raise AssetError(f"transformers: {r['name']} 在線變壓器需有 lv_bus / 一次 / 二次電壓")
            if r["lv_bus"] in lv:
                raise AssetError(f"transformers: lv_bus={r['lv_bus']} 重複")
            lv.add(r["lv_bus"])
    for r in t["loads"]:
        tr = trs.get(r["transformer"])
        if tr is None or tr.get("status") == "disabled":
            raise AssetError(f"loads: {r['name']} 的 transformer={r['transformer']} 不存在或停用")
        if not 0 < float(r["pf"]) <= 1:
            raise AssetError(f"loads: {r['name']} 功因需介於 0–1")
        if float(r["p_kw"]) < 0:
            raise AssetError(f"loads: {r['name']} p_kw 不可為負")
        if r["building"] not in blds:
            raise AssetError(f"loads: {r['name']} 的 building={r['building']} 不在 buildings")
    for r in t["capacitors"]:
        if r["transformer"] not in trs:
            raise AssetError(f"capacitors: {r['name']} 的 transformer={r['transformer']} 不存在")
    for r in t["ders"]:
        tr = trs.get(r["transformer"])
        if tr is None or tr["lv_bus"] != r["lv_bus"]:
            raise AssetError(f"ders: {r['name']} 的 lv_bus={r['lv_bus']} 與變壓器 {r['transformer']} 不符")
        if r["kind"] not in ("pv", "ess", "gen"):
            raise AssetError(f"ders: {r['name']} kind 需為 pv / ess / gen")


def feeders(t: dict) -> dict:
    """FEEDERS:{VCB: {name, bus_id, [cable_to_bus], substations | shunt_feeder}}。"""
    loads_by_tr: dict[str, list[str]] = {}
    for r in t["loads"]:
        loads_by_tr.setdefault(r["transformer"], []).append(r["name"])
    caps_by_tr: dict[str, list[dict]] = {}
    for r in t["capacitors"]:
        caps_by_tr.setdefault(r["transformer"], []).append({"name": r["name"], "rating": num(r["rating_kvar"])})
    shunts = {r["vcb"]: r for r in t["shunt_feeders"]}

    out: dict = {}
    for f in t["feeders"]:
        v: dict = {"name": f["name"], "bus_id": f["bus_id"]}
        if f.get("cable_length_m"):
            c: dict = {"cross_section": num(f["cable_mm2"]), "length": _length(f)}
            if f.get("length_unknown") == "Y":
                c["length_unknown"] = True
            if f.get("r_ohm_per_km"):
                c["resistance"], c["reactance"] = num(f["r_ohm_per_km"]), num(f["x_ohm_per_km"])
            v["cable_to_bus"] = c
        if f["kind"] == "shunt":
            s = shunts[f["vcb"]]
            sf: dict = {"bus": s["bus"], "bus_vn_kv": num(s["bus_vn_kv"])}
            if s.get("cable_length_m"):   # 南 VCB5 無進線電纜 (直接耦合)
                cable = {"cross_section": num(s["cable_mm2"]), "quantity": num(s["cable_quantity"]),
                         "resistance": num(s["r_ohm_per_km"]), "reactance": num(s["x_ohm_per_km"]),
                         "length": num(s["cable_length_m"])}
                if s.get("length_unknown") == "Y":
                    cable["length_unknown"] = True
                sf["cable"] = cable
            sf["capacitor"] = {"name": s["capacitor"], "rating": num(s["rating_kvar"]), "rated_kv": num(s["rated_kv"])}
            v["shunt_feeder"] = sf
        else:
            subs = []
            for sr in (r for r in t["substations"] if r["vcb"] == f["vcb"]):
                sub: dict = {"bus": sr["bus"]}
                if sr.get("parent_bus"):
                    sub["parent_bus"] = sr["parent_bus"]
                if sr.get("cable_length_m"):
                    sub["cable"] = {"cross_section": num(sr["cable_mm2"]), "length": _length(sr)}
                trs = []
                for tr in (r for r in t["transformers"] if r["bus"] == sr["bus"]):
                    d: dict = {"name": tr["name"], "capacity": num(tr["capacity_kva"])}
                    for k_csv, k in (("voltage_hv_kv", "voltage_hv"), ("voltage_lv_kv", "voltage_lv"), ("lv_bus", "lv_bus"),
                                     ("type", "type"), ("status", "status"), ("reason", "reason")):
                        if tr.get(k_csv):
                            d[k] = num(tr[k_csv]) if k.startswith("voltage") else tr[k_csv]
                    if tr["name"] in loads_by_tr:
                        d["loads"] = loads_by_tr[tr["name"]]
                    if tr["name"] in caps_by_tr:
                        d["capacitors"] = caps_by_tr[tr["name"]]
                    if tr.get("lv_cable_note"):
                        d["lv_cable_note"] = tr["lv_cable_note"]
                    trs.append(d)
                sub["transformers"] = trs
                subs.append(sub)
            v["substations"] = subs
        out[f["vcb"]] = v
    return out


def building_loads(t: dict) -> dict:
    """DEFAULT_BUILDING_LOADS:{負載點: {p_kw, pf}}。"""
    return {r["name"]: {"p_kw": num(r["p_kw"]), "pf": num(r["pf"])} for r in t["loads"]}


def load_building(t: dict) -> dict:
    """LOAD_BUILDING:{負載點: 棟別}。"""
    return {r["name"]: r["building"] for r in t["loads"]}


def building_area(t: dict) -> dict:
    """BUILDING_AREA:{棟別: 樓地板面積 m²}。"""
    return {r["building"]: num(r["floor_area_m2"]) for r in t["buildings"]}


def microgrid_sites(t: dict) -> list[dict]:
    """MICROGRID_SITES:依 site 分組 (順序 = 首次出現)。"""
    sites: dict[str, dict] = {}
    for r in t["ders"]:
        s = sites.setdefault(r["site"], {"site": r["site"], "building": r["building"], "transformer": r["transformer"],
                                         "lv_bus": r["lv_bus"], "devices": []})
        d: dict = {"name": r["name"], "kind": r["kind"], "rating_kw": num(r["rating_kw"])}
        if r["kwp"]:
            d["kwp"] = num(r["kwp"])
        if r["energy_kwh"]:
            d["energy_kwh"] = num(r["energy_kwh"])
        d["interface"], d["note"] = r["interface"], r["note"]
        s["devices"].append(d)
    return list(sites.values())


class AssetRegister:
    """某電網的設備主檔 (asset_dir 下的 CSV)。tables() 載入並驗證一次後快取。"""

    def __init__(self, asset_dir: Path):
        self.asset_dir = Path(asset_dir)
        self._t: dict | None = None

    def tables(self) -> dict[str, list[dict[str, str]]]:
        if self._t is None:
            t = read_tables(self.asset_dir)
            validate(t)
            self._t = t
        return self._t

    def feeders(self) -> dict:
        return feeders(self.tables())

    def building_loads(self) -> dict:
        return building_loads(self.tables())

    def load_building(self) -> dict:
        return load_building(self.tables())

    def building_area(self) -> dict:
        return building_area(self.tables())

    def microgrid_sites(self) -> list[dict]:
        return microgrid_sites(self.tables())
