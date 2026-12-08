"""Dashboard:9 個 KPI,全部取自 base model + 已快取的 base 潮流結果。"""
from __future__ import annotations

from webapi import state
from webapi.schemas import DashboardSummary

def _load_basis() -> str:
    """負載基準(情境/時點)說明 —— 由作用中電網 provider 提供 (南北各自)。"""
    try:
        return state.get_base().provider.load_basis()
    except Exception:  # noqa: BLE001
        return ""


def get_summary() -> DashboardSummary:
    model = state.get_base_model()
    result = state.get_base_result()
    return DashboardSummary(
        building_count=len(model.buildings),
        substation_count=len({t.substation_bus for t in model.transformers}),
        transformer_count=len(model.transformers),
        feeder_count=len(model.feeders),
        vcb_count=len(model.vcbs),
        total_load_kw=result.total_load_kw,
        total_load_kvar=result.total_load_kvar,
        system_loss_kw=result.system_loss_kw,
        system_loss_kvar=result.system_loss_kvar,
        grid_import_kw=result.grid_import_kw,
        grid_import_kvar=result.grid_import_kvar,
        min_voltage_pu=result.min_voltage_pu,
        max_transformer_load_ratio_percent=result.max_transformer_load_ratio_percent,
        max_feeder_load_ratio_percent=result.max_feeder_load_ratio_percent,
        status=result.status,
        load_basis=_load_basis(),
    )
