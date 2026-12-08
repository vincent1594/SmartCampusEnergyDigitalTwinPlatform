"""需量 / 契約容量 API (營繕組)。

GET /api/demand                     現況需量 vs 契約 (預設契約/費率取 demand_config)
GET /api/demand/forecast?date=...   某日逐時需量預測 + 超約評估 + 卸載建議

contract_kw / rate 可由 query 覆寫,讓營繕組以自家合約數字試算 (不改後端設定)。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from webapi.assumptions import value as assume
from webapi.deps import require_capability
from webapi.demand_config import CONTRACT_CAPACITY_KW, DEMAND_CHARGE_NT_PER_KW, WINDOW_NOTE
from webapi.schemas import (
    BillRequest,
    ContractOptimization,
    DemandForecast,
    DemandStatus,
    MonthlyBill,
    TariffInfo,
)
from webapi.services import bill_service, contract_service, demand_service

router = APIRouter(prefix="/api/{network_id}/demand", tags=["demand"],
                   dependencies=[Depends(require_capability("demand"))])


def _default_contract() -> float:
    from webapi.services import settings_service
    return float(settings_service.get("demand.contract_kw", CONTRACT_CAPACITY_KW))


def _default_rate() -> float:
    from webapi.services import settings_service
    return float(settings_service.get("demand.rate", DEMAND_CHARGE_NT_PER_KW))


@router.get("/", response_model=DemandStatus)
def get_demand(
    contract_kw: Optional[float] = Query(None, gt=0),
    rate: Optional[float] = Query(None, ge=0),
) -> DemandStatus:
    # 未帶參數 → 用已存設定(營繕組校正過的)為預設,否則回退常數
    return demand_service.get_status(
        contract_kw if contract_kw is not None else _default_contract(),
        rate if rate is not None else _default_rate(),
    )


@router.get("/forecast", response_model=DemandForecast)
def get_demand_forecast(
    date: str = Query(..., description="YYYY-MM-DD"),
    contract_kw: float = Query(CONTRACT_CAPACITY_KW, gt=0),
    rate: float = Query(DEMAND_CHARGE_NT_PER_KW, ge=0),
) -> DemandForecast:
    try:
        return demand_service.get_forecast(date, contract_kw, rate)
    except Exception as exc:  # noqa: BLE001 - 日期格式/預測失敗轉友善訊息
        raise HTTPException(status_code=400, detail=f"需量預測失敗:{exc}") from exc


@router.get("/optimize", response_model=ContractOptimization)
def get_optimize(
    contract_kw: float = Query(CONTRACT_CAPACITY_KW, gt=0),
    rate: float = Query(DEMAND_CHARGE_NT_PER_KW, ge=0),
    high_months: int = Query(assume("contract_high_months"), ge=0, le=12, description="全年高需量月數 (假設)"),
    offseason_ratio: float = Query(assume("contract_offseason_ratio"), ge=0.0, le=1.0, description="離峰季尖峰/夏季尖峰 (假設)"),
) -> ContractOptimization:
    """契約容量最佳化:掃契約求基本電費+全年超約罰款最小者。"""
    try:
        return contract_service.optimize(contract_kw, rate, high_months, offseason_ratio)
    except Exception as exc:  # noqa: BLE001 - 轉友善訊息
        raise HTTPException(status_code=400, detail=f"契約最佳化失敗:{exc}") from exc


@router.get("/tariff", response_model=TariffInfo)
def get_tariff() -> TariffInfo:
    """時間電價預設費率 + 時段窗格說明 (供前端預填可編輯表單)。"""
    return TariffInfo(rates=bill_service.default_rates(), window_note=WINDOW_NOTE)


@router.post("/bill", response_model=MonthlyBill)
def post_bill(req: BillRequest) -> MonthlyBill:
    """時間電價 月電費試算。"""
    try:
        return bill_service.compute_bill(req.month, req.contract_capacity_kw, req.rates)
    except Exception as exc:  # noqa: BLE001 - 月份格式/預測失敗轉友善訊息
        raise HTTPException(status_code=400, detail=f"電費試算失敗:{exc}") from exc
