"""
EMS 實測負載分配 (S0)
---------------------
直接採用 EMS 各 VCB 饋線「實測逐時功率」,按各台變壓器容量分配到負載點。
實測值本為系統同時值,無須分散係數。pf 沿用各棟運轉值 (load_data)。

資料來源: dataset/ems_feeders_hourly.csv (EMS 匯出 11203-04 / 11205-06(北) 原始逐時值,未經任何處理;
         由 tools/build_dataset.py 從原始 Excel 轉出,Excel 本身不進 git。若 CSV 不存在或設
         BAYESGRID_FROM_EXCEL=1 則改讀 dataset/ 內原始 Excel)
EMS 饋線欄 VCB1~VCB12 直接對應模型 FEEDERS 同名饋線。

抄表抖動平滑 (2026-12):EMS 逐時值 = 相鄰兩次抄表讀數差,抄表時點不固定 → 相鄰小時用量互相錯置,
全期每條饋線皆呈「一高一低」鋸齒 (日鋸齒度中位數 0.34;例:2023/06/08 12–16 時 4045/2698/4220/2909/3920)。
本模組對外讀取函式 (_read_ems / read_feeder_ems_all) 一律回傳中心加權 [¼,½,¼] 平滑值
(鋸齒度 → 0.04、總能量守恆、時間不位移;資料首尾以可用鄰點重新加權)。原始值見 *_raw()。
全期 (2023/03–06) 無缺漏、無全表停擺、無負值,故北電錶僅需此一項處理 (南電錶另有斷線/補傳處理)。
"""

import glob
import json
import os
from functools import lru_cache
import pandas as pd
from pathlib import Path
from .network_structure import FEEDERS

# EMS 檔 (11205-06 北):以 glob 定位,對副檔名 (.xls / .xlsx) 變動免疫
_EMS_DIR = Path(__file__).resolve().parent.parent / "dataset"
_cands = sorted(glob.glob(str(_EMS_DIR / "11205*")))
EMS_FILE = Path(_cands[0]) if _cands else (_EMS_DIR / "11205-06(北).xlsx")
DEFAULT_TIMESTAMP = "2023-06-08 14:00"   # 全期系統尖峰
# 精簡資料檔 (git 追蹤):原始 Excel 的逐時讀值原封不動轉存;meta 記來源檔名與 11205-06 期間
EMS_CSV = _EMS_DIR / "ems_feeders_hourly.csv"
EMS_META = _EMS_DIR / "ems_feeders_hourly.meta.json"


def _from_csv() -> bool:
    return EMS_CSV.exists() and not os.environ.get("BAYESGRID_FROM_EXCEL")


@lru_cache(maxsize=1)
def ems_meta() -> dict:
    return json.loads(EMS_META.read_text(encoding="utf-8"))
_COLS = ["dt", "總", "VCB1", "VCB2", "VCB3", "VCB4", "VCB5", "VCB6",
         "VCB7", "VCB8", "VCB9", "VCB10", "VCB11", "VCB12"]


@lru_cache(maxsize=1)
def _read_ems_raw():
    """11205-06 單檔期間原始逐時值。"""
    if _from_csv():
        allr = read_feeder_ems_all_raw()
        lo, hi = (pd.Timestamp(x) for x in ems_meta()["main_period"])
        return allr[(allr["dt"] >= lo) & (allr["dt"] <= hi)].reset_index(drop=True)
    f = str(EMS_FILE)
    try:
        t = pd.read_excel(f, sheet_name=0, header=None)   # 真 .xlsx
    except Exception:
        t = pd.read_html(f)[0]                            # 舊版 HTML 偽 .xls 後備
    t.columns = _COLS
    t = t.drop(0).reset_index(drop=True)
    t["dt"] = pd.to_datetime(t["dt"])
    for c in _COLS[1:]:
        t[c] = pd.to_numeric(t[c], errors="coerce")
    return t.dropna(subset=["dt"])


def _read_one_ems(f):
    """讀單一 EMS 檔 → DataFrame(dt + 各饋線);非完整饋線格式(如僅總盤)回 None。"""
    try:
        try:
            t = pd.read_excel(f, sheet_name=0, header=None)
        except Exception:  # noqa: BLE001 - 舊版 HTML 偽 .xls 後備
            t = pd.read_html(f)[0]
    except Exception:  # noqa: BLE001
        return None
    if t.shape[1] < len(_COLS):            # 欄數不足(如只有總盤2欄)→ 非各饋線檔,略過
        return None
    t = t.iloc[:, :len(_COLS)].copy()
    t.columns = _COLS
    t = t.drop(0).reset_index(drop=True)
    t["dt"] = pd.to_datetime(t["dt"], errors="coerce")
    for c in _COLS[1:]:
        t[c] = pd.to_numeric(t[c], errors="coerce")
    return t.dropna(subset=["dt"])


