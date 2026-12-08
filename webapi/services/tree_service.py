"""決策樹行事曆用電分析 —— 包覆 networks.north.analysis.calendar_tree,補饋線名稱。"""
from __future__ import annotations

from networks.north.analysis import calendar_tree
from webapi import state
from webapi.schemas import TreeAnalysis, TreeFeederOption

_SOURCE = ("EMS 北電錶實測 2023/03–06 逐時 (11 饋線) 彙總為每日;僅約 4 個月、"
           "各含一次期中/期末考,考試週效應無法與季節完全分離,需更長資料驗證。")


def _feeder_options() -> list[TreeFeederOption]:
    model = state.get_base_model()
    opts = [TreeFeederOption(feeder="total", name="全校總量")]
    for c in calendar_tree.FEEDER_COLS:
        v = model.vcb(c)
        opts.append(TreeFeederOption(feeder=c, name=v.name if v else c))
    return opts


def get_analysis(target: str, series: str, max_depth: int, use_semweek: bool) -> TreeAnalysis:
    r = calendar_tree.analyze(target, series, max_depth, use_semweek)
    feeders = _feeder_options()
    name = next((f.name for f in feeders if f.feeder == series), series)
    return TreeAnalysis(**r, series_name=name, feeders=feeders, source=_SOURCE)
