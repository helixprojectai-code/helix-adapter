# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The policy decides about a command STRING; the executor must never hand that string to a shell.

`helix-tools.cedar` permits with `context.command like "git *"` and forbids with
`like "git push*"`. Both are claims about text. That reasoning is sound only while the text reaches
the kernel exactly as the argv vector it was parsed into — the moment a shell re-parses it, every
`forbid` becomes advisory. `echo hi; git push origin main` matches the `echo` permit and would run
`git push` as a second command; `$(...)`, backticks, `&&` and a pipe all do the same thing. No
policy test would catch it, because the policy keeps answering correctly about the string it was
shown.

So this file holds the executor, not the policy:

* behaviour — metacharacters come back as literal arguments, never as syntax;
* a redirect creates no file, because `>` is an argument to `echo` and not a redirection;
* a wrapper binary (`bash -c ...`) does not get to be the shell either;
* a source guard, because a behaviour test only covers the commands it lists and one added
  `shell=True` elsewhere in the plane would leave every case here green.
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_goose_mcp import speak  # noqa: E402 - the stdio driver, shared not copied

# command -> what `echo` must print if the string was executed as an argv vector
LITERAL_CASES = [
    ("echo hi; id", "hi; id"),
    ("echo a && id", "a && id"),
    ("echo a || id", "a || id"),
    ("echo a | id", "a | id"),
    ("echo $(id)", "$(id)"),
    ("echo `id`", "`id`"),
    ("echo a > escaped.txt", "a > escaped.txt"),
    ("echo a >> escaped.txt", "a >> escaped.txt"),
]


def call(ledger: Path, sandbox: Path, command: str) -> dict:
    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "call",
                "method": "tools/call",
                "params": {
                    "name": "helix_run_command",
                    "arguments": {"command": command},
                },
            }
        ],
    )
    return next(r for r in responses if r.get("id") == "call")["result"]


@pytest.mark.parametrize("command,expected", LITERAL_CASES)
def test_metacharacters_are_arguments_not_syntax(tmp_path, plane_sandbox, command, expected):
    result = call(tmp_path / "ledger.db", plane_sandbox, command)

    assert result.get("isError") is False, result
    text = result["content"][0]["text"]
    assert text.strip() == expected, (
        f"{command!r} did not come back as literal arguments: {text!r}. If this ran, the policy's "
        f"prefix matching is now advisory — a shell is parsing the command."
    )
    # The sharp end of every one of these: a shell would have resolved them to real output.
    assert "uid=" not in text
    assert "root:" not in text


def test_a_credential_path_is_refused_even_as_an_inert_argument(tmp_path, plane_sandbox):
    """`$(cat /etc/shadow)` never runs — argv[0] is `echo` — and the policy still refuses it.

    That is the belt-and-braces worth having: the executor makes the substitution inert, and the
    resource rule refuses the *string* anyway, so neither layer has to be perfect on its own.
    """
    result = call(tmp_path / "ledger.db", plane_sandbox, "echo $(cat /etc/shadow)")

    assert result.get("isError") is True
    text = result["content"][0]["text"]
    # the refusal must NAME the rule: the positional id alone ("p2") is an index into a file that
    # gets edited, so since 2026-11-24 the reason carries the rule's annotated name beside the raw
    # id
    assert "denied by Cedar policy:" in text, text
    assert "TOOLS-03-refuse-ssh-and-shadow" in text, text
    assert "(p2)" in text, text
    assert "root:" not in text


def test_a_redirect_creates_no_file(tmp_path, plane_sandbox):
    """`>` must be argv, so nothing is written — and the sandbox stays as clean as it started."""
    before = sorted(p.name for p in plane_sandbox.iterdir())
    result = call(tmp_path / "ledger.db", plane_sandbox, "echo x > escaped.txt")

    assert result.get("isError") is False, result
    assert "escaped.txt" in result["content"][0]["text"]
    assert sorted(p.name for p in plane_sandbox.iterdir()) == before


def test_a_wrapper_binary_is_not_a_shell(tmp_path, plane_sandbox):
    """`bash -c 'id'` must not become a way to run `id` past the allowlist."""
    result = call(tmp_path / "ledger.db", plane_sandbox, "bash -c 'id'")

    text = result["content"][0]["text"]
    assert "uid=" not in text
    assert (
        result.get("isError") is True
    ), "a wrapper binary was allowed; the allowlist is about argv[0], so this must be refused"


def test_nothing_in_the_plane_executes_through_a_shell():
    """The drift guard: one `shell=True` anywhere would make every case above pass while unsafe."""
    # `os.system("")` is not a shell execution path — it is the documented Windows idiom for
    # enabling ANSI escapes, with no string anywhere. Every other call form is a finding.
    patterns = {
        "shell=True": re.compile(r"shell\s*=\s*True"),
        # Matches `os.system(cmd)` and its aliased spelling `_os.system(cmd)`, but not the
        # empty-literal Windows idiom: an empty string is not a command anyone can influence.
        "os.system(cmd)": re.compile(r"(?<![\w.])_?os\.system\(\s*(?![\"']{2}\s*\))"),
        "os.popen(": re.compile(r"os\.popen\("),
    }
    offenders = []
    for path in list((ROOT / "src").rglob("*.py")) + list((ROOT / "integrations").rglob("*.py")):
        text = path.read_text()
        for label, pattern in patterns.items():
            if pattern.search(text):
                offenders.append(f"{path.relative_to(ROOT)}: {label}")

    assert offenders == [], "the plane must execute argv vectors, never strings: " + "; ".join(
        offenders
    )
