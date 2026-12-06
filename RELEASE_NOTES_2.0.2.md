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

That digest is the **wheel as published on PyPI**, re-verified against the PyPI JSON API on 2026-12-06.
A local rebuild of 2.0.1 does not reproduce it — wheel builds are not byte-reproducible, and the tree's own
`dist/` copy hashes differently while carrying the same source. Check the published artefact, not a rebuild,
or the comparison will read as a mismatch that is only a build artefact.

The proxy's default upstream remains `http://127.0.0.1:11435` — correct for a local gate. TLS is
supported, not imposed.

## Known and NOT fixed in this release

Named so nobody reads a clean CHANGELOG as a clean package.

- **F03 — a Cedar evaluation error becomes an allow.** Source-verified in the wheel: `policy.py` sets
  `authorized = result.allowed` and merely appends `result.errors` to the reason string, so the shape of the
  defect is real — an erroring rule cannot by itself force a deny. **The audit's named reproducer did not
  reproduce when re-run against the current wheel (2026-12-06):** `{"path": 123}` on a write returns
  `authorized=False` with two type errors, because the rules that error there are the *permit* rules
  themselves, so no permit matches and the default is deny. Ten context shapes were tried
  (wrong-typed `path`, `command`, `bytes`, `timeout`, plus objects where strings belong) and none produced an
  allow with a non-empty error list. The exposure is therefore **latent and unproven**: it needs a forbid that
  errors while a permit still matches on the same request, and no such request has been found yet. Stated this
  way deliberately — a defect claim that only survives as an inference should not be published as a
  reproduction, and the difference matters to anyone deciding whether to upgrade.
- **F17 — private argument values are persisted in refusal reasons.** `_describe_call` writes `path=` and
  `command=` into the reason text, while `strand.py` states that argument values never enter the ledger.
- **F29 — concurrent writers can lose a receipt.** Reported externally, not yet reproduced here.
- **F30 — a chain cannot witness its own truncation.** Reproduced: deleting the newest ledger row leaves
  `verify_chain`, `verify_merkle` and `health.check_ledger` all `True`. The repair is an external anchor
  on the head, which is a design change rather than a patch.
