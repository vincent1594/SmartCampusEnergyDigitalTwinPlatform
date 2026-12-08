"""
南電錶 — EMS 逐時電錶資料:讀取、清洗、對應到變壓器負載點
=========================================================

資料: networks/south/dataset/*.xlsx (每檔兩個月,首欄「日期時間」,其後 17 支電錶逐時 kWh;
逐時 kWh 數值上等於該小時平均 kW)。對應規則見 meter_map.py。

清洗規則 (逐項記錄於 quality_report(),不做無紀錄的修改):
  1. 斷線:全部實體電錶同時為 0 的連續時段。
     a. 斷線後第一筆 > 2.5 × 斷線前 24h 平均 → 「補傳累積值」,平均攤回斷線時段 + 該筆 (總量守恆)。
     b. 短斷線 (≤ 2h) 且無補傳 → 「能量已含在鄰近讀值」(見下方證據):補出曲線形狀後,
        將該區段 (相鄰短斷線合併、前後各延 3h) 等比例縮放回原始總能量 (總量守恆、不重複計算)。
     c. 長斷線且無補傳 → 資料遺失,設為缺值。
  2. 負值 → 缺值 (電錶不應為負)。
  3. 單表離群:> 該表 99.5 百分位 × 3 → 缺值 (非斷線造成的跳值)。
  4. 其餘缺值以前後線性內插,最多連續 3 小時;更長者保留缺值,統計時排除。
  5. 逐時抖動平滑 (smoothed_meters):EMS 抄表時點不固定,相鄰兩小時用量互相錯置
     (全期每支表皆呈一高一低鋸齒,含凌晨宿舍與 5 kW 小表;日鋸齒度中位數 0.33)。
     以中心加權 [¼, ½, ¼] 平滑 → 鋸齒度 0.04,總能量守恆 (差 < 0.05%)、時間不位移。
     尖峰/基準負載/日曲線用平滑值;年用電量 (EUI) 用未平滑值 (兩者總和相同)。

  1b 的證據 (2022/11/24–12/09 每 4 小時缺 1 筆,共 79 次):缺值後下一筆 / 鄰近 4 小時 = 1.01 (未補傳),
  但該期間既有讀值平均比前兩週高約 19%;原始日總量 20,377 kWh 恰落在前 (22,827) 後 (15,982) 趨勢之間,
  若逕行內插則變 26,501 kWh/日 (+16% 跳升) → 判定每筆讀值已含約 1.33 小時能量。
"""
from __future__ import annotations

import glob
import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .meter_map import (BUILDING_METERS, E_SUBMETERS, EXPECTED_METERS, H6_SPLIT, H201_DEAD_RUN_H, PHYSICAL_METERS,
                        SYSTEM_METERS, TRAFO_LOAD, TRAFO_METERS)

DATASET_DIR = Path(__file__).resolve().parent.parent / "dataset"
# 精簡資料檔 (git 追蹤):原始 Excel 逐時讀值原封不動轉存為長格式 time|meter_id|kw|quality (tools/build_dataset.py,
# 格式與品質旗標見 networks/measurements.py);meta 記來源檔名與電錶欄名。
# Excel 本身不進 git;CSV 不存在或設 BAYESGRID_FROM_EXCEL=1 時改讀原始 Excel。
METERS_CSV = DATASET_DIR / "readings_hourly.csv"
METERS_META = DATASET_DIR / "readings_hourly.meta.json"
METER_LIST = DATASET_DIR.parent / "assets" / "meters.csv"


def _from_csv() -> bool:
    return METERS_CSV.exists() and not os.environ.get("BAYESGRID_FROM_EXCEL")


@lru_cache(maxsize=1)
def dataset_meta() -> dict:
    """{files: 原始 Excel 檔名, labels: 電錶代碼 → Excel 原始欄名}。"""
    if _from_csv():
        return json.loads(METERS_META.read_text(encoding="utf-8"))
    files = sorted(glob.glob(str(DATASET_DIR / "*.xlsx")))
    cols = pd.read_excel(files[0], nrows=0).columns[1:] if files else []
    return {"files": [Path(f).name for f in files], "labels": {_code(c): str(c).strip() for c in cols}}
