"""由 config/assumptions.toml 產生前端用的 webui/src/generated/assumptions.json。

執行 (repo 根目錄):
    python -m tools.build_assumptions          # 重產並寫檔
    python -m tools.build_assumptions --check  # 只比對;過時則以非 0 結束 (CI 亦由 tests 檢查)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "webui" / "src" / "generated" / "assumptions.json"


def render() -> str:
    from webapi.assumptions import items
    return json.dumps(items(), ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    new = render()
    old = OUT.read_text(encoding="utf-8") if OUT.exists() else None
    if "--check" in sys.argv[1:]:
        if old != new:
            print(f"✗ {OUT.relative_to(REPO)} 與 config/assumptions.toml 不一致,請執行 python -m tools.build_assumptions")
            return 1
        print(f"✓ {OUT.relative_to(REPO)} 已是最新")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(new, encoding="utf-8", newline="\n")
    print(f"✓ 已寫入 {OUT.relative_to(REPO)}({len(new):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
