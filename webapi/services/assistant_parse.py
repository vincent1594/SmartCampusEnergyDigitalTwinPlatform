"""用電小助手 —— 從使用者的話取出建物、功率、日期、電網等 (純程式,不經過模型)。

原則:會影響數字的參數一律以使用者寫出來的為準;看不懂或對不起來就回報,由對話層反問。
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from functools import lru_cache
from typing import Optional

from webapi import state

MAX_ADD_KW = 5000

# ---------- 建物 ----------
_NAME = re.compile(r"^(.*?)\s*\(([A-Z]\d?)棟?(?:-(\d))?\)$")
_CODE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]\d?)\s*(?:棟(?:\s*-\s*(\d)(?!\d))?|-(\d)(?!\d))")
_ALIAS = {"圖書館": "圖書資訊館", "圖資館": "圖書資訊館", "一舍": "學生宿舍(一)", "二舍": "學生宿舍(二)", "三舍": "學生宿舍(三)",
          "六舍": "學生宿舍(六)", "宿舍一": "學生宿舍(一)", "宿舍二": "學生宿舍(二)", "宿舍三": "學生宿舍(三)", "宿舍六": "學生宿舍(六)"}


@lru_cache(maxsize=1)
def catalog() -> tuple[dict, ...]:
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


def match(text: str) -> list[dict]:
    """文字中提到的負載點。先看完整名稱 / 變壓器編號,再看棟別代號 (A棟 / K棟-3 / H6-1),最後看建物名稱。"""
    cat = catalog()
    exact = [b for b in cat if b["name"] in text or b["id"] == text.strip()
             or re.search(rf"(?<![A-Za-z0-9_]){re.escape(b['trafo'])}(?![A-Za-z0-9_])", text, re.I)]
    if exact:
        return exact
    hits: list[dict] = []
    for m in _CODE.finditer(text):
        code, sub = m[1].upper(), m[2] or m[3]
        same = [b for b in cat if b["code"] == code]
        hits += ([b for b in same if b["sub"] == sub] or same) if sub else same
    if not hits:
        for k, v in _ALIAS.items():
            if v not in text:
                text = text.replace(k, v)
        hits = [b for b in cat if b["base"] in text]
        if not hits:   # 複合名稱 (餐旅/資管/休閒系) 任一段亦可
            hits = [b for b in cat if "/" in b["base"] and any(len(p) >= 2 and p in text for p in b["base"].split("/"))]
    return list({b["id"]: b for b in hits}.values())


def match_hint(name: str, message: str) -> list[dict]:
    """模型說的建物,只有在話裡真的出現代號或簡稱 (人文大樓 → 人文藝術大樓) 時才採用。"""
    def said(b: dict) -> bool:
        if re.search(rf"(?<![A-Za-z0-9]){b['code']}(?![A-Za-z0-9])", message, re.I):
            return True
        head = b["base"][:2]
        return head in message and len({x["base"] for x in catalog() if x["base"].startswith(head)}) == 1
    return [b for b in match(name) if b["code"] and said(b)]


def only_building(message: str) -> bool:
    """整句只有建物 (正在補答「是哪一棟」)。"""
    if not match(message):
        return False
    rest = _CODE.sub("", message)
    for w in [b["name"] for b in catalog()] + [b["base"] for b in catalog()] + list(_ALIAS):
        rest = rest.replace(w, "")
    return len(re.sub(r"[\s,。、.的在是喔啊吧]", "", rest)) <= 2


# ---------- 電網 / VCB ----------
def network(message: str, sites: Optional[list[dict]] = None) -> Optional[str]:
    """north / south;沒指定或兩者都提到回 None (= 全校)。"""
    if sites and len({b["net"] for b in sites}) == 1:
        return sites[0]["net"]
    t = message.replace("台南", "").replace("南台", "").replace("南臺", "")
    n, s = "北" in t, "南" in t
    return None if n == s else ("north" if n else "south")


def vcb(message: str) -> Optional[str]:
    m = re.search(r"vcb\s*-?\s*(\d{1,2})", message, re.I)
    return f"VCB{int(m[1])}" if m else None


# ---------- 功率 / 容量 / 倍率 ----------
_POWER = re.compile(r"(\d+(?:\.\d+)?)\s*(kw(?!h)|千瓦|瓩|mw|百萬瓦|w(?![a-z])|瓦)", re.I)
_OTHER_UNIT = re.compile(r"馬力|(?<![a-z])hp(?![a-z])|安培|\d\s*A(?![a-z棟-])|冷凍噸|\d\s*(?:噸|RT)|\d\s*度|kwh", re.I)
_KVA = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kva|千伏安)", re.I)
_COUNT = re.compile(r"(\d+|[一二兩三四五六七八九十]+)\s*(?:台|臺|支|座|組|部|個|間|盞|套|顆)")
_CN = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"兩": 2}
_REDUCE = re.compile(r"拿掉|減少|移除|拆除|拆掉|關掉|降低")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).strip()   # 全形數字 / 符號 → 半形
    return re.sub(r"(?<=\d),(?=\d{3})", "", text)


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


def power(message: str, llm_kw, strict: bool = True) -> tuple[Optional[float], str]:
    """回傳 (kW, 問題說明)。只接受使用者明確寫出的功率,或「台數 × 單台功率」;與模型的理解不一致就反問。"""
    message = _KVA.sub("", message)
    if strict and _REDUCE.search(message):
        return None, "我目前只能計算「增加」用電。請告訴我要增加多少 kW。"
    if _OTHER_UNIT.search(message):
        return None, "我目前只能用 kW 計算,請把馬力、安培、冷凍噸或度數換算成 kW 再告訴我。"
    if re.search(r"-\s*\d+(?:\.\d+)?\s*(?:kw|千瓦|瓩)", message, re.I):
        return None, "增加的用電要大於 0 kW。"
    found = _POWER.findall(message)
    if not found:
        return None, ""
    unit = {"kw": 1, "千瓦": 1, "瓩": 1, "mw": 1000, "百萬瓦": 1000, "w": .001, "瓦": .001}
    vals = {round(float(n) * unit[u.lower()], 6) for n, u in found}
    counts = {_count(n) for n in _COUNT.findall(message)}
    if len(counts) > 1:
        counts.discard(1)      # 「裝四台,一台18kW」的「一台」是單價說法
    ask = "我不確定總共要增加多少,請直接告訴我總 kW,例如「總共 60 kW」。"
    if len(vals) > 1 or len(counts) > 1 or None in counts:
        return None, ask
    val, n = vals.pop(), counts.pop() if counts else 1
    kw = val if re.search(r"共|總|合計|加起來", message) else val * n
    # W 為單位時,模型可能忘了換成 kW
    same = isinstance(llm_kw, (int, float)) and any(abs(llm_kw * k - kw) < 1e-3 for k in ((1, .001) if val < 10 else (1,)))
    if strict and not same and (n != 1 or llm_kw is not None):
        return None, ask
    if not 0 < kw <= MAX_ADD_KW:
        return None, f"功率請填 0 到 {MAX_ADD_KW} kW 之間。"
    return round(kw, 2), ""


def kva(message: str) -> Optional[float]:
    vals = {float(x) for x in _KVA.findall(message)}
    return vals.pop() if len(vals) == 1 else None


def meters(message: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(公尺|米|m(?![a-zA-Z²])|公里|km)", message)
    return None if not m else float(m[1]) * (1000 if m[2] in ("公里", "km") else 1)


def ratio(message: str) -> Optional[float]:
    """用電倍率:增加 20% → 1.2;變兩倍 → 2;減少一成 → 0.9。"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|趴|百分)", message) or re.search(r"百分之(\d+(?:\.\d+)?)", message)
    pct = float(m[1]) if m else None
    if pct is None and (m := re.search(r"([一二兩三四五六七八九\d])成", message)):
        pct = (_count(m[1]) or 0) * 10
    if pct:
        return 1 - pct / 100 if re.search(r"減|降|少|省", message) else 1 + pct / 100
    if re.search(r"加倍|翻倍|多一倍", message):
        return 2.0
    if m := re.search(r"(\d+(?:\.\d+)?|[兩二三四五])\s*倍", message):
        return float(m[1]) if m[1][0].isdigit() else float(_count(m[1]) or 0)
    return None