@lru_cache(maxsize=1)
def read_feeder_ems_all_raw():
    """合併 EMS 內所有「各饋線」檔(3-4、5-6…),依 dt 排序去重。

    僅含總盤(無 VCB 分項)的檔(如 9-10月 11209-10)會自動略過,因模型需逐饋線。
    找不到任何完整檔時退回單檔 _read_ems()。精簡資料檔 (ems_feeders_hourly.csv) 存在時直接讀它 (內容相同)。
    """
    if _from_csv():
        t = pd.read_csv(EMS_CSV, parse_dates=["dt"])
        return t[_COLS]
    frames = []
    for f in sorted(glob.glob(str(_EMS_DIR / "11*(北)*"))):
        df = _read_one_ems(f)
        if df is not None:
            frames.append(df)
    if not frames:
        return _read_ems_raw()
    return (pd.concat(frames, ignore_index=True)
            .drop_duplicates("dt").sort_values("dt").reset_index(drop=True))


def _smooth(t: pd.DataFrame) -> pd.DataFrame:
    """[¼,½,¼] 中心加權平滑 (逐時連續索引);缺鄰點時以可用權重重新正規化 (首尾不變 NaN)。"""
    cols = [c for c in _COLS[1:] if c in t.columns]
    d = t.set_index("dt")[cols].astype(float)
    full = d.reindex(pd.date_range(d.index.min(), d.index.max(), freq="h"))
    prev, nxt = full.shift(1), full.shift(-1)
    num = full * 0.5 + prev.fillna(0) * 0.25 + nxt.fillna(0) * 0.25
    w = 0.5 + prev.notna() * 0.25 + nxt.notna() * 0.25
    sm = (num / w).where(full.notna()).reindex(d.index)
    out = t.copy()
    out[cols] = sm.to_numpy()
    return out


@lru_cache(maxsize=1)
def read_feeder_ems_all():
    """全期各饋線逐時 (平滑後)。所有消費端 (基準潮流/日曲線/需量/XGBoost/契約/決策樹) 皆經此。"""
    return _smooth(read_feeder_ems_all_raw())


@lru_cache(maxsize=1)
def _read_ems():
    """單檔期間 (11205-06,2023/05–06) 各饋線逐時 (平滑後)。
    取自全期平滑結果再截期間 → 5/1 00:00 的平滑會用到 4/30 23:00,與全期讀取一致。"""
    raw = _read_ems_raw()
    allp = read_feeder_ems_all()
    sub = allp[(allp["dt"] >= raw["dt"].min()) & (allp["dt"] <= raw["dt"].max())].reset_index(drop=True)
    return sub if len(sub) == len(raw) else _smooth(raw)


def get_feeder_kw(timestamp=DEFAULT_TIMESTAMP):
    """回傳該時刻各饋線實測 kW {VCBx: kw}。查全期 (2023/03–06),日曲線可選任一有資料日。"""
    t = read_feeder_ems_all()
    row = t[t["dt"] == pd.Timestamp(timestamp)]
    if row.empty:
        raise ValueError(f"EMS 無此時刻: {timestamp}")
    row = row.iloc[0]
    return {f"VCB{i}": float(row[f"VCB{i}"]) for i in range(1, 13)}


# ── VCB3 (K.L.Q.R) 實測校正 ──────────────────────────────────────────
# 來源: L,Q,R用電.xlsx (2023/5 平日 08-18 平均) + 11205-06 VCB3 餘額 → K機械。
# 以「各棟實測 kW」取代容量法,作為 VCB3 內部分配權重(其餘饋線仍用容量)。
_CALIB_VCB3_BLD_KW = {"K": 191.3, "L": 114.3, "Qg": 42.1, "Rc": 16.6}
_CALIB_VCB3_LOAD_BLD = {
    "LOAD_K1": "K", "LOAD_K2": "K", "LOAD_K3": "K", "LOAD_K4": "K", "LOAD_K5": "K",
    "LOAD_L1": "L", "LOAD_L2": "L", "LOAD_Q": "Qg", "LOAD_R": "Rc", "LOAD_R1": "Rc",
}


