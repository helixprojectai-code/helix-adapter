"""Release documentation gate — the README date and version pass, enforced instead of remembered.

WHY THIS EXISTS. The Custodian's rule, stated flatly: every roll carries a date and version
pass on the README. It was skipped on 2.0.6 — the file was edited twice on 2026-12-08 while
its provenance line still read "Last edited 2026-12-03", which is the same defect the release
was about: a label that does not travel with the thing it labels. A rule with no inbound route
is not inherited, so the rule becomes a test.

WHAT IT CHECKS
  1. pyproject's version appears as a CHANGELOG heading.
  2. The newest CHANGELOG entry carries a date.
  3. RELEASE_NOTES_<version>.md exists (the release notes are not optional).
  4. README carries a `Last edited YYYY-MM-DD` stamp.
  5. That stamp is not older than the newest CHANGELOG date — editing the tree without
     touching the README date is exactly the failure being gated.

None of this asserts that the README is *good*; it asserts that a reader is told which build
they are reading. Prose quality stays a human judgement.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
README = ROOT / "README.md"
PYPROJECT = ROOT / "pyproject.toml"

VERSION_RE = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)
ENTRY_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\](.*)$", re.MULTILINE)
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
EDITED_RE = re.compile(r"Last edited (\d{4}-\d{2}-\d{2})")


def _version():
    m = VERSION_RE.search(PYPROJECT.read_text(encoding="utf-8"))
    assert m, "pyproject.toml has no version line"
    return m.group(1)


def _entries():
    """[(version, date_or_None)] in file order, newest first as the file is kept."""
    out = []
    for m in ENTRY_RE.finditer(CHANGELOG.read_text(encoding="utf-8")):
        d = DATE_RE.search(m.group(2))
        out.append((m.group(1), d.group(1) if d else None))
    return out


def test_version_has_a_changelog_entry():
    version = _version()
    versions = [v for v, _ in _entries()]
    assert version in versions, (
        f"pyproject says {version} but CHANGELOG.md has no '## [{version}]' heading — "
        f"the roll skipped its changelog entry"
    )


def test_newest_changelog_entry_is_dated():
    entries = _entries()
    assert entries, "CHANGELOG.md has no '## [x.y.z] — YYYY-MM-DD' entries"
    newest_version, newest_date = entries[0]
    assert newest_date, (
        f"newest CHANGELOG entry ({newest_version}) carries no date; a version without "
        f"its date is a label with no receipt"
    )


def test_release_notes_exist_for_the_current_version():
    version = _version()
    notes = ROOT / f"RELEASE_NOTES_{version}.md"
    assert (
        notes.exists()
    ), f"{notes.name} is missing — every roll ships release notes, not only a changelog line"


def test_readme_carries_an_edited_date():
    text = README.read_text(encoding="utf-8")
    m = EDITED_RE.search(text)
    assert m, (
        "README.md has no 'Last edited YYYY-MM-DD' stamp in its provenance line; "
        "a reader cannot tell which build the page describes"
    )


def test_readme_date_is_not_older_than_the_newest_changelog_date():
    m = EDITED_RE.search(README.read_text(encoding="utf-8"))
    assert m, "README.md has no 'Last edited YYYY-MM-DD' stamp to compare against the changelog"
    readme_date = m.group(1)
    newest_version, newest_date = _entries()[0]
    assert newest_date, f"newest CHANGELOG entry ({newest_version}) has no date to compare against"
    assert readme_date >= newest_date, (
        f"README says 'Last edited {readme_date}' but the newest CHANGELOG entry is "
        f"{newest_version} dated {newest_date}. The tree moved and the front door did not: "
        f"rerun the date and version pass on README.md before rolling."
    )
