# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The proxy's own health, which is a question about evidence rather than uptime.

A proxy that is running and a proxy that is *sealing* are different claims, and only the second
one matters: the ledger is the record. These tests make each way of going quiet fail loudly —
locked ledger, unreachable provider, a seal that raised — because every one of them leaves a
live process and an empty journal.
"""

from __future__ import annotations

import http.client
import json
import socket
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server


class _Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    script: dict = {}

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = json.dumps(_Provider.script["response"]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def provider():
    _Provider.script = {
        "response": {
            "model": "test-model",
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
        }
    }
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def _start_proxy(tmp_path, upstream_port: int, name="ledger.db"):
    server = build_server(
        upstream=f"http://127.0.0.1:{upstream_port}",
        ledger=str(tmp_path / name),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=10,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _get(proxy, path="/healthz") -> tuple[int, dict]:
    connection = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=20)
    connection.request("GET", path)
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    try:
        return response.status, json.loads(body)
    except ValueError:
        return response.status, {"raw": body}


def _chat(proxy) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=20)
    connection.request(
        "POST",
        "/v1/chat/completions",
        body=json.dumps({"model": "test-model", "messages": [{"role": "user", "content": "hi"}]}),
        headers={"Content-Type": "application/json"},
    )
    connection.getresponse().read()
    connection.close()


def test_a_healthy_proxy_reports_ok_and_its_counters(tmp_path, provider):
    proxy = _start_proxy(tmp_path, provider.server_address[1])
    try:
        status, body = _get(proxy)
        assert status == 200
        assert body["status"] == "ok"
        assert body["ledger_writable"] is True
        assert body["upstream_reachable"] is True
        assert body["seals_ok"] == 0
        assert body["last_seal_age_s"] is None

        _chat(proxy)
        status, body = _get(proxy)
        assert status == 200
        assert body["seals_ok"] == 1
        assert body["last_seal_age_s"] is not None
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_a_probe_leaves_no_rows_behind(tmp_path, provider):
    """Health checks must not fabricate the evidence they are checking for."""
    proxy = _start_proxy(tmp_path, provider.server_address[1])
    try:
        for _ in range(3):
            _get(proxy)
        assert proxy.config["stats"]["seals_ok"] == 0
        connection = sqlite3.connect(str(tmp_path / "ledger.db"))
        try:
            count = connection.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
        finally:
            connection.close()
        assert count == 0
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_a_locked_ledger_is_reported_degraded(tmp_path, provider):
    """The case this whole endpoint exists for: up, serving, and recording nothing."""
    proxy = _start_proxy(tmp_path, provider.server_address[1])
    blocker = sqlite3.connect(str(tmp_path / "ledger.db"))
    try:
        _get(proxy)  # healthy first
        blocker.execute("BEGIN EXCLUSIVE")  # hold the write lock
        status, body = _get(proxy)
        assert status == 503
        assert body["status"] == "degraded"
        assert body["ledger_writable"] is False
        assert any("ledger not writable" in p for p in body["problems"])
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
        proxy.shutdown()
        proxy.server_close()


def test_an_unreachable_provider_is_reported_degraded(tmp_path):
    """Pick a port nothing listens on; the probe must not spend a token finding out."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
    proxy = _start_proxy(tmp_path, dead_port)
    try:
        status, body = _get(proxy)
        assert status == 503
        assert body["upstream_reachable"] is False
        assert any("upstream unreachable" in p for p in body["problems"])
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_a_failed_seal_makes_the_proxy_degraded_until_one_succeeds(tmp_path, provider):
    """A seal that raised is a period of missing evidence, even if the next one works."""

    class Broken:
        model_name = "test-model"

        def record_exchange(self, *args, **kwargs):
            raise RuntimeError("ledger unavailable")

    proxy = _start_proxy(tmp_path, provider.server_address[1])
    good_session = proxy.config["session_obj"]
    try:
        proxy.config["session_obj"] = Broken()
        _chat(proxy)
        status, body = _get(proxy)
        assert status == 503
        assert body["seals_failed"] == 1
        assert body["seals_ok"] == 0
        assert any("last seal failed" in p for p in body["problems"])

        proxy.config["session_obj"] = good_session
        _chat(proxy)
        status, body = _get(proxy)
        assert status == 200, "a working seal clears the state; the failure is still counted"
        assert body["seals_failed"] == 1
        assert body["seals_ok"] == 1
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_healthz_never_touches_the_provider(tmp_path, provider):
    """No completions, no forwarding: a monitor that costs tokens gets switched off."""
    calls: list[int] = []
    original = _Provider.do_POST

    def counting(self):
        calls.append(1)
        original(self)

    proxy = _start_proxy(tmp_path, provider.server_address[1])
    _Provider.do_POST = counting
    try:
        _get(proxy)
        _get(proxy)
        assert calls == []
    finally:
        _Provider.do_POST = original
        proxy.shutdown()
        proxy.server_close()


def test_healthz_does_not_require_a_key(tmp_path, provider):
    proxy = _start_proxy(tmp_path, provider.server_address[1])
    try:
        deadline = time.time() + 5
        status, body = _get(proxy)
        assert status in (200, 503)
        assert "session" in body, "the monitor needs the identity it is reporting on"
        assert time.time() < deadline
    finally:
        proxy.shutdown()
        proxy.server_close()