def _calib_weights():
    """VCB3 校正權重 {load: weight} = 各棟實測 × 棟內容量占比。"""
    capw = {}
    for vcb, d in FEEDERS.items():
        for sub in d.get("substations", []):
            for tr in sub.get("transformers", []):
                if tr.get("status") == "disabled":
                    continue
                cap = tr.get("capacity", 0) or 0
                lst = tr.get("loads", [])
                for ln in lst:
                    capw[ln] = cap / len(lst) if lst else 0
    grp = {}
    for ln, b in _CALIB_VCB3_LOAD_BLD.items():
        grp[b] = grp.get(b, 0.0) + capw.get(ln, 0.0)
    out = {}
    for ln, b in _CALIB_VCB3_LOAD_BLD.items():
        gc = grp.get(b, 0.0)
        out[ln] = _CALIB_VCB3_BLD_KW[b] * (capw.get(ln, 0.0) / gc) if gc else 0.0
    return out


def _distribute(feeder_kw, pv_by_load=None, calib_weights=None):
    """將各饋線淨值 {VCBx: kw} 分到負載點 → {load_name: 淨台電 kw}。
    權重: calib_weights 有提供者用實測校正權重,否則用變壓器容量。
    pv_by_load 提供時:按權重拆饋線用電 (gross),再扣各棟 PV → 各棟淨台電 (PV 建築變小、饋線總量減少)。
    若 EMS 為已扣 PV 的淨值 (pv.EMS_NET_OF_PV),先加回 PV 還原 gross;2023 資料實證未扣,故直接拆。"""
    from .pv import EMS_NET_OF_PV
    pv_by_load = pv_by_load or {}
    calib_weights = calib_weights or {}
    out = {}
    for vcb, d in FEEDERS.items():
        if "shunt_feeder" in d:        # VCB12 純電容,無負載
            continue
        loads = []                     # (load_name, 權重)
        for sub in d.get("substations", []):
            for tr in sub.get("transformers", []):
                if tr.get("status") == "disabled":
                    continue
                cap = tr.get("capacity", 0) or 0
                lst = tr.get("loads", [])
                for ln in lst:
                    w = calib_weights.get(ln, cap / len(lst) if lst else 0)
                    loads.append((ln, w))
        totw = sum(w for _, w in loads)
        pv_feeder = sum(pv_by_load.get(ln, 0.0) for ln, _ in loads)
        feeder_gross = feeder_kw.get(vcb, 0.0) + (pv_feeder if EMS_NET_OF_PV else 0.0)
        for ln, w in loads:
            gross_i = feeder_gross * w / totw if totw else 0.0
            out[ln] = gross_i - pv_by_load.get(ln, 0.0)         # 淨台電 = gross − PV
    return out


def compute_ems_loads(timestamp=DEFAULT_TIMESTAMP, pv_factor=0.8):
    """S0 實測法: 取某時刻各饋線實測值,按權重分到負載點 (VCB3 用實測校正,考慮 PV)。"""
    from .pv import pv_output_by_load
    return _distribute(get_feeder_kw(timestamp), pv_output_by_load(pv_factor), _calib_weights())


def feeder_weekday_shares(hour_lo=8, hour_hi=18):
    """平日(一~五)日間各饋線平均占比 {VCBx: share},Σ=1。"""
    t = _read_ems()
    t = t[(t["dt"].dt.dayofweek <= 4) & (t["dt"].dt.hour >= hour_lo) & (t["dt"].dt.hour <= hour_hi)]
    fc = [f"VCB{i}" for i in range(1, 12)]   # VCB12=電容,排除
    avg = {c: t[c].mean() for c in fc}
    s = sum(avg.values())
    return {c: (avg[c] / s if s else 0.0) for c in fc}


def compute_ems_profile_loads(total_kw, hour_lo=8, hour_hi=18, pv_factor=0.8):
    """以平日日間平均饋線占比 × 總量,再按容量分到負載點 (考慮 PV 建築)。"""
    from .pv import pv_output_by_load
    shares = feeder_weekday_shares(hour_lo, hour_hi)
    feeder_kw = {c: total_kw * sh for c, sh in shares.items()}
    return _distribute(feeder_kw, pv_output_by_load(pv_factor), _calib_weights())
