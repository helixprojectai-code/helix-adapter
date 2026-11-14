# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Sizes are a boundary, not a detail: an unbounded read is the attack.

The proxy read the request body with ``rfile.read(Content-Length)`` and the upstream body with
``response.read()``. Both grow a buffer to fit whatever arrives, so "send something enormous" is a
memory-exhaustion primitive against the one process that holds the ledger. The caps are now ceilings
with a named refusal, and the refusal is sealed like any other — an exchange that did not happen for
a reason is worth a row.

The other half of the brief's payload-weight vector does not apply here: the meter counts the tokens
the model reports after the call, not an estimate made before it, so there is no pre-flight weight
to spoof into a near-zero cost. What an oversized payload costs is memory, which is what these
caps address.
"""

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter import proxy
from helix_adapter.store import SQLiteReceiptStore


class _Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    body_size = 4096

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        filler = "x" * self.body_size
        body = json.dumps({"choices": [{"message": {"content": filler}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _StreamingProvider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        piece = b'data: {"choices":[{"delta":{"content":"' + b"y" * 1000 + b'"}}]}\n\n'
        for _ in range(20):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def _serve(handler) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def fake_provider():
    servers: list[ThreadingHTTPServer] = []

    def start(handler):
        server = _serve(handler)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _proxy_for(tmp_path, provider):
    server = proxy.build_server(
        upstream=f"http://127.0.0.1:{provider.server_address[1]}",
        ledger=str(tmp_path / "ledger.db"),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=20,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _request(proxy_server, payload: bytes) -> tuple[int, str]:
    connection = http.client.HTTPConnection("127.0.0.1", proxy_server.server_address[1], timeout=30)
    connection.request(
        "POST", "/v1/chat/completions", body=payload, headers={"Content-Type": "application/json"}
    )
    response = connection.getresponse()
    body = response.read().decode(errors="replace")
    connection.close()
    return response.status, body


def test_an_oversized_request_is_refused_before_it_is_read(tmp_path, fake_provider, monkeypatch):
    monkeypatch.setattr(proxy, "MAX_REQUEST_BYTES", 1024)
    provider = fake_provider(_Provider)
    server = _proxy_for(tmp_path, provider)

    oversized = json.dumps(
        {"model": "test-model", "messages": [{"role": "user", "content": "z" * 5000}]}
    ).encode()
    status, body = _request(server, oversized)

    assert status == 413
    assert "helix_request_too_large" in body


def test_an_oversized_response_is_refused_and_sealed(tmp_path, fake_provider, monkeypatch):
    monkeypatch.setattr(proxy, "MAX_RESPONSE_BYTES", 2048)
    provider = fake_provider(_Provider)
    server = _proxy_for(tmp_path, provider)

    payload = json.dumps(
        {"model": "test-model", "messages": [{"role": "user", "content": "hello"}]}
    ).encode()
    status, body = _request(server, payload)

    assert status == 502
    assert "helix_response_too_large" in body
    assert "xxxx" not in body, "the oversized body reached the client anyway"

    rows = SQLiteReceiptStore(str(tmp_path / "ledger.db")).get_session("goose")
    assert [row["verdict"] for row in rows] == ["denied"]
    assert "exceeded" in rows[0]["reason"]


def test_a_stream_that_runs_past_the_ceiling_is_cut_and_not_completed(
    tmp_path, fake_provider, monkeypatch
):
    monkeypatch.setattr(proxy, "MAX_RESPONSE_BYTES", 2048)
    provider = fake_provider(_StreamingProvider)
    server = _proxy_for(tmp_path, provider)

    payload = json.dumps(
        {"model": "test-model", "messages": [{"role": "user", "content": "hello"}], "stream": True}
    ).encode()
    status, body = _request(server, payload)

    assert status == 200
    assert "helix_unparseable_exchange" in body
    assert "stream exceeded" in body
    assert "[DONE]" not in body, "an over-long stream completed as if it were whole"