# ---------- 日期 ----------
DATA_YEAR = 2023     # 只說月日時,預設指實測資料那一年


def _year(message: str) -> int:
    this = date.today().year
    return next((this - n for w, n in (("前年", 2), ("去年", 1), ("今年", 0), ("明年", -1)) if w in message), DATA_YEAR)


def day(message: str) -> Optional[str]:
    """使用者說的日期 (YYYY-MM-DD);沒說或不合理回 None。"""
    message = re.sub(r"([一二三四五六七八九十]+)(?=\s*[月日號])", lambda m: str(_count(m[1]) or m[1]), message)   # 五月三十日 → 5月30日
    today = date.today()
    for w, d in (("大後天", 3), ("後天", 2), ("明天", 1), ("今天", 0), ("昨天", -1), ("前天", -2)):
        if w in message:
            return (today + timedelta(days=d)).isoformat()
    m = (re.search(r"(20\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})", message)
         or re.search(r"()(?<![\d/])(\d{1,2})\s*[/月]\s*(\d{1,2})(?:\s*[日號]|(?!\d))", message))
    if not m:
        return None
    try:
        return date(int(m[1] or _year(message)), int(m[2]), int(m[3])).isoformat()
    except ValueError:
        return None


def month(message: str) -> Optional[str]:
    today = date.today()
    if re.search(r"這個月|本月|當月", message):
        return f"{today:%Y-%m}"
    if re.search(r"上個月|上月", message):
        return f"{today.replace(day=1) - timedelta(days=1):%Y-%m}"
    if re.search(r"下個月|下月", message):
        return f"{today.replace(day=28) + timedelta(days=7):%Y-%m}"
    m = re.search(r"(20\d\d)\s*[-/年]\s*(\d{1,2})", message) or re.search(r"()(\d{1,2}|[一二三四五六七八九十]+)\s*月", message)
    n = _count(m[2]) if m else None
    return f"{int(m[1] or _year(message))}-{n:02d}" if n and 1 <= n <= 12 else None


def hour(message: str) -> Optional[int]:
    m = re.search(r"(早上|上午|中午|下午|晚上|凌晨)?\s*(\d{1,2}|[一二兩三四五六七八九十]+)\s*(?:點|:\d\d|時(?!間))", message)
    h = _count(m[2]) if m else None
    if h is None:
        return None
    if m[1] in ("下午", "晚上") and h < 12:
        h += 12
    return h if 0 <= h <= 23 else None
