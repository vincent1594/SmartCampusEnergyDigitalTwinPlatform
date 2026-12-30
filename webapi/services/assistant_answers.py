"""用電小助手 —— 各類問題的回答。每個 handler 呼叫既有服務取數字,依門檻組句;不含任何模型產生的文字。

handler(q: Query) -> AssistantReply,登記在 HANDLERS (鍵 = 模型可選的 intent)。
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Optional

from webapi import state
from webapi.assumptions import items as assumption_items, value as assume
from webapi.context import current_network
from webapi.powerflow import PowerFlowError
from webapi.schemas import (AssistantContext, AssistantLink, AssistantOption, AssistantReply, AssistantRow,
                            BuildingLoadOverride, DerAddition, PlanBuildingIn, PlanSimulateRequest, PlanTransformerIn, ScenarioRequest)
from webapi.services import assistant_parse as P

# 判定門檻 (暫定,待營繕組確認)
WARN_PCT, LIMIT_PCT, V_MIN, V_MAX = 80.0, 100.0, 0.95, 1.05
NETS = ("north", "south")
NET_NAME = {"north": "北電錶", "south": "南電錶"}
BASIS = "以 2023-05-30 14:00 全校尖峰計算,不是即時資料"
NO_LV = "未檢查分電盤、開關與低壓電纜,正式增設仍須專業評估"
VERDICT = {"ok": "可增設", "warn": "需進一步確認", "bad": "不建議直接增設"}
PAGES = {"/": "校園總覽", "/assets": "設備查詢", "/scenario": "規劃模擬", "/demand": "能源管理", "/eui": "用電強度",
         "/tree": "決策樹分析", "/alarms": "告警紀錄", "/report": "報表匯出", "/verify": "驗證中心"}


@dataclass
class Query:
    text: str
    sites: list[dict] = field(default_factory=list)
    llm_kw: Optional[float] = None

    @property
    def net(self) -> Optional[str]:
        return P.network(self.text, self.sites)

    @property
    def nets(self) -> tuple[str, ...]:
        return (self.net,) if self.net else NETS


def has(q: Query, pat: str) -> bool:
    return re.search(pat, q.text, re.I) is not None


def row(label: str, value) -> AssistantRow:
    return AssistantRow(label=label, value=str(value))


def link(path: str) -> AssistantLink:
    return AssistantLink(path=path, label=f"開啟「{PAGES[path]}」")


def nt(v: float) -> str:
    return f"{v / 10000:,.1f} 萬元" if abs(v) >= 10000 else f"{v:,.0f} 元"


@contextmanager
def on(net: str):
    tok = current_network.set(net)
    try:
        yield
    finally:
        current_network.reset(tok)


def info(title: str, text: str = "", **kw) -> AssistantReply:
    return AssistantReply(kind="info", title=title, text=text, **kw)


def ask(q: Query, title: str, text: str, awaiting: Optional[str] = None, **kw) -> AssistantReply:
    ctx = AssistantContext(pending=q.text[:700], awaiting=awaiting, building=q.sites[0]["name"] if len(q.sites) == 1 else None) if awaiting else None
    return AssistantReply(kind="ask", title=title, text=text, context=ctx, **kw)


def need_site(q: Query) -> Optional[AssistantReply]:
    """需要「單一負載點」的問題:缺建物或有多個負載點時反問;齊全回 None。"""
    if not q.sites:
        if "宿舍" in q.text:
            return ask(q, "是哪一棟宿舍?", "請告訴我一舍、二舍、三舍或六舍。", "building")
        return ask(q, "是哪一棟?", "請告訴我建物名稱或棟別代號,例如「A棟」或「圖書館」。", "building")
    if len(q.sites) > 1:
        same = len({b["code"] for b in q.sites}) == 1
        return ask(q, "是哪一個負載點?", "這棟有多個負載點,接在不同變壓器上,請選一個。" if same else "你提到不只一棟,一次請選一個負載點。",
                   options=[AssistantOption(label=b["name"], message=f"{b['name']}:{q.text}"[:400]) for b in q.sites])
    return None


def pick_net(q: Query, text: str) -> AssistantReply:
    return ask(q, "是北電錶還是南電錶?", text,
               options=[AssistantOption(label=NET_NAME[n], message=f"{NET_NAME[n]}:{q.text}"[:400]) for n in NETS])


def keep(b: dict) -> AssistantContext:
    return AssistantContext(building=b["name"])


# ==================== 增設類 what-if ====================
def simulate(b: dict, add_kw: float = 0, kva: Optional[float] = None, der: Optional[DerAddition] = None) -> dict:
    from webapi.services import scenario_service
    with on(b["net"]):
        c = scenario_service.run_scenario(ScenarioRequest(
            building_loads=[BuildingLoadOverride(building_id=b["id"], load_kw=b["kw"] + add_kw)] if add_kw else None,
            transformer_capacities={b["trafo"]: kva} if kva else None, ders=[der] if der else None))

    def pick(r):
        t = next(t for t in r.transformer_loadings if t.transformer_id == b["trafo"])
        return {"trafo": t.load_ratio_percent, "p": t.power_kw or 0.0,
                "feeder": next((f.load_ratio_percent for f in r.feeder_loadings if f.feeder_id == b["feeder"]), None),
                "volt": next(v.voltage_pu for v in r.building_voltages if v.building_id == b["id"])}
    return {"before": pick(c.base), "after": pick(c.scenario)}


def judge(trafo: float, feeder: Optional[float], volt: float) -> tuple[str, str]:
    """(等級, 理由)。等級:ok / warn 需進一步確認 / bad 不建議。"""
    f = feeder or 0.0
    bad = [s for s, hit in (("變壓器會過載", trafo > LIMIT_PCT), ("饋線會過載", f > LIMIT_PCT),
                            (f"電壓低於 {V_MIN} pu", volt < V_MIN), (f"電壓高於 {V_MAX} pu", volt > V_MAX)) if hit]
    if bad:
        return "bad", "、".join(bad)
    warn = [s for s, hit in ((f"變壓器負載率超過 {WARN_PCT:.0f}%", trafo > WARN_PCT),
                             (f"饋線負載率超過 {WARN_PCT:.0f}%", f > WARN_PCT)) if hit]
    return ("warn", "、".join(warn)) if warn else ("ok", "變壓器、饋線與電壓都在範圍內")


@lru_cache(maxsize=256)
def max_kw(building_id: str) -> int:
    """維持在「可增設」等級的最大整數 kW (二分搜尋)。"""
    b = next(x for x in P.catalog() if x["id"] == building_id)

    def ok(kw: int) -> bool:
        try:
            a = simulate(b, kw)["after"]
        except PowerFlowError:   # 不收斂 = 遠超過可供電範圍
            return False
        return judge(a["trafo"], a["feeder"], a["volt"])[0] == "ok"
    lo, hi = 0, P.MAX_ADD_KW
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def site_notes(b: dict) -> list[str]:
    if b["net"] == "north":   # 北網量測到饋線 (VCB):只供一個負載點者才等於該棟實測,其餘為依容量分攤
        measured = sum(x["net"] == "north" and x["vcb"] == b["vcb"] for x in P.catalog()) == 1
    else:
        from networks.south.data.meter_map import TRAFO_METERS
        measured = TRAFO_METERS.get(b["trafo"], {}).get("method") == "direct"
    return [BASIS] + ([] if measured else ["這棟的現有負載是推估值,接近上限時請現場量測"])


def change_rows(b: dict, r: dict) -> list[AssistantRow]:
    x, y = r["before"], r["after"]
    out = [row(f"變壓器 {b['trafo']}", f"{x['trafo']:.1f}% → {y['trafo']:.1f}%")]
    if y["feeder"] is not None:
        out.append(row("饋線負載率", f"{x['feeder']:.1f}% → {y['feeder']:.1f}%"))
    return out + [row("低壓側電壓", f"{x['volt']:.3f} → {y['volt']:.3f} pu")]


def add_load(q: Query) -> AssistantReply:
    kw, msg = P.power(q.text, q.llm_kw)
    ratio = P.ratio(q.text) if kw is None and not msg else None
    if not q.sites and ratio:
        return scale_load(q)
    if q.sites and kw is None and not ratio:
        one = q.sites[0]
        return ask(q, "要增加多少 kW?", msg or "沒有功率就無法判斷會不會過載。請告訴我總共多少 kW,例如「50 kW」。", "kw",
                   understood=one["name"] if len(q.sites) == 1 else f"{one['base']}({one['code']}棟)")
    if r := need_site(q):
        if msg:
            r.text = msg
        elif kw:
            r.understood = f"增加 {kw:g} kW"
        return r
    b = q.sites[0]
    if ratio:
        if ratio <= 1:
            return ask(q, "要增加多少 kW?", "我目前只能計算「增加」用電。", "kw", understood=b["name"])
        kw = round(b["kw"] * (ratio - 1), 1)
    understood = f"{b['name']},增加 {kw:g} kW" + (f"(現有 {b['kw']} kW 的 {ratio:g} 倍)" if ratio else "")
    notes = site_notes(b) + [NO_LV]
    try:
        r = simulate(b, kw)
    except PowerFlowError:
        return AssistantReply(kind="result", level="bad", understood=understood, title=VERDICT["bad"],
                              text="增加量過大,潮流計算無法收斂。", notes=notes, context=keep(b), link=link("/scenario"))
    y = r["after"]
    level, why = judge(y["trafo"], y["feeder"], y["volt"])
    rows = change_rows(b, r)
    if level != "ok":
        rows.append(row("建議上限", f"約 {max_kw(b['id'])} kW"))
    if b["net"] == "north":
        notes.insert(1, "北電錶尖峰已超過契約容量,增設可能增加超約費用")
    return AssistantReply(kind="result", level=level, understood=understood, title=VERDICT[level], text=why + "。",
                          rows=rows, notes=notes, context=keep(b), link=link("/scenario"))


def max_addable(q: Query) -> AssistantReply:
    if r := need_site(q):
        return r
    b = q.sites[0]
    cap = max_kw(b["id"])
    return AssistantReply(kind="result", level="info", understood=f"{b['name']},查可增設量", title=f"約可再增加 {cap} kW",
                          text=f"以變壓器和饋線不超過 {WARN_PCT:.0f}%、電壓不低於 {V_MIN} pu 計算。",
                          rows=[row("變壓器", f"{b['trafo']}({b['kva']:.0f} kVA)"), row("現有負載", f"{b['kw']} kW")],
                          notes=site_notes(b) + [NO_LV], context=keep(b), link=link("/scenario"))


def _trafo_size(q: Query, b: dict) -> AssistantReply:
    """要換多大才夠:由小到大試標準容量,找第一個在「可增設」等級的。"""
    kw, msg = P.power(q.text, q.llm_kw)
    if kw is None:
        return ask(q, "要增加多少 kW?", msg or "請告訴我要增加的總用電,我再找出足夠的變壓器容量。", "kw", understood=f"{b['name']},現為 {b['kva']:.0f} kVA")
    for kva in (k for k in (200, 300, 400, 500, 600, 750, 1000, 1250, 1500, 2000) if k >= b["kva"]):
        try:
            r = simulate(b, kw, kva)
        except PowerFlowError:
            continue
        if judge(*(r["after"][k] for k in ("trafo", "feeder", "volt")))[0] == "ok":
            return AssistantReply(kind="result", level="info", title="現有容量就夠" if kva == b["kva"] else f"至少 {kva} kVA", understood=f"{b['name']}增加 {kw:g} kW",
                                  text=f"變壓器負載率約 {r['after']['trafo']:.1f}%。", rows=change_rows(b, r), context=keep(b), link=link("/scenario"),
                                  notes=site_notes(b) + ["只試算常見容量,實際以新機規格為準"])
    return AssistantReply(kind="result", level="bad", title="只換變壓器不夠", text="換到 2000 kVA 仍超過範圍,可能受饋線或電壓限制。", context=keep(b), link=link("/scenario"))


def replace_trafo(q: Query) -> AssistantReply:
    if r := need_site(q):
        return r
    b, kva = q.sites[0], P.kva(q.text)
    if not kva and has(q, r"多大|多少|什麼容量"):
        return _trafo_size(q, b)
    if not kva or not 50 <= kva <= 5000:
        return ask(q, "要換成多大容量?", "請告訴我新變壓器的 kVA(50 到 5000),例如「500 kVA」。", "kva", understood=f"{b['name']},現為 {b['kva']:.0f} kVA")
    kw, msg = P.power(q.text, q.llm_kw, strict=False)
    if msg:
        return ask(q, "要增加多少 kW?", msg, "kw", understood=b["name"])
    try:
        r = simulate(b, kw or 0, kva)
    except PowerFlowError:
        return AssistantReply(kind="result", level="bad", title="不可行", text="潮流計算無法收斂。", context=keep(b), link=link("/scenario"))
    y = r["after"]
    level, why = judge(y["trafo"], y["feeder"], y["volt"])
    return AssistantReply(kind="result", level=level, title={"ok": "容量足夠", "warn": "需進一步確認", "bad": "容量仍不足"}[level], text=why + "。",
                          understood=f"{b['trafo']}({b['name']})由 {b['kva']:.0f} 換成 {kva:.0f} kVA" + (f",並增加 {kw:g} kW" if kw else ""),
                          rows=change_rows(b, r), notes=site_notes(b) + ["只改變容量,沿用原機阻抗與損耗;實際以新機規格為準"],
                          context=keep(b), link=link("/scenario"))


def solar_storage(q: Query) -> AssistantReply:
    ess = has(q, r"儲能|電池|充電|放電")
    kw, msg = P.power(q.text, q.llm_kw, strict=False)
    if kw is None and not msg and (has(q, r"現有|目前|哪些|哪裡|哪幾|哪棟|有沒有|多少(太陽|儲能)|幾(組|台)") or not q.sites and not has(q, r"裝|加|設")):
        from webapi.services import asset_service
        with on("north"):
            ders = asset_service.list_der()
        kinds = {"pv": "太陽能", "ess": "儲能", "gen": "發電機"}
        tot = {k: sum(d.rating_kw for d in ders if d.kind == k) for k in kinds}
        return info("校內的太陽能與儲能", "、".join(f"{n} {tot[k]:.0f} kW" for k, n in kinds.items() if tot[k]),
                    rows=[row(f"{d.building}棟 {d.name}", f"{kinds.get(d.kind, d.kind)} {d.rating_kw:.0f} kW" + (f"/{d.energy_kwh:.0f} kWh" if d.energy_kwh else "")) for d in ders],
                    notes=["額定容量,非目前發電量;設備資料來自竣工圖"], link=link("/"))
    if q.sites and kw is None:
        return ask(q, "要裝多少 kW?", msg or f"請告訴我{'儲能充放電' if ess else '太陽能發電'}功率,例如「100 kW」。", "kw", understood=q.sites[0]["base"])
    if r := need_site(q):
        return r
    b = q.sites[0]
    charge = ess and has(q, r"充電") and not has(q, r"放電")
    try:
        r = simulate(b, der=DerAddition(kind="ess" if ess else "pv", transformer_id=b["trafo"], p_kw=-kw if charge else kw))
    except PowerFlowError:
        return AssistantReply(kind="result", level="bad", title="不建議", text="潮流計算無法收斂。", context=keep(b), link=link("/scenario"))
    y = r["after"]
    level, why = judge(y["trafo"], y["feeder"], y["volt"])
    rows = change_rows(b, r)
    if y["p"] < -0.5:
        level = "warn" if level == "ok" else level
        why += f";發電大於當地用電,約 {-y['p']:.0f} kW 會逆送回高壓側"
        rows.append(row("逆送功率", f"{-y['p']:.0f} kW"))
    what = "儲能充電" if charge else "儲能放電" if ess else "太陽能發電"
    return AssistantReply(kind="result", level=level, title={"ok": "設備可承受", "warn": "需進一步確認", "bad": "不建議"}[level], text=why + "。",
                          understood=f"{b['name']},{what} {kw:g} kW", rows=rows, context=keep(b), link=link("/scenario"),
                          notes=site_notes(b) + ["只看單一時刻的功率,不含日照變化、儲能電量、發電收益與回收年限", "併網須符合台電規定"])


def scale_load(q: Query) -> AssistantReply:
    from webapi.services import scenario_service
    ratio = P.ratio(q.text)
    if not ratio or not 0.1 <= ratio <= 5:
        return ask(q, "總負載要變成多少?", "請用百分比或倍數告訴我,例如「北電錶總負載增加 20%」。")
    rows, worst, whys = [], "ok", []
    for n in q.nets:
        with on(n):
            base = state.get_base_result(n)
            try:
                c = scenario_service.run_scenario(ScenarioRequest(total_load_kw=base.total_load_kw * ratio))
            except PowerFlowError:
                worst = "bad"; whys.append(f"{NET_NAME[n]}潮流無法收斂"); continue
        x, y = c.base, c.scenario
        lv, why = judge(y.max_transformer_load_ratio_percent, y.max_feeder_load_ratio_percent, y.min_voltage_pu)
        worst = max(worst, lv, key=("ok", "warn", "bad").index)
        whys.append(f"{NET_NAME[n]}{why}")
        rows += [row(f"{NET_NAME[n]}總負載", f"{x.total_load_kw:,.0f} → {y.total_load_kw:,.0f} kW"),
                 row(f"{NET_NAME[n]}最高變壓器負載率", f"{x.max_transformer_load_ratio_percent:.1f}% → {y.max_transformer_load_ratio_percent:.1f}%"),
                 row(f"{NET_NAME[n]}最低電壓", f"{x.min_voltage_pu:.3f} → {y.min_voltage_pu:.3f} pu")]
    return AssistantReply(kind="result", level=worst, title={"ok": "設備可承受", "warn": "需進一步確認", "bad": "會超過設備範圍"}[worst],
                          text=";".join(whys) + "。", understood=f"{'、'.join(NET_NAME[n] for n in q.nets)}總負載 × {ratio:g}",
                          rows=rows, notes=[BASIS, "各棟依現況比例一起增減"], link=link("/scenario"))


def new_building(q: Query) -> AssistantReply:
    from webapi.services import plan_service
    kva, (kw, msg) = P.kva(q.text), P.power(q.text, q.llm_kw, strict=False)
    if not kva or kw is None:
        return ask(q, "新建物的規格是?", msg or "請在一句話裡告訴我變壓器 kVA 和預估用電 kW,例如「北電錶新建一棟,變壓器 1000 kVA、用電 400 kW、電纜 200 公尺」。")
    if q.net == "south":
        return info("南電錶還不能模擬新建物", "平台的新建物模擬目前只支援北電錶。", link=link("/scenario"))
    q = Query(f"北電錶:{q.text}", [], q.llm_kw)
    m = P.meters(q.text) or 100.0
    with on(q.net):
        try:
            r = plan_service.simulate_plan(PlanSimulateRequest(buildings=[PlanBuildingIn(
                id="NEW", name="新建物", cable_length_m=m, transformers=[PlanTransformerIn(capacity_kva=kva, load_kw=kw)])]))
        except PowerFlowError:
            return AssistantReply(kind="result", level="bad", title="不可行", text="潮流計算無法收斂。", link=link("/scenario"))
    t, f, v = r.added_transformers[0].load_ratio_percent, r.added_feeders[0].load_ratio_percent, r.building_loadings[0].voltage_pu
    level, why = judge(t, f, v)
    return AssistantReply(kind="result", level=level, title={"ok": "可以供電", "warn": "需進一步確認", "bad": "規格不足"}[level], text=why + "。",
                          understood=f"{NET_NAME[q.net]}新增一棟,{kva:.0f} kVA、{kw:g} kW、電纜 {m:g} 公尺",
                          rows=[row("新變壓器負載率", f"{t:.1f}%"), row("進站電纜負載率", f"{f:.1f}%"), row("低壓側電壓", f"{v:.3f} pu")],
                          notes=[BASIS, "新建物模擬只支援北電錶", "假設自受電匯流排新拉一路 60 mm² 電纜、功率因數 0.9" + ("" if P.meters(q.text) else "、長度 100 公尺")], link=link("/scenario"))


# ==================== 現況查詢 ====================
def overview(q: Query) -> AssistantReply:
    from webapi.services import dashboard_service
    d = {}
    for n in q.nets:
        with on(n):
            d[n] = dashboard_service.get_summary()
    load, imp = sum(x.total_load_kw for x in d.values()), sum(x.grid_import_kw for x in d.values())
    q_imp = sum(x.grid_import_kvar for x in d.values())
    name = NET_NAME[q.net] if q.net else "全校"
    rows = [row(f"{NET_NAME[n]}負載", f"{x.total_load_kw:,.0f} kW") for n, x in d.items()] if not q.net else []
    loss, pf, co2 = sum(x.system_loss_kw for x in d.values()), imp / (imp ** 2 + q_imp ** 2) ** .5, imp * assume("co2_kg_per_kwh")
    rows += [row("向台電購電", f"{imp:,.0f} kW"), row("線路與變壓器損耗", f"{loss:.0f} kW"),
             row("功率因數", f"{pf:.3f}"), row("最低電壓", f"{min(x.min_voltage_pu for x in d.values()):.3f} pu"),
             row("最高變壓器負載率", f"{max(x.max_transformer_load_ratio_percent for x in d.values()):.1f}%"),
             row("最高饋線負載率", f"{max(x.max_feeder_load_ratio_percent for x in d.values()):.1f}%"),
             row("碳排放", f"約 {co2:,.0f} kg CO₂e/小時"),
             row("設備數", f"{sum(x.transformer_count for x in d.values())} 台變壓器、{sum(x.vcb_count for x in d.values())} 個 VCB")]
    title = (f"{name}損耗 {loss:.0f} kW" if has(q, r"損耗|線損") else f"{name}每小時約排碳 {co2:,.0f} kg" if has(q, r"碳")
             else f"{name}功率因數 {pf:.3f}" if has(q, r"功率因數|功因") else f"{name}總負載 {load:,.0f} kW")
    return info(title, "", rows=rows, notes=[BASIS], link=link("/"))


def ranking(q: Query) -> AssistantReply:
    low = has(q, r"最低|最輕|最少|最小|最閒|最空|最省|最不|用電少|後(五|5|三|3)名|省電")
    rs = {n: state.get_base_result(n) for n in q.nets}
    scope = NET_NAME[q.net] if q.net else "全校"
    if has(q, r"電壓|壓降"):
        v = sorted(((b.voltage_pu, b.building_name) for r in rs.values() for b in r.building_voltages), reverse=has(q, r"電壓.{0,3}最高|最高.{0,3}電壓"))[:5]
        return info(f"{scope}電壓{'最高' if len(v) > 1 and v[0][0] > v[-1][0] else '最低'}:{v[0][1]}", f"{v[0][0]:.3f} pu(正常範圍 {V_MIN}~{V_MAX})",
                    rows=[row(n, f"{x:.3f} pu") for x, n in v], notes=[BASIS], link=link("/"))
    if has(q, r"饋線|線路|電纜"):
        v = sorted(((f.load_ratio_percent, f"{NET_NAME[n][0]} {f.feeder_name}") for n, r in rs.items() for f in r.feeder_loadings), reverse=not low)[:5]
        what = "饋線負載率"
    elif has(q, r"變壓器|變電|設備|負載率"):
        v = sorted(((t.load_ratio_percent, f"{t.transformer_name}({t.capacity_kva:.0f} kVA)") for r in rs.values() for t in r.transformer_loadings), reverse=not low)[:5]
        what = "變壓器負載率"
    else:
        agg: dict[str, float] = {}
        codes = {b["code"] for b in q.sites}     # 點名兩棟以上 → 只比這幾棟
        if len(codes) > 1:
            scope = "這幾棟中"
        for b in P.catalog():
            if b["net"] in rs and (len(codes) < 2 or b["code"] in codes):
                k = f"{b['base']}({b['code']}棟)"
                agg[k] = agg.get(k, 0) + b["kw"]
        v = sorted(((kw, k) for k, kw in agg.items()), reverse=not low)[:5]
        return info(f"{scope}用電{'最低' if low else '最高'}:{v[0][1]}", f"{v[0][0]:,.0f} kW", rows=[row(k, f"{kw:,.0f} kW") for kw, k in v],
                    notes=[BASIS, "同一棟的多個負載點已合計;北電錶各棟多為推估"], link=link("/"))
    return info(f"{scope}{what}{'最低' if low else '最高'}:{v[0][1]}", f"{v[0][0]:.1f}%", rows=[row(k, f"{x:.1f}%") for x, k in v], notes=[BASIS], link=link("/assets"))


def alarms(q: Query) -> AssistantReply:
    out = []
    for n in q.nets:
        r = state.get_base_result(n)
        out += [(t.load_ratio_percent > 100, t.transformer_name, f"負載率 {t.load_ratio_percent:.1f}%") for t in r.transformer_loadings if t.load_ratio_percent >= 80]
        out += [(f.load_ratio_percent > 100, f.feeder_name, f"負載率 {f.load_ratio_percent:.1f}%") for f in r.feeder_loadings if f.load_ratio_percent >= 80]
        out += [(False, b.building_name, f"電壓 {b.voltage_pu:.3f} pu") for b in r.building_voltages if b.voltage_pu < V_MIN]
    out.sort(key=lambda x: not x[0])
    peak = max(state.get_base_result(n).max_transformer_load_ratio_percent for n in q.nets)
    return AssistantReply(kind="info", level="warn" if out else "ok", title=f"尖峰負載下有 {len(out)} 項超過門檻" if out else "尖峰負載下沒有告警",
                          text="" if out else f"所有設備負載率都低於 80%(最高 {peak:.1f}%),電壓也正常。",
                          rows=[row(a, b) for _, a, b in out[:8]], notes=[BASIS + ",無法偵測目前的異常"], link=link("/alarms"))


def building_info(q: Query) -> AssistantReply:
    if not q.sites:
        return need_site(q)
    from webapi.services import building_service
    title = "、".join(dict.fromkeys(f"{b['base']}({b['code']}棟)" for b in q.sites))
    if len(q.sites) == 1:
        b = q.sites[0]
        with on(b["net"]):
            d = building_service.get_building(b["id"])
        return info(title if not b["sub"] else b["name"], f"目前負載 {b['kw']} kW。", context=keep(b), notes=site_notes(b), link=link("/"),
                    rows=[row("供電路徑", " → ".join(n.name for n in d.supply_path)), row("變壓器", f"{b['trafo']}({b['kva']:.0f} kVA)"),
                          row("斷路器", d.vcb_name), row("功率因數", d.power_factor)]
                    + ([row("樓地板面積", f"{d.floor_area_m2:,.0f} m²")] if d.floor_area_m2 else [])
                    + [row(s.name, f"{s.rating_kw:.0f} kW") for s in d.local_sources])
    return info(title, f"合計負載 {sum(b['kw'] for b in q.sites):,.1f} kW。", notes=site_notes(q.sites[0]), link=link("/"),
                rows=[row(b["name"], f"{b['kw']} kW · {b['trafo']}({b['kva']:.0f} kVA)· {b['vcb']}") for b in q.sites])


def feeder(q: Query) -> AssistantReply:
    """饋線 / VCB 資料;說了新長度則模擬。"""
    from webapi.services import asset_service, scenario_service
    v, m = P.vcb(q.text), P.meters(q.text)
    if v and not q.net:
        if int(v[3:]) > 6:
            q = Query(f"北電錶:{q.text}", q.sites, q.llm_kw)
        else:
            return pick_net(q, f"兩邊都有 {v}。")
    found = []
    for n in q.nets:
        with on(n):
            fs = asset_service.list_feeders()
            found += [(n, f) for f in fs if (f.vcb_id == v if v else f.id in {b["feeder"] for b in q.sites} if q.sites else True)]
            if v:
                vd = next((x for x in asset_service.list_vcbs() if x.id == v), None)
    if v and vd is None:
        return info(f"{NET_NAME[q.net]}沒有 {v}", "請確認斷路器編號。", link=link("/assets"))
    if m and len(found) != 1:
        return ask(q, "是哪一條饋線?", "這樣會對到不只一條饋線,請改用單一建物來指定,例如「A棟的饋線改成 500 公尺」。")
    if m:
        n, f = found[0]
        if not 1 <= m <= 20000:
            return ask(q, "長度是多少?", "請填 1 到 20000 公尺。")
        with on(n):
            c = scenario_service.run_scenario(ScenarioRequest(feeder_lengths={f.id: m}))
        ids = {b["id"] for b in P.catalog() if b["feeder"] == f.id and b["net"] == n}
        lo = [min((x.voltage_pu for x in r.building_voltages if x.building_id in ids), default=r.min_voltage_pu) for r in (c.base, c.scenario)]
        load = [next(x.load_ratio_percent for x in r.feeder_loadings if x.feeder_id == f.id) for r in (c.base, c.scenario)]
        level, why = judge(0, load[1], lo[1])
        return AssistantReply(kind="result", level=level, title={"ok": "影響在範圍內", "warn": "需進一步確認", "bad": "不建議"}[level],
                              text=("饋線負載率與末端電壓都在範圍內" if level == "ok" else why) + "。", understood=f"饋線 {f.name} 由 {f.length_m:.0f} 改為 {m:g} 公尺",
                              rows=[row("饋線負載率", f"{load[0]:.1f}% → {load[1]:.1f}%"), row("末端最低電壓", f"{lo[0]:.4f} → {lo[1]:.4f} pu"),
                                    row("系統損耗", f"{c.base.system_loss_kw:.1f} → {c.scenario.system_loss_kw:.1f} kW")], notes=[BASIS], link=link("/scenario"))
    rows = [row(f"{NET_NAME[n][0]} {f.name}", f"{f.length_m:.0f} m · {f.cross_section_mm2 or '—'} mm² · 負載率 {f.load_ratio_percent or 0:.1f}%") for n, f in found[:8]]
    note = ["長度為推估值,未實際量測"]
    if v:
        names = [b["name"] for b in P.catalog() if b["net"] == q.net and b["vcb"] == v]
        return info(f"{NET_NAME[q.net]} {vd.name}", f"供 {len(names)} 個負載點、{vd.transformer_count} 台變壓器,合計 {vd.total_connected_load_kw:,.0f} kW。",
                    rows=[row("供電對象", "、".join(names) or "電容器補償")] + rows, notes=[BASIS] + note, link=link("/assets"))
    if len(found) > 8:
        note.insert(0, f"共 {len(found)} 條,只列前 8 條;可指定建物或 VCB")
    return info(f"{q.sites[0]['base']}的饋線" if q.sites else "饋線清單", "", rows=rows, notes=note, link=link("/assets"))


# ==================== 故障 / 短路 ====================
def fault(q: Query) -> AssistantReply:
    from webapi.services import contingency_service
    v = P.vcb(q.text)
    if v and not q.net:
        if int(v[3:]) > 6:
            q = Query(f"北電錶:{q.text}", q.sites, q.llm_kw)
        else:
            return pick_net(q, f"兩邊都有 {v}。")
    data = {}
    for n in q.nets:
        with on(n):
            data[n] = contingency_service.run_n1()
    if v or q.sites:
        rows = data[q.net]["rows"]
        if v:
            r = next((x for x in rows if x["kind"] == "vcb" and x["target"] == v), None)
        else:
            if len({b["trafo"] for b in q.sites}) > 1:
                return need_site(Query(q.text, list({b["trafo"]: b for b in q.sites}.values())))
            r = next((x for x in rows if x["kind"] == "trafo" and x["target"] == q.sites[0]["trafo"]), None)
        if r is None:
            return info(f"{NET_NAME[q.net]}沒有這個設備", "請確認編號。", link=link("/scenario"))
        return AssistantReply(kind="result", level="bad" if r["severity"] == "critical" else "warn" if r["lost_kw"] else "info", understood=f"{NET_NAME[q.net]},{r['label']}",
                              title=f"會停電 {r['lost_kw']:,.0f} kW" if r["lost_kw"] else "不會造成建物停電",
                              text=f"約占{NET_NAME[q.net]}負載 {r['lost_share_pct']}%。" if r["lost_kw"] else "、".join(r["issues"]),
                              rows=[row("停電範圍", "、".join(r["buildings"]) or "無"), row("其餘設備最高負載率", f"{r['max_transformer_load_pct']}%"), row("其餘最低電壓", f"{r['min_voltage_pu']} pu")],
                              notes=[BASIS, "系統為輻射狀,沒有備援線路可轉供"], link=link("/scenario"))
    kind = "vcb" if has(q, r"vcb|斷路器") else "feeder" if has(q, r"電纜|饋線") else "trafo" if has(q, r"變壓器") else None
    allr = [(n, x) for n, d in data.items() for x in d["rows"]
            if kind is None or x["kind"] == kind or (kind == "feeder" and x["also"])]     # 與 VCB 同影響的電纜併在 VCB 列
    top = sorted(allr, key=lambda t: -t[1]["lost_kw"])[:5]
    n, r = top[0]
    name = lambda x: "、".join(x["also"]) if kind == "feeder" and x["also"] else x["label"]
    return AssistantReply(kind="result", level="info", title=f"影響最大:{NET_NAME[n]} {name(r)}", text=f"會停電 {r['lost_kw']:,.0f} kW,包括{'、'.join(r['buildings'])}。",
                          rows=[row(f"{NET_NAME[a][0]} {name(x)}", f"{x['lost_kw']:,.0f} kW") for a, x in top], notes=[BASIS, "依停電負載排序,一次只考慮一個設備故障"], link=link("/scenario"))


def short_circuit(q: Query) -> AssistantReply:
    from webapi.services import shortcircuit_service as sc
    d, data = sc.DEFAULTS, {}
    for n in q.nets:
        with on(n):
            data[n] = sc.run_short_circuit(d["s_sc_mva"], d["rx"], d["hv_rating_ka"], d["lv_rating_ka"])
    notes = [f"斷路器額定為工程假設(高壓 {d['hv_rating_ka']:g} kA、低壓 {d['lv_rating_ka']:g} kA),請以現場銘牌核對"]
    lv = {"ok": "ok", "warn": "warn", "fail": "bad"}
    word = {"ok": "遮斷容量足夠", "warn": "遮斷容量接近上限", "fail": "遮斷容量不足"}
    if q.sites:
        ids = {b["trafo"] for b in q.sites}
        hit = sorted((r for r in data[q.sites[0]["net"]]["rows"] if r["transformer"] in ids), key=lambda r: -r["usage_pct"])
        w = hit[0]
        return AssistantReply(kind="result", level=lv[w["status"]], title=word[w["status"]], understood=f"{q.sites[0]['base']}({q.sites[0]['code']}棟)低壓主斷路器",
                              rows=[row(r["transformer"], f"{r['ikss_ka']} kA / {r['rating_ka']:g} kA({r['usage_pct']:.0f}%)") for r in hit], notes=notes, link=link("/scenario"))
    allr = [(n, r) for n, x in data.items() for r in x["rows"]]
    bad = sorted((t for t in allr if t[1]["status"] != "ok"), key=lambda t: -t[1]["usage_pct"])
    st = "fail" if any(r["status"] == "fail" for _, r in bad) else "warn" if bad else "ok"
    n_fail = sum(r["status"] == "fail" for _, r in bad)
    return AssistantReply(kind="result", level=lv[st], title=f"{n_fail} 處遮斷容量不足" if n_fail else word[st],
                          text=f"共檢查 {len(allr)} 處,{len(bad) - n_fail} 處接近上限。",
                          rows=[row("高壓側最大短路電流", f"{max(x['max_hv_ka'] for x in data.values())} kA"), row("低壓側最大短路電流", f"{max(x['max_lv_ka'] for x in data.values())} kA")]
                          + [row(f"{NET_NAME[n][0]} {r['transformer'] or r['bus']}", f"{r['ikss_ka']} kA({r['usage_pct']:.0f}%)") for n, r in bad[:5]], notes=notes, link=link("/scenario"))


# ==================== 設備汰換 / 規格 ====================
def _spec_filter(items: list, q: Query) -> list:
    codes = {b["code"] for b in q.sites}
    return [x for x in items if not codes or any(re.match(rf"{c}(?!\d)", x.building) for c in codes)]


def replacement(q: Query) -> AssistantReply:
    from webapi.services import replacement_service as R
    money = not has(q, r"先換|優先") and has(q, r"划得來|回收|回本|成本|多少錢|花費|費用|預算|划算|省")
    items, econ = [], []
    for n in q.nets:
        with on(n):
            items += R.replacement_priority()
            econ.append(R.replacement_economics())
    if money:
        e = sorted(_spec_filter([x for r in econ for x in r.items], q), key=lambda x: x.payback_years if x.payback_years is not None else 1e9)
        if not e:
            return info("沒有這棟的變壓器規格資料", link=link("/assets"))
        cap = sum(r.high_risk_capex_nt for r in econ)
        return info(f"回收最快:{e[0].building} {e[0].tag}", f"約 {e[0].payback_years} 年回收。" if e[0].payback_years else "節省的電費不足以回收。",
                    rows=[row(f"{x.building} {x.tag}", f"{nt(x.capex_nt)} · {f'{x.payback_years} 年' if x.payback_years else '無法回收'}") for x in e[:5]]
                    + ([row(f"高風險 {sum(r.high_risk_count for r in econ)} 台總費用", nt(cap))] if not q.sites else []),
                    notes=["單價、電價與損耗都是規劃假設,實際以報價為準"], link=link("/assets"))
    items = sorted(_spec_filter(items, q), key=lambda x: -x.risk_score)
    if not items:
        return info("沒有這棟的變壓器規格資料", link=link("/assets"))
    return info(f"最優先:{items[0].building} {items[0].tag}", items[0].reason, notes=["依屆齡、負載、溫度、效率加權排序;權重為工程假設"], link=link("/assets"),
                rows=[row(f"{x.building} {x.tag}", f"風險{x.risk_level} {x.risk_score:.0f} 分 · {x.age_years if x.age_years is not None else '?'} 年") for x in items[:6]])


def equipment(q: Query) -> AssistantReply:
    from webapi.services import asset_service
    items = []
    for n in q.nets:
        with on(n):
            items += asset_service.list_transformer_specs()
    items = _spec_filter(items, q)
    if not items:
        return info("沒有這棟的變壓器規格資料", link=link("/assets"))
    brand = [x for x in items if x.brand and len(x.brand) >= 2 and x.brand.lower() in q.text.lower()]
    if brand:
        return info(f"{brand[0].brand}變壓器共 {len(brand)} 台", "", link=link("/assets"), notes=["只列前 8 台"] if len(brand) > 8 else [],
                    rows=[row(f"{x.building} {x.tag}", f"{x.year} 年 · {x.capacity_kva} kVA {x.trafo_type}") for x in brand[:8]])
    if has(q, r"最老|最舊|最久"):
        items = sorted(items, key=lambda x: x.year or "9999")
        return info(f"最老:{items[0].building} {items[0].tag}", f"{items[0].year} 年出廠。", link=link("/assets"),
                    rows=[row(f"{x.building} {x.tag}", f"{x.year} 年 · {x.capacity_kva} kVA") for x in items[:6]])
    return info(f"{q.sites[0]['base']}的變壓器規格" if q.sites else f"變壓器規格(共 {len(items)} 台)", "", link=link("/assets"),
                rows=[row(f"{x.building} {x.tag}", f"{x.brand} {x.year} 年 · {x.capacity_kva} kVA {x.trafo_type} · {x.temperature_c or '?'}°C") for x in items[:8]],
                notes=(["只列前 8 台,完整清單請開啟設備查詢"] if len(items) > 8 else []) + ["銘牌與當年量測資料"])


# ==================== 契約 / 需量 / 電費 (只有北電錶) ====================
NORTH_ONLY = "契約、需量與電費目前只有北電錶的資料"


def _no_south(q: Query, what: str, path: str) -> Optional[AssistantReply]:
    if q.sites and what != "行事曆分析":
        return info(f"沒有單棟的{what}資料", f"{what}是以整個北電錶計算,無法拆到單棟。", link=link(path))
    return info(f"南電錶沒有{what}資料", f"目前只有北電錶可以查詢{what}。", link=link(path)) if q.net == "south" else None


def _contract_rate() -> tuple[float, float]:
    from webapi.demand_config import CONTRACT_CAPACITY_KW, DEMAND_CHARGE_NT_PER_KW
    from webapi.services import settings_service
    return (float(settings_service.get("demand.contract_kw", CONTRACT_CAPACITY_KW)), float(settings_service.get("demand.rate", DEMAND_CHARGE_NT_PER_KW)))


def contract(q: Query) -> AssistantReply:
    from webapi.services import contract_service
    if r := _no_south(q, "契約容量", "/demand"):
        return r
    now, rate = _contract_rate()
    new = P.power(q.text, None, strict=False)[0] if has(q, r"改|調|變|訂|降|提高") else None
    new = new if new and new >= 500 else None
    with on("north"):
        def opt(kw):
            return contract_service.optimize(kw, rate, int(assume("contract_high_months")), assume("contract_offseason_ratio"))
        c = opt(now)
        alt = opt(new) if new and abs(new - now) > 0.5 else None
    months = [row(f"{m.month} 實測最高需量", f"{m.peak_kw:,.0f} kW" + (f"(超約 {m.overshoot_kw:.0f} kW,估罰 {nt(m.penalty_nt)})" if m.overshoot_kw > 0 else "")) for m in c.measured]
    notes = ["每年費用用 4 個月實測外推,屬估算", "逐時平均需量低於台電 15 分鐘需量,實際超約可能更高", NORTH_ONLY]
    if alt:
        diff = alt.current_annual_nt - c.current_annual_nt
        return AssistantReply(kind="result", level="info", title=f"每年約{'多' if diff > 0 else '少'}付 {nt(abs(diff))}", understood=f"契約容量由 {now:,.0f} 改為 {new:,.0f} kW",
                              rows=[row("現況年費用", nt(c.current_annual_nt)), row("改後年費用", nt(alt.current_annual_nt)), row("費用最低的契約", f"{c.recommended_contract_kw:,.0f} kW")], notes=notes, link=link("/demand"))
    if has(q, r"最佳|最划算|最省|建議|該訂|訂多少|調整|改成|改多少|要不要|怎麼訂"):
        return AssistantReply(kind="result", level="info", title=f"費用最低約為 {c.recommended_contract_kw:,.0f} kW", text=f"比現在的 {now:,.0f} kW 每年約省 {nt(c.annual_savings_nt)}。",
                              rows=[row("現況年費用", nt(c.current_annual_nt)), row("其中超約罰款", nt(c.current_penalty_nt)), row("最佳年費用", nt(c.recommended_annual_nt)), row("削峰到契約內可省", nt(c.peakshave_savings_nt))] + months,
                              notes=notes, link=link("/demand"))
    over = [m for m in c.measured if m.overshoot_kw > 0]
    return AssistantReply(kind="info", level="warn" if over else "ok", title=f"契約容量 {now:,.0f} kW", text=f"實測 {len(c.measured)} 個月中有 {len(over)} 個月超約。" if over else "實測月份都沒有超約。",
                          rows=months, notes=[notes[1], "資料為 2023 年 3–6 月,不是目前月份", NORTH_ONLY], link=link("/demand"))


def _in_data(d: str) -> bool:
    return "2023-03-01" <= d <= "2023-06-30"


def demand(q: Query) -> AssistantReply:
    from webapi.services import demand_service
    if r := _no_south(q, "需量預測", "/demand"):
        return r
    d = P.day(q.text) or "2023-06-08"
    now, rate = _contract_rate()
    with on("north"):
        f = demand_service.get_forecast(d, now, rate)
    if not _in_data(d):
        return AssistantReply(kind="info", title=f"{d} 沒有可靠的預測", text=f"模型只學過 2023 年 3–6 月,套到這一天得到 {f.peak_kw:,.0f} kW,但不適合拿來判斷會不會超約。",
                              understood=f"{d} 的需量", notes=["需要更新電表資料並重新訓練模型,才能預測現在或未來", NORTH_ONLY], link=link("/demand"))
    peak = f.actual_peak_kw or f.peak_kw
    over = max(0.0, peak - now)
    rows = [row("實測最高需量", f"{f.actual_peak_kw:,.0f} kW")] if f.actual_peak_kw else []
    rows += [row("模型預測最高", f"{f.peak_kw:,.0f} kW({f.peak_hour}:00)"), row("契約容量", f"{now:,.0f} kW")]
    if f.mape_pct is not None:
        rows.append(row("預測平均誤差", f"{f.mape_pct}%"))
    if over or has(q, r"卸載|降載|關哪|削峰|減少"):
        rows += [row(f"尖峰用電 {x.feeder_name}", f"{x.demand_kw:,.0f} kW") for x in f.peak_feeders[:3]]
    return AssistantReply(kind="result", level="bad" if over else "warn" if peak > now * assume("demand_warn_ratio") else "ok",
                          title=f"超約 {over:,.0f} kW" if over else "沒有超約", text="" if P.day(q.text) else "你沒有指定日期,以下用資料中需量最高的一天。",
                          understood=f"北電錶 {d} 的需量", rows=rows, notes=["結論以實測值判斷" if f.actual_peak_kw else "結論以模型預測判斷", NORTH_ONLY], link=link("/demand"))


def bill(q: Query) -> AssistantReply:
    from webapi.services import bill_service
    if r := _no_south(q, "電費", "/demand"):
        return r
    mo = P.month(q.text)
    if not mo:
        return ask(q, "要算哪一個月?", "請告訴我月份,目前可試算 2023 年 3 到 6 月。",
                   options=[AssistantOption(label=f"2023 年 {m} 月", message=f"2023年{m}月:{q.text}"[:400]) for m in (3, 4, 5, 6)])
    if not "2023-03" <= mo <= "2023-06":
        return info(f"{mo} 沒有可靠的電費資料", "只有 2023 年 3–6 月有電表資料可供試算,也沒有即時用電,無法估算其他月份。", understood=f"北電錶 {mo} 電費", notes=[NORTH_ONLY], link=link("/demand"))
    now, _ = _contract_rate()
    with on("north"):
        b = bill_service.compute_bill(mo, now)
    return info(f"約 {nt(b.total)}", "由模型預測用電試算,不是電費單金額。", understood=f"北電錶 {mo} 電費", link=link("/demand"),
                rows=[row(f"{x.period}電費", f"{nt(x.charge)}({x.kwh:,.0f} 度)") for x in b.energy_lines] + [row("基本電費", nt(b.basic_charge)), row("超約罰款", nt(b.overshoot_penalty))],
                notes=["電價為預設範例值,請依台電最新電價校正", "模型會低估尖峰,超約罰款可能偏低;實測超約可問「契約有沒有超約」", NORTH_ONLY])


# ==================== 用電分析 ====================
def eui(q: Query) -> AssistantReply:
    from webapi.services import eui_service
    rs = {}
    for n in q.nets:
        with on(n):
            rs[n] = eui_service.get_eui()
    bs = [b for r in rs.values() for b in r.buildings]
    bench = next(iter(rs.values())).benchmark
    notes = [f"參考基準 {bench:g} 為全國大專參考值", "北電錶各棟年用電量為推估,南電錶為電錶實測"]
    if q.sites:
        codes = {b["code"] for b in q.sites}
        hit = [b for b in bs if b.letter in codes]
        if not hit:
            return info("沒有這棟的用電強度資料", link=link("/eui"))
        b = hit[0]
        return info(f"{b.name}({b.letter}棟)用電強度 {b.eui}", "單位為每平方公尺每年度數,數字越高越耗電。", notes=notes, link=link("/eui"),
                    rows=[row("年用電量", f"{b.annual_kwh:,.0f} 度"), row("樓地板面積", f"{b.floor_area_m2:,.0f} m²"), row("與參考基準比", "高於基準" if b.eui > bench else "低於基準")]
                    + ([] if b.area_reliable else [row("提醒", "面積偏小,數字僅供參考")]))
    if has(q, r"全校|整體|北電錶|南電錶") and not has(q, r"最|哪"):
        return info("、".join(f"{NET_NAME[n]} {r.campus_eui}" for n, r in rs.items()), "整體用電強度,單位為每平方公尺每年度數。", notes=notes, link=link("/eui"))
    if has(q, r"平均|基準|標準"):
        over = sorted((b for b in bs if b.eui > bench), key=lambda b: -b.eui)
        return info(f"{len(over)} 棟高於參考基準", f"基準為 {bench:g} 度/m²·年。", notes=notes, link=link("/eui"),
                    rows=[row(f"{b.name}({b.letter}棟)", f"{b.eui}" + ("" if b.area_reliable else "(面積偏小)")) for b in over[:8]])
    low = has(q, r"最低|最省|最少|最不|最小")
    top = sorted(bs, key=lambda b: b.eui if low else -b.eui)[:6]
    return info(f"用電強度最{'低' if low else '高'}:{top[0].name}({top[0].letter}棟)", f"{top[0].eui} 度/m²·年", notes=notes, link=link("/eui"),
                rows=[row(f"{NET_NAME[n]}整體", r.campus_eui) for n, r in rs.items()] + [row(f"{b.name}({b.letter}棟)", f"{b.eui}" + ("" if b.area_reliable else "(面積偏小)")) for b in top])


def calendar(q: Query) -> AssistantReply:
    from webapi.services import tree_service
    if r := _no_south(q, "行事曆分析", "/tree"):
        return r
    v = P.vcb(q.text) or (q.sites[0]["vcb"] if q.sites else None)
    with on("north"):
        t = tree_service.get_analysis("peak", "total", 3, True)
    val = lambda e: e.feeder_pct.get(v) if v else e.total_pct
    rows = [row(f"{e.event}({e.n_days} 天)", f"{val(e):+.1f}%") for e in t.effects if val(e) is not None]
    if not rows:
        return info(f"{v} 沒有行事曆分析資料", link=link("/tree"))
    return info(f"{v or '北電錶'}:行事曆對尖峰用電的影響", "和前後 14 天的一般上課日相比。", rows=rows, link=link("/tree"),
                notes=["只有 2023 年 3–6 月的資料,每種考試週只出現一次,無法確定是考試造成", "考試週日期為暫定"])


def history(q: Query) -> AssistantReply:
    """某日 / 某時的實測總負載;沒給日期則回全校尖峰日。"""
    from networks.registry import get_provider
    d, h = P.day(q.text), P.hour(q.text)
    given = d is not None or has(q, r"最高|歷史|紀錄")
    d = d or "2023-05-30"
    if q.sites:
        return info("沒有單棟的歷史查詢", "目前只能查北電錶、南電錶或全校合計的逐時實測。", link=link("/"))
    rows, vals = [], {}
    for n in q.nets:
        s = get_provider(n).hourly_total()
        x = s[s.index.strftime("%Y-%m-%d") == d].dropna()
        if len(x):
            vals[n] = x
            rows += [row(f"{NET_NAME[n]}最高", f"{x.max():,.0f} kW({x.idxmax().hour}:00)"), row(f"{NET_NAME[n]}最低", f"{x.min():,.0f} kW({x.idxmin().hour}:00)")]
            if h is not None and (x.index.hour == h).any():
                rows.insert(0, row(f"{NET_NAME[n]} {h}:00", f"{x[x.index.hour == h].iloc[0]:,.0f} kW"))
    span = "北電錶 2023-03-01~06-30、南電錶 2022-08-01~2023-09-30"
    if not vals:
        return info(f"{d} 沒有實測資料", f"資料期間:{span}。", link=link("/"))
    tot = sum(vals.values()) if len(vals) == len(q.nets) else None
    if tot is not None and len(vals) > 1:
        tot = tot.dropna()
    missing = [NET_NAME[n] for n in q.nets if n not in vals]
    if tot is not None and len(tot):
        if h is not None and (tot.index.hour == h).any():
            title = f"{d} {h}:00 為 {tot[tot.index.hour == h].iloc[0]:,.0f} kW"
        else:
            title = f"{d} 最高 {tot.max():,.0f} kW({tot.idxmax().hour}:00)"
    else:
        title = f"{d} 只有部分資料"
    return info(title, "" if given else "你沒有指定日期,以下是全校合計用電最高的一天。", rows=rows, understood=f"{NET_NAME[q.net] if q.net else '全校'} {d} 實測負載",
                notes=[f"資料期間:{span}"] + ([f"{'、'.join(missing)}當天沒有資料"] if missing else []), link=link("/"))


def data_source(q: Query) -> AssistantReply:
    from webapi.services import asset_service
    if q.sites:
        b = q.sites[0]
        with on(b["net"]):
            rep = asset_service.meter_report()
        rep = rep if isinstance(rep, dict) else rep.model_dump()
        ids = {x["trafo"] for x in q.sites}
        rs = [r for r in rep["rows"] if r["transformer"] in ids]
        return info(f"{b['base']}({b['code']}棟)的負載來源", "", rows=[row(r["transformer"], f"{'、'.join(r['meters'])};{r['note']}" if r.get("note") else "、".join(r["meters"])) for r in rs], link=link("/verify"))
    from webapi.main import measurements_quality
    m, rows = measurements_quality(), []
    for n in q.nets:
        x = m[n]
        rows += [row(f"{NET_NAME[n]}期間", f"{x['start'][:10]} ~ {x['end'][:10]}"), row(f"{NET_NAME[n]}正常比例", f"{x['ok_pct']}%({x['meters']} 支電錶)")]
    return info("資料來自 EMS 電錶逐時實測", "北電錶量到各饋線,單棟多為推估;南電錶多數可對應到變壓器。目前沒有即時資料。", rows=rows, link=link("/verify"))


# ==================== 說明 ====================
GLOSSARY: list[tuple[str, str, str]] = [
    (r"n\s*-\s*1", "N-1 分析", "假設任何一個設備故障停用,檢查會停多少電、其餘設備會不會過載。"),
    (r"潮流", "潮流計算", "依電網接線和各棟用電,算出每條線路、每台變壓器的負載和各處電壓。"),
    (r"負載率", "負載率", "設備目前的負載占額定容量的比例。本平台 80% 以上列為注意,超過 100% 為過載。"),
    (r"(?<![a-z])pu(?![a-z])|標么", "pu(標么值)", "實際值除以額定值。電壓 1.00 pu 就是額定電壓,一般希望在 0.95 到 1.05 之間。"),
    (r"功率因數|功因", "功率因數", "真正做功的電力占總電力的比例,越接近 1 越好;太低會增加線路損耗。"),
    (r"需量", "需量", "一段時間內的平均用電功率,台電以 15 分鐘計。每月最高需量超過契約容量就會加收費用。"),
    (r"超約", "超約", "最高需量超過契約容量。台電會對超過的部分加倍計收基本電費。"),
    (r"契約", "契約容量", "和台電約定的最高用電功率。訂太高多付基本電費,訂太低會有超約費用。"),
    (r"eui|用電強度", "EUI(用電強度)", "每平方公尺樓地板面積一年用多少度電,用來比較不同大小建物的耗電程度。"),
    (r"遮斷", "遮斷容量", "斷路器能安全切斷的最大電流。短路電流超過它,斷路器可能無法切斷故障。"),
    (r"短路", "短路電流", "發生短路時流過的極大電流,用來確認斷路器是否夠力。"),
    (r"vcb|真空斷路", "VCB", "真空斷路器,裝在高壓側,故障時切斷整條饋線。"),
    (r"饋線", "饋線", "從受電站送電到各棟變電站的高壓電纜。"),
    (r"kva", "kVA 和 kW", "kW 是真正做功的功率;kVA 是設備要承受的總功率,變壓器容量用 kVA 表示。kW = kVA × 功率因數。"),
    (r"kwh|度電|一度", "度(kWh)", "用電量單位。1 kW 的設備用 1 小時就是 1 度。"),
    (r"儲能", "儲能", "用電池在離峰充電、尖峰放電,可降低最高需量。"),
    (r"逆送", "逆送", "太陽能發電大於當地用電時,電力反向送回上一級電網。"),
    (r"決策樹", "決策樹", "把日子依上課日、週末、考試週等條件分組,找出哪些因素影響用電。"),
    (r"尖峰|離峰", "尖峰與離峰", "台電依時段訂不同電價,尖峰最貴、離峰最便宜。"),
    (r"變壓器", "變壓器", "把 11.4 kV 高壓電降成各棟使用的低壓電。"),
]
HOWTO: list[tuple[str, str, str]] = [
    (r"意見|回饋|評分|留言", "/", "校園總覽的「意見回饋」可以評分和留言。"),
    (r"匯出|下載|報表|csv|excel", "/report", "到「報表匯出」先預覽,再下載 CSV;有變壓器、規格、汰換、建築、饋線、告警、契約和系統摘要。"),
    (r"模擬|情境|規劃|新建", "/scenario", "到「規劃模擬」在左側設定變更,按「執行模擬」,右側會顯示前後比較。"),
    (r"契約|電費|需量|費率", "/demand", "到「能源管理」填入契約容量和費率試算;按「存為預設」可保留校正值。"),
    (r"設備|變壓器|汰換|規格", "/assets", "到「設備查詢」用上方分頁切換建築、變壓器、VCB、饋線與汰換工具。"),
    (r"告警|警報", "/alarms", "到「告警紀錄」查看負載率 80% 以上或電壓偏低的設備。"),
    (r"決策樹|行事曆", "/tree", "到「決策樹分析」在左側選擇用電指標和分析對象。"),
    (r"可信|來源|驗證|待辦", "/verify", "到「驗證中心」查看每個數字是實測、推算還是假設。"),
    (r"強度|eui", "/eui", "到「用電強度」查看各棟比較,也可以匯出 CSV。"),
    (r"地圖|單線圖|曲線|切換|總覽", "/", "在「校園總覽」點建物看供電關係;拖曳日負載曲線可看不同時段;上方可切換地圖、單線圖和南北電錶。"),
]


def _assumption(text: str) -> Optional[dict]:
    """依名稱找參數 (契約容量 / 排碳係數 / 電價…):比對雙字詞重疊,至少兩個才算。"""
    grams = {text[i:i + 2] for i in range(len(text) - 1)}
    score = lambda x: len(grams & {x["label"][i:i + 2] for i in range(len(x["label"]) - 1)})
    best = max(assumption_items(), key=score)
    return best if score(best) >= 2 else None


def explain(q: Query) -> AssistantReply:
    if has(q, r"係數|單價|電價|費率|參數|門檻|假設|權重") and (a := _assumption(q.text)):
        st = {"confirmed": "已確認", "assumption": "假設,待校正", "setting": "平台設定"}[a["status"]]
        return info(f"{a['label']}:{a['value']:g} {a['unit']}", a.get("note", ""), rows=[row("狀態", st), row("來源", a["source"])], link=link("/verify"))
    for pat, title, text in GLOSSARY:
        if has(q, pat):
            return info(title, text)
    return howto(q)


def howto(q: Query) -> AssistantReply:
    for pat, path, text in HOWTO:
        if has(q, pat):
            return info(f"在「{PAGES[path]}」", text, link=link(path))
    return menu("我可以幫你查這些", "點一個例子,或直接用平常的說法問。")


SUGGEST = ["A棟加200kW會過載嗎?", "J棟還能增加多少用電?", "全校用電狀況如何?", "哪台變壓器負載最高?", "哪個設備故障影響最大?", "哪幾台變壓器該優先換?", "契約容量訂多少最划算?", "哪棟用電強度最高?"]


def menu(title: str, text: str) -> AssistantReply:
    return AssistantReply(kind="help", title=title, text=text, options=[AssistantOption(label=s, message=s) for s in SUGGEST])


def other(q: Query) -> AssistantReply:
    if has(q, r"關掉|關閉|切掉|斷電|打開|開啟|啟動|切斷|送電|復電|幫我(改|換|設|關|開|調)|修改|刪除"):
        return menu("我不能操作或修改設備", "我只能查詢和模擬。需要操作設備請聯絡管理人員。")
    if has(q, r"現在|目前|即時|剛剛|今天|昨天|正在"):
        return menu("我沒有即時資料", "資料是 2022–2023 年的電表紀錄,看不到目前的用電或異常。")
    return menu("這個問題我不會", "我只能回答校園用電相關的問題,例如:")


HANDLERS: dict[str, Callable[[Query], AssistantReply]] = {
    "add_load": add_load, "max_addable": max_addable, "replace_trafo": replace_trafo, "solar_storage": solar_storage,
    "scale_load": scale_load, "new_building": new_building, "overview": overview, "ranking": ranking, "alarms": alarms,
    "building_info": building_info, "feeder": feeder, "fault": fault, "short_circuit": short_circuit, "replacement": replacement,
    "equipment": equipment, "contract": contract, "demand": demand, "bill": bill, "eui": eui, "calendar": calendar,
    "history": history, "data_source": data_source, "explain": explain, "howto": howto, "other": other,
}
