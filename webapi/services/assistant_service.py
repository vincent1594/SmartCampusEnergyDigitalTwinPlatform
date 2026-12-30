"""用電小助手 (本機展示版) —— 用中文問平台上的各種功能。

分工 (刻意不讓模型決定結論):
  語言模型 (Ollama)     只把問題整理成 {intent, building, add_kw},不產生任何對外文字。
  assistant_parse      從使用者的話取出建物 / 功率 / 日期,與模型理解對不起來就反問。
  assistant_answers    呼叫既有服務取數字,依門檻判定並組句。
故模型聽錯最多是「理解錯」,畫面會顯示理解內容供使用者核對,不會出現編造的數字或結論。

預設關閉;環境變數 ASSISTANT_ENABLED=1 才啟用 (見 .env.example)。線上部署不設即不開放。
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from functools import lru_cache
from typing import Optional

from webapi.schemas import AssistantContext, AssistantReply, AssistantStatus
from webapi.services import assistant_answers as A, assistant_parse as P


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


# ---------- 語言模型:只做理解 ----------
_SCHEMA = {"type": "object", "required": ["intent", "building", "add_kw"], "properties": {
    "intent": {"type": "string", "enum": list(A.HANDLERS)},
    "building": {"type": ["string", "null"]},
    "add_kw": {"type": ["number", "null"]}}}

_PROMPT = """把使用者關於校園用電平台的問題整理成 JSON,不要回答問題。
intent 選最符合的一個:
- add_load:某棟想增加、加裝、多用設備,問可不可以、會不會過載 (沒說多少 kW 也算)。例:A棟加50kW行嗎
- max_addable:某棟還能、最多、剩多少可以增加。例:J棟還有多少餘裕
- replace_trafo:把變壓器換成別的容量會怎樣。例:A棟換500kVA夠嗎
- solar_storage:太陽能、光電、儲能、電池
- scale_load:全校或整個電網的總負載增減百分比或倍數。例:總用電增加兩成會怎樣
- new_building:新蓋一棟建物要接電
- overview:全校或北/南電錶的整體狀況、總負載、損耗、碳排、功率因數
- ranking:哪台、哪條、哪棟的負載、用電或電壓最高或最低
- alarms:有沒有告警、過載或異常的設備,系統正不正常
- building_info:某一棟現在的負載、由哪台變壓器或哪條線供電、變壓器容量
- feeder:饋線或 VCB 的資料、供電範圍、線徑、長度,或改變長度的影響
- fault:設備故障、跳脫、壞掉會停哪些地方、哪個影響最大
- short_circuit:短路電流、斷路器或開關的遮斷容量夠不夠
- replacement:哪些變壓器該汰換、換新的費用與回收年限
- equipment:變壓器的廠牌、出廠年份、型式、溫度、規格
- contract:契約容量多少、該訂多少、有沒有超約、改契約的費用
- demand:某一天的需量預測、會不會超約、尖峰幾點、該降哪些負載
- bill:某個月的電費
- eui:用電強度、EUI、每平方公尺用電、年用電量
- calendar:上課日、假日、週末、考試週、暑假對用電的影響
- history:過去某天某時實際用了多少電、歷史最高用電
- data_source:資料從哪來、準不準、電錶對應、資料期間
- explain:問名詞意思或平台參數值。例:什麼是N-1、排碳係數多少
- howto:問平台怎麼操作、在哪裡看、怎麼下載報表、小助手會什麼
- other:即時監控、操作或修改設備、天氣、閒聊、與校園用電無關
building:使用者說的建物名稱或棟別 (含 -1、-2 等編號),沒說填 null。
add_kw:新增用電或發電的總 kW。多台要相乘 (4台15kW=60),1MW=1000。沒說功率填 null,不可猜測。
建物名單:"""


@lru_cache(maxsize=1)
def _system_prompt() -> str:
    return _PROMPT + "、".join(sorted({f"{b['base']}={b['code']}棟" for b in P.catalog()}))


def _understand(message: str) -> dict:
    r = _ollama("/api/chat", {
        "model": _model(), "stream": False, "think": False, "format": _SCHEMA, "keep_alive": "10m",
        "options": {"temperature": 0, "seed": 1, "num_ctx": 4096},
        "messages": [{"role": "system", "content": _system_prompt()}, {"role": "user", "content": message}]}, 60)
    try:
        d = json.loads(r["message"]["content"])
        name = str(d.get("building") or "")
        return {"intent": d["intent"] if d.get("intent") in A.HANDLERS else "other",
                "building": "" if name.lower() in ("null", "none") else name, "add_kw": d.get("add_kw")}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"intent": "other", "building": "", "add_kw": None}


# ---------- 對話 ----------
_FOLLOW_UP = {"add_load", "max_addable", "replace_trafo", "solar_storage", "building_info", "fault", "short_circuit"}   # 可沿用上一題的建物
_NEED_BUILDING = {"add_load", "max_addable", "replace_trafo", "building_info"}


def _merge(message: str, ctx: AssistantContext) -> str:
    """正在補答上一題 (只回「A棟」「50kW」) → 與原問題合併成一句,重新理解。"""
    if not ctx.pending or not ctx.awaiting:
        return message
    if ctx.awaiting == "building":
        return f"{ctx.pending} {message}" if P.only_building(message) else message
    if P.match(message) or len(message) > 14 or re.search(r"[??嗎呢]", message) or not re.search(r"\d", message):
        return message
    unit = "kVA" if ctx.awaiting == "kva" else "kW"
    if re.fullmatch(r"\D{0,4}\d+(?:\.\d+)?", message):   # 只回數字 → 補上正在問的單位
        message += unit
    return f"{ctx.pending} {message}"


def _route(intent: str, message: str, sites: list[dict]) -> str:
    """模型分類的程式防線:選錯會導致結論方向錯誤的情況,一律以使用者的字為準。"""
    has = lambda p: re.search(p, message, re.I) is not None
    if intent in ("overview", "alarms", "ranking", "building_info", "history") and has(r"即時|這一秒|此刻|剛剛|正在"):
        return "other"
    if intent in ("add_load", "max_addable") and has(r"太陽能|光電|儲能|電池"):   # 發電 / 放電與增加用電方向相反
        return "solar_storage"
    if intent == "add_load" and not sites and has(r"新蓋|加蓋|新建|蓋一棟"):
        return "new_building"
    if intent in ("contract", "data_source") and P.day(message):
        return "demand"
    if intent == "contract" and has(r"單價|費率"):
        return "explain"
    if intent == "demand" and has(r"超約") and P.month(message) and not P.day(message):   # 只說月份 → 看各月實測
        return "contract"
    if intent == "overview" and has(r"健康|正常嗎|有沒有問題"):
        return "alarms"
    if intent == "add_load" and has(r"變壓器") and has(r"換|改") and (P.kva(message) or has(r"多大")):
        return "replace_trafo"
    if intent in ("overview", "building_info") and not sites and P.ratio(message) and has(r"加|減|多|少|增|降|倍"):
        return "scale_load"
    if intent == "feeder" and has(r"跳脫|跳掉|故障|壞|燒掉"):
        return "fault"
    if intent == "fault" and has(r"遮斷|短路|夠力|低壓開關"):
        return "short_circuit"
    if intent == "ranking" and has(r"平方公尺|全國平均|用電強度|eui"):
        return "eui"
    if intent == "bill" and has(r"超約|罰") and not P.month(message):
        return "contract"
    if intent == "explain" and has(r"碳") and has(r"排多少|排了多少|碳排多少|排碳多少|多少碳"):
        return "overview"
    if intent in ("overview", "building_info") and P.day(message):
        return "history"
    if intent == "scale_load" and sites:                       # 只放大該棟,不可算成整個電網
        return "add_load"
    if intent == "overview" and sites:
        return "building_info"
    return intent


def chat(message: str, ctx: Optional[AssistantContext] = None) -> AssistantReply:
    ctx = ctx or AssistantContext()
    message = _merge(P.norm(message), ctx)
    u = _understand(message)
    intent, sites = u["intent"], P.match(message)
    if not sites and u["building"]:
        sites = P.match_hint(u["building"], message)
    if not sites and intent in _FOLLOW_UP and ctx.building and not u["building"] and not P.vcb(message) and not P.network(message):
        sites = P.match(ctx.building)
    if (not sites and intent in _NEED_BUILDING and u["building"] and "宿舍" not in message
            and not P.ratio(message) and u["building"] in message and not re.search(r"電網|電錶|[北南]網|全校", u["building"])):
        return AssistantReply(kind="ask", intent=intent, title="找不到這棟建物", text=f"我找不到「{u['building']}」,請用棟別代號再說一次,例如「A棟」。",
                              context=AssistantContext(pending=None))
    intent = _route(intent, message, sites)
    reply = A.HANDLERS[intent](A.Query(message, sites, u["add_kw"]))
    reply.intent = intent
    return reply
