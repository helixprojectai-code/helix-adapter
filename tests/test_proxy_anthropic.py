# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The proxy in front of an Anthropic-shaped provider.

Written after wiring the adapter into a dsh sandbox lane was attempted: dsh posts `/v1/messages`
and receives Anthropic-shaped replies, while the proxy's sealed path keyed on
`/v1/chat/completions` and its parsers read `choices[].message.content`. A request on the other
dialect therefore took the `_relay_simple` branch — passed through and sealed **nothing**, which is
the quiet failure: the traffic looks fine and the ledger has no row for it.

These tests fix the behaviour, so the two dialects are both sealed:

1. a non-streaming `/v1/messages` exchange is relayed and sealed with its assistant text;
2. a streamed `/v1/messages` reply is assembled from `content_block_delta` events and sealed;
3. `tool_use` blocks reach the receipt as tool calls, so a proposal is recorded rather than lost;
4. the OpenAI path is unchanged — the same assertions on `/v1/chat/completions`.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server
from helix_adapter.store import SQLiteReceiptStore


class _AnthropicProvider(BaseHTTPRequestHandler):
    """A provider that answers in the Anthropic shape, chosen per test."""

    protocol_version = "HTTP/1.1"
    script: dict = {}

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        script = self.script
        if script.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for event in script["events"]:
                data = b"event: %s\ndata: %s\n\n" % (
                    script.get("event_name", "message").encode(),
                    json.dumps(event).encode(),
                )
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()
            tail = b"data: [DONE]\n\n"
            self.wfile.write(b"%x\r\n%s\r\n" % (len(tail), tail))
            self.wfile.flush()
            return

        body = json.dumps(script["body"]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def provider():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _AnthropicProvider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _proxy(upstream: str, tmp_path, name: str):
    ledger = tmp_path / name
    server = build_server(
        upstream=upstream, ledger=str(ledger), session_id="dsh", port=0, model="probe", timeout=10
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, ledger


def _post(port: int, path: str, body: dict) -> bytes:
    import urllib.request

    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer probe"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def _receipts(ledger) -> list[dict]:
    return SQLiteReceiptStore(ledger).all_receipts()


def test_a_messages_exchange_is_relayed_and_sealed(provider, tmp_path):
    """/v1/messages must take the sealed path, not the relay-only branch."""
    server, upstream = provider
    _AnthropicProvider.script = {
        "body": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": "the answer is 4"}],
            "usage": {"input_tokens": 12, "output_tokens": 5},
        }
    }
    proxy, ledger = _proxy(upstream, tmp_path, "a.db")
    try:
        raw = _post(
            proxy.server_address[1],
            "/v1/messages",
            {
                "model": "probe",
                "messages": [{"role": "user", "content": "what is 2+2"}],
                "max_tokens": 32,
            },
        )
        assert json.loads(raw)["content"][0]["text"] == "the answer is 4"
        rows = _receipts(ledger)
        assert len(rows) == 1, "no receipt sealed for an anthropic-shaped exchange"
        assert rows[0]["assistant_response"] == "the answer is 4"
        assert rows[0]["user_message"] == "what is 2+2"
    finally:
        proxy.shutdown()
        server.shutdown()


def test_a_streamed_messages_reply_is_assembled(provider, tmp_path):
    """Streaming anthropic events carry the text in content_block_delta."""
    server, upstream = provider
    _AnthropicProvider.script = {
        "stream": True,
        "events": [
            {
                "type": "message_start",
                "message": {"usage": {"input_tokens": 9, "output_tokens": 0}},
            },
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "the "},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "answer is 4"},
            },
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"input_tokens": 12, "output_tokens": 5},
            },
            {"type": "message_stop"},
        ],
    }
    proxy, ledger = _proxy(upstream, tmp_path, "b.db")
    try:
        _post(
            proxy.server_address[1],
            "/v1/messages",
            {
                "model": "probe",
                "stream": True,
                "messages": [{"role": "user", "content": "what is 2+2"}],
                "max_tokens": 32,
            },
        )
        rows = _receipts(ledger)
        assert len(rows) == 1, "no receipt sealed for a streamed anthropic exchange"
        assert rows[0]["assistant_response"] == "the answer is 4"
    finally:
        proxy.shutdown()
        server.shutdown()


def test_tool_use_blocks_reach_the_receipt(provider, tmp_path):
    """A tool_use block is a proposal the agent may act on; it must not be dropped."""
    server, upstream = provider
    _AnthropicProvider.script = {
        "body": {
            "id": "msg_2",
            "type": "message",
            "role": "assistant",
            "content": [
                {"type": "text", "text": "I will look."},
                {"type": "tool_use", "id": "tu_1", "name": "bash", "input": {"command": "ls -la"}},
            ],
            "usage": {"input_tokens": 20, "output_tokens": 9},
        }
    }
    proxy, ledger = _proxy(upstream, tmp_path, "c.db")
    try:
        _post(
            proxy.server_address[1],
            "/v1/messages",
            {
                "model": "probe",
                "messages": [{"role": "user", "content": "list files"}],
                "max_tokens": 64,
            },
        )
        rows = _receipts(ledger)
        assert len(rows) == 1
        assert rows[0]["assistant_response"] == "I will look."
        calls = rows[0].get("tool_calls") or []
        assert calls, "tool_use block was dropped from the receipt"
        assert calls[0]["name"] == "bash"
        assert calls[0]["arguments"] == {"command": "ls -la"}
    finally:
        proxy.shutdown()
        server.shutdown()


def test_the_openai_path_still_works(provider, tmp_path):
    """The control: the original dialect must be unaffected by the second one."""
    server, upstream = provider
    _AnthropicProvider.script = {
        "body": {
            "choices": [{"message": {"role": "assistant", "content": "the answer is 4"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 4},
        }
    }
    proxy, ledger = _proxy(upstream, tmp_path, "d.db")
    try:
        raw = _post(
            proxy.server_address[1],
            "/v1/chat/completions",
            {"model": "probe", "messages": [{"role": "user", "content": "what is 2+2"}]},
        )
        assert json.loads(raw)["choices"][0]["message"]["content"] == "the answer is 4"
        rows = _receipts(ledger)
        assert len(rows) == 1
        assert rows[0]["assistant_response"] == "the answer is 4"
    finally:
        proxy.shutdown()
        server.shutdown()
