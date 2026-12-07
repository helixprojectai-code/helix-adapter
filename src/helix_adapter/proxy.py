# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Inference proxy: seal what the model said, in the same session as what the system did.

An agent process that calls a provider itself cannot be made to route its conversation
through ``HelixSession.send()`` — it speaks HTTP and nothing else. So the seam moves: the
agent is pointed at this proxy instead of at the provider, and every exchange that passes
through is sealed as an ``inference_receipt`` in the session journal, next to the
``action_intent``/``action_outcome`` leaves the action plane writes.

That gives one session, one chain and one Merkle root over the claim and the effect, and it
makes the join in :mod:`helix_adapter.strand` possible: a tool call can be traced to the
model turn that proposed it, or shown to have no recorded proposal.

Failure behaviour, and why it is this way
-----------------------------------------
Sealing happens *before* the client is told the response is complete. A non-streaming reply is
buffered, sealed, then returned. A streaming reply is relayed as it arrives — but the final
``[DONE]`` is withheld until the seal lands, and if the seal fails the stream ends with an
error event instead. The consequence is deliberate: an unsealed claim cannot become an action,
because a client that never sees a completed response does not execute the tool calls in it.

Environment
-----------
``HELIX_PROXY_UPSTREAM``    provider base URL (default ``http://127.0.0.1:11435``)
``HELIX_LEDGER_DB``         ledger path (default ``~/.helix/ledger.db``)
``HELIX_PROXY_SESSION``     session id to seal into (default ``goose``)
``HELIX_PROXY_HOST``/``_PORT``  listen address (default ``127.0.0.1:11436``)
``HELIX_PROXY_MODEL``       model name recorded when the request does not name one
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import socket
import sqlite3
import ssl
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .journal import INFERENCE_REFUSAL
from .session import HelixSession
from .store import SQLiteReceiptStore

#: A body that can grow until the machine notices is not a body, it is the attack. Both directions
#: get a ceiling, and going over is a refusal rather than a bigger buffer.
MAX_REQUEST_BYTES = int(os.environ.get("HELIX_MAX_REQUEST_BYTES", 8 * 1024 * 1024))
#: Request paths whose exchanges are assembled and sealed. A path missing from here is
#: relayed unsealed — the client sees a normal reply and the ledger has no row.
SEALED_PATHS = ("/v1/chat/completions", "/v1/messages")
MAX_RESPONSE_BYTES = int(os.environ.get("HELIX_MAX_RESPONSE_BYTES", 32 * 1024 * 1024))

#: Hop-by-hop headers must not be forwarded; the rest of the client's headers travel as-is so
#: provider authentication keeps working (the proxy never needs to know the key).
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}

#: Requests are relayed concurrently, but a session's journal is a single chain: seal one at a
#: time within this process. Across processes the journal's own position race handling applies.
_SEAL_LOCK = threading.Lock()

#: Free space below this on the ledger's filesystem is reported as degraded before SQLite has
#: to fail a write — the point is to see it coming, not to describe it afterwards.
LOW_DISK_BYTES = 50 * 1024 * 1024


def _user_message(payload: dict) -> str:
    """The most recent user turn that actually carries text, flattened.

    Scanning backwards for the first user-role message is not the same as finding the instruction.
    dsh sends tool RESULTS as user-role messages whose content is a list of ``tool_result`` parts
    and no text at all, so on a continuation turn the first match flattened to the empty string and
    the receipt recorded ``user_message: ""`` — the row no longer said what was asked. Found in live
    traffic on 2026-12-07, after the proxy was placed in a dsh lane; see
    tests/test_proxy_dsh_shapes.py.
    """
    for message in reversed(payload.get("messages") or []):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") in (None, "text")
            )
        else:
            text = "" if content is None else str(content)
        if text.strip():
            return text
    return ""


