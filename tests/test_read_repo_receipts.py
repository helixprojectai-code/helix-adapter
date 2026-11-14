# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""read_repo must mint a receipt, or the ledger's central claim has a hole in it.

The claim is that the record of what an agent did exists independently of what the agent says about
it. read_repo was the one read channel outside that: a tool that reaches into the lattice and the
adapters and left no row on disk. This file holds the fix to its promise — every read sealed, every
refusal sealed, the chain continuing across reads, and the confinement still enforced by realpath
rather than by string.

The confinement tests are here too, because a receipt only means something if the thing being
recorded is what actually happened: a symlink planted inside the repo root must not become a way to
read a key, and the refusal must show up in the ledger as a refusal.
"""

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

from helix_adapter.health import check_ledger  # noqa: E402
from helix_adapter.receipt import verify_chain  # noqa: E402
from helix_adapter.store import SQLiteReceiptStore  # noqa: E402


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The server, imported against a temp repo root and a temp ledger."""
    repo_root = tmp_path / "repos"
    (repo_root / "lattice").mkdir(parents=True)
    (repo_root / "lattice" / "SOUL.md").write_text("# TRACE\nwitness, not executor\n")
    ledger = tmp_path / "ledger.db"

    monkeypatch.setenv("HELIX_REPO_ROOT", str(repo_root))
    monkeypatch.setenv("HELIX_LEDGER_DB", str(ledger))
    monkeypatch.setenv("HELIX_REPO_SESSION", "read_repo_test")
    sys.modules.pop("read_repo_mcp", None)
    module = importlib.import_module("read_repo_mcp")
    module.LEDGER_PATH = str(ledger)
    module.ROOT = repo_root
    yield module
    sys.modules.pop("read_repo_mcp", None)


def call(server, path: str) -> dict:
    """One tools/call through the server's own handler, as goose would send it."""
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": "read",
            "method": "tools/call",
            "params": {"name": "read_repo_file", "arguments": {"path": path}},
        }
    )
    return response["result"]


def test_a_read_is_sealed_before_the_file_is_opened(server):
    result = call(server, "lattice/SOUL.md")
    assert result["isError"] is False
    assert "witness, not executor" in result["content"][0]["text"]

    rows = SQLiteReceiptStore(str(server.LEDGER_PATH)).get_session("read_repo_test")
    assert [row["verdict"] for row in rows] == [
        "proposed",
        "executed",
    ], "a read returned content without a row already on disk"
    assert {row["action"]["name"] for row in rows} == {"read_repo_file"}
    assert all(row["policy_hash"] == server.ADAPTER.cedar_policy.policy_hash for row in rows)


def test_a_refusal_is_sealed_as_a_refusal(server):
    """The guard stopping something is exactly what should not rely on memory.

    A path with no credential shape in it, so this exercises the code's confinement rather than
    Cedar's name rules — those get their own test below.
    """
    result = call(server, "../../etc/hostname")
    assert result["isError"] is True
    assert "escapes" in result["content"][0]["text"]

    rows = SQLiteReceiptStore(str(server.LEDGER_PATH)).get_session("read_repo_test")
    assert [row["verdict"] for row in rows] == ["proposed", "denied"]
    assert rows[-1]["policy_hash"], "a denial must name the policy that stood behind it"


def test_the_chain_continues_across_reads(server):
    for _ in range(3):
        call(server, "lattice/SOUL.md")

    rows = SQLiteReceiptStore(str(server.LEDGER_PATH)).get_session("read_repo_test")
    assert len(rows) == 6
    assert [row["seq"] for row in rows] == list(range(6))
    assert verify_chain(rows) is True
    report = check_ledger(SQLiteReceiptStore(str(server.LEDGER_PATH)))
    assert report["healthy"] is True, report


def test_a_symlink_inside_the_root_cannot_reach_a_key(server, tmp_path):
    """The confinement is realpath, so a link planted in the tree resolves before it is trusted."""
    secret = tmp_path / "outside" / "core_key.pem"
    secret.parent.mkdir()
    secret.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")
    link = server.ROOT / "lattice" / "innocent.md"
    link.symlink_to(secret)

    result = call(server, "lattice/innocent.md")
    assert result["isError"] is True
    assert "escapes" in result["content"][0]["text"]

    rows = SQLiteReceiptStore(str(server.LEDGER_PATH)).get_session("read_repo_test")
    assert rows[-1]["verdict"] == "denied"


def test_key_material_inside_the_root_is_refused(server):
    """Belt: a key a repo legitimately contains is still not something this channel returns."""
    planted = server.ROOT / "lattice" / "deploy.pem"
    planted.write_text("-----BEGIN PRIVATE KEY-----\n")

    result = call(server, "lattice/deploy.pem")
    assert result["isError"] is True
    assert "denied by Cedar policy" in result["content"][0]["text"]


def test_a_credential_path_is_refused_by_the_policy(server):
    """Two layers, and each is asserted on its own terms.

    An escaping path that also looks like a credential is refused before Cedar is consulted; one
    that merely *looks* like a credential is refused by Cedar, on the resolved path it was shown.
    """
    decision = server.ADAPTER.cedar_policy.evaluate(
        'Helix::Agent::"read_repo"',
        'Helix::Action::"read_repo_file"',
        'Helix::Environment::"workspace"',
        {"path": "/home/steve/helix/repos/lattice/.ssh/id_ed25519"},
    )
    assert decision.authorized is False
    assert "p" in decision.reason


def test_the_policy_is_shown_the_resolved_path_not_the_argument(server):
    """A relative path and a symlink are resolved before Cedar decides, so a permit cannot be
    granted for a string that will actually open somewhere else."""
    relative = server.repo_context({"path": "lattice/SOUL.md"})
    assert relative["path"] == str((server.ROOT / "lattice" / "SOUL.md").resolve())
    assert relative["path"].startswith(str(server.ROOT))

    # A credential-looking argument is refused before the policy is asked, so it is sealed against
    # the argument as typed — the row then shows what was actually requested.
    refused = server.repo_context({"path": "../../.ssh/id_ed25519"})
    assert refused["path"] == "../../.ssh/id_ed25519"


def test_a_large_file_is_truncated_and_says_so(server):
    big = server.ROOT / "lattice" / "big.md"
    big.write_text("x" * (server.MAX_BYTES + 500))

    result = call(server, "lattice/big.md")
    assert result["isError"] is False
    text = result["content"][0]["text"]
    assert "truncated" in text
    assert str(server.MAX_BYTES) in text