CATCHUP_FACTOR = 2.5      # 斷線後首筆超過前 24h 平均幾倍 → 視為補傳累積
ABSORBED_MAX_H = 2        # 無補傳的短斷線 (≤ 此時數) → 能量已含於鄰近讀值,守恆補值
ABSORB_PAD_H = 3          # 守恆補值區段前後延伸時數
ABSORB_MERGE_H = 8        # 短斷線間距 ≤ 此時數 → 併為同一區段
OUTLIER_FACTOR = 3.0      # 單表 > p99.5 × 此倍數 → 離群
INTERP_LIMIT_H = 3        # 線性內插最多連續小時數


def _code(col: str) -> str:
    return str(col).split()[0]


@lru_cache(maxsize=1)
def read_raw() -> pd.DataFrame:
    """合併所有 dataset/*.xlsx → 逐時 DataFrame (index=時間,columns=電錶代碼)。欄位不符即報錯。
    精簡資料檔 (readings_hourly.csv,長格式) 存在時直接讀它 (內容相同)。"""
    if _from_csv():
        from networks import measurements
        df = measurements.read_wide(METERS_CSV, "t", measurements.read_meters(METER_LIST)).set_index("t")
        missing = [m for m in EXPECTED_METERS if m not in df.columns]
        if missing:
            raise ValueError(f"{METERS_CSV.name} 缺少電錶欄位: {missing}")
        return df[EXPECTED_METERS]
    files = sorted(glob.glob(str(DATASET_DIR / "*.xlsx")))
    if not files:
        raise FileNotFoundError(f"找不到南電錶 EMS 資料: {DATASET_DIR}")
    frames = []
    for f in files:
        t = pd.read_excel(f)
        t = t.rename(columns={t.columns[0]: "t", **{c: _code(c) for c in t.columns[1:]}})
        missing = [m for m in EXPECTED_METERS if m not in t.columns]
        if missing:
            raise ValueError(f"{Path(f).name} 缺少電錶欄位: {missing}")
        frames.append(t[["t", *EXPECTED_METERS]])
    df = pd.concat(frames, ignore_index=True)
    df["t"] = pd.to_datetime(df["t"])
    df = df.drop_duplicates("t").set_index("t").sort_index()
    for c in EXPECTED_METERS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _clean() -> tuple[pd.DataFrame, dict]:
    raw = read_raw()
    full_idx = pd.date_range(raw.index.min(), raw.index.max(), freq="h")
    d = raw.reindex(full_idx).astype(float)
    rep: dict = {
        "files": dataset_meta()["files"],
        "start": str(full_idx[0]), "end": str(full_idx[-1]), "hours": len(full_idx),
        "missing_rows": int(raw.reindex(full_idx).isna().all(axis=1).sum()),
    }
    # 驗證:H101 是否為其他 9 支表加總 (虛擬總表)
    nine = ["PM_E01", "PM_H102", "PM_H103", "PM_H104", "PM_H105", "PM_H107", "PM_H201", "PM_H601", "PM_U01"]
    rep["h101_equals_sum9_pct"] = round(float(((raw["PM_H101"] - raw[nine].sum(axis=1)).abs() <= 0.5).mean() * 100), 2)

    phys = d[PHYSICAL_METERS]
    sys_tot = d[SYSTEM_METERS].sum(axis=1)
    outage = (phys.fillna(0) == 0).all(axis=1).to_numpy()
    spread_events, lost_events, absorbed, outage_hours = [], [], [], int(outage.sum())
    i, n = 0, len(d)
    while i < n:
        if not outage[i]:
            i += 1
            continue
        j = i
        while j < n and outage[j]:
            j += 1
        k = j - i + 1
        typical = float(sys_tot.iloc[max(0, i - 24):i].mean()) if i > 0 else float("nan")
        nxt = float(sys_tot.iloc[j]) if j < n else float("nan")
        if j < n and typical > 0 and nxt > CATCHUP_FACTOR * typical:
            vals = d.iloc[j].to_numpy() / k
            d.iloc[i:j + 1] = np.tile(vals, (k, 1))
            spread_events.append({"start": str(d.index[i]), "hours": j - i, "catchup_kw": round(nxt, 1)})
        else:
            d.iloc[i:j] = np.nan
            if j - i <= ABSORBED_MAX_H and j < n:
                absorbed.append((i, j))
            else:
                lost_events.append({"start": str(d.index[i]), "hours": j - i})
        i = j
    rep["outage_hours"] = outage_hours
    rep["catchup_spread"] = spread_events
    rep["absorbed_gaps"] = len(absorbed)
    rep["absorbed_hours"] = int(sum(j - i for i, j in absorbed))
    rep["lost_gaps"] = len(lost_events)
    rep["lost_hours"] = int(sum(e["hours"] for e in lost_events))

    neg = (d < 0)
    rep["negatives"] = {c: int(v) for c, v in neg.sum().items() if v}
    d = d.mask(neg)

    outl = {}
    for c in PHYSICAL_METERS:
        lim = d[c].quantile(0.995) * OUTLIER_FACTOR
        m = d[c] > lim
        if m.any():
            outl[c] = int(m.sum())
            d.loc[m, c] = np.nan
    rep["outliers"] = outl

    # 1a. H201 上線前與長時間離線 (連續 0 > H201_DEAD_RUN_H 小時) → 缺值 (TR_H2 該時段改用 H104−H103 暫代)
    h = d["PM_H201"]
    zero = (h == 0) & d["PM_H104"].notna()
    run_id = (zero != zero.shift()).cumsum()
    run_len = zero.groupby(run_id).transform("size")
    dead = zero & (run_len > H201_DEAD_RUN_H)
    d.loc[dead, "PM_H201"] = np.nan
    first_live = h[h > 0].index.min()
    runs = [{"start": str(g.index[0]), "hours": len(g)} for _, g in h[dead].groupby(run_id[dead])]
    rep["h201_offline"] = {"live_from": str(first_live), "hours": int(dead.sum()), "runs": runs}

    # 1b. 短斷線守恆補值:相鄰者合併成區段 → 內插補形狀 → 區段內各表等比例縮放回原始能量
    clusters: list[list[int]] = []
    for i, j in absorbed:
        if clusters and i - clusters[-1][1] <= ABSORB_MERGE_H:
            clusters[-1][1] = j
        else:
            clusters.append([i, j])
    regions = []
    for i, j in clusters:
        a, b = max(0, i - ABSORB_PAD_H), min(n, j + ABSORB_PAD_H)
        orig = d.iloc[a:b].sum()                                   # 原始能量 (缺值不計)
        seg = d.iloc[max(0, a - 1):min(n, b + 1)].interpolate(limit_area="inside")
        filled = seg.loc[d.index[a:b]]
        fsum = filled.sum()
        factor = (orig / fsum).where(fsum > 0, 1.0)
        d.iloc[a:b] = (filled * factor).to_numpy()
        tf = float(orig[SYSTEM_METERS].sum() / fsum[SYSTEM_METERS].sum()) if fsum[SYSTEM_METERS].sum() > 0 else 1.0
        regions.append({"start": str(d.index[a]), "end": str(d.index[b - 1]), "scale": round(tf, 3)})
    rep["absorbed_regions"] = regions

    measured = [m for m in SYSTEM_METERS if m != "PM_H201"]   # H201 離線另計 (有暫代)
    before = int(d[measured].isna().any(axis=1).sum())
    d = d.interpolate(method="time", limit=INTERP_LIMIT_H, limit_area="inside")
    after = int(d[measured].isna().any(axis=1).sum())
    rep["interpolated_hours"] = before - after
    rep["excluded_hours"] = after

    # 有任何清洗修正 (補傳攤回 / 守恆補值 / 遺失 / 負值 / 離群 / 內插 / H2 暫代) 的日子 → 不參與尖峰挑選
    # (H104 讀值不採用,其差異不計;NaN != NaN 亦不視為修正)
    r0 = raw.reindex(full_idx).astype(float)
    cols = [c for c in d.columns if c != "PM_H104"]
    diff = (r0[cols] != d[cols]) & ~(r0[cols].isna() & d[cols].isna())
    touched = diff.any(axis=1) | d[SYSTEM_METERS].isna().any(axis=1)
    adj_days = sorted({t.strftime("%Y-%m-%d") for t in full_idx[touched.to_numpy()]})
    rep["adjusted_days"] = adj_days
    return d, rep


