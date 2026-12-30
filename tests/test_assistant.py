"""用電小助手:不需 Ollama (以假的理解結果代替模型),專測「程式把關」的部分。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from webapi.main import app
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
    r2 = ask("50kW", intent="other", context=r["context"])
    assert r2["kind"] == "result" and "B棟" in r2["understood"]


def test_kw_must_come_from_user(ask):
    assert ask("A棟加50kW", add_kw=500)["kind"] == "ask"                    # 模型抄錯 → 反問,不自行挑
    assert "50 kW" in ask("C棟增設兩台25kW空壓機", add_kw=50)["understood"]  # 中文台數
    assert "240 kW" in ask("W棟-1裝十二台20kW", add_kw=240)["understood"]
    assert ask("C棟增設兩台25kW空壓機", add_kw=25)["kind"] == "ask"          # 模型漏乘台數 → 不可低估
    assert "50 kW" in ask("C棟增設兩台空壓機共50kW", add_kw=50)["understood"]
    assert "72 kW" in ask("K棟-5裝四台,一台18kW", add_kw=72)["understood"]
    assert ask("C棟加50kW和30kW", add_kw=50)["kind"] == "ask"
    assert ask("C棟拿掉20kW", add_kw=20)["kind"] == "ask"
    assert "60 kW" in ask("高齡福祉館裝4台15kW", add_kw=60)["understood"]
    assert ask("高齡福祉館裝4台15kW", add_kw=45)["kind"] == "ask"          # 對不起來 → 反問
    assert "7.5 kW" in ask("優活館裝1500W的吹風機5支", add_kw=7500)["understood"]
    assert "100 kW" in ask("Z棟加0.1MW", add_kw=100)["understood"]
    for q in ("A棟加10馬力", "A棟加30安培", "A棟加-50kW", "A棟加0kW", "A棟加99999kW"):
        assert ask(q, add_kw=10)["kind"] == "ask", q


def test_building_resolution(ask):
    assert "K棟-3" in ask("機械系館 K棟-3 增加30千瓦", building="機械系館", add_kw=30)["understood"]
    r = ask("圖書館加50kW", add_kw=50)                                      # 多負載點 → 給選項,選了就算
    assert r["kind"] == "ask" and len(r["options"]) == 5
    r2 = ask(r["options"][0]["id"], intent="other", context=r["context"])
    assert r2["kind"] == "result" and "E棟-1" in r2["understood"] and "50 kW" in r2["understood"]
    assert "M棟" in ask("人文大樓加45kW", building="M棟", add_kw=45)["understood"]
    assert "六舍" in ask("宿舍要加冷氣", building="學生宿舍(一)")["text"]
    assert ask("火星館加50kW", building="火星館", add_kw=50)["kind"] == "ask"
    r = ask("圖書館要加冷氣")                                               # 先補 kW,再選負載點
    r = ask("50kW", intent="other", context=r["context"])
    assert len(r["options"]) == 5 and r["context"]["add_kw"] == 50


def test_max_addable_consistent(ask):
    """上限內為可增設,再多 1 kW 就不是。"""
    cap = svc._max_addable("LOAD_A")
    assert 80 < cap < 100
    assert ask(f"A棟加{cap}kW", add_kw=cap)["level"] == "ok"
    assert ask(f"A棟加{cap + 1}kW", add_kw=cap + 1)["level"] == "warn"
    assert str(cap) in ask("A棟還能加多少", intent="max_addable")["title"]


def test_other_is_refused(ask):
    r = ask("幫我把VCB3關掉", intent="other")
    assert r["kind"] == "help" and r["level"] is None
