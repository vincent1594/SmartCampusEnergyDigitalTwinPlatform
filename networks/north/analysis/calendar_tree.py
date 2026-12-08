"""
行事曆決策樹用電分析 —— 以可解釋決策樹找出「學期行事曆如何影響校園用電」
==========================================================================
資料: EMS 北電錶逐時 (2023/03-06, 11 饋線) 彙總成「每日」一列 (共約 122 天)。
特徵: 學期行事曆 (上課日/週六/週日/國定假日/補課日/期中考週/期末考週/暑假)
      + 選用「學期週次」(代理季節 —— 3→6 月氣溫上升、冷氣負載增加)。
目標: 日平均需量 / 日尖峰需量 / 日間 (8-17 時) 平均 / 晚間 (18-23 時) 平均。

方法:
  * CART 迴歸樹 (sklearn DecisionTreeRegressor),限制深度以保可讀性,萃取 if-then 規則。
  * 驗證: 5 折「依時間連續切塊」交叉驗證 (KFold 不打亂) —— 避免時間序列用未來預測過去。
  * 比較基準: 只分「上課日/非上課日」的平均 (深度 1 樹) 與隨機森林 (準確度上限參考)。
  * 行事曆效應: 每類事件日 vs 前後 14 天內「一般上課日」平均的增減 %,
    以相鄰期間對照,降低季節 (氣溫) 干擾;全校總量與各饋線各算一次。

限制 (分析頁會顯示): 僅 4 個月、只含一次期中與一次期末考,考試週效應無法與季節
完全分離;行事曆日期暫定見 networks/north/data/academic_calendar.py。

用法:
    python -m networks.north.analysis.calendar_tree      # 印出規則與指標
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from networks.north.data import academic_calendar as cal

FEEDER_COLS = [f"VCB{i}" for i in range(1, 12)]   # VCB12=電容,排除

TARGETS = {
    "avg": "日平均需量",
    "peak": "日尖峰需量",
    "daytime": "日間 (8–17 時) 平均需量",
    "evening": "晚間 (18–23 時) 平均需量",
}

# (key, 中文名, 是否為 0/1 旗標)
FEATURES = [
    ("workday", "上課日", True),
    ("saturday", "週六", True),
    ("sunday", "週日", True),
    ("holiday", "國定假日/彈性放假", True),
    ("makeup", "補班補課日", True),
    ("midterm", "期中考週", True),
    ("final", "期末考週", True),
    ("summer", "學期結束(暑假)", True),
    ("semweek", "學期週次", False),
]
FEATURE_LABEL = {k: lbl for k, lbl, _ in FEATURES}
FEATURE_BINARY = {k: b for k, _, b in FEATURES}

EVENTS = [
    ("midterm", "期中考週"),
    ("final", "期末考週"),
    ("summer", "學期結束後平日"),
    ("saturday", "週六"),
    ("sunday", "週日"),
    ("holiday", "國定假日/彈性放假"),
]
_EFFECT_WINDOW_DAYS = 14


# ---------------------------------------------------------------- 資料
@lru_cache(maxsize=1)
def _hourly() -> pd.DataFrame:
    from networks.north.data.ems_loads import read_feeder_ems_all
    t = read_feeder_ems_all()[["dt", *FEEDER_COLS]].copy()
    t["total"] = t[FEEDER_COLS].sum(axis=1)
    t["date"] = t["dt"].dt.normalize()
    return t


def daily_targets(series: str = "total") -> pd.DataFrame:
    """某序列 (total 或 VCBx) 的每日 avg/peak/daytime/evening。"""
    t = _hourly()
    h = t["dt"].dt.hour
    g = t.groupby("date")[series]
    d = pd.DataFrame({"avg": g.mean(), "peak": g.max()})
    d["daytime"] = t[h.between(8, 17)].groupby("date")[series].mean()
    d["evening"] = t[h.between(18, 23)].groupby("date")[series].mean()
    return d.reset_index()


def in_range(day: str, rng) -> bool:
    return bool(rng) and rng[0] <= day <= rng[1]


def calendar_frame(dates: pd.Series) -> pd.DataFrame:
    """日期 → 行事曆特徵 (全部欄位;是否用 semweek 由呼叫端選)。"""
    dates = pd.Series(pd.to_datetime(dates)).reset_index(drop=True)
    s = dates.dt.strftime("%Y-%m-%d")
    dow = dates.dt.dayofweek
    workday = dates.map(cal.is_workday).astype(bool)
    start = pd.Timestamp(cal.ANALYSIS_SEMESTER_START)
    return pd.DataFrame({
        "workday": workday.astype(int),
        "saturday": ((dow == 5) & ~workday).astype(int),
        "sunday": ((dow == 6) & ~workday).astype(int),
        "holiday": s.isin(cal.HOLIDAYS).astype(int),
        "makeup": s.isin(cal.MAKEUP_WORKDAYS).astype(int),
        "midterm": s.map(lambda x: in_range(x, cal.ANALYSIS_MIDTERM_WEEK)).astype(int),
        "final": s.map(lambda x: in_range(x, cal.ANALYSIS_FINAL_WEEK)).astype(int),
        "summer": (s > cal.ANALYSIS_SEMESTER_END).astype(int),
        "semweek": ((dates - start).dt.days // 7 + 1).astype(int),
    })


def day_tags(row: pd.Series) -> list[str]:
    tags = []
    for k in ("holiday", "makeup", "midterm", "final", "summer", "saturday", "sunday"):
        if row[k]:
            tags.append(FEATURE_LABEL[k])
    if not tags and row["workday"]:
        tags.append("一般上課日")
    return tags


# ---------------------------------------------------------------- 樹 → 圖 / 規則
def _fmt_kw(v: float) -> str:
    return f"{v:,.0f} kW"


def _branch_text(feat: str, thr: float, left: bool) -> str:
    """sklearn: 左支 = x <= thr。旗標特徵 thr=0.5 → 左=否、右=是。"""
    lbl = FEATURE_LABEL[feat]
    if FEATURE_BINARY[feat]:
        return f"非{lbl}" if left else lbl
    n = int(np.floor(thr))
    return f"{lbl} ≤ {n}" if left else f"{lbl} ≥ {n + 1}"


def tree_to_dict(model, feats: list[str], overall: float) -> dict:
    tr = model.tree_

    def walk(i: int, edge: str) -> dict:
        val = float(tr.value[i][0][0])
        node = {
            "id": i,
            "edge": edge,
            "value_kw": round(val, 1),
            "samples": int(tr.n_node_samples[i]),
            "diff_pct": round((val / overall - 1) * 100, 1) if overall else 0.0,
        }
        if tr.children_left[i] == -1:
            node["split"] = None
            node["children"] = []
        else:
            f = feats[tr.feature[i]]
            thr = float(tr.threshold[i])
            node["split"] = (f"是否為{FEATURE_LABEL[f]}?" if FEATURE_BINARY[f]
                             else f"{FEATURE_LABEL[f]} ≤ {int(np.floor(thr))}?")
            node["children"] = [
                walk(tr.children_left[i], _branch_text(f, thr, True)),
                walk(tr.children_right[i], _branch_text(f, thr, False)),
            ]
        return node

    return walk(0, "")


def leaf_rules(model, feats: list[str], overall: float) -> list[dict]:
    """每個葉節點一條規則;同特徵多次切分合併成區間 (例:學期週次 10–13)。"""
    tr = model.tree_
    out = []

    def walk(i: int, bounds: dict):
        if tr.children_left[i] == -1:
            conds = []
            for f, (lo, hi) in bounds.items():
                lbl = FEATURE_LABEL[f]
                if FEATURE_BINARY[f]:
                    conds.append(lbl if lo is not None else f"非{lbl}")
                elif lo is not None and lo == hi:
                    conds.append(f"{lbl} {lo}")
                elif lo is not None and hi is not None:
                    conds.append(f"{lbl} {lo}–{hi}")
                elif lo is not None:
                    conds.append(f"{lbl} ≥ {lo}")
                else:
                    conds.append(f"{lbl} ≤ {hi}")
            val = float(tr.value[i][0][0])
            out.append({
                "leaf_id": i,
                "conditions": conds or ["全部日子"],
                "value_kw": round(val, 1),
                "samples": int(tr.n_node_samples[i]),
                "diff_pct": round((val / overall - 1) * 100, 1) if overall else 0.0,
            })
            return
        f = feats[tr.feature[i]]
        n = int(np.floor(tr.threshold[i]))
        lo, hi = bounds.get(f, (None, None))
        walk(tr.children_left[i], {**bounds, f: (lo, n)})
        walk(tr.children_right[i], {**bounds, f: (n + 1, hi)})

    walk(0, {})
    return sorted(out, key=lambda r: r["value_kw"], reverse=True)


# ---------------------------------------------------------------- 指標
def _metrics(y: np.ndarray, p: np.ndarray) -> dict:
    ss = float(((y - y.mean()) ** 2).sum())
    return {
        "r2": round(1 - float(((y - p) ** 2).sum()) / ss, 3) if ss else 0.0,
        "mae_kw": round(float(np.abs(y - p).mean()), 1),
        "mape_pct": round(float(np.mean(np.abs(y - p) / np.clip(np.abs(y), 1e-6, None))) * 100, 1),
    }


def calendar_effects(target: str) -> list[dict]:
    """各事件日 vs 前後 14 天一般上課日的增減 % (全校總量 + 各饋線)。"""
    series = ["total", *FEEDER_COLS]
    vals = {s: daily_targets(s).set_index("date")[target] for s in series}
    dates = vals["total"].index
    X = calendar_frame(pd.Series(dates)).set_index(dates)
    normal = (X["workday"] == 1) & (X[["midterm", "final", "summer"]].sum(axis=1) == 0)

    rows = []
    for key, label in EVENTS:
        ev_days = X.index[X[key] == 1]
        if key in ("midterm", "final", "summer"):
            ev_days = ev_days[X.loc[ev_days, "workday"] == 1]   # 只比平日,排除週末混入
        if len(ev_days) == 0:
            continue
        lo = ev_days.min() - pd.Timedelta(days=_EFFECT_WINDOW_DAYS)
        hi = ev_days.max() + pd.Timedelta(days=_EFFECT_WINDOW_DAYS)
        ref = X.index[normal & (X.index >= lo) & (X.index <= hi)]
        if len(ref) == 0:
            continue
        eff = {}
        for s in series:
            base = float(vals[s].loc[ref].mean())
            eff[s] = round((float(vals[s].loc[ev_days].mean()) / base - 1) * 100, 1) if base else None
        rows.append({
            "event": label,
            "n_days": int(len(ev_days)),
            "n_reference_days": int(len(ref)),
            "event_kw": round(float(vals["total"].loc[ev_days].mean()), 1),
            "reference_kw": round(float(vals["total"].loc[ref].mean()), 1),
            "total_pct": eff["total"],
            "feeder_pct": {s: eff[s] for s in FEEDER_COLS},
        })
    return rows


# ---------------------------------------------------------------- 主分析
@lru_cache(maxsize=64)
def analyze(target: str = "peak", series: str = "total", max_depth: int = 3,
            use_semweek: bool = True, min_samples_leaf: int = 4) -> dict:
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.model_selection import KFold, cross_val_predict
    from sklearn.tree import DecisionTreeRegressor

    if target not in TARGETS:
        raise ValueError(f"未知目標:{target}")
    if series != "total" and series not in FEEDER_COLS:
        raise ValueError(f"未知饋線:{series}")

    d = daily_targets(series)
    Xall = calendar_frame(d["date"])
    feats = [k for k, _, _ in FEATURES if use_semweek or k != "semweek"]
    X = Xall[feats]
    y = d[target].to_numpy(dtype=float)
    overall = float(y.mean())
    cv = KFold(5)   # 不打亂 = 依時間連續切塊

    tree = DecisionTreeRegressor(max_depth=max_depth, min_samples_leaf=min_samples_leaf, random_state=0)
    p_tree = cross_val_predict(tree, X, y, cv=cv)
    p_base = cross_val_predict(DecisionTreeRegressor(max_depth=1), Xall[["workday"]], y, cv=cv)
    rf = RandomForestRegressor(n_estimators=200, min_samples_leaf=3, random_state=0, n_jobs=1)
    p_rf = cross_val_predict(rf, X, y, cv=cv)

    tree.fit(X, y)
    fitted = tree.predict(X)
    leaves = tree.apply(X)

    days = []
    for i, dt in enumerate(d["date"]):
        days.append({
            "date": dt.strftime("%Y-%m-%d"),
            "actual_kw": round(float(y[i]), 1),
            "fitted_kw": round(float(fitted[i]), 1),
            "cv_pred_kw": round(float(p_tree[i]), 1),
            "leaf_id": int(leaves[i]),
            "tags": day_tags(Xall.iloc[i]),
        })

    return {
        "target": target,
        "target_label": TARGETS[target],
        "series": series,
        "max_depth": max_depth,
        "use_semweek": use_semweek,
        "period_start": d["date"].min().strftime("%Y-%m-%d"),
        "period_end": d["date"].max().strftime("%Y-%m-%d"),
        "n_days": int(len(d)),
        "overall_kw": round(overall, 1),
        "tree": tree_to_dict(tree, feats, overall),
        "rules": leaf_rules(tree, feats, overall),
        "importances": sorted(
            [{"feature": f, "label": FEATURE_LABEL[f], "importance": round(float(v), 4)}
             for f, v in zip(feats, tree.feature_importances_)],
            key=lambda r: r["importance"], reverse=True),
        "metrics": [
            {"model": "決策樹 (本分析)", **_metrics(y, p_tree)},
            {"model": "基準:只分上課日/非上課日", **_metrics(y, p_base)},
            {"model": "隨機森林 (準確度參考)", **_metrics(y, p_rf)},
        ],
        "days": days,
        "effects": calendar_effects(target),
        "calendar": {
            "confirmed": bool(cal.ANALYSIS_CALENDAR_CONFIRMED),
            "semester_start": cal.ANALYSIS_SEMESTER_START,
            "midterm_week": list(cal.ANALYSIS_MIDTERM_WEEK),
            "final_week": list(cal.ANALYSIS_FINAL_WEEK),
            "semester_end": cal.ANALYSIS_SEMESTER_END,
        },
    }


if __name__ == "__main__":
    r = analyze()
    print(f"{r['target_label']}  {r['period_start']}~{r['period_end']} ({r['n_days']} 天)")
    for m in r["metrics"]:
        print(f"  {m['model']:<22} R2 {m['r2']:>6}  MAE {m['mae_kw']:>7} kW  MAPE {m['mape_pct']}%")
    print("規則:")
    for rule in r["rules"]:
        print(f"  {' 且 '.join(rule['conditions']):<40} → {_fmt_kw(rule['value_kw'])} "
              f"({rule['diff_pct']:+.1f}%, {rule['samples']} 天)")
    print("行事曆效應 (vs 前後 14 天一般上課日):")
    for e in r["effects"]:
        print(f"  {e['event']:<12} {e['n_days']:>3} 天  {e['total_pct']:+.1f}%")