class _Assembler:
    """Rebuild one assistant message from an SSE stream, including tool calls.

    Providers split content and tool arguments across arbitrary chunks; arguments arrive as
    JSON *fragments* indexed by call, so they are concatenated per index and parsed once at
    the end. A call whose arguments never parse is still recorded, with the raw text, because
    dropping it would hide a proposal that the agent may well have acted on.
    """

    def __init__(self) -> None:
        self.content: list[str] = []
        self.calls: dict[int, dict] = {}
        self.error: str | None = None

    def feed(self, chunk: dict) -> None:
        if not isinstance(chunk, dict):
            return
        if chunk.get("error"):
            error = chunk["error"]
            self.error = error.get("message") if isinstance(error, dict) else str(error)
            return
        etype = chunk.get("type")
        if etype == "content_block_delta":
            delta = chunk.get("delta") or {}
            if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                self.content.append(delta["text"])
            elif delta.get("type") == "input_json_delta":
                index = chunk.get("index", len(self.calls))
                slot = self.calls.setdefault(index, {"id": None, "name": None, "arguments": ""})
                slot["arguments"] += delta.get("partial_json") or ""
            return
        if etype == "content_block_start":
            block = chunk.get("content_block") or {}
            if block.get("type") == "tool_use":
                index = chunk.get("index", len(self.calls))
                slot = self.calls.setdefault(index, {"id": None, "name": None, "arguments": ""})
                slot["id"] = block.get("id")
                slot["name"] = block.get("name")
                if isinstance(block.get("input"), dict) and block["input"]:
                    slot["arguments"] += json.dumps(block["input"])
            elif block.get("type") == "text" and isinstance(block.get("text"), str):
                self.content.append(block["text"])
            return
        if etype in {
            "message_start",
            "message_delta",
            "message_stop",
            "content_block_stop",
            "ping",
        }:
            return  # plumbing: carries usage and stop reason, not text

        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or choice.get("message") or {}
            piece = delta.get("content")
            if isinstance(piece, str):
                self.content.append(piece)
            for call in delta.get("tool_calls") or []:
                index = call.get("index", len(self.calls))
                slot = self.calls.setdefault(
                    index, {"id": call.get("id"), "name": None, "arguments": ""}
                )
                function = call.get("function") or {}
                if function.get("name"):
                    slot["name"] = (slot["name"] or "") + function["name"]
                if function.get("arguments"):
                    slot["arguments"] += function["arguments"]
                if call.get("id"):
                    slot["id"] = call["id"]

    def text(self) -> str:
        return "".join(self.content)

    def tool_calls(self) -> list[dict]:
        out = []
        for index in sorted(self.calls):
            slot = self.calls[index]
            if not slot.get("name"):
                continue
            arguments = slot.get("arguments") or ""
            try:
                parsed = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                parsed = {"__unparsed__": arguments}
            out.append({"id": slot.get("id"), "name": slot["name"], "arguments": parsed})
        return out


def _anthropic_message(body: dict) -> tuple[str, list[dict]]:
    """Text and tool calls of a non-streaming Anthropic-shaped reply.

    Content is a list of blocks: ``{"type": "text", "text": ...}`` and
    ``{"type": "tool_use", "id": ..., "name": ..., "input": {...}}``. A tool_use block is a
    proposal the agent may act on, so it is recorded rather than dropped.
    """
    parts: list[str] = []
    calls: list[dict] = []
    for block in body.get("content") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif block.get("type") == "tool_use" and block.get("name"):
            calls.append(
                {
                    "id": block.get("id"),
                    "name": block["name"],
                    "arguments": block.get("input") if isinstance(block.get("input"), dict) else {},
                }
            )
    return "".join(parts), calls


def _assistant_message(body: dict) -> tuple[str, list[dict]]:
    """Text and tool calls of a non-streaming reply, in either wire dialect."""
    if "choices" not in body and isinstance(body.get("content"), list):
        return _anthropic_message(body)
    choices = body.get("choices") or []
    if not choices:
        return "", []
    message = choices[0].get("message") or {}
    content = message.get("content")
    text = content if isinstance(content, str) else ""
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        if not function.get("name"):
            continue
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                arguments = {"__unparsed__": arguments}
        calls.append({"id": call.get("id"), "name": function["name"], "arguments": arguments})
    return text, calls


