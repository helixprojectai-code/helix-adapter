"""Packaging guard: can a stranger reach first success from `pip install helix-adapter`?

WHY THIS FILE EXISTS

`helix-setup` and `helix-chat` are the two commands the README tells a new user to run. Both are
console scripts the package itself ships, so every module they import must be satisfiable from
the package's own declared dependencies — `pip install helix-adapter`, nothing else.

On 2026-11-05 that was false. `chat.py` does `from openai import OpenAI` at module scope while
`openai` was declared only in the `[widget]` extra, so the documented install produced a
ModuleNotFoundError on the documented command. Nothing caught it: no test imported a console
script, and every developer machine has `openai` installed anyway, so the break was invisible
locally and total for a new user. This is the barrier the retail refocus is about, in its most
literal form — the first command failing.

The check reads `pyproject.toml` and the modules by AST and imports nothing, so a rich local
environment cannot make it pass. It fails on the tree as it stood before the fix, which is the
only property that makes a guard worth keeping.
"""

import ast
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
SRC = ROOT / "src"

# Distribution name -> the top-level module it provides, where the two differ.
DIST_MODULE = {
    "cedar_python": "cedar",
}

# Imports a console script may rely on without declaring: none. Stdlib is filtered by name, and
# the package's own modules by name. Everything else must appear in [project].dependencies.
FIRST_PARTY = {"helix_adapter"}


def _project() -> dict:
    return tomllib.loads(PYPROJECT.read_text())


def _declared_dependencies() -> set:
    """Top-level module names implied by [project].dependencies."""
    declared = set()
    for spec in _project()["project"]["dependencies"]:
        dist = spec.split(";")[0].split("[")[0].strip()
        for sep in ("==", ">=", "<=", "~=", "!=", ">", "<", " "):
            dist = dist.split(sep)[0]
        dist = dist.strip()
        declared.add(DIST_MODULE.get(dist, dist.replace("-", "_")))
    return declared


def _entry_module(script_target: str) -> Path:
    """`helix_adapter.chat:main` -> src/helix_adapter/chat.py"""
    mod = script_target.split(":")[0]
    return SRC / (mod.replace(".", "/") + ".py")


def _module_level_imports(path: Path) -> set:
    """Top-level third-party module names imported at module scope.

    Module scope only: a deferred import inside a function is a deliberate optional dependency
    and is not a first-run barrier. Nothing is executed, so no local environment can influence
    the result.

    Module-level `try` / `if` / `with` bodies ARE descended into, deliberately. A guard of the
    form `try: from openai import OpenAI / except ModuleNotFoundError:` is still a module that
    needs `openai` to do its job; reading only the direct children of the file would let a
    friendly error message hide the undeclared dependency behind it. A scanner that silently
    excludes inputs is a blind instrument, so the descent is explicit rather than incidental.
    """
    tree = ast.parse(path.read_text())
    found = set()

    def walk(body):
        for node in body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    found.add(node.module.split(".")[0])
            elif isinstance(node, (ast.Try, ast.If, ast.With, ast.AsyncWith)):
                walk(node.body)
                walk(getattr(node, "orelse", []))
                for handler in getattr(node, "handlers", []):
                    walk(handler.body)

    walk(tree.body)
    stdlib = set(sys.stdlib_module_names)
    return {m for m in found if m not in stdlib and m not in FIRST_PARTY}


def test_every_console_script_import_is_a_declared_dependency():
    """`pip install helix-adapter` must be enough to run the commands the README advertises."""
    declared = _declared_dependencies()
    scripts = _project()["project"]["scripts"]
    assert scripts, "no console scripts declared — the README advertises two"

    missing = {}
    for name, target in scripts.items():
        path = _entry_module(target)
        assert path.exists(), f"{name} points at {target}, but {path} does not exist"
        undeclared = _module_level_imports(path) - declared
        if undeclared:
            missing[name] = (str(path.relative_to(ROOT)), sorted(undeclared))

    assert not missing, (
        "console scripts import modules the base install does not provide — a new user hits "
        "ModuleNotFoundError on the first command:\n"
        + "\n".join(
            f"  {name}: {path} imports {mods}; add to [project].dependencies "
            f"(or move the import inside the function that needs it)"
            for name, (path, mods) in sorted(missing.items())
        )
    )


def test_package_imports_are_satisfiable_from_declared_dependencies():
    """`import helix_adapter` itself must not need an extra either."""
    declared = _declared_dependencies()
    undeclared = set()
    for path in sorted((SRC / "helix_adapter").glob("*.py")):
        undeclared |= _module_level_imports(path) - declared
    assert not undeclared, (
        f"modules under src/helix_adapter/ import {sorted(undeclared)} at module scope, which "
        f"the declared core dependencies do not provide: {sorted(declared)}"
    )