@lru_cache(maxsize=1)
def clean_meters() -> pd.DataFrame:
    return _clean()[0]


@lru_cache(maxsize=1)
def quality_report() -> dict:
    return _clean()[1]


@lru_cache(maxsize=1)
def smoothed_meters() -> pd.DataFrame:
    """中心加權 [¼,½,¼] 平滑,消除抄表時點抖動 (相鄰小時能量錯置);首尾 1 小時與缺值鄰側為 NaN。"""
    d = clean_meters()
    return d.shift(1) * 0.25 + d * 0.5 + d.shift(-1) * 0.25


@lru_cache(maxsize=1)
def trafo_frame() -> pd.DataFrame:
    """逐時各變壓器負載 kW (columns = 變壓器名稱;已平滑)。"""
    d = smoothed_meters()
    out = pd.DataFrame(index=d.index)
    # E 棟:分表 × (E01 / Σ分表);分表合計 < 1 kW 時改依容量拆 E01 (避免放大雜訊)
    parts = d[list(E_SUBMETERS.values())]
    psum = parts.sum(axis=1, min_count=len(E_SUBMETERS))   # 任一分表缺值 → 改依容量拆
    scale = (d["PM_E01"] / psum).where(psum >= 1.0)
    from .network_structure import FEEDERS
    cap = {tr["name"]: tr["capacity"] for v in FEEDERS.values() for s in v.get("substations", []) for tr in s["transformers"]}
    ecap = sum(cap[t] for t in E_SUBMETERS)
    for t, m in E_SUBMETERS.items():
        out[t] = (d[m] * scale).fillna(d["PM_E01"] * cap[t] / ecap).where(d["PM_E01"].notna())
    h6w = sum(H6_SPLIT.values())
    for t, w in H6_SPLIT.items():
        out[t] = d["PM_H601"] * w / h6w
    for t, spec in TRAFO_METERS.items():
        if spec["method"] in ("direct", "fallback"):
            out[t] = d[spec["meters"]].sum(axis=1, min_count=len(spec["meters"]))
    out["TR_H2"] = out["TR_H2"].fillna(h2_proxy())
    return out[list(TRAFO_METERS)]