class _Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "helix-inference-proxy/1.0"

    # -- plumbing -------------------------------------------------------- #

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base class signature
        sys.stderr.write("proxy: " + (format % args) + "\n")

    def _config(self) -> dict:
        return self.server.config  # type: ignore[attr-defined]

    def _upstream(self) -> tuple[http.client.HTTPConnection, str]:
        """Build the upstream connection the SCHEME asks for.

        Until 2026-12-06 this always constructed ``http.client.HTTPConnection`` with a default
        port of 80, whatever the configured upstream said. An ``https://`` upstream was therefore
        dialled in plaintext: the Authorization header and the entire prompt went out unencrypted
        to whatever the DNS answer was, which is precisely what the bring-your-own-endpoint
        posture promises not to do. The scheme now decides the class, the default port and the
        TLS context, and an unknown scheme raises rather than silently downgrading.
        """
        config = self._config()
        parts = urlsplit(config["upstream"])
        scheme = (parts.scheme or "http").lower()
        host = parts.hostname or "127.0.0.1"
        if scheme == "https":
            connection = http.client.HTTPSConnection(
                host,
                parts.port or 443,
                timeout=config["timeout"],
                context=config.get("ssl_context") or ssl.create_default_context(),
            )
        elif scheme == "http":
            connection = http.client.HTTPConnection(
                host, parts.port or 80, timeout=config["timeout"]
            )
        else:
            raise ValueError(f"unsupported upstream scheme {scheme!r}: expected 'http' or 'https'")
        return connection, (parts.path.rstrip("/") if parts.path else "")

    def _forward_headers(self) -> dict:
        headers = {}
        for key, value in self.headers.items():
            if key.lower() in HOP_BY_HOP:
                continue
            headers[key] = value
        return headers

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _seal(self, payload: dict, text: str, calls: list[dict]) -> str | None:
        """Seal one exchange. Returns an error string on failure, None on success."""
        config = self._config()
        stats = config["stats"]
        model = payload.get("model") or config["model"]
        user_message = _user_message(payload)
        try:
            with _SEAL_LOCK:
                session = config["session_obj"]
                session.model_name = model
                receipt = session.record_exchange(
                    user_message, text, model=model, tool_calls=calls or None
                )
        except Exception as exc:  # noqa: BLE001 - a seal failure must be reported, not raised
            with _SEAL_LOCK:
                stats["seals_failed"] += 1
                stats["last_seal_ok"] = False
                stats["last_error"] = f"{type(exc).__name__}: {exc}"
            sys.stderr.write(f"proxy: SEAL FAILED: {type(exc).__name__}: {exc}\n")
            return f"{type(exc).__name__}: {exc}"

        # Counted inside the same lock that bounds the write, so /healthz cannot read a
        # success count that has not actually been sealed yet.
        with _SEAL_LOCK:
            stats["seals_ok"] += 1
            stats["last_seal_ok"] = bool(receipt)
            stats["last_seal_ts"] = time.time()
            stats["last_error"] = None
        return None if receipt else "no receipt produced"

    def _seal_refusal(self, payload: dict, reason: str) -> bool:
        """Seal a refusal, so "the proxy rejected this" is a row rather than a claim.

        A refusal carries no assistant text — there was no exchange — so it is sealed as its own
        leaf type with the reason and the user turn. Whoever reads the ledger afterwards can see
        that a reply arrived, was unreadable, and was refused; the alternative is a gap that looks
        exactly like a request that never happened.
        """
        config = self._config()
        try:
            with _SEAL_LOCK:
                session = config["session_obj"]
                ts = time.time()
                session.journal.seal(
                    {
                        # The row needs the identity columns every receipt carries, or the
                        # store refuses it — and a refusal that cannot be stored is a silent
                        # gap wearing the mask of a clean run.
                        "exchange_id": hashlib.sha256(
                            (session.session_id + str(ts) + uuid.uuid4().hex).encode()
                        ).hexdigest()[:16],
                        "session_id": session.session_id,
                        "turn": session._turn,
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))
                        + f".{int((ts % 1) * 1_000_000_000):09d}Z",
                        "verdict": "denied",
                        "reason": reason,
                        # Without this the verifier takes the legacy path and the row fails its
                        # own integrity check at save time.
                        "canonical_version": "1.0",
                        "model": payload.get("model") or config["model"],
                        "user_message": _user_message(payload),
                    },
                    INFERENCE_REFUSAL,
                )
        except Exception as exc:  # noqa: BLE001 - reported to stderr and health, never raised
            sys.stderr.write(f"proxy: REFUSAL NOT SEALED: {type(exc).__name__}: {exc}\n")
            return False
        sys.stderr.write(f"proxy: refused exchange: {reason}\n")
        return True

    def _refuse_unparseable(
        self,
        payload: dict,
        reason: str,
        stream: bool,
        error_type: str = "helix_unparseable_exchange",
    ) -> None:
        """Deliver a named failure the client cannot mistake for a completed reply.

        The name matters downstream: "we could not read this" and "this was too large to accept"
        are different refusals, and an operator reading a ledger should not have to infer which one
        happened from the prose.
        """
        self._seal_refusal(payload, reason)
        error = {"error": {"message": f"helix: {reason}", "type": error_type}}
        if stream:
            self._write_chunk(b"data: " + json.dumps(error).encode() + b"\n\n")
            self._finish_chunked()
            return
        self._send(502, json.dumps(error).encode(), "application/json")

    # -- request handling ------------------------------------------------ #

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's naming
        if str(self.path).startswith("/healthz"):
            self._healthz()
            return
        self._relay_simple("GET")

    # -- health ---------------------------------------------------------- #

    def _healthz(self) -> None:
        """Report whether this proxy is *sealing*, not merely running.

        A process that is up but cannot write is the failure worth catching: goose keeps
        asking, the ledger stays empty, and the record ends without anything erroring. So the
        probe takes a real write lock on the ledger (and rolls it back), checks the upstream is
        reachable, and reports the last seal outcome and its age.

        Local-only and unauthenticated by design: it is bound to 127.0.0.1, it exposes no
        prompts or responses, and it must be answerable by a monitor that holds no key.
        """
        config = self._config()
        stats = config["stats"]
        now = time.time()

        ledger_ok, ledger_detail = _ledger_writable(config["ledger"])
        upstream_ok, upstream_detail = _upstream_reachable(config["upstream"])
        free = shutil.disk_usage(os.path.dirname(config["ledger"]) or ".").free
        last_ts = stats["last_seal_ts"]

        degraded = []
        if not ledger_ok:
            degraded.append(f"ledger not writable: {ledger_detail}")
        if free < LOW_DISK_BYTES:
            degraded.append(f"low disk: {free // (1024 * 1024)} MiB free")
        if not upstream_ok:
            degraded.append(f"upstream unreachable: {upstream_detail}")
        if stats["last_seal_ok"] is False:
            degraded.append(f"last seal failed: {stats['last_error']}")

        body = {
            "status": "degraded" if degraded else "ok",
            "session": config["session_id"],
            "ledger": config["ledger"],
            "ledger_writable": ledger_ok,
            "ledger_free_mb": free // (1024 * 1024),
            "upstream": config["upstream"],
            "upstream_reachable": upstream_ok,
            "seals_ok": stats["seals_ok"],
            "seals_failed": stats["seals_failed"],
            "last_seal_age_s": None if last_ts is None else round(now - last_ts, 1),
            "last_error": stats["last_error"],
            "uptime_s": round(now - stats["started"], 1),
            "problems": degraded,
        }
        self._send(
            200 if not degraded else 503,
            json.dumps(body, indent=2, sort_keys=True).encode(),
            "application/json",
        )

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length < 0 or length > MAX_REQUEST_BYTES:
            # Not read, not buffered: the refusal is the point.
            reason = f"request body of {length} bytes exceeds {MAX_REQUEST_BYTES}"
            self._seal_refusal({}, reason)
            self._send(
                413,
                json.dumps(
                    {"error": {"message": f"helix: {reason}", "type": "helix_request_too_large"}}
                ).encode(),
                "application/json",
            )
            return
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {}

        # Both wire dialects take the sealed path. dsh posts /v1/messages and receives
        # Anthropic-shaped replies; anything not named here falls to _relay_simple and is
        # passed through WITHOUT a receipt, which is the quiet failure this list prevents.
        if not str(self.path).startswith(SEALED_PATHS) or not payload:
            self._relay_simple("POST", raw)
            return

        connection, prefix = self._upstream()
        try:
            connection.request(
                "POST", prefix + self.path, body=raw, headers=self._forward_headers()
            )
            response = connection.getresponse()
        except Exception as exc:  # noqa: BLE001 - upstream down: say so, seal nothing
            self._send(
                502,
                json.dumps({"error": {"message": f"upstream unreachable: {exc}"}}).encode(),
                "application/json",
            )
            return

        content_type = response.getheader("Content-Type", "")
        streaming = bool(payload.get("stream")) and "event-stream" in content_type
        if streaming:
            self._relay_stream(response, payload, content_type)
        else:
            self._relay_completion(response, payload, content_type)
        connection.close()

    def _read_capped(self, response) -> bytes | None:
        """Read the body up to the ceiling; ``None`` means it went over and was refused.

        ``response.read()`` grows a buffer to fit whatever arrives, which is how an upstream
        exhausts our memory. Reading in bounded pieces and stopping at the ceiling keeps the peak
        allocation ours to choose.
        """
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                return None
            chunks.append(chunk)
        return b"".join(chunks)

    def _relay_simple(self, method: str, body: bytes | None = None) -> None:
        connection, prefix = self._upstream()
        try:
            connection.request(
                method, prefix + self.path, body=body, headers=self._forward_headers()
            )
            response = connection.getresponse()
            data = self._read_capped(response)
            if data is None:
                self._send(
                    502,
                    json.dumps(
                        {
                            "error": {
                                "message": "helix: upstream response exceeded "
                                f"{MAX_RESPONSE_BYTES} bytes",
                                "type": "helix_response_too_large",
                            }
                        }
                    ).encode(),
                    "application/json",
                )
                return
            self._send(
                response.status,
                data,
                response.getheader("Content-Type", "application/json"),
            )
        except Exception as exc:  # noqa: BLE001
            self._send(
                502,
                json.dumps({"error": {"message": f"upstream unreachable: {exc}"}}).encode(),
                "application/json",
            )
        finally:
            connection.close()

    def _relay_completion(self, response, payload: dict, content_type: str) -> None:
        data = self._read_capped(response)
        if data is None:
            self._refuse_unparseable(
                payload,
                f"upstream response exceeded {MAX_RESPONSE_BYTES} bytes",
                stream=False,
                error_type="helix_response_too_large",
            )
            return
        if response.status != 200:
            # A provider error is not an exchange: nothing was said, so nothing is sealed.
            self._send(response.status, data, content_type or "application/json")
            return
        try:
            body = json.loads(data)
        except ValueError:
            # 200 and unreadable: relaying it hands the client provider bytes that no receipt
            # covers, and the client's tolerance is not ours to assume. Fail closed.
            self._refuse_unparseable(payload, "provider reply was not JSON", stream=False)
            return

        text, calls = _assistant_message(body)
        failure = self._seal(payload, text, calls)
        if failure:
            # Sealed-or-nothing: the client must not treat this reply as complete.
            self._send(
                503,
                json.dumps(
                    {
                        "error": {
                            "message": f"helix: exchange not sealed ({failure})",
                            "type": "helix_seal_failed",
                        }
                    }
                ).encode(),
                "application/json",
            )
            return
        self._send(response.status, data, content_type or "application/json")

    def _relay_stream(self, response, payload: dict, content_type: str) -> None:
        self.send_response(response.status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        assembler = _Assembler()
        terminator = False
        poisoned = None
        relayed = 0
        try:
            while True:
                line = response.readline()
                if not line:
                    break
                if line.startswith(b"data:"):
                    chunk = line[5:].strip()
                    if chunk == b"[DONE]":
                        terminator = True
                        break
                    try:
                        assembler.feed(json.loads(chunk))
                    except ValueError:
                        # Relayed-but-not-assembled is the worst of both: the client acts on text
                        # the receipt never covered. Stop, and say why.
                        poisoned = f"stream carried an unparseable chunk: {chunk[:60]!r}"
                        break
                relayed += len(line)
                if relayed > MAX_RESPONSE_BYTES:
                    poisoned = f"stream exceeded {MAX_RESPONSE_BYTES} bytes"
                    break
                self._write_chunk(line)
        finally:
            response.close()

        if poisoned:
            self._refuse_unparseable(payload, poisoned, stream=True)
            return

        if assembler.error and not assembler.text and not assembler.calls:
            # The provider itself failed mid-stream; there is no claim to seal.
            self._write_chunk(
                b"data: " + json.dumps({"error": {"message": assembler.error}}).encode() + b"\n\n"
            )
            self._finish_chunked()
            return

        failure = self._seal(payload, assembler.text(), assembler.tool_calls())
        if failure:
            error = {
                "error": {
                    "message": f"helix: exchange not sealed ({failure})",
                    "type": "helix_seal_failed",
                }
            }
            self._write_chunk(b"data: " + json.dumps(error).encode() + b"\n\n")
        elif terminator:
            # Only now may the client consider the reply complete — and only now will it act
            # on the tool calls inside it.
            self._write_chunk(b"data: [DONE]\n\n")
        self._finish_chunked()

    def _write_chunk(self, data: bytes) -> None:
        try:
            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            raise

    def _finish_chunked(self) -> None:
        try:
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


def _ledger_writable(path: str) -> tuple[bool, str]:
    """Prove the ledger can be written right now, then leave no trace.

    ``BEGIN IMMEDIATE`` takes the write lock, which fails on a locked database, a full disk or
    a corrupted file — the three ways this proxy goes quiet while staying up. Rolling back
    means the probe costs no rows, so health checks do not fabricate evidence.
    """
    try:
        connection = sqlite3.connect(path, timeout=2.0)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("ROLLBACK")
        finally:
            connection.close()
        return True, "ok"
    except Exception as exc:  # noqa: BLE001 - any failure here is the answer
        return False, f"{type(exc).__name__}: {exc}"


def _upstream_reachable(upstream: str) -> tuple[bool, str]:
    """TCP reachability of the provider, without spending a token to find out.

    Deliberately not a completion: a monitor that bills a model call every few minutes is a
    monitor that gets turned off.
    """
    parts = urlsplit(upstream)
    scheme = (parts.scheme or "http").lower()
    port = parts.port or (443 if scheme == "https" else 80)
    try:
        with socket.create_connection((parts.hostname or "127.0.0.1", port), timeout=2.0):
            return True, "ok"
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


def build_server(
    upstream: str,
    ledger: str,
    session_id: str,
    host: str = "127.0.0.1",
    port: int = 11436,
    model: str = "unknown",
    timeout: float = 300.0,
) -> ThreadingHTTPServer:
    """Create the proxy server. Exposed so tests can start one on an ephemeral port."""
    store = SQLiteReceiptStore(str(ledger))
    session = HelixSession.attach(session_id, store, model_name=model)
    server = ThreadingHTTPServer((host, port), _Proxy)
    server.config = {  # type: ignore[attr-defined]
        "upstream": upstream,
        "session_obj": session,
        "session_id": session_id,
        "model": model,
        "timeout": timeout,
        "ledger": str(ledger),
        "stats": {
            "started": time.time(),
            "seals_ok": 0,
            "seals_failed": 0,
            "last_seal_ts": None,
            "last_seal_ok": None,
            "last_error": None,
        },
    }
    return server


def main(argv: list[str] | None = None) -> int:
    ledger = os.environ.get("HELIX_LEDGER_DB") or str(Path.home() / ".helix" / "ledger.db")
    server = build_server(
        upstream=os.environ.get("HELIX_PROXY_UPSTREAM", "http://127.0.0.1:11435"),
        ledger=ledger,
        session_id=os.environ.get("HELIX_PROXY_SESSION", "goose"),
        host=os.environ.get("HELIX_PROXY_HOST", "127.0.0.1"),
        port=int(os.environ.get("HELIX_PROXY_PORT", "11436")),
        model=os.environ.get("HELIX_PROXY_MODEL", "unknown"),
    )
    host, port = server.server_address[:2]
    sys.stderr.write(f"helix inference proxy: {host}:{port} -> ledger {ledger}\n")
    sys.stderr.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised as a process
    raise SystemExit(main())
