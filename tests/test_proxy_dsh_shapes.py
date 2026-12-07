# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Shapes that dsh actually sends, found by putting the proxy in a live lane.

Both cases below were observed in real traffic on 2026-12-07 after the injector was pointed at the
proxy (see the core lane's ledger). Neither was reachable from the OpenAI dialect the suite was
written against.

1. A tool-using turn replies with `tool_use` blocks and NO text. The receipt then carries an empty
   `assistant_response` and a populated `tool_calls`. That is correct — the model said nothing —
   but it reads like a blank row, so it is pinned here rather than left to be "fixed" into a
   fabrication.

2. dsh sends tool RESULTS as `role: "user"` messages whose content is a list of `tool_result`
   parts. `_user_message()` returned on the first user message it met scanning backwards and
   flattened it to the empty string, so a continuation turn sealed `user_message: ""`. The user's
   actual instruction was one or two messages earlier and was dropped. That is a data-loss defect in
   the receipt, not a cosmetic one: the row no longer says what was asked.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server
from helix_adapter.store import SQLiteReceiptStore


class _Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    script: dict = {}

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = json.dumps(self.script["body"]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def provider():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _proxy(upstream: str, tmp_path, name: str):
    ledger = tmp_path / name
    server = build_server(
        upstream=upstream, ledger=str(ledger), session_id="dsh", port=0, model="probe", timeout=10
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, ledger


def _post(port: int, body: dict) -> bytes:
    import urllib.request

    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/messages",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer probe"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def _only_receipt(ledger) -> dict:
    rows = SQLiteReceiptStore(ledger).all_receipts()
    assert len(rows) == 1, "expected exactly one sealed receipt"
    return rows[0]


def test_a_tool_only_turn_seals_empty_text_beside_its_calls(provider, tmp_path):
    """Pinned: no text is not missing text. The tool calls are the content of that turn."""
    _Provider.script = {
        "body": {
            "id": "msg_tool",
            "type": "message",
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "tu_1",
                    "name": "write",
                    "input": {"path": "/work/a.txt", "content": "HELLO"},
                }
            ],
            "usage": {"input_tokens": 40, "output_tokens": 12},
        }
    }
    proxy, ledger = _proxy(provider, tmp_path, "tool.db")
    try:
        _post(
            proxy.server_address[1],
            {
                "model": "probe",
                "max_tokens": 64,
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": "write a.txt"}]}
                ],
            },
        )
        row = _only_receipt(ledger)
        assert row["assistant_response"] == ""
        calls = row.get("tool_calls") or []
        assert [c["name"] for c in calls] == ["write"]
        assert calls[0]["arguments"] == {"path": "/work/a.txt", "content": "HELLO"}
        assert row["user_message"] == "write a.txt"
    finally:
        proxy.shutdown()


def test_a_continuation_turn_keeps_the_instruction_it_follows(provider, tmp_path):
    """The tool-result turn must not erase the user's instruction from the receipt."""
    _Provider.script = {
        "body": {
            "id": "msg_cont",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": "The file contains HELLO."}],
            "usage": {"input_tokens": 60, "output_tokens": 8},
        }
    }
    proxy, ledger = _proxy(provider, tmp_path, "cont.db")
    try:
        _post(
            proxy.server_address[1],
            {
                "model": "probe",
                "max_tokens": 64,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Create a file called a.txt containing HELLO."}
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": "tu_1",
                                "name": "write",
                                "input": {"path": "/work/a.txt", "content": "HELLO"},
                            }
                        ],
                    },
                    # dsh sends the tool RESULT as a user-role message carrying no text at all
                    {
                        "role": "user",
                        "content": [
                            {"type": "tool_result", "tool_use_id": "tu_1", "content": "ok"}
                        ],
                    },
                ],
            },
        )
        row = _only_receipt(ledger)
        assert (
            row["user_message"] == "Create a file called a.txt containing HELLO."
        ), "the receipt lost the user's instruction when a tool result arrived as a user message"
        assert row["assistant_response"] == "The file contains HELLO."
    finally:
        proxy.shutdown()
