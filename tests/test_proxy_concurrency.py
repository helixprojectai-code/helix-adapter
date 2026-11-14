# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Concurrency, held where it can actually be held: one chain per session, no lost leaf.

The streaming window is real and cannot be closed from inside the proxy — tokens reach the client
before the seal lands, and a client that acts on partial content without waiting for ``[DONE]`` is
outside our reach. What the proxy can guarantee is the other half: every completed exchange is
sealed, exactly once, in one contiguous chain, and the client is never told a reply is complete
before its seal is durable. A client that ignores the protocol is then detectable afterwards
(``helix_adapter.strand`` shows an action with no recorded proposal) rather than invisible.

These tests hit the in-process lock, which is the piece that has a race: several threads relaying
into one session's journal at once. Across processes the journal's own position handling covers it,
and ``tests/test_goose_crossprocess.py`` is where that lives.
"""

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server
from helix_adapter.receipt import verify_chain
from helix_adapter.store import SQLiteReceiptStore

CONCURRENT = 8


class _Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps(
            {"choices": [{"message": {"role": "assistant", "content": "[FACT] ok"}}]}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def proxy(tmp_path):
    provider = ThreadingHTTPServer(("127.0.0.1", 0), _Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    server = build_server(
        upstream=f"http://127.0.0.1:{provider.server_address[1]}",
        ledger=str(tmp_path / "ledger.db"),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=20,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()
    provider.shutdown()
    provider.server_close()


def _ask(proxy, question: str) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=30)
    body = json.dumps(
        {"model": "test-model", "messages": [{"role": "user", "content": question}]}
    ).encode()
    connection.request(
        "POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json"}
    )
    response = connection.getresponse()
    response.read()
    status = response.status
    connection.close()
    return status


def test_every_concurrent_exchange_is_sealed_once_in_one_chain(tmp_path, proxy):
    results: list[int] = []
    lock = threading.Lock()

    def worker(n: int) -> None:
        status = _ask(proxy, f"question {n}")
        with lock:
            results.append(status)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(CONCURRENT)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert results == [200] * CONCURRENT, f"not all exchanges completed: {results}"

    rows = SQLiteReceiptStore(str(tmp_path / "ledger.db")).get_session("goose")
    assert len(rows) == CONCURRENT, f"expected {CONCURRENT} receipts, got {len(rows)}"
    assert len({row["exchange_id"] for row in rows}) == CONCURRENT, "a receipt overwrote another"
    assert [row["seq"] for row in rows] == list(
        range(CONCURRENT)
    ), "the chain has a gap or a duplicate position — two threads took the same sequence number"
    assert verify_chain(rows) is True


def test_no_client_is_told_complete_before_its_seal_is_durable(tmp_path, proxy):
    """The seal lands before the response body is handed over, so a 200 means a row exists."""
    assert _ask(proxy, "one question") == 200
    rows = SQLiteReceiptStore(str(tmp_path / "ledger.db")).get_session("goose")
    assert len(rows) == 1
    assert rows[0]["hash"] and rows[0]["chain_hash"]
    assert rows[0]["leaf_type"] == "inference_receipt"
    assert "[FACT] ok" in rows[0]["assistant_response"]
