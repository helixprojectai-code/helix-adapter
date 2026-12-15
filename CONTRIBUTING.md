# Contributing to Helix-Adapter

First off — thank you. This project exists because people who care about structural AI governance found each other.

## Constitutional Alignment

All contributions to helix-adapter must align with Helix's constitutional governance principles:

- **Epistemic Discipline:** All code, documentation, and design decisions must use structured epistemic framing (`[FACT]` / `[HYPOTHESIS]` / `[ASSUMPTION]`) when appropriate. Empirical claims must be verifiable; theoretical claims must be explicitly framed as such.

- **Out-of-Band Enforcement:** The model is never trusted to self-report compliance. All governance (epistemic markers, marker coverage, receipts) is computed *outside* the model. Contributions that move governance logic into the model will not be accepted.

- **Fail-Closed by Default:** Authorization and validation systems must deny by default. Contributions that relax security boundaries require explicit security review and ratification.

- **Tamper-Evident Auditability:** All artifacts (receipts, decisions, audit trails) must be cryptographically sealed and verifiable by external parties. No opaque states; no side channels.

For detailed governance principles, see [helix-adapter ARCHITECTURE.md](ARCHITECTURE.md) and the RFC series in `docs/rfc/`.

---

## Scope

We welcome contributions that improve the adapter's ability to enforce epistemic discipline, measure marker coverage, and produce tamper-evident receipts. This includes:

- **Bug reports** — especially boundary conditions in marker extraction, marker-coverage calculation, or receipt generation
- **Red-team findings** — if you find a way to bypass constitutional invariants, we want to know
- **Documentation** — clarity, correctness, examples
- **Tests** — regression tests for edge cases discovered in the wild
- **Tooling** — linting, CI, build improvements

## What We Don't Merge

- Changes that weaken constitutional invariants
- Features that depend on model self-reporting (the model is never trusted to self-report compliance or its own coverage score)
- Anything that removes or relaxes the out-of-band enforcement layer

## How to Contribute

1. Fork the repo
2. Create a branch (`git checkout -b fix/something`)
3. Make your changes
4. Run the tests: `pytest tests/`
5. Run the linters, on the same four directories CI checks:
   `ruff check src/ tests/ foundry/ widget/` and `black --check src/ tests/ foundry/ widget/`
6. Install the credential hook once per clone: `git config core.hooksPath .githooks`. It scans the
   staged blobs and blocks a commit that would publish a key (`scripts/scan_committed_secrets.py`,
   stdlib-only, values never printed). CI runs the same scan over the tracked tree, so skipping the
   hook is still caught. Legitimate fixtures are exempted in `.credential-scan-allow`, keyed on the
   matched value's hash — see [SECURITY.md](SECURITY.md).
7. Open a PR against `main`

Keep PRs focused. One fix, one feature, one improvement per PR.

## Code Style

- Line length: 100 characters
- Formatter: Black (configured in `pyproject.toml`)
- Linter: Ruff (E, F, I, W rules)
- Docstrings: Not required, but explain why if the code isn't obvious

## Reporting Security Issues

See [SECURITY.md](SECURITY.md). Do not open a public issue for security vulnerabilities.

## Community

- **Live Demo:** [helixaiinnovations.ca/chat/](https://helixaiinnovations.ca/chat/) — DM for access
- **Author:** Stephen Hope on [LinkedIn](https://www.linkedin.com/in/stephen-hope-75497937a)
- **Discussions:** Use GitHub Issues for technical discussion. For broader architectural conversation, reach out directly.

## License

Apache 2.0. By contributing, you agree that your contributions will be licensed under the same terms.