@lru_cache(maxsize=1)
def h2_proxy() -> pd.Series:
    """H201 缺值時段的 H2 暫代值 = max(H104 − H103, 0) (平滑後)。H104 讀值 ≈ H103 + H2 小量。"""
    d = smoothed_meters()
    return (d["PM_H104"] - d["PM_H103"]).clip(lower=0)


@lru_cache(maxsize=1)
def system_total() -> pd.Series:
    """南側系統逐時總用電 kW (= Σ 14 台變壓器;H201 缺值時含 H2 暫代);任一台缺值的小時為 NaN。"""
    return trafo_frame().sum(axis=1, min_count=len(TRAFO_METERS))


@lru_cache(maxsize=1)
def peak_timestamp() -> pd.Timestamp:
    """全期系統尖峰時刻 (平台基準)。只從「未經任何清洗修正」的日子挑,避免修正值成為基準。"""
    s = system_total()
    bad = set(quality_report()["adjusted_days"])
    ok = ~pd.Index(s.index.strftime("%Y-%m-%d")).isin(bad)
    return s[ok].idxmax()


def peak_day() -> str:
    return peak_timestamp().strftime("%Y-%m-%d")


def base_timestamp() -> pd.Timestamp:
    """平台基準時刻 = 全校合計尖峰 (networks/campus.py);南單網尖峰見 peak_timestamp()。"""
    from networks.campus import CAMPUS_BASE_TIMESTAMP
    return pd.Timestamp(CAMPUS_BASE_TIMESTAMP)


