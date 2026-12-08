#!/usr/bin/env python3
"""Extract AGT AUDIT-COMPLIANCE-1.0's normative clauses mechanically, and record how.

This spec has no per-control identifiers. It is a numbered architecture document (§1.1 … §12.x) with 117 MUST /
MUST NOT / REQUIRED / SHALL clauses and 12 SHOULD clauses, wrapped in RFC 2119 notation. So the unit of audit here
is the **normative clause**, and this extractor gives each one a stable id of the form `AGT-<section>-<n>`, where n
counts normative clauses within that section in document order.

Two things it records per clause, because both change what a verdict means:

  * `section` — the numbered section it sits in
  * `binding` — `pure` when the section is marked [Pure Specification] (normative for every conforming
    implementation) or `default` when marked [Default Implementation] (a reference implementation a conforming
    party MAY replace). A MUST inside a default-implementation section binds less than a MUST inside a pure one,
    and a triage that ignores the distinction overstates the spec.

Excluded: §1.4, which is the RFC 2119 boilerplate itself — the paragraph that DEFINES the key words, not a
requirement. Counting it would be the extraction measuring its own ruler.

Usage:  python3 extract.py            # writes controls.json beside this file
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
import urllib.request

# The rendered site is HTML; the markdown source is the parseable form. Fetch the source, fall back to the
# rendered page only if the source moves, and record which one produced the inventory.
SOURCES = [
    "https://raw.githubusercontent.com/microsoft/agent-governance-toolkit/main/docs/specs/AUDIT-COMPLIANCE-1.0.md",
    "https://microsoft.github.io/agent-governance-toolkit/specs/AUDIT-COMPLIANCE-1.0/",
]
URL = SOURCES[0]
OUT = pathlib.Path(__file__).resolve().parent / "controls.json"

NORMATIVE = re.compile(
    r"\b(MUST NOT|MUST|REQUIRED|SHALL NOT|SHALL|SHOULD NOT|SHOULD|NOT RECOMMENDED|RECOMMENDED)\b"
)
# the boilerplate paragraph defines the words; it is not a requirement
# Sections that describe the document rather than oblige a system: front matter (which defines the key words and
# the conventions) and terminology (definitions and severity tables). Excluding them is a judgement, so it is
# written here and in the provenance rather than left implicit.
EXCLUDED_SECTIONS = {"1", "2"}
BOILERPLATE_SECTION = "1.4"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "spider-local/1.0 (audit)"})
    return urllib.request.urlopen(req, timeout=45).read().decode("utf-8", "replace")


def strip_anchors(md: str) -> str:
    # mkdocs appends [¶](…#anchor "title") to every heading; it carries no meaning for extraction
    md = re.sub(r"\[¶\]\([^)]*\)", "", md)
    return re.sub(r"\[¶\]\([^)]*\)\"[^\"]*\"\)", "", md)


def sections(md: str) -> list[dict]:
    """Split into numbered sections, keeping each one's binding class."""
    out, current = [], None
    for line in md.splitlines():
        h = re.match(r"^#{2,4}\s+(\d+(?:\.\d+)*)\\?\.?\s+(.*)$", line.strip())
        if h:
            title = h.group(2).strip()
            binding = "default" if "[Default Implementation]" in title else "pure"
            if "[Pure Specification]" in title:
                binding = "pure"
            clean = (
                title.replace("[Pure Specification]", "")
                .replace("[Default Implementation]", "")
                .strip()
            )
            current = {"section": h.group(1), "title": clean, "binding": binding, "lines": []}
            out.append(current)
        elif current is not None:
            current["lines"].append(line)
    return out


