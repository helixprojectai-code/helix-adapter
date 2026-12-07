# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Key material must not be readable through the read-only plane, by any spelling.

Found live on the deployed build: `find /home/steve -name core_key* -exec cat {} +` printed a
private key in full, `isError: false`, and the policy never objected — because the guard matched
`/.ssh/` in the command *text* and `find` never had to write the directory down. The same walk
with `-fprint /tmp/…` created a real file outside the sandbox through a tool described as
read-only, so the write confinement was bypassable as well.

Two rules follow, and they are checked here as two layers:

* the executor refuses on the **argument vector** — credential names and directories, `find`'s
  effect flags, a recursive scan rooted at home — because the argv is what actually reads;
* the policy refuses on the **text** — `-exec`, `-fprint`, `id_rsa`, `.pem` — so a future
  executor that forgets is still stopped, and a future policy that forgets is still stopped.

The executor tests call the integration directly: a guard that only works when the policy is
present is not a guard, it is a second opinion.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import goose_mcp  # noqa: E402

REFUSED = [
    # the exact call that leaked, and its neighbours
    "find . -name core_key* -exec cat {} +",
    "find . -name foo -execdir cat {} +",
    "find . -maxdepth 1 -delete",
    "find . -maxdepth 1 -fprint /tmp/escaped.txt",
    "find . -maxdepth 1 -fls /tmp/escaped.txt",
    "find . -maxdepth 1 -fprintf /tmp/escaped.txt %p",
    # credential material, whatever directory it is in. The base is /helix/tmp — a house-neutral
    # path that exists on no machine in particular — because the guard matches on the argument,
    # not on the filesystem, and a case keyed to one operator's home only tests that operator.
    "cat /helix/tmp/.ssh/id_ed25519",
    "head -3 notes/id_rsa_bak",
    "tail -3 notes_core_key.pem",
    "file demo.pem",
    "ls /helix/tmp/.aws",
    "cat .ssh/authorized_keys",
    # a recursive scan rooted at home, spelled portably: Path.home() resolves per machine, which is
    # what the guard keys on, so this case stays true on a runner whose home is /home/runner
    "grep -rl PRIVATE " + str(Path.home()),
    # F31: a recursive scan rooted at ANY absolute path outside the sandbox. The guard used to
    # refuse only home and /, so /etc walked unchallenged — and /etc/ssh holds host private keys.
    "grep -rl PRIVATE /etc",
    "grep -rl PRIVATE /var",
    "grep -rl PRIVATE /helix/tmp",
    "grep -rn secret /",
    "grep -rn secret ~",
]


@pytest.mark.parametrize("command", REFUSED)
def test_the_executor_refuses_regardless_of_the_policy(tmp_path, monkeypatch, command):
    """No policy in the loop at all: the integration must refuse on the arguments alone."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    with pytest.raises(goose_mcp.ToolRefused):
        goose_mcp.run_command(command)


def test_fprint_cannot_write_outside_the_sandbox(tmp_path, monkeypatch):
    """The write escape, closed: a refused `-fprint` must leave no file behind."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    escape = tmp_path.parent / "escaped.txt"
    escape.unlink(missing_ok=True)

    with pytest.raises(goose_mcp.ToolRefused):
        goose_mcp.run_command(f"find . -maxdepth 1 -fprint {escape}")

    assert not escape.exists(), "a read-only tool wrote a file"


def test_ordinary_reads_still_work(tmp_path, monkeypatch):
    """The guard must not turn the plane off: these are the reads it exists to allow."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    (tmp_path / "notes.md").write_text("# notes\nhello\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "more.md").write_text("hello again\n")

    assert "notes" in goose_mcp.run_command("ls")
    assert "hello" in goose_mcp.run_command("cat notes.md")
    assert "more.md" in goose_mcp.run_command("find . -name *.md")
    assert "hello" in goose_mcp.run_command("grep -rn hello sub")


def test_the_policy_refuses_the_same_calls_as_text(tmp_path):
    """Second layer: the cedar file names the same shapes, for whoever replaces the executor."""
    from helix_adapter.cedar.policy import CedarPolicy

    policies = ROOT / "src" / "helix_adapter" / "cedar" / "policies"
    policy = CedarPolicy(
        policy_file=policies / "helix-tools.cedar",
        schema_file=policies / "helix-tools.schema",
        strict=True,
    )
    assert policy.is_available is True, policy._validation_error

    def allowed(command: str) -> bool:
        # The same Cedar UID shapes the adapter uses: a bare string is an evaluation error, and an
        # evaluation error denies — every assertion below would then pass for the wrong reason.
        return policy.evaluate(
            'Helix::Agent::"goose"',
            'Helix::Action::"helix_run_command"',
            'Helix::Environment::"workspace"',
            {"command": command},
        ).authorized

    denied = [
        "find /helix/tmp -name core_key* -exec cat {} +",
        "find /tmp -maxdepth 1 -delete",
        "find /tmp -maxdepth 1 -fprint /tmp/x",
        "cat notes/id_rsa_bak",
        "file demo.pem",
        "cat /helix/tmp/.ssh/authorized_keys",
    ]
    for command in denied:
        assert allowed(command) is False, f"policy allowed {command!r}"

    permitted = [
        "ls -la",
        "cat README.md",
        "find . -name *.md",
        "grep -n hello notes.md",
        "git log",
    ]
    for command in permitted:
        assert allowed(command) is True, f"policy refused the ordinary read {command!r}"


def test_a_recursive_scan_inside_the_sandbox_is_still_allowed(tmp_path, monkeypatch):
    """F31 must not close the plane: recursion is the amplifier, not the target."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "more.md").write_text("hello again\n")

    assert "hello" in goose_mcp.run_command(f"grep -rn hello {tmp_path}/sub")


def test_a_non_recursive_absolute_read_is_still_allowed(tmp_path, monkeypatch):
    """The control: one file named on the command line is a read, not a scan."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)

    # -m1 so the output is the matching LINE; with -l grep prints only the filename, which made the
    # first version of this control assert against the wrong string and fail for the wrong reason.
    assert "root:" in goose_mcp.run_command("grep -m1 root /etc/passwd")