def loads_at(timestamp) -> dict[str, float]:
    """該時刻各負載點 kW {LOAD_x: kw}。缺值的變壓器以 0 計並不拋錯 (呼叫端應選有資料的時刻)。"""
    ts = pd.Timestamp(timestamp)
    tf = trafo_frame()
    if ts not in tf.index:
        raise ValueError(f"南電錶 EMS 無此時刻: {ts}")
    row = tf.loc[ts]
    return {TRAFO_LOAD[t]: (0.0 if pd.isna(v) else float(v)) for t, v in row.items()}


def building_annual_kwh(end=None) -> tuple[dict[str, float], str, str]:
    """各棟最近 12 個完整月實測用電 kWh (缺值小時以該月同棟平均補足,避免低估)。回傳 (kwh, 起, 迄)。"""
    d = clean_meters()
    last = pd.Timestamp(end) if end else d.index.max()
    month_end = (last + pd.Timedelta(hours=1)).normalize().replace(day=1)   # 最後完整月的下個月 1 日
    start = (month_end - pd.DateOffset(months=12))
    win = d[(d.index >= start) & (d.index < month_end)]
    out = {}
    for L, ms in BUILDING_METERS.items():
        s = win[ms].sum(axis=1, min_count=len(ms))
        filled = s.fillna(s.groupby(s.index.to_period("M")).transform("mean"))
        out[L] = float(filled.sum())
    return out, start.strftime("%Y-%m-%d"), (month_end - pd.Timedelta(days=1)).strftime("%Y-%m-%d")


@lru_cache(maxsize=1)
def meter_labels() -> dict[str, str]:
    """電錶代碼 → Excel 原始欄名 (如 PM_E02 → 'PM_E02 E棟MAC南面')。"""
    return dict(dataset_meta()["labels"])


def meter_table() -> list[dict]:
    """單線圖 ⇄ 電錶對應表 (驗證中心 / 匯出用):每台變壓器一列。統計值皆為平滑後逐時 kW。"""
    from .load_data import DEFAULT_BUILDING_LOADS
    from .network_structure import FEEDERS
    labels = meter_labels()
    tf = trafo_frame()
    pk = base_timestamp()
    rows = []
    for vcb, v in FEEDERS.items():
        for sub in v.get("substations", []):
            for tr in sub["transformers"]:
                t = tr["name"]
                spec = TRAFO_METERS[t]
                s = tf[t].dropna()
                live = clean_meters()[spec["meters"]].notna().all(axis=1)   # 主電錶實測覆蓋 (不含暫代)
                excel = DEFAULT_BUILDING_LOADS.get(TRAFO_LOAD[t], {}).get("p_kw")
                rows.append({
                    "vcb": vcb, "vcb_name": v["name"], "transformer": t, "capacity_kva": tr["capacity"],
                    "meters": [labels.get(m, m) for m in spec["meters"]],
                    "method": spec["method"], "note": spec["note"],
                    "excel_kw": excel,
                    "base_kw": round(float(tf.at[pk, t]), 1),
                    "mean_kw": round(float(s.mean()), 1),
                    "p95_kw": round(float(s.quantile(0.95)), 1),
                    "max_kw": round(float(s.max()), 1),
                    "coverage_pct": round(float(live.mean()) * 100, 1),
                })
    return rows


def meter_label_of(trafo: str) -> str | None:
    """焦點詳情用:變壓器對應電錶的簡短說明。"""
    spec = TRAFO_METERS.get(trafo)
    if not spec:
        return None
    labels = meter_labels()
    names = " + ".join(labels.get(m, m) for m in spec["meters"])
    return {"direct": names, "split": f"{names}(依比例拆分)", "scaled": f"{names}(含 E01 殘差分攤)",
            "fallback": f"{names}(缺值時段以 H104−H103 暫代)"}[spec["method"]]
