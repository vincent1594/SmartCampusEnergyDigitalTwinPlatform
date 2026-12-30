"""用電小助手:不需 Ollama (以假的理解結果代替模型),專測「程式把關」的部分。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from webapi.main import app
from webapi.services import assistant_answers as ans
from webapi.services import assistant_parse as parse
from webapi.services import assistant_service as svc


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ask(client, monkeypatch):
    monkeypatch.setenv("ASSISTANT_ENABLED", "1")

    def _ask(message, intent="add_load", building="", add_kw=None, context=None):
        monkeypatch.setattr(svc, "_understand", lambda m: {"intent": intent, "building": building, "add_kw": add_kw})
        r = client.post("/api/assistant/chat", json={"message": message, "context": context})
        assert r.status_code == 200, r.text
        return r.json()
    return _ask


def test_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("ASSISTANT_ENABLED", raising=False)
    assert client.get("/api/assistant/status").json() == {"enabled": False, "online": False}
    assert client.post("/api/assistant/chat", json={"message": "你好"}).status_code == 404


def test_offline(client, monkeypatch):
    monkeypatch.setenv("ASSISTANT_ENABLED", "1")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    assert client.get("/api/assistant/status").json() == {"enabled": True, "online": False}
    assert client.post("/api/assistant/chat", json={"message": "A棟加50kW"}).status_code == 503


def test_verdict_levels(ask):
    assert ask("A棟加200kW會過載嗎", add_kw=200)["level"] == "bad"
    assert ask("A棟加100kW", add_kw=100)["level"] == "warn"
    r = ask("A棟加50kW", add_kw=50)
    assert r["level"] == "ok" and "A棟" in r["understood"] and "50 kW" in r["understood"]


def test_no_kw_no_verdict(ask):
    """最重要的保護:沒說功率時,即使模型自己填了數字也不給結論。"""
    r = ask("B棟要加充電樁,會過載嗎?", building="B棟", add_kw=50)
    assert r["kind"] == "ask" and r["level"] is None and r["context"]["awaiting"] == "kw"
    for answer in ("80kW", "80", "總共80kW"):
        r2 = ask(answer, add_kw=80, context=r["context"])
        assert r2["kind"] == "result" and "B棟" in r2["understood"] and "80 kW" in r2["understood"], answer


def test_kw_must_come_from_user(ask):
    assert ask("A棟加50kW", add_kw=500)["kind"] == "ask"                    # 模型抄錯 → 反問,不自行挑
    assert "50 kW" in ask("C棟增設兩台25kW空壓機", add_kw=50)["understood"]  # 中文台數
    assert "240 kW" in ask("W棟-1裝十二台20kW", add_kw=240)["understood"]
    assert ask("C棟增設兩台25kW空壓機", add_kw=25)["kind"] == "ask"          # 模型漏乘台數 → 不可低估
    assert ask("C棟增設兩台25kW空壓機", add_kw=None)["kind"] == "ask"
    assert "50 kW" in ask("C棟增設兩台空壓機共50kW", add_kw=50)["understood"]
    assert "72 kW" in ask("K棟-5裝四台,一台18kW", add_kw=72)["understood"]
    assert ask("C棟加50kW和30kW", add_kw=50)["kind"] == "ask"
    assert ask("C棟拿掉20kW", add_kw=20)["kind"] == "ask"
    assert "60 kW" in ask("高齡福祉館裝4台15kW", add_kw=60)["understood"]
    assert "7.5 kW" in ask("優活館裝1500W的吹風機5支", add_kw=7500)["understood"]
    assert "100 kW" in ask("Z棟加0.1MW", add_kw=100)["understood"]
    for q in ("A棟加10馬力", "A棟加30安培", "A棟加-50kW", "A棟加0kW", "A棟加99999kW"):
        assert ask(q, add_kw=10)["kind"] == "ask", q


def test_building_resolution(ask):
    assert "K棟-3" in ask("機械系館 K棟-3 增加30千瓦", building="機械系館", add_kw=30)["understood"]
    r = ask("圖書館加50kW", add_kw=50)                                      # 多負載點 → 給選項,選了就算
    assert r["kind"] == "ask" and len(r["options"]) == 5
    r2 = ask(r["options"][0]["message"], add_kw=50)
    assert r2["kind"] == "result" and "E棟-1" in r2["understood"] and "50 kW" in r2["understood"]
    assert ask("火星館加50kW", building="火星館", add_kw=50)["kind"] == "ask"
    assert "M棟" in ask("人文大樓加45kW", building="M棟", add_kw=45)["understood"]
    assert "六舍" in ask("宿舍要加冷氣", building="學生宿舍(一)")["text"]
    r = ask("要多裝60kW的烤箱", add_kw=60)
    assert r["context"]["awaiting"] == "building"
    assert "A棟" in ask("A棟", add_kw=60, context=r["context"])["understood"]
    assert "Q棟" in ask("Q棟還能加多少", intent="max_addable", context=r["context"])["understood"]   # 換問新問題不受上一題影響
    r = ask("A棟加50kW", add_kw=50)
    assert "A棟" in ask("那加100kW呢", add_kw=100, context=r["context"])["understood"]


def test_max_addable_consistent(ask):
    """上限內為可增設,再多 1 kW 就不是。"""
    cap = ans.max_kw("LOAD_A")
    assert 80 < cap < 100
    assert ask(f"A棟加{cap}kW", add_kw=cap)["level"] == "ok"
    assert ask(f"A棟加{cap + 1}kW", add_kw=cap + 1)["level"] == "warn"
    assert str(cap) in ask("A棟還能加多少", intent="max_addable")["title"]


@pytest.mark.parametrize("intent,question,expect", [
    ("replace_trafo", "A棟換成500kVA後加200kW", "容量足夠"), ("solar_storage", "T棟裝100kW太陽能", "可承受"),
    ("solar_storage", "Z棟裝150kW太陽能", "進一步確認"), ("solar_storage", "目前有哪些太陽能", "太陽能"),
    ("scale_load", "北電錶總負載增加20%", "可承受"), ("new_building", "南電錶新建一棟750kVA、用電300kW", "只支援|不能模擬"), ("new_building", "北電錶新建一棟1000kVA、用電400kW", "可以供電"),
    ("overview", "全校用電多少", "5,030"), ("overview", "南電錶總負載", "1,544"), ("ranking", "哪台變壓器負載最高", "TR_P"),
    ("ranking", "哪棟用電最多", "學生宿舍\\(六\\)"), ("ranking", "北電錶哪棟用電最多", "磅礡館"), ("ranking", "電壓最低的是哪裡", "最低"), ("alarms", "有沒有告警", "沒有告警"),
    ("building_info", "行政大樓由哪台變壓器供電", "L棟"), ("feeder", "北電錶VCB5供哪些棟", "VCB5"), ("feeder", "A棟的饋線改成2000公尺", "範圍內"),
    ("fault", "北電錶VCB3跳脫會停哪裡", "會停電 500 kW"), ("fault", "哪個設備壞掉影響最大", "六舍|H6|VCB2"),
    ("short_circuit", "A棟開關夠力嗎", "遮斷容量"), ("short_circuit", "南電錶短路", "不足"), ("replacement", "哪些變壓器該換", "TR-23"),
    ("replacement", "換變壓器要多少錢多久回收", "回收最快"), ("equipment", "A棟變壓器什麼廠牌", "電機系"), ("contract", "契約訂多少最划算", "3,175"),
    ("contract", "有沒有超約", "3,250"), ("contract", "契約改成3500kW", "每年約"), ("demand", "6/8會超約嗎", "超約 262"),
    ("bill", "2023年6月電費", "萬元"), ("eui", "哪棟用電強度最高", "能源工程館"), ("calendar", "考試週用電有差嗎", "行事曆"),
    ("history", "2023/5/30下午2點用多少", "5,030"), ("data_source", "資料哪來的", "EMS"), ("explain", "什麼是N-1", "N-1"), ("explain", "pu是什麼", "pu"), ("eui", "哪些棟比全國平均耗電", "高於參考基準"),
    ("explain", "排碳係數多少", "0.494"), ("howto", "怎麼下載報表", "報表匯出"), ("other", "幫我把VCB3關掉", "不能操作"), ("other", "現在哪裡異常", "即時"),
])
def test_every_feature_answers(ask, intent, question, expect):
    """平台每一類功能都答得出來,且數字與既有服務一致。"""
    import re
    kw = {"T棟裝100kW太陽能": 100, "Z棟裝150kW太陽能": 150}.get(question)
    r = ask(question, intent=intent, add_kw=kw)
    assert re.search(expect, r["title"]), r


def test_all_intents_covered_and_safe_when_vague(ask):
    """任何 intent 遇到空泛的一句話都不可當掉,也不可給出增設結論。"""
    for intent in ans.HANDLERS:
        r = ask("這個怎麼樣", intent=intent)
        assert r["title"], intent
        if intent in ("add_load", "max_addable", "replace_trafo", "solar_storage", "new_building", "scale_load"):
            assert r["level"] is None, intent


def test_unsupported_scope_is_stated(ask):
    """只有北電錶 / 2023 資料的功能,不可拿去套南電錶或其他年份。"""
    for intent in ("contract", "demand", "bill", "calendar"):
        assert "南電錶沒有" in ask("南電錶的狀況", intent=intent)["title"], intent
    assert "沒有可靠" in ask("明天會不會超約", intent="demand")["title"]
    assert "沒有可靠" in ask("這個月電費多少", intent="bill")["title"]
    assert "沒有實測" in ask("2025/1/1用多少電", intent="history")["title"]
    assert len(ask("VCB3跳脫會停哪裡", intent="fault")["options"]) == 2          # 兩邊都有 VCB3 → 先問哪一邊


def test_wrong_direction_is_blocked(ask):
    """模型把發電 / 放電當成增加用電、把即時問題當成告警查詢時,程式要擋下來。"""
    r = ask("D棟加50kW儲能放電", intent="add_load", add_kw=50)
    assert r["intent"] == "solar_storage" and "放電" in r["understood"]
    low, high = ask("最不耗電的大樓是哪棟", intent="ranking")["title"], ask("最耗電的大樓是哪棟", intent="ranking")["title"]
    assert "最低" in low and "最高" in high and low != high
    r = ask("如果B棟用電變兩倍會怎樣", intent="scale_load")
    assert r["intent"] == "add_load" and "B棟" in r["understood"] and "TR_B_MAIN" in r["rows"][0]["label"]
    assert "單棟" in ask("D棟的電費多少", intent="bill")["title"]
    r = ask("A棟跟B棟哪個比較省電", intent="ranking")
    assert "這幾棟中" in r["title"] and len(r["rows"]) == 2
    assert ask("5月16日有沒有超過契約容量", intent="contract")["intent"] == "demand"
    assert "即時" in ask("現在這一秒哪裡用電異常", intent="alarms")["title"]
    assert "LOAD" not in ask("T棟用電大概多少", intent="overview")["title"]
    assert ask("2023/4/10南電錶用多少", intent="overview")["intent"] == "history"
    assert "沒有實測" in ask("去年6月8日用多少", intent="history")["title"]
    assert "至少" in ask("A棟加200kW要換多大的變壓器", intent="replace_trafo", add_kw=200)["title"]


def test_parse_dates_and_ratios():
    assert parse.day("五月三十日早上十點") == "2023-05-30" and parse.hour("早上十點") == 10
    assert parse.power("A棟裝10hp馬達", None)[1]
    assert parse.day("6月8日") == "2023-06-08" and parse.day("2023/5/30") == "2023-05-30" and parse.day("13月40日") is None
    assert parse.month("六月電費") == "2023-06" and parse.month("2023年4月") == "2023-04"
    assert parse.hour("下午2點") == 14 and parse.ratio("增加兩成") == 1.2 and parse.ratio("減少10%") == 0.9 and parse.ratio("變兩倍") == 2
    assert parse.network("台南的學校") is None and parse.network("南電錶") == "south"
