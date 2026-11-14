# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Rotating a policy must show up in the ledger, and must not invalidate what came before.

Every sealed row carries `policy_hash` — the claim being that a reader can tell which rules were
in force when an action was allowed. Two halves, and they fail in opposite directions:

* if the hash does not change when the policy changes, it is decorative and every past decision is
  unattributable;
* if changing the policy breaks the replay of rows sealed under the old one, then the ledger is
  only verifiable against today's rules — which is the opposite of evidence, because the party who
  controls the policy could retire a rule and take the record of having used it down with it.

So this file seals under policy A, rotates to policy B (one appended forbid — a semantic change,
not a byte change), seals under B in the same session, and asserts both halves against one ledger.
"""

import shutil
from pathlib import Path

import pytest

from helix_adapter.adapter import HelixAdapter
from helix_adapter.cedar.policy import CedarPolicy
from helix_adapter.health import check_ledger
from helix_adapter.receipt import verify_chain
from helix_adapter.session import HelixSession
from helix_adapter.store import SQLiteReceiptStore

ROOT = Path(__file__).resolve().parents[1]
POLICY_DIR = ROOT / "src" / "helix_adapter" / "cedar" / "policies"

SESSION = "rotation-test"

# One appended forbid: `echo` is permitted by the shipped policy and refused after the rotation.
ROTATED_FORBID = """
// ── Appended after the fact, to prove rotation is visible ─────────────────
forbid(
    principal is Helix::Agent,
    action == Helix::Action::\"helix_run_command\",
    resource is Helix::Environment
)
when {
    context.command == \"echo\" || context.command like \"echo *\"
};
"""


def load(policy_file: Path, schema_file: Path) -> CedarPolicy:
    return CedarPolicy(policy_file=policy_file, schema_file=schema_file, strict=True)


@pytest.fixture
def rotated(tmp_path) -> CedarPolicy:
    """The shipped policy plus one forbid, in its own directory so nothing else moves."""
    variant = tmp_path / "policies"
    variant.mkdir()
    for name in ("helix-tools.cedar", "helix-tools.schema"):
        shutil.copy(POLICY_DIR / name, variant / name)
    shipped = (variant / "helix-tools.cedar").read_text()
    (variant / "helix-tools.cedar").write_text(shipped + ROTATED_FORBID)
    return load(variant / "helix-tools.cedar", variant / "helix-tools.schema")


def seal(staged: list[str], policy: CedarPolicy, session) -> None:
    """One tool call through the gate, so the ledger gets a real intent/outcome pair."""

    def echo(command: str, timeout: int = 30) -> str:
        staged.append(command)
        return command + "\n"

    adapter = HelixAdapter(
        model_fn=lambda messages: "",
        model_name="test",
        session=session,
        cedar_policy=policy,
    )
    adapter.register_tool("helix_run_command", context_fn=lambda kw: {"command": kw["command"]})(
        echo
    )
    adapter._tools["helix_run_command"](command="echo hi", timeout=30)


def test_the_shipped_hash_is_stable():
    """Two loads of the same file agree, or the hash is measuring something other than the rules."""
    a = load(POLICY_DIR / "helix-tools.cedar", POLICY_DIR / "helix-tools.schema")
    b = load(POLICY_DIR / "helix-tools.cedar", POLICY_DIR / "helix-tools.schema")
    assert a.policy_hash == b.policy_hash
    assert len(a.policy_hash) == 16


def test_a_semantic_change_changes_the_hash(rotated):
    shipped = load(POLICY_DIR / "helix-tools.cedar", POLICY_DIR / "helix-tools.schema")
    assert rotated.policy_hash != shipped.policy_hash, (
        "policy_hash did not change when the rules did — every past decision would be "
        "unattributable, because the seal would name a policy that never decided anything"
    )
    assert rotated.is_available is True, rotated._validation_error


def test_rotation_is_visible_in_the_ledger_and_old_rows_still_verify(tmp_path, rotated):
    shipped = load(POLICY_DIR / "helix-tools.cedar", POLICY_DIR / "helix-tools.schema")
    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    session = HelixSession.attach(SESSION, store, model_name="test")

    # Under the shipped policy: `echo hi` is permitted and runs.
    ran_before: list[str] = []
    seal(ran_before, shipped, session)
    assert ran_before == ["echo hi"], "the premise: this command is allowed by the shipped policy"

    # Rotate. Same session, same ledger, same chain.
    ran_after: list[str] = []
    with pytest.raises(Exception) as excinfo:
        seal(ran_after, rotated, session)
    assert ran_after == [], "the rotated policy forbids `echo`, so the function must not run"
    assert "Cedar policy" in str(excinfo.value)

    rows = store.get_session(SESSION)
    assert len(rows) == 4, [row["verdict"] for row in rows]
    assert [row["verdict"] for row in rows] == ["proposed", "executed", "proposed", "denied"]

    hashes = [row["policy_hash"] for row in rows]
    assert (
        hashes[:2] == [shipped.policy_hash] * 2
    ), "the first pair names the policy that allowed it"
    assert (
        hashes[2:] == [rotated.policy_hash] * 2
    ), "the second pair names the policy that refused it"
    assert hashes[0] != hashes[2], "a rotation that does not move the seal is not a rotation"

    # The half that matters most: the replay is a property of the chain, not of today's rules.
    assert verify_chain(rows) is True, (
        "rows sealed under the previous policy failed replay after rotation — then the party who "
        "edits the policy can destroy the record of what the old one permitted"
    )
    report = check_ledger(store)
    assert report["healthy"] is True, report
    assert report["sessions"][0]["merkle_ok"] is True


def test_an_old_row_does_not_claim_the_new_policy(tmp_path, rotated):
    """Rotation must not retro-label history: rows sealed before it keep the old hash."""
    shipped = load(POLICY_DIR / "helix-tools.cedar", POLICY_DIR / "helix-tools.schema")
    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    session = HelixSession.attach(SESSION, store, model_name="test")

    seal([], shipped, session)
    before = store.get_session(SESSION)

    # A fresh store reading the same file after the rotation sees the old rows unchanged.
    reread = SQLiteReceiptStore(str(tmp_path / "ledger.db")).get_session(SESSION)
    assert [row["policy_hash"] for row in reread] == [row["policy_hash"] for row in before]
    assert all(row["policy_hash"] == shipped.policy_hash for row in reread)
    assert all(row["policy_hash"] != rotated.policy_hash for row in reread)
