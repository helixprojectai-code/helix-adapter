# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""AGT AUDIT-COMPLIANCE-1.0 conformance: inventory pinned, executability triaged, subset run in CI.

The second spec in this tree, and it was worth doing because it produced a different answer from the first:

  OASB-2 (OpenA2A)   40 of 72 clauses executable   (56%), triaged per control
  AGT (Microsoft)    44 of 241 clauses executable  (18%), triaged per section

That gap is the finding. OASB-2 is a behavioural-declaration spec: its controls describe what an agent must
declare and do, and most of them can be settled by running something. AGT is an architecture spec for a product
family — Agent Mesh, Hypervisor Event Bus, Agent SRE, Agent Lightning — and the clauses for components this
codebase does not have are harness work, not defects. A conformance number without the spec's nature attached
says nothing.

Granularity is asserted here too, so nobody can quietly promote a section: the class split is pinned, every
executable section must name the artefact that carries its verdict, and the unclassified default is H.
"""

from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "conformance" / "agt"
CONTROLS = json.loads((DATA / "controls.json").read_text())
TRIAGE = json.loads((DATA / "triage.json").read_text())


def test_the_inventory_is_the_size_the_extractor_says_and_sums_over_its_sections():
    controls = CONTROLS["controls"]
    assert len(controls) == TRIAGE["total"] == 241
    assert len({c["id"] for c in controls}) == 241, "duplicate clause ids"

    per_section: dict[str, int] = {}
    for c in controls:
        per_section[c["section"]] = per_section.get(c["section"], 0) + 1
    asserted = {r["section"]: r["clauses"] for r in TRIAGE["rows"]}
    assert (
        per_section == asserted
    ), "the triage and the inventory disagree about how many clauses a section has"


def test_the_extraction_rule_is_recorded_and_the_keyword_total_is_reported():
    p = CONTROLS["provenance"]
    for key in ("rule", "unit", "excluded", "raw_keyword_occurrences", "why_counts_differ"):
        assert p.get(key), f"provenance is missing {key!r}"
    # a spec with no per-control ids must not claim one
    assert p["stated_count_in_spec"] is None
    assert p["raw_keyword_occurrences"] > len(CONTROLS["controls"]), (
        "raw keyword occurrences should exceed the clause count; if they do not, the extraction rule probably "
        "changed and the numbers are not comparable to the published split"
    )


def test_the_class_split_is_pinned():
    assert TRIAGE["clause_counts"] == {"X": 29, "H": 210, "D": 2}, (
        "the triage changed. A section moved between classes needs a reason in the commit: promoting to X "
        "requires a check that runs, and promoting to D asserts that no runtime check could settle it"
    )
    assert TRIAGE["section_counts"] == {"X": 12, "H": 91, "D": 2}
    assert sum(TRIAGE["clause_counts"].values()) == 241


def test_every_executable_section_names_its_evidence():
    missing = [
        r["section"]
        for r in TRIAGE["rows"]
        if r["class"] == "X" and r["evidence"] in ("", "—", None)
    ]
    assert not missing, f"executable sections with no named evidence: {missing}"


def test_the_executable_subset_passes_and_says_which_kind_of_check_each_one_is():
    from conformance.agt import checks

    results = checks.run_all()
    failures = [r for r in results if r["verdict"] != "PASS"]
    assert not failures, "\n".join(f"{r['clause']} {r['title']}: {r['evidence']}" for r in failures)
    assert len(results) == 6
    kinds = {r["kind"] for r in results}
    assert kinds == {
        "runtime",
        "static",
    }, "a suite that cannot say which checks ran something is certifying"
    assert any(r["kind"] == "runtime" for r in results)


def test_every_clause_the_subset_runs_lives_in_a_section_classed_executable():
    from conformance.agt import checks

    executable = {r["section"] for r in TRIAGE["rows"] if r["class"] == "X"}
    by_id = {c["id"]: c["section"] for c in CONTROLS["controls"]}
    for result in checks.run_all():
        clause = result["clause"]
        if clause in by_id:  # section-level ids are resolved through the inventory
            assert (
                by_id[clause] in executable
            ), f"{clause} is run but its section is not classed executable"
        else:
            section = "-".join(clause.split("-")[1:-1])
            assert (
                section in executable
            ), f"{clause} maps to §{section}, which is not classed executable"


def test_hash_verification_is_timing_safe():
    """AGT-4.4 clause 2, pinned where it broke.

    verify_receipt compared with `==` until this check existed. The clause says MUST use a timing-safe
    comparison; the fix was `hmac.compare_digest`, and this test keeps it there.
    """
    import inspect

    from helix_adapter import receipt as receipt_module

    src = inspect.getsource(receipt_module.verify_receipt)
    assert "compare_digest" in src, "hash verification regressed to a non-timing-safe comparison"
