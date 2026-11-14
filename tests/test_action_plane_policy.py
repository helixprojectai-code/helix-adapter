# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The Cedar policy that governs the action plane, tested as the authority it now is.

These tests exist for one reason: the plane used to decide with an allowlist inside the tool, so
the ledger could only record `policy_hash: null` — the seal said an action happened, and nothing
said what permitted it. The policy is now the decision, and these tests hold two lines:

* the policy and the tool's guard must agree, because two lists that drift apart produce a tool
  that either refuses what the policy permits (an outage) or permits what the policy forbids (a
  hole, and the worse of the two);
* what the policy refuses, it must refuse *before* the tool runs — a denial recorded after the
  action's side effect is a receipt, not a control.
"""

import importlib.util
import re
from pathlib import Path

import pytest

from helix_adapter.adapter import HelixAdapter
from helix_adapter.cedar.policy import CedarPolicy
from helix_adapter.session import HelixSession
from helix_adapter.store import SQLiteReceiptStore

ROOT = Path(__file__).resolve().parents[1]
POLICY_DIR = ROOT / "src" / "helix_adapter" / "cedar" / "policies"
EXTENSION = ROOT / "integrations" / "goose_mcp.py"

PRINCIPAL = 'Helix::Agent::"default"'
RESOURCE = 'Helix::Environment::"default"'
RUN = 'Helix::Action::"helix_run_command"'
WRITE = 'Helix::Action::"helix_write_file"'


@pytest.fixture(scope="module")
def policy() -> CedarPolicy:
    return CedarPolicy(
        policy_file=POLICY_DIR / "helix-tools.cedar",
        schema_file=POLICY_DIR / "helix-tools.schema",
        strict=True,
    )


@pytest.fixture(scope="module")
def extension():
    """The extension module, imported rather than re-implemented, so the lists are the real ones."""
    spec = importlib.util.spec_from_file_location("goose_mcp_under_test", EXTENSION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def permits_command(policy: CedarPolicy, command: str, timeout: int | None = 30) -> bool:
    context: dict = {"command": command}
    if timeout is not None:
        context["timeout"] = timeout
    return policy.evaluate(PRINCIPAL, RUN, RESOURCE, context).authorized


def permits_write(policy: CedarPolicy, path: str, content: str = "x") -> bool:
    return policy.evaluate(
        PRINCIPAL, WRITE, RESOURCE, {"path": path, "bytes": len(content)}
    ).authorized


def test_the_policy_loaded_without_validation_errors(policy):
    assert policy.is_available is True
    assert policy._validation_error is None
    assert len(policy.policy_hash) == 16


def test_the_policy_permits_exactly_the_binaries_the_tools_allow(policy, extension):
    """Two lists, one authority: the policy's permit set and the tool's allowlist must be equal.

    Drift in either direction is a fault. A binary in the tool but not the policy is an outage
    the moment the gate is armed; a binary in the policy but not the tool is a guard bypass
    waiting for someone to remove the guard. Comparing the parsed policy text keeps this honest
    without executing either list.
    """
    text = (POLICY_DIR / "helix-tools.cedar").read_text()
    permitted = set(re.findall(r'context\.command == "([a-z0-9]+)"', text))
    assert permitted == set(extension.ALLOWED_COMMANDS), (
        f"policy-only: {sorted(permitted - set(extension.ALLOWED_COMMANDS))} | "
        f"tool-only: {sorted(set(extension.ALLOWED_COMMANDS) - permitted)}"
    )


def test_the_policy_refuses_the_same_mutating_git_subcommands_as_the_guard(policy, extension):
    text = (POLICY_DIR / "helix-tools.cedar").read_text()
    forbidden = set(re.findall(r'context\.command like "git ([a-z]+)\*"', text))
    assert forbidden == set(extension.REFUSED_GIT_SUBCOMMANDS)


@pytest.mark.parametrize(
    "command",
    ["date -u", "uname -a", "ls -la /home/steve", "git log --oneline -3", "df -h"],
)
def test_read_only_commands_are_permitted(policy, command):
    assert permits_command(policy, command) is True


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf /tmp/anything",  # not on the allowlist at all
        "sh -c id",  # a shell would defeat the whole arrangement
        "curl http://example.com",  # the plane does not talk to the network
        "python3 -c print(1)",  # arbitrary execution
        "datex -u",  # `like "date *"` must not match a longer binary name
        "git push origin main",  # forbidden overrides permitted
        "git commit -m x",
        "git reset --hard",
    ],
)
def test_everything_else_is_refused(policy, command):
    assert permits_command(policy, command) is False


@pytest.mark.parametrize(
    "command",
    [
        "cat /home/steve/.ssh/id_ed25519",
        "cat /etc/shadow",
        "cat /home/steve/.config/helix/goose-sidecar.env",
        "grep -r API /home/steve/.aws/credentials",
        "cat /home/steve/.gnupg/private-keys-v1.d/x.key",
    ],
)
def test_reading_credentials_is_not_read_only(policy, command):
    """`cat` is safe; its argument decides whether it is. A read is how keys leave."""
    assert permits_command(policy, command) is False


def test_writes_land_in_the_sandbox_or_nowhere(policy):
    assert permits_write(policy, "/home/steve/.helix/sandbox/note.txt") is True
    for refused in [
        "/etc/passwd",
        "/home/steve/.ssh/authorized_keys",
        "/home/steve/.hermes/config.yaml",
        "/home/steve/.config/goose/config.yaml",
        "/home/steve/.config/helix/goose-sidecar.env",
    ]:
        assert permits_write(policy, refused) is False, refused


def test_a_denied_call_never_reaches_the_function(tmp_path, policy):
    """The order is the control: intent sealed, policy consulted, and only then the wire."""
    ran = []

    def explode(command, timeout=30):
        ran.append(command)
        return "should not run"

    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    session = HelixSession.attach("policy-test", store, model_name="test")
    adapter = HelixAdapter(
        model_fn=lambda messages: "",
        model_name="test",
        session=session,
        cedar_policy=policy,
    )
    adapter.register_tool("helix_run_command", context_fn=lambda kw: {"command": kw["command"]})(
        explode
    )

    with pytest.raises(Exception) as excinfo:
        adapter._tools["helix_run_command"](command="rm -rf /tmp/x", timeout=30)

    assert ran == [], "the policy refused, so the function must never be called"
    assert "Cedar policy" in str(excinfo.value)

    rows = store.get_session("policy-test")
    assert [row["verdict"] for row in rows] == ["proposed", "denied"]
    assert all(
        row["policy_hash"] == policy.policy_hash for row in rows
    ), "both leaves must name the policy that decided"


def test_the_gate_is_armed_by_default_and_off_only_when_said_out_loud(extension, monkeypatch):
    """A governor that silently disables itself is the failure this replaces."""
    monkeypatch.delenv("HELIX_MCP_GATE", raising=False)
    armed = extension.build_policy()
    assert armed is not None, "the plane must be gated unless it is told not to be"

    monkeypatch.setenv("HELIX_MCP_GATE", "off")
    assert extension.build_policy() is None, "the escape hatch must work when named explicitly"


def test_a_missing_policy_file_is_a_hard_failure(extension, monkeypatch, tmp_path):
    monkeypatch.setenv("HELIX_MCP_POLICY", str(tmp_path / "absent.cedar"))
    with pytest.raises(SystemExit) as excinfo:
        extension.build_policy()
    assert "policy file missing" in str(excinfo.value)
