#!/usr/bin/env python3
"""Classify AGT's normative clauses into X (executable) / H (harness work) / D (declarative).

Granularity, stated up front because it decides what the numbers mean: the spec has 241 normative clauses across
sections §3.1–§24, so this triage is **per section**, not per clause. A section is X when the artefacts that settle
its clauses exist and run in this codebase; every clause in it inherits that class. Where a section was read
clause-by-clause the reason names the clause.

Why not per clause: 241 rows of individually-judged evidence would be 241 opinions. Section-level classification is
what an auditor does first, it is checkable against the section titles, and the drill-down happens in the checks
module for the sections classed X.
"""

from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
DATA = json.loads((HERE / "controls.json").read_text())

#: Sections read clause-by-clause. Anything not listed falls to the keyword rule below.
READ = {
    "3.1": (
        "X",
        "receipts + hash chain + merkle root",
        "the five properties it demands (capture, integrity, assessment, correlation, export) each have an "
        "artefact here; export is the ledger itself",
    ),
    "3.4": (
        "X",
        "journal lock + concurrency tests",
        "thread-safety and serialized writes are exercised by the concurrent-seal tests, not asserted",
    ),
    "3.5": (
        "X",
        "fail-closed evaluation tests",
        "engine errors deny rather than default; measured in the routing fail-closed suite",
    ),
    "4.1": (
        "X",
        "receipt canonical schema",
        "the schema exists as code and every receipt carries it",
    ),
    "4.2": ("X", "make_receipt", "the default entry shape is the implementation itself"),
    "4.3": ("X", "merkle_root + leaf_type fields", "the additive fields exist and are populated"),
    "4.3.1": (
        "X",
        "receipt_hash_bytes excludes integrity fields",
        "clause 2 says these fields are outside the canonical hash; that is exactly testable, and tested",
    ),
    "4.4": (
        "X",
        "canonicalize() + receipt_hash_bytes()",
        "hash computation is deterministic and excludes integrity fields; timing-safe comparison is a static "
        "property of the verifier",
    ),
    "4.5": (
        "D",
        "—",
        "environment auto-population is deployment policy, not something this package decides",
    ),
    "5.1": ("H", "—", "the AGT backend SPI is a protocol this package does not implement"),
    "5.2": ("H", "—", "same: protocol conformance needs an adapter before it can be checked"),
    "5.3": ("H", "—", "JSONL backend is a reference implementation we do not ship"),
    "5.4": ("H", "—", "in-memory backend likewise"),
    "5.5": ("H", "—", "logging backend likewise"),
    "5.6": ("H", "—", "multi-backend fan-out likewise"),
    "6.1": ("H", "—", "schema version string: checkable once events are emitted; none are"),
    "6.2": ("H", "—", "event kind enumeration: same"),
    "6.3": ("H", "—", "governance event schema: same"),
    "6.4": (
        "X",
        "receipt immutability drill",
        "mutating a sealed entry changes the chain and the root; run in the checks module",
    ),
    "6.5": ("H", "—", "event identity uniqueness: needs the event envelope first"),
    "9.2": (
        "X",
        "receipt fields hash + chain_hash",
        "the chain entry shape the clause demands is the receipt's own integrity fields",
    ),
    "9.7": ("X", "verify_chain()", "chain verification exists and is exercised by the suite"),
    "12.4": ("H", "—", "Hypervisor event immutability: a component this codebase does not have"),
    "13.4": ("H", "—", "semantic delta hashing: no delta engine here"),
    "13.5": (
        "H",
        "—",
        "delta chain expects verify_chain() -> (bool, description); ours returns bool",
    ),
    "21.2.4": (
        "X",
        "hmac.compare_digest in verify_receipt",
        "clause 1 is the exact defect this triage found; fixed and pinned by a test",
    ),
    "21.4": (
        "H",
        "—",
        "file modes are 0600 on the estate (set 2026-12-08) but there is no automated check, "
        "and audit-endpoint auth is the gate rather than the ledger",
    ),
    "22.3": (
        "H",
        "—",
        "configurable retention with a 90-day default and automatic purge: not implemented for "
        "ledger rows; the snapshot prune is a different store",
    ),
    "9.3": (
        "X",
        "MerkleTree.from receipts",
        "incremental tree with stored historical roots; append and proof are runnable",
    ),
}

