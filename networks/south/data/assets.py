"""南電錶設備主檔:networks/south/assets/*.csv (共用載入器見 networks/asset_register.py)。

除共用的設備表外,南電錶另有電錶對應表:
  meters.csv        — EMS 電錶 (code / role / system_total / note);列順序 = Excel 欄位檢查順序
  trafo_meters.csv  — 變壓器 → 電錶與計算方式 (direct / split / scaled / fallback);note 的 {share} 由拆分比例代入
  buildings.csv 的 meters 欄 — 各棟實測 EUI 所用電錶 (分號分隔)
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from networks.asset_register import AssetError, AssetRegister, read_csv, validate  # noqa: F401

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets"
REGISTER = AssetRegister(ASSET_DIR)
tables = REGISTER.tables
feeders = REGISTER.feeders
building_loads = REGISTER.building_loads
load_building = REGISTER.load_building
building_area = REGISTER.building_area

ROLES = {"virtual", "total", "trafo", "sub", "empty", "invalid"}
METHODS = {"direct", "split", "scaled", "fallback"}


def _split(s: str) -> list[str]:
    return [x.strip() for x in s.split(";") if x.strip()]


def validate_meters(t: dict, meters: list[dict], tm: list[dict]) -> None:
    """電錶對應一致性:電錶代碼不重複、角色合法、每台變壓器恰有一列對應、參照的電錶都存在。"""
    codes = [r["code"] for r in meters]
    if len(codes) != len(set(codes)):
        raise AssetError("meters: code 重複")
    for r in meters:
        if r["role"] not in ROLES:
            raise AssetError(f"meters: {r['code']} role={r['role']} 不合法 ({'/'.join(sorted(ROLES))})")
    trs = [r["name"] for r in t["transformers"]]
    mapped = [r["transformer"] for r in tm]
    if sorted(mapped) != sorted(trs):
        raise AssetError(f"trafo_meters: 變壓器需各一列;缺 {sorted(set(trs) - set(mapped))}、多 {sorted(set(mapped) - set(trs))}")
    for r in tm:
        if r["method"] not in METHODS:
            raise AssetError(f"trafo_meters: {r['transformer']} method={r['method']} 不合法")
        for m in _split(r["meters"]):
            if m not in codes:
                raise AssetError(f"trafo_meters: {r['transformer']} 的電錶 {m} 不在 meters.csv")
    for r in t["buildings"]:
        for m in _split(r.get("meters", "")):
            if m not in codes:
                raise AssetError(f"buildings: {r['building']} 的電錶 {m} 不在 meters.csv")


@lru_cache(maxsize=1)
def meter_tables() -> tuple[list[dict], list[dict]]:
    meters, tm = read_csv(ASSET_DIR / "meters.csv"), read_csv(ASSET_DIR / "trafo_meters.csv")
    validate_meters(tables(), meters, tm)
    return meters, tm


def meter_map() -> dict:
    """組回 meter_map.py 的常數 (EXPECTED_METERS / METER_ROLE / SYSTEM_METERS / TRAFO_METERS / TRAFO_LOAD /
    H6_SPLIT / E_SUBMETERS / BUILDING_METERS)。"""
    meters, tm = meter_tables()
    trafo_load = {r["transformer"]: r["name"] for r in tables()["loads"]}
    p_kw = {r["name"]: building_loads()[r["name"]]["p_kw"] for r in tables()["loads"]}
    split = {r["transformer"]: p_kw[trafo_load[r["transformer"]]] for r in tm if r["method"] == "split"}
    wsum = sum(split.values())
    trafo_meters = {}
    for r in tm:
        note = r["note"]
        if "{share}" in note:
            note = note.replace("{share}", f"{split[r['transformer']] / wsum:.1%}")
        trafo_meters[r["transformer"]] = {"meters": _split(r["meters"]), "method": r["method"], "note": note}
    return {
        "EXPECTED_METERS": [r["code"] for r in meters],
        "METER_ROLE": {r["code"]: r["role"] for r in meters},
        "SYSTEM_METERS": [r["code"] for r in meters if r["system_total"] == "Y"],
        "TRAFO_METERS": trafo_meters,
        "TRAFO_LOAD": trafo_load,
        "H6_SPLIT": split,
        "E_SUBMETERS": {r["transformer"]: _split(r["meters"])[0] for r in tm if r["method"] == "scaled"},
        "BUILDING_METERS": {r["building"]: _split(r["meters"]) for r in tables()["buildings"] if r.get("meters")},
    }
