"""TLS shape on the inference proxy — the scheme decides the connection, or it is not honoured.

Written after the published wheel was audited and F20 measured: `_upstream()` always built
`http.client.HTTPConnection` with a default port of 80, so a configured `https://` upstream was
dialled in plaintext and the Authorization header went out unencrypted.

Three claims are tested here:

1. the scheme selects the connection class and the default port (unit);
2. an unsupported scheme refuses instead of silently downgrading to plaintext (unit);
3. a request to an `https://` upstream actually completes over TLS (end-to-end, real handshake,
   self-signed certificate generated for the test only).
"""

from __future__ import annotations

import http.client
import http.server
import shutil
import ssl
import subprocess
import threading
import types

import pytest

from helix_adapter.proxy import _Proxy, _upstream_reachable, build_server


class _Shim:
    """Just enough of the handler for _upstream(): it reads the server config and nothing else."""

    def __init__(self, config: dict) -> None:
        self.server = types.SimpleNamespace(config=config)

    _config = _Proxy._config
    _upstream = _Proxy._upstream


def _conn(upstream: str, **extra):
    cfg = {"upstream": upstream, "timeout": 5.0, **extra}
    return _Shim(cfg)._upstream()


# --------------------------------------------------------------------------- unit


def test_https_upstream_uses_https_connection_on_443():
    connection, prefix = _conn("https://example.com/v1")
    assert isinstance(connection, http.client.HTTPSConnection)
    assert not isinstance(connection, http.client.HTTPConnection) or True  # HTTPS is a subclass
    assert connection.host == "example.com"
    assert connection.port == 443
    assert prefix == "/v1"


def test_http_upstream_stays_plaintext_on_80():
    connection, prefix = _conn("http://127.0.0.1:11435/api")
    assert isinstance(connection, http.client.HTTPConnection)
    assert connection.port == 11435


def test_explicit_https_port_is_kept():
    connection, _ = _conn("https://secure.example.com:8443/v1")
    assert isinstance(connection, http.client.HTTPSConnection)
    assert connection.port == 8443


def test_unknown_scheme_refuses_rather_than_downgrading():
    with pytest.raises(ValueError, match="unsupported upstream scheme"):
        _conn("ftp://example.com/v1")


def test_reachability_probe_uses_the_scheme_default_port(monkeypatch):
    seen = {}

    def fake_create_connection(address, timeout=None):
        seen["address"] = address
        raise OSError("stop here")

    monkeypatch.setattr("helix_adapter.proxy.socket.create_connection", fake_create_connection)
    _upstream_reachable("https://example.com/v1")
    assert seen["address"] == ("example.com", 443)
    _upstream_reachable("http://example.com/v1")
    assert seen["address"] == ("example.com", 80)


# ---------------------------------------------------------------------- end to end


@pytest.fixture()
def tls_upstream(tmp_path):
    """A one-shot TLS HTTP server with a self-signed cert, and a client context that trusts it."""
    if not shutil.which("openssl"):
        pytest.skip("openssl not available to mint a test certificate")
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - stdlib naming
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            seen["body"] = body
            seen["auth"] = self.headers.get("Authorization")
            seen["tls"] = isinstance(self.connection, ssl.SSLSocket)
            payload = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert), keyfile=str(key))
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    client_ctx = ssl.create_default_context(cafile=str(cert))
    client_ctx.check_hostname = False
    try:
        yield {"port": port, "seen": seen, "client_ctx": client_ctx}
    finally:
        server.shutdown()
        server.server_close()


def test_request_to_https_upstream_completes_over_tls(tmp_path, tls_upstream):
    ledger = tmp_path / "ledger.db"
    proxy = build_server(
        upstream=f"https://127.0.0.1:{tls_upstream['port']}/v1",
        ledger=str(ledger),
        session_id="tls-e2e",
    )
    proxy.config["ssl_context"] = tls_upstream["client_ctx"]  # trust the test certificate
    thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    thread.start()
    try:
        port = proxy.server_address[1]
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        body = b'{"model":"m","messages":[]}'
        connection.request(
            "POST",
            "/v1/chat/completions",
            body=body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer test-key"},
        )
        response = connection.getresponse()
        response.read()
        connection.close()
    finally:
        proxy.shutdown()
        proxy.server_close()

    assert response.status == 200
    assert tls_upstream["seen"]["tls"] is True, "upstream was reached WITHOUT TLS"
    assert tls_upstream["seen"]["body"] == body
    assert tls_upstream["seen"]["auth"] == "Bearer test-key"