#: Section-title keywords for everything not read above. Order matters: first match wins.
KEYWORD_RULE = [
    # NOTE: no X from keywords. X requires a named artefact, which means it comes only from READ above.
    # The first version of this rule granted X to eight sections with no evidence, and the test caught it.
    (
        "H",
        (
            "spi",
            "protocol",
            "backend",
            "sink",
            "processor",
            "engine",
            "bus",
            "correlation",
            "evidence",
            "retention",
            "redaction",
            "sampling",
        ),
    ),
    (
        "D",
        ("overview", "terminology", "appendix", "conformance", "roadmap", "glossary", "checklist"),
    ),
]


def classify(section: str, title: str) -> tuple[str, str, str]:
    if section in READ:
        return READ[section]
    low = title.lower()
    for cls, keys in KEYWORD_RULE:
        if cls == "X":  # never; see the note on KEYWORD_RULE
            continue
        if any(k in low for k in keys):
            note = {
                "X": "a check exists for this topic in the package or can be run against it",
                "H": "decidable with an adapter or harness this package does not yet have",
                "D": "documents or describes rather than obliges a runnable system",
            }[cls]
            return cls, "—", note
    return "H", "—", "unclassified section defaults to harness work, never to declarative"


def main() -> int:
    by_section: dict[str, dict] = {}
    for c in DATA["controls"]:
        entry = by_section.setdefault(
            c["section"],
            {
                "section": c["section"],
                "title": c["section_title"],
                "binding": c["binding"],
                "clauses": 0,
            },
        )
        entry["clauses"] += 1

    rows = []
    for sec, entry in by_section.items():
        cls, evidence, note = classify(sec, entry["title"])
        rows.append({**entry, "class": cls, "evidence": evidence, "note": note})
    rows.sort(key=lambda r: [int(x) for x in r["section"].split(".")])

    counts = {k: sum(r["clauses"] for r in rows if r["class"] == k) for k in ("X", "H", "D")}
    sections = {k: sum(1 for r in rows if r["class"] == k) for k in ("X", "H", "D")}
    total = sum(counts.values())

    payload = {
        "provenance": {
            "spec": "AGT Audit and Compliance Specification 1.0-DRAFT (Microsoft)",
            "unit": "normative clause; classification per section, inherited by its clauses",
            "why_section_level": "241 clauses individually judged would be 241 opinions; section-level is "
            "checkable against titles and the X sections are drilled down in checks.py",
            "default": "H, never D — a default of D would flatter the spec",
        },
        "clause_counts": counts,
        "section_counts": sections,
        "total": total,
        "rows": rows,
    }
    (HERE / "triage.json").write_text(json.dumps(payload, indent=1))

    md = [
        "# AGT AUDIT-COMPLIANCE-1.0 — which clauses can actually be executed",
        "",
        "Source: `microsoft/agent-governance-toolkit`, `docs/specs/AUDIT-COMPLIANCE-1.0.md` (1.0-DRAFT).",
        f"**{total} normative clauses** in {len(rows)} sections. Classification is per section; every clause in a",
        "section inherits its class. Of the clauses:",
        "",
        f"- **{counts['X']} executable** today ({sections['X']} sections)",
        f"- **{counts['H']} need harness work** ({sections['H']} sections)",
        f"- **{counts['D']} declarative** ({sections['D']} sections)",
        "",
        "| § | section | binding | clauses | class | evidence |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['section']} | {r['title'][:60]} | {r['binding']} | {r['clauses']} | **{r['class']}** "
            f"| {r['evidence']} |"
        )
    (HERE / "AGT_TRIAGE.md").write_text("\n".join(md) + "\n")

    print(f"clauses: {counts} (total {total}); sections: {sections}")
    for r in rows:
        print(f"  §{r['section']:8s} [{r['class']}] {r['clauses']:2d} clause(s)  {r['title'][:58]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
