"""Tests for the anonymous trial gate on the public chat endpoint.

The gate is the thing standing between a public URL and an unbounded model bill, so these tests care
about three properties more than about formatting:

  * a refused question never reaches the model (checked by making the stub raise),
  * the counters that decide refusal are the ones written after a success,
  * deleting the cookie changes the visitor but not the total, which is why both ceilings exist.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

# widget/ is an application tree: clone-to-run, not part of the distribution. Guard on the PACKAGE
# NAME only — importing widget.api here would execute the application at collection time, and
# test_missing_key_stops_the_import exists precisely because that import must fail without a key.
pytest.importorskip(
    "widget",
    reason="widget/ is clone-to-run application code, not part of the distribution",
)


@pytest.fixture()
def widget(monkeypatch, tmp_path):
    """A fresh widget app with a stub model and a private usage database."""
    monkeypatch.setenv("HELIX_USAGE_DB", str(tmp_path / "usage.db"))
    monkeypatch.setenv("HELIX_TRIAL_COOKIE_SECRET", "test-secret-not-a-real-one")
    monkeypatch.setenv("HELIX_TRIAL_VISITOR_DECISIONS", "2")
    monkeypatch.setenv("HELIX_TRIAL_GLOBAL_DECISIONS", "3")
    monkeypatch.setenv("HELIX_RATE_LIMIT", "1000")
    monkeypatch.delenv("HELIX_WIDGET_API_KEY", raising=False)

    import widget.api as api

    api = importlib.reload(api)
    api._rate_buckets.clear()
    api.adapter = _Stub()
    return api


class _Stub:
    """Stands in for HelixAdapter. ``calls`` proves whether the model was reached."""

    # The page names the lane that answered from the adapter's own label, so the stand-in carries
    # the attribute the real HelixAdapter has.
    model_name = "stub lane (trial-gate test)"
    # The exchange path now asks the adapter two more questions: which drift method it used, and
    # what the Cedar gate reports. A stand-in that answers only `chat` is not a stand-in for the
    # adapter any more — the refusal path needs both to seal its receipt.
    drift_method = "char"

    def cedar_status(self):
        return {"active": True, "status": "active", "error": None, "policy_hash": "stub"}

    def __init__(self, fail: bool = False):
        self.calls = 0
        self.fail = fail

    def chat(self, message, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model unavailable")
        return _Result(message)

    def running_drift(self, default=0.0):
        """What the page gauge calls. A stub answers 0.0 so the gauge renders."""
        return default


class _Result:
    def __init__(self, message):
        self.response = "[FACT] A stub answer."
        self.claims = [{"label": "FACT", "text": "A stub answer."}]
        self.receipt = {"exchange_id": "abc123", "hash": "deadbeef", "model": "stub:model"}
        self.drift = 0.0


def _ask(client, text="hello"):
    return client.post("/api/chat", json={"message": text})


def test_page_issues_a_cookie_and_states_the_limits(widget):
    client = TestClient(widget.app)
    page = client.get("/")
    assert page.status_code == 200
    assert "helix_trial" in page.cookies or "helix_trial" in page.headers.get("set-cookie", "")
    notice = page.text
    assert "Live demo with a shared allowance." in notice
    assert "2 questions per visitor per month" in notice
    assert "no account, no email, no IP kept" in notice


def test_the_cookie_is_httponly(widget):
    client = TestClient(widget.app)
    cookie_header = client.get("/").headers.get("set-cookie", "")
    assert "httponly" in cookie_header.lower()
    assert "samesite=lax" in cookie_header.lower()


def test_visitor_ceiling_refuses_the_third_question(widget):
    client = TestClient(widget.app)
    client.get("/")
    first = _ask(client)
    second = _ask(client)
    third = _ask(client)

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 402
    detail = third.json()["detail"]
    assert detail["error"] == "trial_limit"
    assert detail["reason"] == "visitor"
    assert detail["visitor_remaining"] == 0
    assert widget.adapter.calls == 2, "a refused question must not reach the model"


def test_refusal_says_what_is_left_and_when_it_resets(widget):
    client = TestClient(widget.app)
    client.get("/")
    _ask(client)
    _ask(client)
    detail = _ask(client).json()["detail"]
    assert "2 questions per visitor" in detail["message"]
    assert "resets" in detail["message"]


def test_global_ceiling_binds_across_visitors(widget):
    """A new cookie is a new visitor but not a new budget — this is the point of the second cap."""
    first_visitor = TestClient(widget.app)
    first_visitor.get("/")
    _ask(first_visitor)
    _ask(first_visitor)

    # 2 of the 3 global questions are spent. A fresh browser discards the visitor cap entirely.
    second_visitor = TestClient(widget.app)
    second_visitor.get("/")
    allowed = _ask(second_visitor)
    assert allowed.status_code == 200, "a new visitor still has budget today"
    assert allowed.json()["trial"]["global_remaining"] == 0

    blocked = _ask(second_visitor)
    assert blocked.status_code == 402
    detail = blocked.json()["detail"]
    assert detail["reason"] == "global"
    assert "shared daily allowance" in detail["message"]


def test_forged_cookie_is_not_honoured(widget):
    client = TestClient(widget.app)
    client.cookies.set("helix_trial", "f" * 32 + ".0" * 16)
    verdict = widget.trialgate.check(widget.trialgate.visitor_from(_FakeRequest(client.cookies))[0])

    assert widget.trialgate.verify("f" * 32 + ".0" * 16, "test-secret-not-a-real-one") is None
    assert verdict["allowed"] is True


class _FakeRequest:
    def __init__(self, cookies):
        self.cookies = cookies


def test_a_failed_model_call_is_not_billed(widget):
    """A 502 from the model path must not consume either ceiling."""
    client = TestClient(widget.app)
    client.get("/")
    widget.adapter = _Stub(fail=True)
    failed = _ask(client)
    assert failed.status_code == 502
    widget.adapter = _Stub()
    # Nothing was counted, so both questions are still available.
    assert _ask(client).status_code == 200
    assert _ask(client).status_code == 200


def test_gate_is_off_without_a_secret(widget, monkeypatch):
    monkeypatch.delenv("HELIX_TRIAL_COOKIE_SECRET", raising=False)
    api = importlib.reload(widget)
    api.adapter = _Stub()

    client = TestClient(api.app)
    page = client.get("/")
    assert "helix_trial" not in page.headers.get("set-cookie", "").lower()
    assert "Live demo with a shared allowance." not in page.text

    for _ in range(5):
        assert _ask(client).status_code == 200
    assert client.post("/api/chat", json={"message": "x"}).json()["trial"]["enabled"] is False


def test_remaining_counts_are_reported_to_the_page(widget):
    client = TestClient(widget.app)
    client.get("/")
    body = _ask(client).json()
    assert body["trial"]["visitor_remaining"] == 1
    assert body["trial"]["global_remaining"] == 2


def test_a_visitor_never_sees_another_visitors_exchange(widget, monkeypatch, tmp_path):
    """Other visitors' words must not reach the page.

    People paste what they should not paste. This endpoint used to render the last ten
    receipts into a history block for whoever asked, and the page additionally pulled
    /receipts on load, so anything one visitor typed was readable by the next. The property
    worth a test is the negative one.
    """
    import json as _json

    marker = "another-visitors-private-note-8f21"
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text(
        _json.dumps(
            {
                "exchange_id": "seeded-1",
                "hash": "a" * 64,
                "timestamp": 1.0,
                "model": "some other lane",
                "user_message": marker,
                "assistant_response": "an answer that belongs to somebody else",
                "claims": [{"label": "FACT"}],
                "drift_score": 0.0,
            }
        )
        + "\n"
    )
    monkeypatch.setattr(widget, "RECEIPTS_FILE", receipts)

    body = TestClient(widget.app).get("/").text
    assert marker not in body
    assert "an answer that belongs to somebody else" not in body
    assert "Nothing another visitor types ever appears here" in body


def test_receipt_export_is_closed_without_an_operator_key(widget, monkeypatch):
    """The server-side export is the whole file, so its default state is closed."""
    monkeypatch.setattr(widget, "_OPERATOR_KEY", "")
    assert TestClient(widget.app).get("/receipts").status_code == 403


def test_receipt_export_takes_the_operator_key(widget, monkeypatch):
    monkeypatch.setattr(widget, "_OPERATOR_KEY", "operator-key-not-a-real-one")
    client = TestClient(widget.app)
    assert client.get("/receipts").status_code == 401
    assert client.get("/receipts", headers={"X-API-Key": "wrong"}).status_code == 401
    ok = client.get("/receipts", headers={"X-API-Key": "operator-key-not-a-real-one"})
    assert ok.status_code == 200


def test_the_page_carries_the_caution_the_research_use_and_the_deletion_route(widget):
    """A caution nobody can read is not a caution.

    Three things have to be on the page or the visitor cannot act: that this is a demo where pasting
    secrets is a mistake, that receipts may be studied for research, and a deletion route they can
    actually take — an address plus the identifier to quote.
    """
    body = TestClient(widget.app).get("/").text
    caution = "Don&#x27;t paste anything you would mind storing"
    assert caution in body or "Don't paste anything you would mind storing" in body
    assert "research" in body.lower()
    assert "spider@helixaiinnovations.ca" in body
    assert "exchange_id" in body
    assert 'id="forgetBtn"' in body


def _seed_receipts(api, monkeypatch, tmp_path, scores, name="receipts.jsonl"):
    """Write one receipt per drift score, oldest first, and point the app at the file."""
    import json as _json

    f = tmp_path / name
    f.write_text(
        "".join(
            _json.dumps(
                {
                    "exchange_id": f"ex-{i}",
                    "timestamp": float(i),
                    "model": "seeded",
                    "user_message": f"question {i}",
                    "assistant_response": "answer",
                    "claims": [],
                    "drift_score": s,
                }
            )
            + "\n"
            for i, s in enumerate(scores)
        )
    )
    monkeypatch.setattr(api, "RECEIPTS_FILE", f)
    return f


def test_the_coverage_gauge_averages_a_window_not_everything_ever(widget, monkeypatch, tmp_path):
    """The front page shows coverage over a bounded recent window, and says how many
    answers that is.

    Ten clean exchanges and two poor ones must read 91.7%, not the process figure — and the
    page has to name the window, or the number is unfalsifiable.
    """
    _seed_receipts(widget, monkeypatch, tmp_path, [0.0] * 10 + [0.5] * 2)
    body = TestClient(widget.app).get("/").text
    assert "91.7%" in body
    assert "over the last 12 answers" in body


def test_the_window_is_configurable_and_truncates(widget, monkeypatch, tmp_path):
    """A window of two over the same twelve receipts reads the last two, not the average of all."""
    monkeypatch.setenv("HELIX_COVERAGE_WINDOW", "2")
    api = importlib.reload(widget)
    api.adapter = _Stub()
    api._rate_buckets.clear()
    _seed_receipts(api, monkeypatch, tmp_path, [0.0] * 10 + [0.5] * 2)
    body = TestClient(api.app).get("/").text
    assert "50.0%" in body
    assert "over the last 2 answers" in body
