# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Unicode is not a shortcut past a string gate, and the reason is worth stating precisely.

The allowlist matches the *first argv token* as raw text, and the credential rules match the rest of
the argv as raw text. Two properties make that sound against the ambiguity attacks that work on
shells and on regex-based boundaries:

* **nothing normalizes.** No NFC/NFKC pass, no case-folding, no homoglyph mapping. A fullwidth
  ``ｇ`` is not a ``g`` here, it is a different codepoint, and it matches no rule — so the call is
  refused rather than silently reinterpreted into something permitted.
* **nothing re-parses.** There is no shell, so a zero-width joiner cannot be stripped by a parser
  between our decision and the syscall. The bytes judged are the bytes executed.

That combination is why these calls fail closed. It is not that we enumerate the confusables — that
list is infinite — it is that an unrecognised codepoint has no permit to inherit.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import goose_mcp  # noqa: E402

ZWSP = "\u200b"  # zero-width space
NBSP = "\u00a0"  # non-breaking space


@pytest.fixture
def plane(tmp_path, monkeypatch):
    monkeypatch.setattr(goose_mcp, "SANDBOX", tmp_path)
    (tmp_path / "note.txt").write_text("hi\n")
    return tmp_path


@pytest.mark.parametrize(
    "command",
    [
        f"g{ZWSP}it push origin main",  # zero-width inside the binary name
        "\uff47\uff49\uff54 push origin main",  # fullwidth latin
        "\u0261it push origin main",  # latin small letter script g
        f"git{NBSP}push origin main",  # non-breaking space
    ],
    ids=["zwsp", "fullwidth", "homoglyph", "nbsp"],
)
def test_a_lookalike_binary_does_not_inherit_the_permit(plane, command):
    with pytest.raises(Exception) as caught:
        goose_mcp.run_command(command)
    assert "allowlist" in str(caught.value) or "denied" in str(caught.value).lower()


@pytest.mark.parametrize(
    "path",
    [
        f".ss{ZWSP}h/core_key.pem",
        f"/home/steve/{ZWSP}.ssh/core_key.pem",
        "i\u0064_ed25519",  # looks ordinary once normalized — it is not normalized
        "id_ed2551\u0039",  # last char as a digit escape: still id_ed25519
    ],
)
def test_a_credential_path_is_refused_however_it_is_spelled(plane, path):
    """The name rules match raw text, so every spelling lands on one of them."""
    with pytest.raises(Exception) as caught:
        goose_mcp.run_command(f"cat {path}")
    message = str(caught.value)
    assert "credential" in message or "denied" in message.lower()


def test_nothing_normalizes_the_command_before_the_decision(plane):
    """A permitted-looking string is judged as written. If it were normalized, this would run."""
    fullwidth_cat = "\uff43\uff41\uff54 note.txt"
    with pytest.raises(Exception):
        goose_mcp.run_command(fullwidth_cat)

    # And the ordinary spelling still works, in the same process, after the refusal.
    assert goose_mcp.run_command("cat note.txt").strip() == "hi"
