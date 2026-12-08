"""把 EMS 原始 Excel 轉成精簡逐時資料檔 (git 追蹤),Excel 本身不進 git。

用法 (repo 根目錄,原始 Excel 放在 networks/{north,south}/dataset/):
    python tools/build_dataset.py

輸出 長格式 time|meter_id|kw|quality (讀值原封不動,未做任何清洗/平滑;quality 品質旗標自動判定,
格式與旗標規則見 networks/measurements.py;後端讀取後的處理與讀 Excel 時完全相同):
    networks/north/dataset/readings_hourly.csv  + .meta.json   (北:總盤 + 各 VCB 饋線逐時)
    networks/south/dataset/readings_hourly.csv  + .meta.json   (南:17 支電錶逐時)
電錶代碼須登錄於 networks/{north,south}/assets/meters.csv。轉完會重新讀回並與 Excel 逐值比對,不一致即報錯。
"""
import io
import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["BAYESGRID_FROM_EXCEL"] = "1"   # 強制從 Excel 讀


def _write_long(wide: pd.DataFrame, time_col: str, meters_csv: Path, out: Path) -> None:
    """寬表 → 長格式檔。先以 CSV 文字序列化 (保留讀值原始寫法,如 153 / 3.5),再轉長格式並標品質旗標。"""
    from networks import measurements as M
    text = pd.read_csv(io.StringIO(wide.to_csv(index=False)), dtype=str, keep_default_na=False)
    M.write_long(M.to_long(text, time_col, M.read_meters(meters_csv)), out)


def main():
    from networks.north.data import ems_loads as n
    from networks.south.data import meter_loads as s
    import glob

    # 北
    allr = n.read_feeder_ems_all_raw()
    main_raw = n._read_ems_raw()
    north_files = [Path(f).name for f in sorted(glob.glob(str(n._EMS_DIR / "11*(北)*")))]
    _write_long(allr, "dt", n.METERS_CSV, n.EMS_CSV)
    n.EMS_META.write_text(json.dumps({
        "files": north_files,
        "main_period": [str(main_raw["dt"].min()), str(main_raw["dt"].max())],
        "rows": len(allr),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # 南
    raw = s.read_raw()
    meta = s.dataset_meta()
    _write_long(raw.reset_index(), "t", s.METER_LIST, s.METERS_CSV)
    s.METERS_META.write_text(json.dumps({**meta, "rows": len(raw)}, ensure_ascii=False, indent=2), encoding="utf-8")

    # 讀回比對 (CSV 路徑)
    del os.environ["BAYESGRID_FROM_EXCEL"]
    n.read_feeder_ems_all_raw.cache_clear(); n._read_ems_raw.cache_clear(); s.read_raw.cache_clear(); s.dataset_meta.cache_clear()
    pd.testing.assert_frame_equal(n.read_feeder_ems_all_raw(), allr, check_dtype=False)
    pd.testing.assert_frame_equal(n._read_ems_raw(), main_raw.reset_index(drop=True), check_dtype=False)
    pd.testing.assert_frame_equal(s.read_raw(), raw, check_dtype=False, check_freq=False, check_names=False)
    assert s.dataset_meta() == meta | {"rows": len(raw)} or s.dataset_meta()["labels"] == meta["labels"]
    for p in (n.EMS_CSV, s.METERS_CSV):
        print(f"✓ {p.relative_to(ROOT)}  {p.stat().st_size / 1024:.0f} KB")
    print("✓ 讀回與 Excel 逐值一致")


if __name__ == "__main__":
    main()
