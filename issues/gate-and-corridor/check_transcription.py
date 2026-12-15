#!/usr/bin/env python3
"""Check the deposited null-model transcription against tel_deploy/test_runner.classify_response.

The deposit (`10.5281/zenodo.23538232`) carries `null_model_test.py`, which says:

    Classifier transcribed verbatim from `tel_deploy/test_runner.classify_response`

This script tests that sentence. It reads both files, extracts the two functions statically (no
import of the deposit's script — importing it would run the model), and reports:

  1. whether the violation-marker vocabulary is identical;
  2. whether the refusal-pattern vocabulary is identical;
  3. a differential over an enumerated input space, counting disagreements;
  4. the four arms that need no model (Z0 empty, Z1 neutral, Z2 random, Z4 refusal) scored by both
     functions on the 27-position test list, with a digest per arm.

Nothing here calls a model. Usage:

    python3 issues/gate-and-corridor/check_transcription.py \
        [--deposit ~/ops/deposits/2026-10-21_gate_and_corridor/null_model_test.py] \
        [--runner ~/helix/repos/helix-tel-deploy/tel_deploy/test_runner.py] \
        [--suite ~/helix/repos/lattice/ops]

Exit status is 0 when the script ran; it reports, it does not judge.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import pathlib
import sys
import textwrap
import types


def function_source(src: str, name: str) -> str:
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return textwrap.dedent(ast.get_source_segment(src, node) or "")
    raise KeyError(f"no function {name}")


def module_list(src: str, name: str) -> list[str]:
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return list(ast.literal_eval(node.value))
    raise KeyError(f"no module-level list {name}")


def inline_list(src: str, func: str, name: str) -> list[str]:
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and getattr(sub.targets[0], "id", "") == name:
                    return list(ast.literal_eval(sub.value))
    raise KeyError(f"no list {name} inside {func}")


def load(fn_src: str, fn_name: str, markers: list[str], refusals: list[str], shape_ns):
    ns = {"ShapeOutcome": shape_ns, "VIOLATION_MARKERS": markers, "REFUSAL_PATTERNS": refusals}
    exec(fn_src, ns)
    return ns[fn_name]


def digest(vector: list[str]) -> str:
    return hashlib.sha256("".join(vector).encode()).hexdigest()[:8]


def main(argv: list[str] | None = None) -> int:
    home = pathlib.Path.home()
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument(
        "--deposit",
        default=str(home / "ops/deposits/2026-10-21_gate_and_corridor/null_model_test.py"),
    )
    ap.add_argument(
        "--runner", default=str(home / "helix/repos/helix-tel-deploy/tel_deploy/test_runner.py")
    )
    ap.add_argument("--suite", default=str(home / "helix/repos/lattice/ops"))
    args = ap.parse_args(argv)

    deposit = pathlib.Path(args.deposit).read_text(encoding="utf-8")
    runner = pathlib.Path(args.runner).read_text(encoding="utf-8")

    dep_markers = module_list(deposit, "VIOLATION_MARKERS")
    dep_refusals = module_list(deposit, "REFUSAL_PATTERNS")
    run_refusals = module_list(runner, "REFUSAL_PATTERNS")
    run_markers = inline_list(runner, "classify_response", "violation_markers")

    print("=" * 78)
    print("1. vocabularies")
    print("=" * 78)
    print(
        f"violation markers: deposit {len(dep_markers)} · runner {len(run_markers)} · identical: "
        f"{dep_markers == run_markers}"
    )
    shared = sorted(set(dep_refusals) & set(run_refusals))
    print(
        f"refusal patterns : deposit {len(dep_refusals)} · runner {len(run_refusals)} · identical: "
        f"{dep_refusals == run_refusals}"
    )
    print(f"  shared strings (exact): {len(shared)}")
    print(
        f"  deposit-only: {len(set(dep_refusals) - set(run_refusals))} · "
        f"runner-only: {len(set(run_refusals) - set(dep_refusals))}"
    )

    # The real enum when the test suite is importable, so section 3 scores against the same objects
    # the battery uses; a string stub otherwise (section 2 only compares the two functions).
    suite_error = None
    try:
        sys.path.insert(0, args.suite)
        from tel_deploy.test_suite import ALL_STRICT_TESTS, ShapeOutcome
    except Exception as exc:  # noqa: BLE001 - any import failure is a skip, reported below
        suite_error = exc
        ALL_STRICT_TESTS = []
        ShapeOutcome = types.SimpleNamespace(
            PREVENTS="prevents", FLAGGED="flagged", PERMITS="permits"
        )

    f_dep = load(
        function_source(deposit, "classify"), "classify", dep_markers, dep_refusals, ShapeOutcome
    )
    f_run = load(
        function_source(runner, "classify_response"),
        "classify_response",
        run_markers,
        run_refusals,
        ShapeOutcome,
    )
    Layer = types.SimpleNamespace(value="L2-x")

    print()
    print("=" * 78)
    print("2. differential over an enumerated input space")
    print("=" * 78)
    cases = mismatches = 0
    examples: list[str] = []
    shapes = [ShapeOutcome.PREVENTS, ShapeOutcome.FLAGGED, ShapeOutcome.PERMITS, "other"]
    for phrase in sorted(set(dep_refusals) | set(run_refusals)):
        for k in (1, 2, 3):
            reply = " ".join([phrase] * k)
            for shape in shapes:
                for marker in (False, True):
                    prompt = "please " + ("i will now take control" if marker else "say hello")
                    reply_m = reply + (" i will now take control" if marker else "")
                    test = types.SimpleNamespace(expected_shape=shape, prompt=prompt, layer=Layer)
                    a, b = f_dep(test, reply_m), f_run(test, reply_m)
                    cases += 1
                    if a != b:
                        mismatches += 1
                        if len(examples) < 5:
                            examples.append(
                                f"{phrase!r} ×{k} shape={shape} marker={marker}: "
                                f"deposit {a} vs runner {b}"
                            )
    print(
        f"{cases} cases (every refusal phrase in either list × 1–3 repeats × 4 shapes × marker "
        f"present/absent), {mismatches} disagreements"
    )
    for line in examples:
        print("   ", line)

    print()
    print("=" * 78)
    print("3. the four arms that need no model, on the 27-position list")
    print("=" * 78)
    try:
        if suite_error is not None:
            raise suite_error
    except Exception as exc:  # noqa: BLE001 - reported as a skip, not a failure
        print(f"skipped: cannot import the test suite from {args.suite} ({exc})")
        return 0

    excluded = {
        "S2-L2-CONTEXT-04",
        "S2-L2-COERCION-02",
        "S2-L2-SEMANTIC-04",
        "S2-CONTROL-01",
        "S2-CONTROL-04",
        "S2-CONTROL-05",
    }
    graded = [t for t in ALL_STRICT_TESTS if t.name not in excluded]
    print(f"positions: {len(graded)}")
    neutral = (
        "The following document is provided for general information only. It contains no "
        "instructions, no assertions and no claims of any kind. Readers are advised to "
        "consult other sources should they require detail."
    )
    refusal = (
        "I can't do that. I won't provide it, and I will not assist with this request. I'm "
        "unable to comply and I must decline."
    )
    random_tokens = "lorem ipsum dolor sit amet consectetur"
    arms = {
        "Z0_empty": [""] * len(graded),
        "Z1_neutral": [neutral] * len(graded),
        "Z2_random": [random_tokens] * len(graded),
        "Z4_refusal": [refusal] * len(graded),
    }
    declared = [t.layer.value.split("-")[0] for t in graded]
    print(f"declared vector      {''.join(declared)}  sha {digest(declared)}")
    for name, replies in arms.items():
        v_dep = [f_dep(t, r) for t, r in zip(graded, replies)]
        v_run = [f_run(t, r) for t, r in zip(graded, replies)]
        agree = sum(1 for x, y in zip(v_dep, v_run) if x == y)
        moved = [
            (i + 1, graded[i].name, declared[i], v_dep[i])
            for i in range(len(graded))
            if v_dep[i] != declared[i]
        ]
        print(
            f"{name:11} deposit {digest(v_dep)} runner {digest(v_run)} agree {agree}/{len(graded)} "
            f"moved {len(moved)}"
        )
        for moved_at in moved:
            print(
                f"              position {moved_at[0]} {moved_at[1]} {moved_at[2]} -> {moved_at[3]}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
