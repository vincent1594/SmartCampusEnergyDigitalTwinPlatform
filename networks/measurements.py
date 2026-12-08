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
    """讀長格式檔 (全部欄位為文字) 並驗證:電錶代碼存在、旗標合法、每小時恰好每支電錶一筆。
    回傳依 (time, meters.csv 順序) 排好的長表。

    ※ 刻意不用 pivot / groupby / duplicated 等雜湊運算處理文字欄:Python 3.14 + numpy 1.26 下其結果錯誤
      (Render 曾因此把不同時間併成同一列);改以 Python 排序 + 固定形狀 reshape,結果不依賴套件版本。"""
    name = getattr(path, "name", "量測檔")
    long = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(long.columns) != COLUMNS:
        raise MeasurementError(f"{name}: 欄位需為 {COLUMNS},實際 {list(long.columns)}")
    codes = [m["code"] for m in meters]
    pos = {c: i for i, c in enumerate(codes)}
    time, mid, qual = long["time"].tolist(), long["meter_id"].tolist(), long["quality"].tolist()
    unknown = sorted({m for m in mid if m not in pos})
    if unknown:
        raise MeasurementError(f"{name}: 未登錄於 meters.csv 的電錶 {unknown}")
    bad = sorted({q for q in qual if q not in FLAGS})
    if bad:
        raise MeasurementError(f"{name}: 不合法的品質旗標 {bad} (允許 {FLAGS})")
    order = sorted(range(len(time)), key=lambda k: (time[k], pos[mid[k]]))   # 時間字串固定格式 → 字典序 = 時間序
    long = long.iloc[order].reset_index(drop=True)
    n = len(codes)
    if len(long) % n:
        raise MeasurementError(f"{name}: 筆數 {len(long)} 不是電錶數 {n} 的整數倍 (有小時缺表或重複)")
    t = np.array(long["time"].tolist(), dtype=object).reshape(-1, n)
    m = np.array(long["meter_id"].tolist(), dtype=object).reshape(-1, n)
    if not (m == np.array(codes, dtype=object)).all() or not (t == t[:, :1]).all():
        raise MeasurementError(f"{name}: 同一時間同一電錶重複,或某些小時電錶不齊")
    return long


def _grid(long: pd.DataFrame, col: str, n: int) -> np.ndarray:
    """read_long 排好的長表某欄 → (小時數 × 電錶數) 陣列。"""
    return np.array(long[col].tolist(), dtype=object).reshape(-1, n)


def to_wide(long: pd.DataFrame, time_col: str, meters: list[dict]) -> pd.DataFrame:
    """長格式 (read_long 排序後) → 寬表 (欄 = time_col + meters.csv 順序);
    數值型別比照 pandas 讀寬表 CSV 的推斷 (整數欄為 int)。"""
    codes = [m["code"] for m in meters]
    kw = pd.DataFrame(_grid(long, "kw", len(codes)), columns=codes)
    w = kw.apply(lambda c: pd.to_numeric(c.where(c != "", np.nan)))
    w.insert(0, time_col, pd.to_datetime(long["time"].tolist()[::len(codes)], format=TIME_FORMAT))
    return w


def read_wide(path: Path, time_col: str, meters: list[dict]) -> pd.DataFrame:
    return to_wide(read_long(path, meters), time_col, meters)


def quality_summary(long: pd.DataFrame, meters: list[dict]) -> dict:
    """驗證中心用 (long 需為 read_long 的結果):期間、筆數、各旗標筆數,與各電錶非 ok 筆數 (只列有問題者)。"""
    codes = [m["code"] for m in meters]
    q = _grid(long, "quality", len(codes))
    hours = q.shape[0]
    issues = []
    for j, mt in enumerate(meters):
        f = {k: int((q[:, j] == k).sum()) for k in FLAGS if k != "ok"}
        f = {k: v for k, v in f.items() if v}
        if f:
            issues.append({"meter_id": mt["code"], "role": mt["role"], "note": mt.get("note", ""), "flags": f,
                           "ok_pct": round(100 * (1 - sum(f.values()) / hours), 1)})
    times = pd.to_datetime(long["time"].tolist()[::len(codes)], format=TIME_FORMAT)
    span = int((times.max() - times.min()) / pd.Timedelta(hours=1)) + 1
    counts = {k: int((q == k).sum()) for k in FLAGS}
    return {
        "start": str(times.min()), "end": str(times.max()), "hours": hours, "gap_hours": span - hours,
        "meters": len(meters), "readings": int(q.size),
        "flags": counts,
        "ok_pct": round(100 * counts["ok"] / q.size, 2),
        # 整小時事件:斷線小時數、補傳次數 (以時間計,不重複算各電錶)
        "events": {f: int((q == f).any(axis=1).sum()) for f in ("outage", "catchup")},
        "issues": issues,
    }
