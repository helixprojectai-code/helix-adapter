# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The credential canary: a committed secret must fail before it lands, not after.

Companion to `test_credential_guard.py`, which is a *runtime* guard — it stops an agent reading key
material through the read-only plane. This file covers the other direction: a value written into
source. The 2026-12-11 sweep found both real exposures in this estate were committed values
(three ed25519 private keys, a 44-character gate key), and that deletion could not fix either.

The tokens below are built at runtime on purpose: a scanner whose own test file contains a literal
that matches it cannot scan a tree that contains the test file.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCANNER = ROOT / "scripts" / "scan_committed_secrets.py"


def _load():
    spec = importlib.util.spec_from_file_location("scan_committed_secrets", SCANNER)
    assert spec is not None and spec.loader is not None, "cannot load the scanner module"
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("scan_committed_secrets", module)
    spec.loader.exec_module(module)
    return module


scanner = _load()

SYNTHETIC = {
    "sk-token": "sk-" + "a1b2c3d4" * 4,
    "google-api-key": "AIza" + "BcDeFgHiJkLmNoPqRsTuVwXyZ0123456789",
    "github-token": "ghp_" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    "slack-token": "xoxb-" + "1234567890-abcdefghijkl",
    "aws-access-key-id": "AKIA" + "ABCDEFGHIJKLMNO1",
    "jwt": "eyJ" + "abcdefghij" + ".eyJ" + "abcdefghij" + "." + "abcdefghij",
    "bearer-literal": "Bearer " + "AbCdEfGhIjKlMnOpQrSt",
    "assigned-key-literal": 'API_KEY = "' + ("aB3dE6gH9jK2mN5pQ8sT1vW4yZ7bC0fI" * 2)[:43] + '="',
}


@pytest.mark.parametrize("rule,line", sorted(SYNTHETIC.items()))
def test_each_shape_is_caught(rule, line):
    hits = scanner.scan_text(line)
    assert rule in [h["rule"] for h in hits], f"{rule} not caught in {line!r}"


def test_a_private_key_header_is_caught():
    hits = scanner.scan_text("-----" + "BEGIN RSA PRIVATE KEY" + "-----")
    assert [h["rule"] for h in hits] == ["private-key-block"]


@pytest.mark.parametrize(
    "line",
    [
        'API_KEY = "your-key-here"',
        "token = os.environ['DEEPSEEK_API_KEY']",
        "Authorization: Bearer $API_KEY",
        "key = '<redacted>'",
        "# example: sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        'SECRET = "changeme-placeholder-0000000000000000"',
    ],
)
def test_placeholders_and_env_reads_are_not_findings(line):
    assert scanner.scan_text(line) == []


def test_the_report_never_echoes_the_value(tmp_path, capsys):
    secret = SYNTHETIC["sk-token"]
    path = tmp_path / "leak.py"
    path.write_text(f'KEY = "{secret}"\n', encoding="utf-8")
    rc = scanner.main([str(path)])
    captured = capsys.readouterr()
    assert rc == 1
    assert secret not in captured.out + captured.err
    assert "sha256:" in captured.out


def test_the_tracked_tree_is_clean():
    """The canary in CI: if a credential lands on main, this test is the thing that goes red."""
    result = subprocess.run(
        [sys.executable, str(SCANNER), "--tracked"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_hook_blocks_a_staged_secret(tmp_path):
    """End to end: a staged blob with a token makes the hook exit non-zero."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".githooks").mkdir()
    (repo / "scripts" / SCANNER.name).write_text(
        SCANNER.read_text(encoding="utf-8"), encoding="utf-8"
    )
    hook = ROOT / ".githooks" / "pre-commit"
    (repo / ".githooks" / "pre-commit").write_text(
        hook.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (repo / ".githooks" / "pre-commit").chmod(0o755)

    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["config", "core.hooksPath", ".githooks"], check=True)

    (repo / "clean.md").write_text("nothing to see\n", encoding="utf-8")
    subprocess.run(git + ["add", "clean.md"], check=True)
    clean = subprocess.run(git + ["commit", "-q", "-m", "clean"], capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout + clean.stderr

    (repo / "leak.py").write_text(f'API_KEY = "{SYNTHETIC["assigned-key-literal"]}"\n', "utf-8")
    subprocess.run(git + ["add", "leak.py"], check=True)
    dirty = subprocess.run(git + ["commit", "-q", "-m", "dirty"], capture_output=True, text=True)
    assert dirty.returncode != 0, "the hook let a credential through"
    assert SYNTHETIC["assigned-key-literal"] not in dirty.stdout + dirty.stderr
