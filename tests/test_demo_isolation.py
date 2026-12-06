# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Demo mode's promise is the only reason it is allowed on a public page.

`helix-chat --demo` tells a stranger: no key, no network, nothing leaves your machine. A fourth
promise is implied and was not held by the published release: no extra to install first.

WHY THIS FILE EXISTS. The /chat page used to instruct readers to run `pip install helix-adapter`,
then `helix-chat --demo`. Checked against the artefact a reader actually receives (PyPI 1.7.5, in a
clean venv), that release:

  * ships no demo mode at all (no `demo` module, no `--demo` flag), and
  * raises `ModuleNotFoundError: No module named 'openai'` on *any* `helix-chat` invocation,
    including `--help`, because `openai` was imported at module top while only being declared under
    the `widget` extra.

So the instruction was false for every reader, and it was false in a way that looked fine from the
working tree — where the extra happens to be installed. These tests run the demo with every optional
dependency explicitly poisoned, so the demo cannot quietly start needing one again.
"""

import re
import subprocess
import sys

OPTIONAL_DEPS = (
    "openai",
    "anthropic",
    "qdrant_client",
    "sentence_transformers",
    "fastapi",
    "uvicorn",
    "numpy",
)


def _run_isolated(entry: str) -> subprocess.CompletedProcess:
    """Run an entry point in a fresh interpreter where the optional deps cannot be imported.

    `sys.modules[name] = None` makes `import name` raise ImportError, which is the same failure a
    machine without the extra sees — without needing to uninstall anything from this venv.
    """
    poison = "".join(f"sys.modules[{m!r}] = None\n" for m in OPTIONAL_DEPS)
    code = f"import sys\n{poison}{entry}\n"
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180)


def test_demo_runs_with_every_optional_dependency_missing():
    result = _run_isolated("from helix_adapter.demo import run_demo\nraise SystemExit(run_demo())")
    assert result.returncode == 0, result.stderr[-1200:]
    assert "unlabelled fraction" in result.stdout
    assert "fixture:no-model" in result.stdout


def test_the_chat_module_imports_without_a_model_backend_installed():
    """The 1.7.5 defect in one line: importing the CLI must not require the backend SDK."""
    result = _run_isolated("import helix_adapter.chat\nprint('imported')")
    assert result.returncode == 0, result.stderr[-1200:]
    assert "imported" in result.stdout


def test_the_package_imports_without_optional_dependencies():
    """What the page now claims: the pipeline is in the published package and usable."""
    result = _run_isolated(
        "from helix_adapter import HelixAdapter\n"
        "from helix_adapter.drift import compute_drift\n"
        "from helix_adapter.receipt import verify_receipt\n"
        "print('pipeline importable', compute_drift('[FACT] x is y.', [{'label': 'FACT'}]))"
    )
    assert result.returncode == 0, result.stderr[-1200:]
    assert "pipeline importable" in result.stdout


def test_the_isolation_harness_actually_blocks_imports():
    """The control for this file. If poisoning sys.modules did nothing, every test above would pass
    on a package that needs all the extras — the harness would be measuring nothing. Prove it bites:
    a direct import of a poisoned module must FAIL."""
    result = _run_isolated("import openai  # noqa: F401  (deliberately poisoned)")
    assert (
        result.returncode != 0
    ), "the harness did not block the import — the tests above prove nothing"
    assert "ImportError" in result.stderr or "ModuleNotFoundError" in result.stderr


def test_the_control_proves_the_real_demo_really_ran():
    """And the other half: the demo test must be looking at real output, not an empty exit."""
    result = _run_isolated("from helix_adapter.demo import run_demo\nraise SystemExit(run_demo())")
    assert result.returncode == 0
    # Count the per-exchange FIGURES, not the phrase: the banner also says "unlabelled fraction", so
    # a substring count reads 4 for three exchanges. (Same defect as a `grep -c` that counts lines.)
    figures = re.findall(r"unlabelled fraction \d+\.\d+%", result.stdout)
    assert len(figures) == 3, figures
    assert "the sealed receipt behind the last answer" in result.stdout
