"""決策樹行事曆用電分析 API。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from webapi.deps import require_capability
from webapi.schemas import TreeAnalysis
from webapi.services import tree_service

router = APIRouter(prefix="/api/{network_id}/tree", tags=["tree"],
                   dependencies=[Depends(require_capability("tree"))])


@router.get("", response_model=TreeAnalysis)
def get_tree(
    target: str = Query("peak", pattern="^(avg|peak|daytime|evening)$"),
    feeder: str = Query("total"),
    depth: int = Query(3, ge=1, le=5),
    semweek: bool = Query(True),
) -> TreeAnalysis:
    try:
        return tree_service.get_analysis(target, feeder, depth, semweek)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - EMS 讀取/訓練失敗轉友善訊息
        raise HTTPException(status_code=400, detail=f"決策樹分析失敗:{exc}") from exc
