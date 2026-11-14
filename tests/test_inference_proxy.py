# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The inference proxy, tested against a fake provider.

The point of every test here is the same: an exchange that passes through the proxy leaves a
receipt in the session journal, including the tool calls the model proposed — and an exchange
that cannot be sealed is not allowed to look complete to the client.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server
from helix_adapter.store import SQLiteReceiptStore
from helix_adapter.strand import link_actions


class _Provider(BaseHTTPRequestHandler):
    """A stand-in provider whose reply is chosen per test."""

    protocol_version = "HTTP/1.1"
    script: dict = {}

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        script = self.script
        if script.get("status", 200) != 200:
            body = json.dumps({"error": {"message": "provider exploded"}}).encode()
            self.send_response(script["status"])
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if script.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for chunk in script["chunks"]:
                data = b"data: " + json.dumps(chunk).encode() + b"\n\n"
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()
            done = b"data: [DONE]\n\n"
            self.wfile.write(b"%x\r\n%s\r\n" % (len(done), done))
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
            return

        body = json.dumps(script["response"]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start(handler) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def provider():
    server = _start(_Provider)
    yield server
    server.shutdown()
    server.server_close()


def _proxy(tmp_path, provider, name="ledger.db"):
    server = build_server(
        upstream=f"http://127.0.0.1:{provider.server_address[1]}",
        ledger=str(tmp_path / name),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=10,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _post(proxy, payload: dict) -> tuple[int, str]:
    import http.client

    connection = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=20)
    connection.request(
        "POST",
        "/v1/chat/completions",
        body=json.dumps(payload),
        headers={"Content-Type": "application/json", "Authorization": "Bearer test"},
    )
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def _receipts(tmp_path, name="ledger.db") -> list[dict]:
    return SQLiteReceiptStore(str(tmp_path / name)).get_session("goose")


def test_a_completion_is_relayed_and_sealed(tmp_path, provider):
    _Provider.script = {
        "response": {
            "id": "cc-1",
            "model": "test-model",
            "choices": [{"message": {"role": "assistant", "content": "the answer is 4"}}],
        }
    }
    proxy = _proxy(tmp_path, provider)
    try:
        status, body = _post(
            proxy,
            {
                "model": "test-model",
                "messages": [{"role": "user", "content": "what is 2+2?"}],
            },
        )
    finally:
        proxy.shutdown()
        proxy.server_close()

    assert status == 200
    assert json.loads(body)["choices"][0]["message"]["content"] == "the answer is 4"

    receipts = _receipts(tmp_path)
    assert len(receipts) == 1
    row = receipts[0]
    assert row["leaf_type"] == "inference_receipt"
    assert row["user_message"] == "what is 2+2?"
    assert row["assistant_response"] == "the answer is 4"
    assert row["model"] == "test-model"


def test_a_streamed_completion_is_sealed_once_with_the_assembled_text(tmp_path, provider):
    _Provider.script = {
        "stream": True,
        "chunks": [
            {"choices": [{"delta": {"content": "Sun"}}]},
            {"choices": [{"delta": {"content": "day"}}]},
        ],
    }
    proxy = _proxy(tmp_path, provider)
    try:
        status, body = _post(
            proxy,
            {
                "model": "test-model",
                "stream": True,
                "messages": [{"role": "user", "content": "say a day"}],
            },
        )
    finally:
        proxy.shutdown()
        proxy.server_close()

    assert status == 200
    assert "Sun" in body and "day" in body
    assert "[DONE]" in body

    receipts = _receipts(tmp_path)
    assert len(receipts) == 1, "a stream must seal exactly one exchange, not one per chunk"
    assert receipts[0]["assistant_response"] == "Sunday"


def test_tool_calls_are_recorded_with_the_arguments_the_model_proposed(tmp_path, provider):
    """Arguments arrive as JSON fragments; the receipt must hold them parsed and whole."""
    _Provider.script = {
        "stream": True,
        "chunks": [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {"name": "helix_run_", "arguments": '{"comm'},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {
                                        "name": "command",
                                        "arguments": 'and": "date -u"}',
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
        ],
    }
    proxy = _proxy(tmp_path, provider)
    try:
        _post(
            proxy,
            {
                "model": "test-model",
                "stream": True,
                "messages": [{"role": "user", "content": "what time is it"}],
            },
        )
    finally:
        proxy.shutdown()
        proxy.server_close()

    calls = _receipts(tmp_path)[0]["tool_calls"]
    assert len(calls) == 1
    assert calls[0]["name"] == "helix_run_command"
    assert calls[0]["arguments"] == {"command": "date -u"}


class _BrokenSession:
    """Stands in for a session whose recording raises — a full disk, a locked ledger."""

    model_name = "test-model"

    def record_exchange(self, *args, **kwargs):
        raise RuntimeError("ledger unavailable")


@pytest.mark.parametrize("stream", [True, False])
def test_an_unsealable_exchange_is_not_reported_as_complete(tmp_path, provider, stream):
    """Sealed-or-nothing: if the seal fails the client must not see a finished reply.

    A completed reply is what licenses an agent to execute the tool calls inside it, so an
    unsealed one has to fail loudly — the stream loses its terminator, and a non-streaming
    request gets an error status instead of a 200.
    """
    if stream:
        _Provider.script = {
            "stream": True,
            "chunks": [{"choices": [{"delta": {"content": "running it"}}]}],
        }
    else:
        _Provider.script = {
            "response": {
                "model": "test-model",
                "choices": [{"message": {"role": "assistant", "content": "running it"}}],
            }
        }

    proxy = build_server(
        upstream=f"http://127.0.0.1:{provider.server_address[1]}",
        ledger=str(tmp_path / "ledger.db"),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=10,
    )
    proxy.config["session_obj"] = _BrokenSession()  # type: ignore[attr-defined]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        status, body = _post(
            proxy,
            {
                "model": "test-model",
                "stream": stream,
                "messages": [{"role": "user", "content": "go"}],
            },
        )
    finally:
        proxy.shutdown()
        proxy.server_close()

    assert "helix_seal_failed" in body
    if stream:
        assert status == 200, "the bytes already sent were fine"
        assert "[DONE]" not in body, "the stream must not terminate normally without a seal"
    else:
        assert status == 503, "a reply that could not be recorded must not look like a 200"
    assert _receipts(tmp_path) == []


def test_a_provider_error_is_relayed_and_not_sealed(tmp_path, provider):
    """Nothing was said, so there is no claim to record."""
    _Provider.script = {"status": 500}
    proxy = _proxy(tmp_path, provider)
    try:
        status, _ = _post(
            proxy, {"model": "test-model", "messages": [{"role": "user", "content": "hi"}]}
        )
    finally:
        proxy.shutdown()
        proxy.server_close()

    assert status == 500
    assert _receipts(tmp_path) == []


def test_a_proposal_links_to_the_action_the_agent_took(tmp_path, provider):
    """The join: claim first, then effect, matched on tool name and argument fingerprints.

    The action plane adds a `timeout` the model never proposed — the subset rule is what
    makes this link while still refusing a call whose command was altered.
    """
    _Provider.script = {
        "response": {
            "model": "test-model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "helix_run_command",
                                    "arguments": json.dumps({"command": "date -u"}),
                                },
                            }
                        ],
                    }
                }
            ],
        }
    }
    proxy = _proxy(tmp_path, provider)
    try:
        _post(proxy, {"model": "test-model", "messages": [{"role": "user", "content": "time?"}]})
    finally:
        proxy.shutdown()
        proxy.server_close()

    # Now the agent executes what the model proposed, against the same ledger.
    from helix_adapter.adapter import HelixAdapter
    from helix_adapter.session import HelixSession

    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    session = HelixSession.attach("goose", store, model_name="test-model")
    adapter = HelixAdapter(model_fn=lambda _: "", model_name="test-model", session=session)
    adapter.register_tool("helix_run_command")(lambda command, timeout=30: f"{command} {timeout}")
    adapter._tools["helix_run_command"](command="date -u", timeout=30)

    receipts = _receipts(tmp_path)
    links = link_actions(receipts)
    assert links["intents"] == 1
    assert links["unlinked"] == [], "the call was proposed by the model; it must link"
    assert links["linked"][0]["proposed_by"] == receipts[0]["exchange_id"]


def test_an_action_with_no_recorded_proposal_is_reported_unlinked(tmp_path):
    """An operator-issued command is legitimately unlinked — but it must say so."""
    from helix_adapter.adapter import HelixAdapter
    from helix_adapter.session import HelixSession

    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    session = HelixSession.attach("goose", store, model_name="test-model")
    adapter = HelixAdapter(model_fn=lambda _: "", model_name="test-model", session=session)
    adapter.register_tool("helix_run_command")(lambda command: command)
    adapter._tools["helix_run_command"](command="rm -rf /tmp/scratch")

    links = link_actions(_receipts(tmp_path))
    assert links["linked"] == []
    assert len(links["unlinked"]) == 1
    assert links["unlinked"][0]["tool"] == "helix_run_command"
