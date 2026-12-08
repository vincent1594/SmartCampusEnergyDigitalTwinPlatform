"""平台參數與假設值:讀 config/assumptions.toml (全平台唯一一份)。

用法:from webapi.assumptions import value;value("contract_capacity_kw") → 3250.0
前端讀自動產生的 webui/src/generated/assumptions.json (python -m tools.build_assumptions)。
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "assumptions.toml"
STATUSES = ("confirmed", "assumption", "setting")
REQUIRED = ("value", "unit", "label", "status", "source", "page", "group")


@lru_cache(maxsize=1)
def load() -> dict[str, dict]:
    with open(CONFIG, "rb") as f:
        data = tomllib.load(f)
    for key, item in data.items():
        missing = [k for k in REQUIRED if k not in item]
        if missing:
            raise ValueError(f"assumptions.toml [{key}] 缺欄位:{', '.join(missing)}")
        if item["status"] not in STATUSES:
            raise ValueError(f"assumptions.toml [{key}] status={item['status']} 需為 {'/'.join(STATUSES)}")
        if isinstance(item["value"], bool) or not isinstance(item["value"], (int, float)):
            raise ValueError(f"assumptions.toml [{key}] value 需為數字")
    return data


def value(key: str):
    """取參數值 (型別依 TOML:整數或小數)。key 不存在即拋 KeyError,避免靜默用錯預設。"""
    return load()[key]["value"]


def items() -> list[dict]:
    """全部參數 (含 key),依檔案順序。"""
    return [{"key": k, **v} for k, v in load().items()]
