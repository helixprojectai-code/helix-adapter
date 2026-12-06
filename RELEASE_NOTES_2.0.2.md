# helix-adapter 2.0.2 — TLS on the wire

**Scope: one defect. Nothing else rides along.**

## Fixed — an `https://` upstream is now dialled over TLS

Until this release, the inference proxy built every upstream connection with
`http.client.HTTPConnection` and a default port of `80`, whatever the configured upstream said. A
provider configured as `https://` was therefore contacted in plaintext: the `Authorization` header and
the entire prompt — including the visitor's message — were sent unencrypted to whatever the DNS answer
resolved to. That is the opposite of what "bring your own endpoint" is supposed to promise.

Now the scheme decides:

| configured upstream | connection | default port |
|---|---|---|
| `https://…` | `HTTPSConnection` with `ssl.create_default_context()` | 443 |
| `http://…` | `HTTPConnection` | 80 |
| anything else | raises `ValueError` — no silent downgrade | — |

`_upstream_reachable()` carried the same defect and is fixed with it: it probed port 80 for an `https`
upstream, which would have reported a healthy provider as unreachable on an https-only endpoint.

An optional `ssl_context` may be supplied on the server config when a caller needs its own trust store.

**Verification.** Six tests in `tests/test_proxy_tls.py`, including an end-to-end case in which the proxy
is pointed at a local TLS server with a self-signed certificate and the test asserts the upstream socket
**was an `SSLSocket`**, that the request body arrived intact, and that the bearer token was forwarded.
`16 passed` across the TLS, inference-proxy and concurrency suites.

This defect was reported as **F20** against `helix-adapter 2.0.1`
(sha256 `97221b86be2393f65050e47976667baf11542a828617e4cacac8ef333b286c67`). The digest is named here so
the before and after are checkable without trusting this file.

The proxy's default upstream remains `http://127.0.0.1:11435` — correct for a local gate. TLS is
supported, not imposed.

## Known and NOT fixed in this release

Named so nobody reads a clean CHANGELOG as a clean package.

- **F03 — a Cedar evaluation error becomes an allow.** Reproduced: `{"path": 123}` makes the traversal
  forbid rule error; the error is recorded in `result.errors`, appended to the reason string, and the
  decision still takes `result.allowed`, which is `True` because a permit rule matched. Behaviour for any
  erroring policy changes when this is fixed, so it does not belong in a bugfix bump.
- **F17 — private argument values are persisted in refusal reasons.** `_describe_call` writes `path=` and
  `command=` into the reason text, while `strand.py` states that argument values never enter the ledger.
- **F29 — concurrent writers can lose a receipt.** Reported externally, not yet reproduced here.
- **F30 — a chain cannot witness its own truncation.** Reproduced: deleting the newest ledger row leaves
  `verify_chain`, `verify_merkle` and `health.check_ledger` all `True`. The repair is an external anchor
  on the head, which is a design change rather than a patch.
