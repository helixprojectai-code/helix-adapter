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

import pytest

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


# ---------------------------------------------------------------------------------------------
# Import hygiene for the code that actually ships and runs.
#
# Earned 2026-11-05: `foundry/` had no `__init__.py`, so `import foundry` meant the application
# module or the directory's namespace package depending on import order; its sibling imports
# (`import units`, `from conflict import ...`) were bare top-level names that worked only when
# the file's own directory happened to be on sys.path, and `conflict.py` performed a
# `sys.path.insert()` at import time to arrange that. The visible cost was the CI invocation
# `pytest tests/` failing at collection with "No module named 'foundry.units'; 'foundry' is not a
# package" while `python -m pytest` passed.
#
# These three checks are the generalisation, so the next module added cannot reintroduce it.
# ---------------------------------------------------------------------------------------------

APP_DIRS = [SRC / "helix_adapter", ROOT / "foundry"]


def _python_files_under(root: Path):
    for path in sorted(root.rglob("*.py")):
        if any(part in {"__pycache__", ".venv"} for part in path.parts):
            continue
        yield path


def _sibling_names(directory: Path) -> set:
    return {p.stem for p in directory.glob("*.py") if p.stem != "__init__"}


def _sys_aliases(tree) -> set:
    """Names under which `sys` is bound in this module: `import sys`, `import sys as _sys`."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "sys":
                    names.add(alias.asname or "sys")
    return names


def test_no_sys_path_mutation_in_shipped_code():
    """Importing a module must not rewrite the interpreter's search path."""
    offenders = []
    for root in APP_DIRS:
        for path in _python_files_under(root):
            tree = ast.parse(path.read_text())
            sys_names = _sys_aliases(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                # Match on the CALLEE, resolved through any `as` alias. Keying this on the text
                # of the argument, or on the literal name `sys`, misses
                # `import sys as _sys; _sys.path.insert(0, _HERE)` — which is exactly the shape
                # the first version of this check missed in foundry/conflict.py.
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr in {"insert", "append", "extend", "remove"}
                    and isinstance(func.value, ast.Attribute)
                    and func.value.attr == "path"
                    and isinstance(func.value.value, ast.Name)
                    and func.value.value.id in sys_names
                ):
                    offenders.append(
                        f"{path.relative_to(ROOT)}:{node.lineno} {ast.unparse(node)[:70]}"
                    )
    assert not offenders, (
        "these lines mutate sys.path as a side effect of importing a module — the import then "
        "depends on who imported it first, which is how a suite passes under `python -m pytest` "
        "and fails under `pytest`:\n  " + "\n  ".join(offenders)
    )


def test_first_party_imports_are_package_qualified():
    """No bare sibling imports: a sibling is reached relatively, never as a top-level name."""
    offenders = []
    for root in APP_DIRS:
        for path in _python_files_under(root):
            siblings = _sibling_names(path.parent)
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):  # deferred imports count too: they break the same way
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_name = alias.name.split(".")[0]
                        if root_name in siblings:
                            offenders.append(
                                f"{path.relative_to(ROOT)}:{node.lineno} imports '{root_name}' "
                                f"— a sibling of this file; use 'from . import {root_name}'"
                            )
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    name = (node.module or "").split(".")[0]
                    if name in siblings:
                        offenders.append(
                            f"{path.relative_to(ROOT)}:{node.lineno} imports from '{name}' "
                            f"— a sibling of this file; use a relative import"
                        )
    assert not offenders, "\n  ".join(["bare sibling imports found:"] + offenders)


def test_directory_and_module_names_do_not_collide():
    """A directory `X/` containing `X.py` without `__init__.py` makes the name mean two things."""
    collisions = []
    for directory in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        if directory.name.startswith(".") or directory.name in {"src", "__pycache__"}:
            continue
        if (directory / "__init__.py").exists():
            continue
        if (directory / f"{directory.name}.py").exists():
            collisions.append(str(directory.relative_to(ROOT)))
    assert not collisions, (
        "these directories contain a module with the same name as the directory and have no "
        "__init__.py, so `import <name>` resolves to the module or the namespace package "
        "depending on import order:\n  " + "\n  ".join(collisions)
    )


@pytest.mark.skipif(
    not (ROOT / "foundry").is_dir(),
    reason="foundry/ is clone-to-run application code and is not in this checkout",
)
def test_foundry_resolves_to_a_package():
    """`import foundry` must be the package, and its submodules must be reachable through it."""
    import importlib.util

    spec = importlib.util.find_spec("foundry")
    assert spec is not None, "foundry is not importable at all"
    assert spec.submodule_search_locations is not None, (
        "`import foundry` resolves to a module, not a package — the directory/module collision "
        "is back"
    )
    import foundry

    assert getattr(foundry, "__file__", None), "foundry imported as a namespace package (no file)"


# --------------------------------------------------------------------------------------
# Data files: the wheel shipped none of the Cedar policies until 2026-11-25
# --------------------------------------------------------------------------------------


def test_cedar_policy_data_is_declared_for_the_wheel():
    """A policy file is DATA. setuptools ships packages, not data, unless package-data says so.

    Measured before the fix: the built wheel contained `helix_adapter/cedar/policy.py` and no
    `policies/` directory at all, so an installed `CedarPolicy()` pointed at a default file that did
    not exist — fail-closed deny for every action, with a load error rather than `not_configured`.
    The published 1.7.5 wheel has the same gap, so this never shipped: it is not a 2.0 regression.
    Every test passed locally because an editable install reads the source tree.
    """
    pyproject = tomllib.loads(PYPROJECT.read_text())
    data = pyproject.get("tool", {}).get("setuptools", {}).get("package-data") or {}
    patterns = data.get("helix_adapter.cedar") or []
    assert (
        patterns
    ), "no package-data declared for helix_adapter.cedar — the wheel will carry no policies"

    policies = SRC / "helix_adapter" / "cedar" / "policies"
    present = sorted(
        p.name for p in policies.iterdir() if p.suffix in {".policy", ".schema", ".cedar"}
    )
    assert present, "no policy files on disk"

    import fnmatch

    for name in present:
        assert any(
            fnmatch.fnmatch(name, pat.split("/")[-1]) for pat in patterns
        ), f"{name} on disk but matched by no package-data pattern — it would not ship"


def test_the_default_policy_and_schema_exist_next_to_the_module():
    """`CedarPolicy()` with no arguments must resolve to files that are actually there."""
    from helix_adapter.cedar.policy import DEFAULT_POLICY, DEFAULT_SCHEMA

    assert DEFAULT_POLICY.exists(), f"default policy missing: {DEFAULT_POLICY}"
    assert DEFAULT_SCHEMA.exists(), f"default schema missing: {DEFAULT_SCHEMA}"
    assert DEFAULT_POLICY.parent == DEFAULT_SCHEMA.parent


def test_no_superseded_policy_file_lingers_in_the_package():
    """helix.cedar was the pre-2026-06-26 default and stopped parsing when the engine moved on.

    A second policy file beside the live one, in the same directory, is the failure mode where
    someone edits the wrong file and sees no effect. `helix.policy` is the default; anything else
    here has to be loaded explicitly by name.
    """
    policies = SRC / "helix_adapter" / "cedar" / "policies"
    stale = policies / "helix.cedar"
    assert not stale.exists(), (
        "helix.cedar is back: it was superseded on 2026-06-26 and does not parse under the current "
        "engine"
    )
