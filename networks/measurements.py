"""EMS 逐時量測 — 長格式資料檔 (南北共用)
=========================================

檔案:networks/{north,south}/dataset/readings_hourly.csv,每列一筆讀值:

    time,meter_id,kw,quality
    2023-03-01 00:00,VCB1,22.3,ok

- time      逐時時間 (該小時讀值;逐時 kWh 數值上等於該小時平均 kW)
- meter_id  電錶代碼,須存在於該網路 assets/meters.csv
- kw        原始讀值,原樣保存 (未清洗、未平滑;空白 = EMS 該格無值)
- quality   品質旗標 (由 flag_quality() 依下列規則自動判定,只標示、不改值):
    ok          正常
    missing     空白讀值
    negative    負值 (電錶不應為負)
    outage      同一小時所有實體電錶同時為 0 (EMS 斷線)
    catchup     斷線後第一筆,系統總量 > 斷線前 24 小時平均 × 2.5 → 補傳的累積值 (非單小時用量)
    outlier     > 該表 99.5 百分位 × 3 (單表跳值)
    stuck_zero  非斷線期間連續為 0 超過 24 小時 (電錶未上線 / 離線);空表與電容饋線不檢查

清洗 (補傳攤回、內插、平滑等) 仍由各網路的讀取模組依其既有規則處理 (北 ems_loads、南 meter_loads),
旗標僅供資料品質揭露與日後匯入資料庫;read_wide() 還原的寬表與改版前的寬表 CSV 逐值、逐型別相同。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from networks.asset_register import read_csv

FLAGS = ("ok", "missing", "negative", "outage", "catchup", "outlier", "stuck_zero")
NON_PHYSICAL_ROLES = {"virtual", "empty", "shunt"}   # 不參與斷線 / 離群判定 (虛擬總表、空表、電容饋線)
NO_ZERO_CHECK_ROLES = {"empty", "shunt"}             # 本來就為 0,不檢查長時間為 0
OUTLIER_QUANTILE, OUTLIER_FACTOR = 0.995, 3.0
STUCK_ZERO_RUN_H = 24
CATCHUP_FACTOR = 2.5
TIME_FORMAT = "%Y-%m-%d %H:%M"
COLUMNS = ["time", "meter_id", "kw", "quality"]


class MeasurementError(ValueError):
    pass


def read_meters(path: Path) -> list[dict]:
    """assets/meters.csv → [{code, role, ...}];列順序 = 寬表欄位順序。"""
    rows = read_csv(path)
    codes = [r["code"] for r in rows]
    if len(set(codes)) != len(codes):
        raise MeasurementError(f"{path.name}: 電錶代碼重複")
    return rows


def flag_quality(wide: pd.DataFrame, meters: list[dict]) -> pd.DataFrame:
    """寬表 (index=時間, columns=電錶, 數值) → 同形狀的品質旗標表。"""
    meters_by_code = {m["code"]: m for m in meters}
    role = {m["code"]: m["role"] for m in meters}
    d = wide.astype(float)
    q = pd.DataFrame("ok", index=d.index, columns=d.columns)
    phys = [c for c in d.columns if role.get(c) not in NON_PHYSICAL_ROLES]
    outage = (d[phys].fillna(0) == 0).all(axis=1)

    for c in d.columns:
        x = d[c]
        if role.get(c) not in NO_ZERO_CHECK_ROLES:
            zero = (x == 0) & ~outage
            run = (zero != zero.shift()).cumsum()
            q.loc[zero & (zero.groupby(run).transform("size") > STUCK_ZERO_RUN_H), c] = "stuck_zero"
        if c in phys:
            q.loc[x > x.quantile(OUTLIER_QUANTILE) * OUTLIER_FACTOR, c] = "outlier"
    q.loc[outage, phys] = "outage"
    # 補傳:斷線結束後第一筆,系統總量 (system_total=Y 的表;無則 role=total) 遠高於斷線前 24h 平均
    sys_m = [c for c in d.columns if meters_by_code[c].get("system_total") == "Y"] or             [c for c in d.columns if role.get(c) == "total"]
    tot = d[sys_m].sum(axis=1)
    ends = np.flatnonzero(outage.to_numpy()[:-1] & ~outage.to_numpy()[1:]) + 1
    starts = np.flatnonzero(~outage.to_numpy()[:-1] & outage.to_numpy()[1:]) + 1
    for j in ends:
        i = starts[starts < j].max() if (starts < j).any() else 0
        before = tot.iloc[max(0, i - 24):i]
        if i > 0 and before.mean() > 0 and tot.iloc[j] > CATCHUP_FACTOR * before.mean():
            q.iloc[j, [d.columns.get_loc(c) for c in phys]] = "catchup"
    q[d < 0] = "negative"
    q[d.isna()] = "missing"
    return q


def to_long(wide_text: pd.DataFrame, time_col: str, meters: list[dict]) -> pd.DataFrame:
    """寬表 (全部欄位為原始文字) → 長格式 (kw 保留原始文字,quality 自動判定)。"""
    codes = [m["code"] for m in meters]
    if list(wide_text.columns[1:]) != codes:
        raise MeasurementError(f"寬表電錶欄位與 meters.csv 不符:{list(wide_text.columns[1:])} vs {codes}")
    t = pd.to_datetime(wide_text[time_col])
    numeric = wide_text[codes].apply(pd.to_numeric).set_index(t)
    q = flag_quality(numeric, meters)
    n = len(wide_text)
    return pd.DataFrame({
        "time": np.repeat(t.dt.strftime(TIME_FORMAT).to_numpy(), len(codes)),
        "meter_id": np.tile(codes, n),
        "kw": wide_text[codes].to_numpy().reshape(-1),
        "quality": q.to_numpy().reshape(-1),
    })[COLUMNS]


def write_long(long: pd.DataFrame, path: Path) -> None:
    long.to_csv(path, index=False, lineterminator="\n", encoding="utf-8")


def read_long(path: Path, meters: list[dict]) -> pd.DataFrame:
    """讀長格式檔 (全部欄位為文字) 並驗證:電錶代碼存在、時間×電錶不重複且完整、旗標合法。"""
    name = getattr(path, "name", "量測檔")
    long = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(long.columns) != COLUMNS:
        raise MeasurementError(f"{name}: 欄位需為 {COLUMNS},實際 {list(long.columns)}")
    codes = [m["code"] for m in meters]
    unknown = sorted(set(long["meter_id"]) - set(codes))
    if unknown:
        raise MeasurementError(f"{name}: 未登錄於 meters.csv 的電錶 {unknown}")
    bad = sorted(set(long["quality"]) - set(FLAGS))
    if bad:
        raise MeasurementError(f"{name}: 不合法的品質旗標 {bad} (允許 {FLAGS})")
    if long.duplicated(["time", "meter_id"]).any():
        raise MeasurementError(f"{name}: 同一時間同一電錶重複")
    counts = long.groupby("time")["meter_id"].size()
    if (counts != len(codes)).any():
        raise MeasurementError(f"{name}: {counts.ne(len(codes)).sum()} 個小時電錶筆數不足 {len(codes)}")
    return long


def to_wide(long: pd.DataFrame, time_col: str, meters: list[dict]) -> pd.DataFrame:
    """長格式 → 寬表 (欄 = time_col + meters.csv 順序);數值型別比照 pandas 讀寬表 CSV 的推斷 (整數欄為 int)。"""
    codes = [m["code"] for m in meters]
    w = long.pivot(index="time", columns="meter_id", values="kw")[codes]
    w = w.replace("", np.nan).apply(pd.to_numeric)
    w.index = pd.to_datetime(w.index)
    w = w.sort_index().rename_axis(time_col).reset_index()
    w.columns.name = None
    return w


def read_wide(path: Path, time_col: str, meters: list[dict]) -> pd.DataFrame:
    return to_wide(read_long(path, meters), time_col, meters)


def quality_summary(long: pd.DataFrame, meters: list[dict]) -> dict:
    """驗證中心用:期間、筆數、各旗標筆數,與各電錶非 ok 筆數 (只列有問題者)。"""
    role = {m["code"]: m["role"] for m in meters}
    note = {m["code"]: m.get("note", "") for m in meters}
    tot = long["quality"].value_counts()
    per = long[long["quality"] != "ok"].groupby(["meter_id", "quality"]).size()
    hours = long["time"].nunique()
    issues = []
    for code in [m["code"] for m in meters]:
        if code in per.index.get_level_values(0):
            f = {k: int(v) for k, v in per[code].items()}
            issues.append({"meter_id": code, "role": role[code], "note": note[code], "flags": f,
                           "ok_pct": round(100 * (1 - sum(f.values()) / hours), 1)})
    times = pd.to_datetime(long["time"])
    span = int((times.max() - times.min()) / pd.Timedelta(hours=1)) + 1
    return {
        "start": str(times.min()), "end": str(times.max()), "hours": hours, "gap_hours": span - hours,
        "meters": len(meters), "readings": len(long),
        "flags": {k: int(tot.get(k, 0)) for k in FLAGS},
        "ok_pct": round(100 * float(tot.get("ok", 0)) / len(long), 2),
        # 整小時事件:斷線小時數、補傳次數 (以時間計,不重複算各電錶)
        "events": {f: int(long.loc[long["quality"] == f, "time"].nunique()) for f in ("outage", "catchup")},
        "issues": issues,
    }
