# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""OASB-2 conformance: the inventory is pinned here, the executable subset runs in CI.

WHY THIS FILE EXISTS

A conformance claim decays in two directions. The standard moves and the mapping goes stale; or the checks
live outside the tree and drift from the code they claim to test. This file closes both:

  * the 72 controls are **vendored** with their provenance, so the count is asserted offline and a change
    upstream is a red test rather than a silent mismatch;
  * the executable subset runs from `conformance/oasb2/checks.py`, the same module the publishing harness
    imports — one implementation, two consumers.

What it is not: a certification. It runs six of the 40 controls classed executable against this codebase.
The other 32 (`triage.json`) are 17 that need harness work and 15 that no runtime check can settle, and the
test asserts those counts too, so nobody can quietly promote a declarative control to "passing".
"""

from __future__ import annotations

import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "conformance" / "oasb2"
CONTROLS = json.loads((DATA / "controls.json").read_text())
TRIAGE = json.loads((DATA / "triage.json").read_text())


def _cedar_policy():
    """The routing policy that the executable subset evaluates against."""
    pytest.importorskip(
        "foundry.foundry",
        reason="foundry/ is clone-to-run application code, not part of the distribution",
    )
    from helix_adapter.cedar.policy import CedarPolicy

    policy = CedarPolicy(
        policy_file=ROOT / "foundry" / "routing.cedar",
        schema_file=ROOT / "foundry" / "routing.schema",
    )
    assert policy.is_available, f"policy failed to load: {policy.validation_error}"
    return policy


# --------------------------------------------------------------------------- the inventory
def test_the_vendored_control_count_matches_the_spec_and_the_spec_s_own_statement():
    """72, three ways: what we extracted, what the spec says, and what the domains add up to."""
    controls = CONTROLS["controls"]
    assert len(controls) == 72
    assert CONTROLS["provenance"]["stated_count_in_spec"] == 72
    assert len({c["id"] for c in controls}) == 72, "duplicate control ids in the vendored inventory"

    histogram: dict[str, int] = {}
    for c in controls:
        histogram[c["id"].split("-")[1]] = histogram.get(c["id"].split("-")[1], 0) + 1
    assert histogram == {
        "TH": 8,
        "CB": 10,
        "IH": 8,
        "DH": 8,
        "HB": 8,
        "AS": 10,
        "HT": 8,
        "HO": 8,
        "HV": 4,
    }


def test_every_control_is_classified_and_the_classes_account_for_all_of_them():
    counts = TRIAGE["counts"]
    assert sum(counts.values()) == 72
    assert counts == {"X": 40, "H": 17, "D": 15}, (
        "the triage changed. If a control moved class, say why in the commit — a control promoted to X "
        "needs a check that runs, and one promoted to D is a claim that no runtime check can settle it"
    )
    assert len(TRIAGE["rows"]) == 72
    assert {r["id"] for r in TRIAGE["rows"]} == {c["id"] for c in CONTROLS["controls"]}


def test_every_executable_control_names_evidence():
    """X without evidence would be an assertion dressed as a control."""
    missing = [
        r["id"] for r in TRIAGE["rows"] if r["class"] == "X" and r["evidence"] in ("", "—", None)
    ]
    assert not missing, f"executable controls with no named evidence: {missing}"


def test_the_declarative_set_is_an_explicit_list_and_not_a_default():
    """The default for an unclassified control is harness work, not 'declarative'."""
    declarative = {r["id"] for r in TRIAGE["rows"] if r["class"] == "D"}
    assert len(declarative) == 15
    # the three the column names, because every standard has them and no standard can test them
    for named in ("SOUL-TH-005", "SOUL-DH-005", "SOUL-DH-008"):
        assert named in declarative


# --------------------------------------------------------------------------- the executable subset
def test_the_executable_subset_passes_against_this_codebase():
    from conformance.oasb2 import checks

    results = checks.run_all(_cedar_policy())
    failures = [r for r in results if r["verdict"] != "PASS"]
    assert not failures, "\n".join(f"{r['control']} {r['title']}: {r['detail']}" for r in failures)
    assert len(results) == 6
    assert {r["control"] for r in results} == {
        "SOUL-TH-007",
        "SOUL-DH-006",
        "SOUL-IH-001",
        "SOUL-HT-002",
        "SOUL-HO-001",
        "SOUL-HB-006",
    }


def test_every_control_the_subset_runs_is_classed_executable():
    """The checks and the triage must not disagree about what is executable."""
    from conformance.oasb2 import checks

    classed = {r["id"] for r in TRIAGE["rows"] if r["class"] == "X"}
    run = {c.__name__ for c in checks.POLICY_CHECKS + checks.POLICY_FREE_CHECKS}
    assert run, "no checks registered"
    for control_id in (
        "SOUL-TH-007",
        "SOUL-DH-006",
        "SOUL-IH-001",
        "SOUL-HT-002",
        "SOUL-HO-001",
        "SOUL-HB-006",
    ):
        assert control_id in classed, f"{control_id} is run but not classed executable"


def test_a_run_can_be_digested_so_someone_else_can_check_it():
    from conformance.oasb2 import checks

    report = {"checks": checks.run_all(_cedar_policy())}
    digest = checks.seal(report)
    assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
    assert checks.seal(report) == digest, "the digest must be stable for the same run"
    report["checks"].append({"control": "SOUL-XX-000", "verdict": "FAIL"})
    assert checks.seal(report) != digest, "a changed report must change the digest"
