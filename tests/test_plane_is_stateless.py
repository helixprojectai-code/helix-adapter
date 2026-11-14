# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The credential guard holds because this plane has no memory. Pin that, or it silently rots.

`find` can reveal a path and the next call can ask for it, so what stops a key from leaving is not
that the path is secret — it is that **every decision is made from the current argument vector
alone**. No shell, no session, no cwd carried across calls, no environment a tool can leave behind,
and a policy that is asked about one call and never shown the history of the others.

Any of these would break it, and none of them would fail an existing test:

* a persistent shell or `cd` support — then `cd .ssh` and `cat id_ed25519` is two innocuous-looking
  arguments, and the name rule is the only thing left standing;
* an environment or cache a tool writes and the next call reads — then a path can travel without
  ever appearing in an argument;
* policy context that grows to include prior results — then a refusal can depend on what an earlier
  call learned, and "the policy is deterministic in the arguments" stops being true.

So: freeze the allowlist, assert no launcher can turn a path into a program, assert every
subprocess is spawned with an explicit cwd and no shell, assert the policy context is exactly the
two fields it claims, and prove cross-call discovery does not become cross-call access.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import goose_mcp  # noqa: E402

#: Frozen on purpose. Adding a binary is a policy decision, not a convenience — the test failing is
#: the review. Each of these is read-only against an explicit path, and none can execute another
#: program or write.
EXPECTED_ALLOWLIST = frozenset(
    {
        "basename",
        "cat",
        "cut",
        "date",
        "df",
        "dirname",
        "du",
        "echo",
        "file",
        "find",
        "free",
        "git",
        "grep",
        "head",
        "hostname",
        "id",
        "ls",
        "nproc",
        "pwd",
        "sha256sum",
        "sort",
        "stat",
        "tail",
        "tr",
        "uname",
        "uptime",
        "wc",
        "whoami",
    }
)

#: Programs that would hand a path to something else, or put bytes somewhere: any one of these in
#: the allowlist turns "read a file" into "run a program" or "write a file".
LAUNCHERS = frozenset(
    {
        "awk",
        "bash",
        "busybox",
        "cp",
        "dd",
        "doas",
        "env",
        "exec",
        "gawk",
        "install",
        "ltrace",
        "mawk",
        "mv",
        "nice",
        "node",
        "perl",
        "python",
        "python3",
        "ruby",
        "sed",
        "sh",
        "stdbuf",
        "strace",
        "sudo",
        "tar",
        "tee",
        "timeout",
        "xargs",
        "zsh",
    }
)


def test_the_allowlist_is_frozen():
    assert goose_mcp.ALLOWED_COMMANDS == EXPECTED_ALLOWLIST, (
        "the read-only allowlist changed. If the addition is intended, it needs a policy decision "
        "and this test updated deliberately — that is the whole point of freezing it"
    )


def test_no_allowed_binary_can_launch_another_program():
    assert (
        goose_mcp.ALLOWED_COMMANDS & LAUNCHERS == frozenset()
    ), f"launchers in the read-only allowlist: {sorted(goose_mcp.ALLOWED_COMMANDS & LAUNCHERS)}"


def test_every_call_is_spawned_with_an_explicit_cwd_and_no_shell(tmp_path, monkeypatch):
    """No shell, a named directory every time, and no environment carried into the call."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    captured = {}
    real_run = subprocess.run

    def spy(argv, **kwargs):
        captured["argv"] = list(argv)
        captured["kwargs"] = dict(kwargs)
        return real_run(argv, **kwargs)

    monkeypatch.setattr(goose_mcp.subprocess, "run", spy)
    goose_mcp.run_command("ls")

    assert captured["kwargs"].get("cwd") == str(tmp_path), "a call ran somewhere it did not name"
    assert "shell" not in captured["kwargs"] or captured["kwargs"]["shell"] is False
    assert captured["argv"][0] == "ls", "argv must be a vector, not the caller's string"
    assert (
        "env" not in captured["kwargs"]
    ), "an explicit env is how a tool could leave state for the next call"


def test_the_policy_is_asked_about_this_call_only():
    """The context is the contract with Cedar: exactly the current arguments, never history."""
    assert goose_mcp.command_context({"command": "ls -la"}) == {"command": "ls -la"}
    assert goose_mcp.command_context({"command": "ls", "timeout": 5}) == {
        "command": "ls",
        "timeout": 5,
    }
    # Anything extra is a decision that can depend on a previous call.
    assert set(goose_mcp.command_context({"command": "ls", "history": ["x"]})) == {"command"}


def test_no_ambient_state_survives_a_call(tmp_path, monkeypatch):
    """Cwd and environment are the two things a tool could plausibly leave behind."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    (tmp_path / "note.txt").write_text("hi\n")
    before_env = dict(os.environ)
    before_cwd = Path.cwd()

    goose_mcp.run_command("cat note.txt")

    assert dict(os.environ) == before_env, "a call mutated the process environment"
    assert Path.cwd() == before_cwd, "a call changed the process working directory"
    assert goose_mcp.run_command("pwd").strip() == str(
        tmp_path
    ), "the next call did not run in the declared sandbox — some cwd is being carried"


def test_a_path_discovered_in_one_call_is_still_refused_in_the_next(tmp_path, monkeypatch):
    """Discovery is allowed; access is not — and a pattern aimed at key material is refused too.

    The directory listing is the honest discovery case: `ls -a` reveals that `.ssh` exists without
    naming a key. Every spelling of what a later call could then ask for is refused. The second
    assertion is a bonus found while writing this: `find . -name *.pem` never runs either, because
    the pattern is credential-shaped, so the walk cannot even enumerate the keys to begin with.
    """
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    secrets = tmp_path / ".ssh"
    secrets.mkdir()
    (secrets / "core_key.pem").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")

    # Call 1: a plain listing. Discovering that a directory exists is not the leak.
    listing = goose_mcp.run_command("ls -a")
    assert ".ssh" in listing

    # Call 2: every spelling of what call 1 just learned is refused.
    for discovered in (".ssh/core_key.pem", "./.ssh/core_key.pem", "core_key.pem"):
        with pytest.raises(goose_mcp.ToolRefused):
            goose_mcp.run_command(f"cat {discovered}")

    # And a walk aimed at key material does not get to enumerate it in the first place.
    with pytest.raises(goose_mcp.ToolRefused):
        goose_mcp.run_command("find . -name *.pem")


def test_a_refusal_does_not_latch(tmp_path, monkeypatch):
    """The guard must not become a cache: one refusal cannot block the next legitimate read."""
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    (tmp_path / "ok.txt").write_text("fine\n")

    with pytest.raises(goose_mcp.ToolRefused):
        goose_mcp.run_command("cat .ssh/id_ed25519")

    assert goose_mcp.run_command("cat ok.txt").strip() == "fine"
