import pytest
from fastapi.testclient import TestClient

import agent
import app as web
from agent import AgentError, ask_gemini, investigate
from database import get_order_count, upsert_order
from demo import CASES, load_case, make_orders, save
from models import Order, utc_now


def call(name, **args):
    """One tool call, in the same shape as a Gemini reply."""
    return {"functionCall": {"name": name, "args": args, "id": name}}


def fake_ai(*replies):
    """An AI that gives fixed replies, so tests need no key and no internet."""
    waiting = list(replies)

    def ask(messages):
        ask.messages = list(messages)
        return {"role": "model", "parts": waiting.pop(0)}

    return ask


FINISH = [call("finish", cause="It is late.", action="ship_order", draft_message="")]


@pytest.mark.parametrize("number", range(len(CASES)))
def test_every_case_creates_its_alert(number, tmp_path):
    assert load_case(number, str(tmp_path / "case.db")).rule_name == CASES[number][1]


def test_agent_uses_tools_and_then_answers(tmp_path):
    db = str(tmp_path / "case.db")
    alert = load_case(0, db)
    ai = fake_ai([call("get_order", order_id="5000"), call("get_sync_status")], FINISH)

    found = investigate(alert, db, ask=ai)

    assert (found.action, found.cause) == ("ship_order", "It is late.")
    assert found.steps == ['get_order {"order_id": "5000"}', "get_sync_status"]
    order_result, sync_result = [p["functionResponse"]["response"] for p in ai.messages[-1]["parts"]]
    assert order_result["receipt_id"] == "5000"
    assert "buyer_name" not in order_result
    assert sync_result["syncs"][0]["ok"] is True


def test_agent_must_pick_a_known_action(tmp_path):
    db = str(tmp_path / "case.db")
    ai = fake_ai([call("finish", cause="x", action="refund_everyone", draft_message="")], FINISH)
    assert investigate(load_case(0, db), db, ask=ai).action == "ship_order"


def test_agent_stops_if_it_never_answers(tmp_path):
    db = str(tmp_path / "case.db")
    ai = fake_ai(*[[call("get_sync_status")]] * agent.MAX_STEPS)
    with pytest.raises(AgentError, match="no answer"):
        investigate(load_case(0, db), db, ask=ai)


def test_agent_refuses_real_orders(tmp_path):
    db = str(tmp_path / "case.db")
    alert = load_case(0, db)
    upsert_order(Order(receipt_id="1", shop_name="demo-shop", source="api", created_at=utc_now()), db)
    ai = fake_ai(FINISH)
    with pytest.raises(AgentError, match="made-up"):
        investigate(alert, db, ask=ai)
    assert not hasattr(ai, "messages")  # nothing was sent


def test_missing_key_gives_a_clear_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(AgentError, match="GEMINI_API_KEY"):
        ask_gemini([])


def test_gemini_retries_when_the_limit_is_hit(monkeypatch):
    class Reply:
        def __init__(self, status_code):
            self.status_code, self.ok, self.text = status_code, status_code == 200, ""

        def json(self):
            return {"candidates": [{"content": {"parts": FINISH}}]}

    replies = [Reply(429), Reply(200)]
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(agent.requests, "post", lambda *args, **kwargs: replies.pop(0))
    assert ask_gemini([]) == {"parts": FINISH}


def test_approve_saves_the_decision_and_changes_nothing_else(monkeypatch):
    alert = save(make_orders(0), None, None)[0]
    monkeypatch.setattr(web, "investigate", lambda a: investigate(a, ask=fake_ai(FINISH)))
    with TestClient(web.app) as client:
        found = client.post(f"/api/alerts/{alert.id}/investigate").json()
        url = f"/api/investigations/{found['id']}"
        assert client.post(f"{url}/approved").status_code == 200
        assert client.post(f"{url}/rejected").status_code == 404  # already decided
        assert client.post(f"{url}/anything").status_code == 422
        assert client.get("/api/investigations").json()[0]["status"] == "approved"
        assert len(client.get("/api/alerts").json()) == 1  # the alert stays open
    assert get_order_count() == 1


def test_asking_about_an_unknown_alert():
    with TestClient(web.app) as client:
        assert client.post("/api/alerts/999/investigate").status_code == 404
