"""用電小助手 (本機展示版) —— 用中文問增設用電 / 可增設量 / 建物供電。

分工 (刻意不讓模型決定結論):
  語言模型 (Ollama)  只把問題整理成 {intent, building, add_kw},不產生任何對外文字。
  本程式             核對建物與 kW 真的出現在使用者的話裡 → 跑既有潮流服務 → 依門檻判定並組句。
故模型聽錯最多是「理解錯」,畫面會顯示理解內容供使用者核對,不會出現編造的數字或結論。

預設關閉;環境變數 ASSISTANT_ENABLED=1 才啟用 (見 .env.example)。線上部署不設即不開放。
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
import unicodedata
from functools import lru_cache
from typing import Optional

from webapi import state
from webapi.context import current_network
from webapi.schemas import (AssistantContext, AssistantOption, AssistantReply, AssistantRow, AssistantStatus,
                            BuildingLoadOverride, ScenarioRequest)
from webapi.services import scenario_service

# 判定門檻 (暫定,待營繕組確認)
WARN_PCT, LIMIT_PCT, V_MIN = 80.0, 100.0, 0.95
MAX_ADD_KW = 5000
INTENTS = ("add_load", "max_addable", "building_info", "other")
ASK_HELP = "我目前能回答三種問題:增設用電會不會過載、某棟還能增加多少用電、某棟由哪台變壓器供電。"
BASIS = "以 2023-05-30 14:00 全校尖峰模擬,不是即時資料"


class AssistantOffline(Exception):
    """Ollama 未啟動、模型未下載或逾時。"""


def enabled() -> bool:
    return os.getenv("ASSISTANT_ENABLED", "").strip().lower() in ("1", "true", "yes")


def _url() -> str:
    return os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


def _model() -> str:
    return os.getenv("ASSISTANT_MODEL", "qwen3:8b")


def _ollama(path: str, body: Optional[dict], timeout: float) -> dict:
    req = urllib.request.Request(f"{_url()}{path}", json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except (OSError, ValueError) as exc:   # URLError / HTTPError / timeout 皆為 OSError
        raise AssistantOffline(str(exc)) from exc


def get_status() -> AssistantStatus:
    if not enabled():
        return AssistantStatus(enabled=False, online=False)
    try:
        names = {m.get("name") for m in _ollama("/api/tags", None, 2).get("models", [])}
    except AssistantOffline:
        return AssistantStatus(enabled=True, online=False)
    return AssistantStatus(enabled=True, online=_model() in names or f"{_model()}:latest" in names)


# ---------- 建物目錄 ----------
_NAME = re.compile(r"^(.*?)\s*\(([A-Z]\d?)棟?(?:-(\d))?\)$")
_CODE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]\d?)\s*(?:棟(?:\s*-\s*(\d)(?!\d))?|-(\d)(?!\d))")
_ALIAS = {"圖書館": "圖書資訊館", "一舍": "學生宿舍(一)", "二舍": "學生宿舍(二)", "三舍": "學生宿舍(三)",
          "六舍": "學生宿舍(六)", "宿舍一": "學生宿舍(一)", "宿舍二": "學生宿舍(二)", "宿舍三": "學生宿舍(三)", "宿舍六": "學生宿舍(六)"}


@lru_cache(maxsize=1)
def _catalog() -> tuple[dict, ...]:
    """兩網所有負載點;建物代號全校不重複,故使用者不必先選南北網。"""
    from networks.registry import PROVIDERS
    out = []
    for nid in PROVIDERS:
        model = state.get_base_model(nid)
        trafos = {t.id: t for t in model.transformers}
        for b in model.buildings:
            m, t = _NAME.match(b.name), trafos[b.transformer_id]
            base, code, sub = m.groups() if m else (b.name, "", None)
            out.append({"net": nid, "id": b.id, "name": b.name, "base": base, "code": code, "sub": sub,
                        "kw": b.load_kw, "trafo": t.id, "kva": t.capacity_kva, "feeder": t.feeder_id, "vcb": t.vcb_id})
    return tuple(out)


def _match(text: str) -> list[dict]:
    """文字中提到的負載點。先看棟別代號 (A棟 / K棟-3 / H6-1),再看建物名稱。"""
    cat = _catalog()
    exact = [b for b in cat if b["name"] in text or b["id"] == text.strip()]
    if exact:
        return exact
    hits: list[dict] = []
    for m in _CODE.finditer(text):
        code, sub = m[1].upper(), m[2] or m[3]
        same = [b for b in cat if b["code"] == code]
        hits += [b for b in same if b["sub"] == sub] or same if sub else same
    if not hits:
        for k, v in _ALIAS.items():
            text = text.replace(k, v) if v not in text else text
        # 完整名稱優先;複合名稱 (餐旅/資管/休閒系) 任一段亦可
        hits = [b for b in cat if b["base"] in text]
        if not hits:
            hits = [b for b in cat if "/" in b["base"] and any(len(p) >= 2 and p in text for p in b["base"].split("/"))]
    return list({b["id"]: b for b in hits}.values())


def _short_name(base: str, message: str) -> bool:
    """建物名稱前兩字出現在話裡,且全校只有這個名稱以它開頭。"""
    head = base[:2]
    return head in message and len({b["base"] for b in _catalog() if b["base"].startswith(head)}) == 1


# ---------- 語言模型:只做理解 ----------
_SCHEMA = {"type": "object", "required": ["intent", "building", "add_kw"], "properties": {
    "intent": {"type": "string", "enum": list(INTENTS)},
    "building": {"type": ["string", "null"]},
    "add_kw": {"type": ["number", "null"]}}}


@lru_cache(maxsize=1)
def _system_prompt() -> str:
    names = sorted({f"{b['base']}={b['code']}棟" for b in _catalog()})
    return ("把使用者關於校園用電的問題整理成 JSON,不要回答問題。\n"
            "intent:\n"
            "- add_load:想增加、加裝、多用設備或負載,問可不可以、會不會過載、電壓如何 (沒說多少 kW 也算)\n"
            "- max_addable:問還能、最多、剩多少可以增加\n"
            "- building_info:問某一棟現在用電多少、目前負載、由哪台變壓器或哪條饋線供電、變壓器容量\n"
            "- other:其他,包括整個北/南電網的總覽、即時異常、電費、控制或修改設備、故障、短路、天氣、閒聊\n"
            "building:使用者說的建物名稱或棟別 (含 -1、-2 等編號),沒說填 null。\n"
            "add_kw:新增的總 kW。多台要相乘 (4台15kW=60),1MW=1000。沒說功率填 null,不可猜測。\n"
            "建物名單:" + "、".join(names))


def _understand(message: str) -> dict:
    r = _ollama("/api/chat", {
        "model": _model(), "stream": False, "think": False, "format": _SCHEMA, "keep_alive": "10m",
        "options": {"temperature": 0, "seed": 1, "num_ctx": 4096},
        "messages": [{"role": "system", "content": _system_prompt()}, {"role": "user", "content": message}]}, 60)
    try:
        d = json.loads(r["message"]["content"])
        name = str(d.get("building") or "")
        return {"intent": d["intent"] if d.get("intent") in INTENTS else "other",
                "building": "" if name.lower() in ("null", "none") else name, "add_kw": d.get("add_kw")}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"intent": "other", "building": "", "add_kw": None}


# ---------- 核對 kW:必須能由使用者寫的數字得出 ----------
_POWER = re.compile(r"(\d+(?:\.\d+)?)\s*(kw|千瓦|瓩|mw|百萬瓦|w(?![a-z])|瓦)", re.I)
_OTHER_UNIT = re.compile(r"馬力|\bhp\b|安培|\d\s*A(?![a-z])|冷凍噸|\d\s*(?:噸|RT)|kva|\d\s*度|kwh", re.I)


_COUNT = re.compile(r"(\d+|[一二兩三四五六七八九十]+)\s*(?:台|臺|支|座|組|部|個|間|盞|套|顆)")
_CN = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"兩": 2}


def _count(s: str) -> Optional[int]:
    """台數:阿拉伯數字或 99 以內的中文數字;看不懂回 None (由呼叫端反問)。"""
    if s.isdigit():
        return int(s)
    if "十" not in s:
        return _CN.get(s)
    a, _, b = s.partition("十")
    if (a and a not in _CN) or (b and b not in _CN):
        return None
    return _CN.get(a, 1) * 10 + _CN.get(b, 0)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)   # 全形數字 / 符號 → 半形
    return re.sub(r"(?<=\d),(?=\d{3})", "", text)


def _check_kw(message: str, llm_kw, awaiting_kw: bool) -> tuple[Optional[float], str]:
    """回傳 (kW, 問題說明)。只接受使用者明確寫出的功率,或「台數 × 單台功率」。"""
    if re.search(r"拿掉|減少|移除|拆除|拆掉|關掉", message):
        return None, "我目前只能計算「增加」用電。請告訴我要增加多少 kW。"
    if _OTHER_UNIT.search(message):
        return None, "我目前只能用 kW 計算,請把馬力、安培、冷凍噸、kVA 或度數換算成 kW 再告訴我。"
    if re.search(r"-\s*\d+(?:\.\d+)?\s*(?:kw|千瓦|瓩)", message, re.I):
        return None, "增加的用電要大於 0 kW。"
    found = _POWER.findall(message)
    if not found:
        bare = re.fullmatch(r"\D{0,6}(\d+(?:\.\d+)?)\D{0,3}", message.strip()) if awaiting_kw else None
        if not bare:
            return None, ""
        kw = float(bare[1])
    else:
        unit = {"kw": 1, "千瓦": 1, "瓩": 1, "mw": 1000, "百萬瓦": 1000, "w": .001, "瓦": .001}
        vals = {round(float(n) * unit[u.lower()], 6) for n, u in found}
        counts = {_count(n) for n in _COUNT.findall(message)}
        if len(counts) > 1:
            counts.discard(1)      # 「裝四台,一台18kW」的「一台」是單價說法
        ask = "我不確定總共要增加多少,請直接告訴我總 kW,例如「總共 60 kW」。"
        if len(vals) > 1 or len(counts) > 1 or None in counts:
            return None, ask
        val, n = vals.pop(), counts.pop() if counts else 1
        total = re.search(r"共|總|合計|加起來", message) is not None
        kw = val if total else val * n
        # 模型的理解必須一致 (W 為單位時,模型可能忘了換成 kW);不一致就反問,不自行挑一個
        same = isinstance(llm_kw, (int, float)) and any(abs(llm_kw * k - kw) < 1e-3 for k in ((1, .001) if val < 10 else (1,)))
        if not same and not awaiting_kw:
            return None, ask
    if not 0 < kw <= MAX_ADD_KW:
        return None, f"增加的用電請填 0 到 {MAX_ADD_KW} kW 之間。"
    return round(kw, 2), ""


# ---------- 計算 ----------
def _simulate(b: dict, add_kw: float) -> dict:
    tok = current_network.set(b["net"])
    try:
        c = scenario_service.run_scenario(ScenarioRequest(
            building_loads=[BuildingLoadOverride(building_id=b["id"], load_kw=b["kw"] + add_kw)]))
    finally:
        current_network.reset(tok)

    def pick(r):
        return {"trafo": next(t.load_ratio_percent for t in r.transformer_loadings if t.transformer_id == b["trafo"]),
                "feeder": next((f.load_ratio_percent for f in r.feeder_loadings if f.feeder_id == b["feeder"]), None),
                "volt": next(v.voltage_pu for v in r.building_voltages if v.building_id == b["id"])}
    return {"before": pick(c.base), "after": pick(c.scenario)}


def judge(trafo: float, feeder: Optional[float], volt: float) -> tuple[str, str]:
    """(等級, 理由)。等級:ok 可增設 / warn 需進一步確認 / bad 不建議。"""
    f = feeder or 0.0
    bad = [s for s, hit in (("變壓器會過載", trafo > LIMIT_PCT), ("饋線會過載", f > LIMIT_PCT),
                            (f"電壓低於 {V_MIN} pu", volt < V_MIN)) if hit]
    if bad:
        return "bad", "、".join(bad)
    warn = [s for s, hit in ((f"變壓器負載率超過 {WARN_PCT:.0f}%", trafo > WARN_PCT),
                             (f"饋線負載率超過 {WARN_PCT:.0f}%", f > WARN_PCT)) if hit]
    return ("warn", "、".join(warn)) if warn else ("ok", "變壓器、饋線與電壓都在範圍內")


@lru_cache(maxsize=256)
def _max_addable(building_id: str) -> int:
    """維持在「可增設」等級的最大整數 kW (二分搜尋)。"""
    from webapi.powerflow import PowerFlowError
    b = next(x for x in _catalog() if x["id"] == building_id)

    def ok(kw: int) -> bool:
        try:
            a = _simulate(b, kw)["after"]
        except PowerFlowError:   # 不收斂 = 遠超過可供電範圍
            return False
        return judge(a["trafo"], a["feeder"], a["volt"])[0] == "ok"
    lo, hi = 0, MAX_ADD_KW
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def _notes(b: dict) -> list[str]:
    out = [BASIS]
    if b["net"] == "north":
        # 北網量測到饋線 (VCB):只供一個負載點者才等於該棟實測,其餘為依容量分攤
        measured = sum(x["net"] == "north" and x["vcb"] == b["vcb"] for x in _catalog()) == 1
    else:
        from networks.south.data.meter_map import TRAFO_METERS
        measured = TRAFO_METERS.get(b["trafo"], {}).get("method") == "direct"
    if not measured:
        out.append("這棟的現有負載是推估值,接近上限時請現場量測")
    out.append("未檢查分電盤、開關與低壓電纜,正式增設仍須專業評估")
    return out


# ---------- 對話 ----------
def chat(message: str, ctx: Optional[AssistantContext] = None) -> AssistantReply:
    message = _norm(message.strip())
    ctx = ctx or AssistantContext()
    if ctx.building_id and message == ctx.building_id:       # 點選負載點按鈕:不必再問模型
        intent, sites, kw, kw_msg = ctx.intent or "building_info", _match(message), ctx.add_kw, ""
    else:
        u = _understand(message)
        intent, sites = u["intent"], _match(message)
        if not sites and u["building"]:      # 省略「棟」字 (例:A 加 50kW):代號確實出現在話裡才採用
            sites = [b for b in _match(u["building"]) if b["code"]
                     and (re.search(rf"(?<![A-Za-z0-9]){b['code']}(?![A-Za-z0-9])", message, re.I)
                          or _short_name(b["base"], message))]     # 或說了簡稱 (人文大樓 → 人文藝術大樓)
        # 正在補答上一題 (只回「A棟」或「50kW」) → 沿用上一題的意圖
        if ctx.awaiting == "kw" and intent == "other" and _check_kw(message, None, True) != (None, ""):
            intent = ctx.intent or intent
        elif ctx.awaiting == "building" and sites and len(message) <= 10:
            intent = ctx.intent or intent
        kw, kw_msg = _check_kw(message, u["add_kw"], ctx.awaiting == "kw") if intent == "add_load" else (None, "")
        if intent == "add_load" and kw is None and not kw_msg and ctx.awaiting == "building":
            kw = ctx.add_kw
        if not sites and intent != "other" and ctx.building_id and not u["building"]:
            sites = [b for b in _catalog() if b["id"] == ctx.building_id]
        if not sites and re.search(r"電網|電錶|[北南]網|全校", u["building"]):   # 問的是整個電網,不是某一棟
            intent = "other"
        if not sites and intent != "other" and "宿舍" in message:
            return AssistantReply(kind="ask", title="是哪一棟宿舍?", text="請告訴我一舍、二舍、三舍或六舍。",
                                  context=AssistantContext(intent=intent, add_kw=kw, awaiting="building"))
        if not sites and intent != "other" and u["building"]:
            return AssistantReply(kind="ask", title="找不到這棟建物", text=f"我找不到「{u['building']}」,請用棟別代號再說一次,例如「A棟」。",
                                  context=AssistantContext(intent=intent, add_kw=kw, awaiting="building"))
    if intent == "other":
        return AssistantReply(kind="help", title="這個問題我還不會", text=ASK_HELP)

    if not sites:
        return AssistantReply(kind="ask", title="是哪一棟?", text=kw_msg or "請告訴我建物名稱或棟別代號,例如「A棟」或「圖書館」。",
                              context=AssistantContext(intent=intent, add_kw=kw, awaiting="building"))
    if len({(b["base"], b["code"]) for b in sites}) > 1 and intent != "building_info":
        return _choose(intent, sites, kw, "你提到不只一棟,一次請選一個負載點。")
    if intent == "building_info":
        return AssistantReply(kind="info", title="、".join(dict.fromkeys(f"{b['base']}({b['code']}棟)" for b in sites)),
                              text="供電資料如下。",
                              rows=[AssistantRow(label=b["name"], value=f"{b['kw']} kW · {b['trafo']}({b['kva']:.0f} kVA)· {b['vcb']}") for b in sites],
                              notes=_notes(sites[0])[:-1], context=AssistantContext(building_id=sites[0]["id"] if len(sites) == 1 else None))
    if intent == "add_load" and kw is None:
        one = sites[0] if len(sites) == 1 else None
        return AssistantReply(kind="ask", title="要增加多少 kW?", understood=f"{sites[0]['base']}({sites[0]['code']}棟)" if not one else one["name"],
                              text=kw_msg or "沒有功率就無法判斷會不會過載。請告訴我總共多少 kW,例如「50 kW」。",
                              context=AssistantContext(intent=intent, building_id=sites[0]["id"], awaiting="kw", whole=not one))
    if ctx.whole and len(sites) == 1 and ctx.awaiting == "kw":   # 先前只說到「棟」,尚未選負載點
        sites = [b for b in _catalog() if b["code"] == sites[0]["code"]]
    if len(sites) > 1:
        return _choose(intent, sites, kw, "這棟有多個負載點,接在不同變壓器上,請選一個。")

    b = sites[0]
    keep = AssistantContext(intent=intent, building_id=b["id"])
    if intent == "max_addable":
        cap = _max_addable(b["id"])
        return AssistantReply(kind="result", level="info", understood=f"{b['name']},查可增設量", title=f"約可再增加 {cap} kW",
                              text=f"以變壓器和饋線不超過 {WARN_PCT:.0f}%、電壓不低於 {V_MIN} pu 計算。" if cap < MAX_ADD_KW - 1 else "超過可查詢範圍。",
                              rows=[AssistantRow(label="變壓器", value=f"{b['trafo']}({b['kva']:.0f} kVA)"),
                                    AssistantRow(label="現有負載", value=f"{b['kw']} kW")], notes=_notes(b), context=keep)
    from webapi.powerflow import PowerFlowError
    understood = f"{b['name']},增加 {kw:g} kW"
    try:
        r = _simulate(b, kw)
    except PowerFlowError:
        return AssistantReply(kind="result", level="bad", understood=understood, title="不建議直接增設",
                              text="增加量過大,潮流計算無法收斂。", notes=_notes(b), context=keep)
    x, y = r["before"], r["after"]
    level, why = judge(y["trafo"], y["feeder"], y["volt"])
    rows = [AssistantRow(label=f"變壓器 {b['trafo']}", value=f"{x['trafo']:.1f}% → {y['trafo']:.1f}%")]
    if y["feeder"] is not None:
        rows.append(AssistantRow(label="饋線負載率", value=f"{x['feeder']:.1f}% → {y['feeder']:.1f}%"))
    rows.append(AssistantRow(label="低壓側電壓", value=f"{x['volt']:.3f} → {y['volt']:.3f} pu"))
    if level != "ok":
        rows.append(AssistantRow(label="建議上限", value=f"約 {_max_addable(b['id'])} kW"))
    notes = _notes(b)
    if b["net"] == "north":
        notes.insert(1, "北電錶尖峰已超過契約容量,增設可能增加超約費用")
    return AssistantReply(kind="result", level=level, understood=understood, text=why + "。",
                          title={"ok": "可增設", "warn": "需進一步確認", "bad": "不建議直接增設"}[level],
                          rows=rows, notes=notes, context=keep)


def _choose(intent: str, sites: list[dict], kw: Optional[float], text: str) -> AssistantReply:
    return AssistantReply(kind="ask", title="是哪一個負載點?", text=text, understood=f"增加 {kw:g} kW" if kw else None,
                          options=[AssistantOption(id=b["id"], label=b["name"]) for b in sites],
                          context=AssistantContext(intent=intent, add_kw=kw, awaiting="building"))