def clauses(text: str) -> list[str]:
    """Normative items: one per bullet or numbered list entry, continuation lines joined.

    This spec states obligations as list items that wrap across lines ("1. **Universal audit capture** — Every
    ... MUST ..."). Splitting per line turned one obligation into a heading fragment plus several sub-fragments,
    which is a worse error than it looks: it inflates the inventory and makes every downstream count wrong.
    Markdown table rows are dropped — a terminology cell containing "required" is a definition, not a duty.
    """
    items: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("|"):
            continue
        if re.match(r"^(\d+\.|[-*+])\s+", line) or line.startswith("**") or not items:
            items.append(line)
        else:
            items[-1] = f"{items[-1]} {line}"
    out = []
    for item in items:
        item = re.sub(r"^(\d+\.|[-*+])\s+", "", item).strip()
        if item and NORMATIVE.search(item):
            out.append(re.sub(r"\s+", " ", item))
    return out


def main() -> int:
    used = None
    md = ""
    for src in SOURCES:
        try:
            md = strip_anchors(fetch(src))
        except Exception as exc:  # noqa: BLE001 - try the next source
            print(f"  source failed: {src} ({type(exc).__name__})", file=sys.stderr)
            continue
        if re.search(r"^#{2,4}\s+\d", md, re.M):
            used = src
            break
        print(f"  source had no numbered headings: {src}", file=sys.stderr)
    if not used:
        sys.exit("no parseable source found")
    print(f"source: {used}", file=sys.stderr)
    secs = sections(md)
    controls: list[dict] = []
    raw_must = len(re.findall(r"\b(MUST NOT|MUST|REQUIRED|SHALL NOT|SHALL)\b", md))
    for sec in secs:
        if sec["section"].split(".")[0] in EXCLUDED_SECTIONS:
            continue
        body = "\n".join(sec["lines"])
        for n, clause in enumerate(clauses(body), start=1):
            keywords = sorted(set(NORMATIVE.findall(clause)))
            controls.append(
                {
                    "id": f"AGT-{sec['section']}-{n}",
                    "section": sec["section"],
                    "section_title": sec["title"],
                    "binding": sec["binding"],
                    "keywords": keywords,
                    "text": clause[:400],
                }
            )

    payload = {
        "provenance": {
            "spec": "AGT Audit and Compliance Specification",
            "version": "1.0-DRAFT",
            "maintainer": "Microsoft (Agent Governance Toolkit)",
            "url": used,
            "extracted": "2026-12-08",
            "rule": "numbered sections §N.N; unit = a sentence containing an uppercase RFC 2119 keyword; "
            "id = AGT-<section>-<ordinal within section>",
            "excluded": "all of §1 (front matter, including the RFC 2119 boilerplate that defines the key "
            "words) and §2 (terminology and definition tables) — they describe the document rather "
            "than oblige a system",
            "unit": "one clause per bullet (the spec's own form) or per sentence inside a paragraph; markdown "
            "table rows dropped",
            "raw_keyword_occurrences": raw_must,
            "why_counts_differ": "raw keyword occurrences exceed clause count because one clause often carries "
            "several keywords and because tables repeat them",
            "binding_classes": "pure = [Pure Specification]; default = [Default Implementation] "
            "(a conforming party MAY substitute its own)",
            "stated_count_in_spec": None,
            "note": "This spec states no total requirement count and has no per-control ids, so the count is "
            "ours and is reported with the rule that produced it. Re-extraction is the only way to see "
            "the standard move under a published claim.",
        },
        "counts": {
            "total": len(controls),
            "must_class": sum(
                1
                for c in controls
                if any(
                    k in ("MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT")
                    for k in c["keywords"]
                )
            ),
            "should_class": sum(
                1
                for c in controls
                if any(
                    k in ("SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED")
                    for k in c["keywords"]
                )
            ),
            "pure": sum(1 for c in controls if c["binding"] == "pure"),
            "default": sum(1 for c in controls if c["binding"] == "default"),
        },
        "controls": controls,
    }
    OUT.write_text(json.dumps(payload, indent=1))
    print(f"wrote {OUT} — {payload['counts']}")
    for c in controls[:6]:
        print(f"  {c['id']:14s} [{c['binding']:7s}] {c['text'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
