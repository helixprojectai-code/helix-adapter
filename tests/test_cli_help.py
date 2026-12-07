# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""`--help` on the console scripts must answer, not fail.

WHY THIS FILE EXISTS

Both console scripts handled their arguments by hand and neither knew about flags:

  * `helix-chat --help` fell through to `load_config()`, which found no config, printed "No config
    found" and called `sys.exit(1)`. The flag a user reaches for first was answered with a
    statement about their config file, and with a failure status.
  * `helix-setup --help` ignored the flag, ran the interactive wizard, and died on `EOFError` when
    stdin was not a terminal — printing a traceback to someone who asked what the program does.

Neither is a crash in library code, which is why nothing caught them: a suite exercises functions,
not the two lines a console script runs. The tests below run `main()` itself, with `sys.argv` set
the way the entry point receives it, and pin the three properties that matter: the answer is the
usage text, the exit status is 0, and nothing reads a config or prompts for input on the way.
"""

from __future__ import annotations

import sys

import pytest

from helix_adapter import chat
from helix_adapter import setup as setup_cli


def _write_config(tmp_path, endpoint="https://example.invalid/v1"):
    """The minimum a chat can load; the flags must not need it, and must not read it."""
    path = tmp_path / "config.json"
    path.write_text('{"endpoint": "%s", "model": "probe", "api_key": ""}' % endpoint)
    return path


def test_chat_help_answers_with_usage_and_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["helix-chat", "--help"])
    assert chat.main() == 0
    out = capsys.readouterr().out
    assert "--demo" in out, "usage must name the no-key demo — the README's first command"
    assert "--version" in out


def test_chat_help_does_not_depend_on_a_config(monkeypatch, tmp_path, capsys):
    """The defect: --help reported on the config file instead of on the question asked."""
    monkeypatch.setattr(sys, "argv", ["helix-chat", "-h"])
    monkeypatch.setattr(chat, "CONFIG_PATH", tmp_path / "absent" / "config.json")
    assert chat.main() == 0
    out = capsys.readouterr().out
    assert "No config found" not in out
    assert not (tmp_path / "absent").exists(), "--help must not create anything on its way out"


def test_chat_help_wins_even_when_a_config_exists(monkeypatch, tmp_path, capsys):
    """A present config must not turn --help into a model call."""
    config = _write_config(tmp_path)
    monkeypatch.setattr(chat, "CONFIG_PATH", config)
    monkeypatch.setattr(sys, "argv", ["helix-chat", "--help"])

    def no_network(*_a, **_k):  # pragma: no cover - must never run
        raise AssertionError("--help must not build a client")

    monkeypatch.setattr(chat, "_client", no_network)
    assert chat.main() == 0
    assert "helix-chat" in capsys.readouterr().out


def test_chat_version_prints_a_version_and_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["helix-chat", "--version"])
    assert chat.main() == 0
    out = capsys.readouterr().out.strip()
    assert out.startswith("helix-adapter ")
    # The string is the *installed* distribution's version, which an editable checkout may report as
    # anything, so the assertion is on the shape rather than on a number that would rot.
    assert out.split(" ", 1)[1].strip(), "a version flag that prints nothing is not a version flag"


def test_setup_help_never_prompts_and_never_writes(monkeypatch, tmp_path, capsys):
    def no_prompt(*_a, **_k):  # pragma: no cover - must never run
        raise AssertionError("--help must not ask a question")

    monkeypatch.setattr("builtins.input", no_prompt)
    monkeypatch.setattr(setup_cli, "HELIX_DIR", tmp_path / "dot-helix")
    monkeypatch.setattr(sys, "argv", ["helix-setup", "--help"])
    assert setup_cli.main() == 0
    out = capsys.readouterr().out
    assert "helix-setup" in out and "--help" in out
    assert not (tmp_path / "dot-helix").exists(), "--help must not leave a config behind"


@pytest.mark.parametrize("argv", [["helix-setup", "-h"], ["helix-setup", "--help"]])
def test_setup_accepts_both_spellings(monkeypatch, argv, capsys):
    monkeypatch.setattr("builtins.input", lambda *a, **k: pytest.fail("prompted"))
    monkeypatch.setattr(sys, "argv", argv)
    assert setup_cli.main() == 0
    assert capsys.readouterr().out.strip()
