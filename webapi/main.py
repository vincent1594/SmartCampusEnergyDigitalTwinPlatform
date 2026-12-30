"""Campus Electrical Digital Twin V1 —— FastAPI 進入點。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from functools import lru_cache

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from webapi import auth, state
from webapi.config import FRONTEND_ORIGINS
from webapi.routes import analytics, assets, assistant, buildings, dashboard, demand, eui, feedback, powerflow, scenario, settings, topology, tree


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 啟動時載入 base model 並算一次 base 潮流 (之後快取)
    state.init_state()
    # 背景預熱日曲線 24h 快照(非阻塞),讓首位使用者免等;失敗不影響服務
    import threading

    def _warm():
        from networks.registry import PROVIDERS
        from webapi.context import current_network
        from webapi.services import scenario_service
        for nid, prov in PROVIDERS.items():          # 各網日曲線 (有開放 daycurve 者)
            if "daycurve" not in getattr(prov, "CAPABILITIES", set()):
                continue
            tok = current_network.set(nid)
            try:
                scenario_service.run_forecast_day()
            except Exception:  # noqa: BLE001
                pass
            finally:
                current_network.reset(tok)
        # 預熱「能源管理」需量預測路徑:XGBoost 載模型 + EMS 讀檔 + 首日預測。
        # 這條路徑與上面的潮流暖機無關,不預熱則第一位開能源管理頁的人要現付冷啟動。
        # 日期對齊前端預設 (DemandManagement DATA_DEFAULT = 2023-06-08)。
        try:
            from webapi.services import demand_service
            from webapi.demand_config import CONTRACT_CAPACITY_KW, DEMAND_CHARGE_NT_PER_KW
            demand_service.get_status(CONTRACT_CAPACITY_KW, DEMAND_CHARGE_NT_PER_KW)
            demand_service.get_forecast("2023-06-08", CONTRACT_CAPACITY_KW, DEMAND_CHARGE_NT_PER_KW)
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_warm, daemon=True).start()
    yield


app = FastAPI(
    title="校園配電數位孿生平台 API",
    version="1.4.0",
    description="Campus Electrical Digital Twin V1 — Pandapower 為底層計算引擎,對外只暴露業務語意欄位。",
    lifespan=lifespan,
    dependencies=[Depends(auth.require_user)],   # 全站預設要登入;例外見 auth.PUBLIC
)

# 開發階段允許前端 (Vite 預設 5173) 跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=2000)   # 日曲線 24h 快照約 0.5 MB,壓縮後再傳

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(buildings.router)
app.include_router(assets.router)
app.include_router(topology.router)
app.include_router(powerflow.router)
app.include_router(scenario.router)
app.include_router(demand.router)
app.include_router(eui.router)
app.include_router(tree.router)
app.include_router(analytics.router)
app.include_router(settings.router)
app.include_router(feedback.router)
app.include_router(assistant.router)


@app.get("/api/networks", tags=["networks"])
def list_networks():
    """可切換的電網清單 (供前端南/北切換器)。"""
    from networks.registry import list_networks as _list
    return _list()


_campus_day_cache: dict = {}


@app.get("/api/measurements/quality", tags=["networks"])
def measurements_quality():
    """EMS 逐時量測資料品質 (長格式檔的品質旗標統計):南北各自期間、筆數、各旗標筆數與有問題的電錶。"""
    return _measurement_quality()


@lru_cache(maxsize=1)
def _measurement_quality() -> dict:
    from networks import measurements as M
    from networks.north.data import ems_loads as n
    from networks.south.data import meter_loads as s
    out = {}
    for net, path, meters_csv in (("north", n.EMS_CSV, n.METERS_CSV), ("south", s.METERS_CSV, s.METER_LIST)):
        meters = M.read_meters(meters_csv)
        out[net] = M.quality_summary(M.read_long(path, meters), meters)
    return out


@app.get("/api/assumptions", tags=["networks"])
def assumptions():
    """平台參數與假設值 (config/assumptions.toml):值、單位、狀態 (已確認 / 假設 / 平台設定)、出處。"""
    from webapi.assumptions import items
    return items()


@app.get("/api/campus/day-curve", tags=["networks"])
def campus_day_curve():
    """全校 (各網合計) 日負載曲線可選日期:各網 24h 皆有實測的共同日子,附合計 (同時) 尖峰。
    default = 合計尖峰最高、且任一網皆未經清洗修正的那天 (全校總覽雙曲線的基準日)。"""
    if "v" not in _campus_day_cache:
        import pandas as pd
        from networks.registry import PROVIDERS
        provs = [p for p in PROVIDERS.values() if hasattr(p, "hourly_total")]
        tot = pd.concat({p.NETWORK_ID: p.hourly_total() for p in provs}, axis=1).dropna()
        adj = set().union(*(p.adjusted_days() for p in provs))
        campus = tot.sum(axis=1)
        days = []
        for day, s in campus.groupby(campus.index.normalize()):
            if len(s) != 24:
                continue
            d = day.strftime("%Y-%m-%d")
            days.append({"date": d, "peak_kw": round(float(s.max()), 1), "peak_hour": int(s.idxmax().hour),
                         "adjusted": d in adj})
        ok = [x for x in days if not x["adjusted"]] or days
        _campus_day_cache["v"] = {"default": max(ok, key=lambda x: x["peak_kw"])["date"], "days": days,
                                  "networks": [p.NETWORK_ID for p in provs]}
    return _campus_day_cache["v"]


@app.get("/api/health", tags=["health"])
def health():
    from webapi.db import is_postgres
    return {"status": "ok", "db": "postgres" if is_postgres() else "sqlite"}
