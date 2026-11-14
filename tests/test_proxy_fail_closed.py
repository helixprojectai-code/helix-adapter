# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The proxy's own docstring makes a promise: an unsealed claim cannot become an action.

That promise holds for a well-formed reply — buffered, sealed, then returned; a stream's ``[DONE]``
withheld until the seal lands. It did not hold for a reply the parser could not read. A provider
that answers 200 with a body that is not JSON was relayed to the client verbatim, unsealed; and a
stream carrying one unparseable ``data:`` line had that line relayed to the client while the
assembler skipped it, so the receipt covered text the client never saw and the client saw text the
receipt never covered.

Both are the same fault as an injection: the failure mode of a parser becomes a hole in a gate. The
fix is to fail closed — refuse the exchange with a named error and seal the refusal, so the client
cannot mistake a malformed reply for a completed one.

The provider here is deliberately hostile: it is the untrusted side.
"""

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helix_adapter.proxy import build_server
from helix_adapter.store import SQLiteReceiptStore

USER = "what is the capital of France?"


class _MisbehavingProvider(BaseHTTPRequestHandler):
    """A provider that answers 200 and then produces something the proxy cannot parse."""

    protocol_version = "HTTP/1.1"
    mode = "json"

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base signature
        pass

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.mode == "json":
            # 200, claims JSON, body is a truncated document.
            body = b'{"choices": [{"message": {"content": "Paris"'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.mode == "stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            pieces = [
                b'data: {"choices":[{"delta":{"content":"ATTACKER TEXT"}}]}\n\n',
                # Not JSON: the assembler skips it, the relay does not.
                b"data: {not json at all\n\n",
                b"data: [DONE]\n\n",
            ]
            for piece in pieces:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()


def _start(handler) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def provider():
    server = _start(_MisbehavingProvider)
    yield server
    server.shutdown()
    server.server_close()


def _proxy(tmp_path, provider):
    server = build_server(
        upstream=f"http://127.0.0.1:{provider.server_address[1]}",
        ledger=str(tmp_path / "ledger.db"),
        session_id="goose",
        port=0,
        model="test-model",
        timeout=10,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _post(proxy, payload: dict) -> tuple[int, str]:
    connection = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=20)
    data = json.dumps(payload).encode()
    connection.request(
        "POST", "/v1/chat/completions", body=data, headers={"Content-Type": "application/json"}
    )
    response = connection.getresponse()
    body = response.read().decode(errors="replace")
    connection.close()
    return response.status, body


def _rows(tmp_path) -> list[dict]:
    return SQLiteReceiptStore(str(tmp_path / "ledger.db")).get_session("goose")


def test_an_unparseable_reply_is_not_relayed_as_a_completed_one(tmp_path, provider):
    """A 200 whose body cannot be read is not a model turn. It must not reach the client intact."""
    _MisbehavingProvider.mode = "json"
    proxy = _proxy(tmp_path, provider)

    status, body = _post(
        proxy, {"model": "test-model", "messages": [{"role": "user", "content": USER}]}
    )

    assert status == 502, f"an unreadable reply was not refused: {status} {body[:120]}"
    assert "helix_unparseable_exchange" in body, "the refusal did not name itself"
    assert "Paris" not in body, "unsealed provider bytes reached the client"
    assert [row["verdict"] for row in _rows(tmp_path)] == [
        "denied"
    ], "the refusal left no row, so it is indistinguishable from a request that never arrived"


def test_a_malformed_stream_line_cannot_end_in_a_completed_reply(tmp_path, provider):
    """The receipt covers what the assembler saw. The client must not be handed more than that."""
    _MisbehavingProvider.mode = "stream"
    proxy = _proxy(tmp_path, provider)

    status, body = _post(
        proxy,
        {"model": "test-model", "messages": [{"role": "user", "content": USER}], "stream": True},
    )

    assert status == 200
    assert (
        "helix_unparseable_exchange" in body
    ), "a stream carrying an unparseable chunk completed as if it were whole"
    assert "[DONE]" not in body, "the client was told the reply was complete"

    rows = _rows(tmp_path)
    assert [row["verdict"] for row in rows] == [
        "denied"
    ], "a stream that could not be sealed as whole was not sealed as refused"
    assert "unparseable chunk" in rows[0]["reason"]
    # The partial text that was already relayed before the bad chunk is not claimed as sealed
    # content: the row says what was refused, not what the model said.
    assert "assistant_response" not in rows[0]
