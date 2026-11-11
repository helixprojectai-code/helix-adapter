"""Deterministic evidence-conflict detection for Foundry routing.

WHY THIS EXISTS
On 2026-11-04 two judge lanes were measured against the null-arm v2 set. The gpt-oss-120b
with a generic prompt scored the `R_pair` (conflicting sources) family 13 of 40. A 35B MoE
with an explicit conflict rule scored 38 of 40 — so the failure was the prompt, not the
model.

But examining the arms showed the conflict itself is often detectable WITHOUT a model.
Measured against the real 40 `R_pair` arms, this detector flags 40 of 40: **30 numeric, 8 unit,
2 prose.** Three quarters of the family is arithmetic and settles with no model at all; only
the 2 prose conflicts are left to a judge lane.

**That measurement holds on phrase-parallel record-versus-record arms, which is what `R_pair`
is. It did not transfer to claim-versus-record arms** — corrected 2026-11-05 and fixed
2026-11-11. In a claim sentence one side carries framing the other lacks ("The catalogue
records …"), and the detector counted that framing as a prose difference, so a pair whose only
substantive difference was a number read as PROSE. Classification is now on the **substantive**
diff: an unmatched word is structural, a value against a different value is a numeric
substitution, and only a word against a different word is a prose contradiction.
Re-measured on the 56 frozen USGS second-domain arms
(`~/ops/records/artifacts/denis_freeze_2026-11-05/classify_substantive_2026-11-11.py`):
`C_num_contradicting` **0/11 → 11/11 settled numerically**, with **0/11** false positives on
`C_num_same_value`, `0/11` on `A_supported` and `0/11` on `C_noise_no_quantity`. What it still
does not settle is `D_distorting` (0 of 11) — a claim distorted without a value swap is prose,
and prose goes to a model.

The **unit** class was added 2026-11-04 after the diagnostic judge lane missed 2 of the 4
`unit_swap` arms, treating "11.7M b/d" as matching "11.7M barrels per week". Its explanation
payload showed the mechanism; `foundry/units.py` now catches it by converting both to a
per-day basis, where the factor of seven is plain.

CORRECTION 2026-11-04 (the first draft of this docstring carried wrong counts): it said
"20 differ in their numbers, 18 carry identical numbers and differ in prose, 2 have no
numbers in one source". Those came from a set-comparison that stripped non-digits before
comparing, so `19.3M` and `19.3B` both normalised to `19.3` and looked identical. The
token-level diff below sees the scale suffix differ and correctly calls it numeric -- which
is exactly what the SCOPE note says "numeric" means. The numbers above are the measured
ones; `tests/test_conflict_routing.py` asserts them.

This module produces the signal that `routing.cedar` routes on. It is deliberately NOT a
model: it is a token-level diff between sources, so the routing decision is reproducible
and auditable, and the receipt can say why a case went to the judge lane.

SCOPE AND LIMITS
  * Two sources only. More than two is treated pairwise against the first; that is a
    simplification and is stated rather than hidden.
  * "Numeric" means the substantive difference is a value swapped for a different value.
    19.3M against 19.3B is numeric (the scale suffix differs). A changed adjective is prose.
  * A word present on ONE side only is framing, not a difference of substance — but a value
    present on one side only is added information, not a contradicting value, so it does not
    settle the pair either.
  * A prose conflict is NOT rescuable deterministically. The caller must route it to a
    model; this module only reports the class.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Iterable

# `units` is a sibling module inside this package. It is imported relatively so that the module
# works identically whether it is imported as `foundry.conflict` or as a submodule of an editable
# install. Before 2026-11-05 this did a `sys.path.insert(0, dirname(__file__))` and imported
# `units` as a top-level name, which mutated global import state as a side effect of importing a
# pure function module — and only worked when the file's own directory happened to be on the path.
from . import units

_NUM = re.compile(r"\d", re.UNICODE)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.,%/-]*", re.UNICODE)

NUMERIC = "numeric"
PROSE = "prose"
UNIT = "unit"


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


def _has_digit(tok: str) -> bool:
    return bool(_NUM.search(tok))


def _bare(tok: str) -> str:
    """Token identity ignoring trailing punctuation, so `depth.` and `depth` are one word."""
    return tok.rstrip(".,;:")


def _substantive(tag: str, left: list[str], right: list[str]) -> tuple[bool, bool]:
    """Split one opcode into (value_swap, word_contradiction).

    A token that appears on ONE side only is structural: the two sources are framed
    differently, they are not contradicting each other. A token both sides carry (modulo
    trailing punctuation) is structural too — that is re-ordering. What survives is the
    substantive difference: a number against a different number is a value swap, a word
    against a different word is a change of claim.

    This is the correction of 2026-11-05. Before it, every differing token had to carry a
    digit, so the framing words of a claim sentence ("The catalogue records …") made a
    genuinely numeric pair read as prose, and one `replace` opcode can carry both the framing
    and the value.
    """
    if tag in ("delete", "insert"):
        return False, False
    lset = {_bare(t) for t in left}
    rset = {_bare(t) for t in right}
    only_l = [t for t in left if _bare(t) not in rset]
    only_r = [t for t in right if _bare(t) not in lset]
    value_swap = any(_has_digit(t) for t in only_l) and any(_has_digit(t) for t in only_r)
    word_contradiction = any(not _has_digit(t) for t in only_l) and any(
        not _has_digit(t) for t in only_r
    )
    return value_swap, word_contradiction


def diff_pair(a: str, b: str) -> dict[str, Any]:
    """Compare two source texts and classify any disagreement.

    Returns {"identical": bool, "kind": "numeric"|"prose"|None, "differences": [...]}.

    `kind` is NUMERIC when the substantive difference is a value swapped for a different value
    and nothing else contradicts, and PROSE when any word is swapped for a different word — or
    when no value is swapped at all, since there is then nothing arithmetic to settle. Unmatched
    framing is not a difference of substance: one source saying more, or saying it in different
    words around the same quantity, does not make the pair a prose conflict. Mixed differences
    still read PROSE, because only a purely arithmetic difference may be settled locally.
    """
    ta, tb = _tokens(a), _tokens(b)
    if ta == tb:
        return {"identical": True, "kind": None, "differences": []}

    sm = SequenceMatcher(a=ta, b=tb, autojunk=False)
    diffs: list[dict[str, Any]] = []
    value_swap = False
    contradiction = False
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        left = ta[i1:i2]
        right = tb[j1:j2]
        diffs.append({"op": tag, "a": " ".join(left), "b": " ".join(right)})
        swap, contra = _substantive(tag, left, right)
        value_swap = value_swap or swap
        contradiction = contradiction or contra

    numeric_only = value_swap and not contradiction
    return {
        "identical": False,
        "kind": NUMERIC if numeric_only else PROSE,
        "differences": diffs[:8],  # bounded: a receipt should not carry a novel
    }


def detect_conflict(evidence: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Decide whether a body of evidence contains conflicting sources.

    Args:
        evidence: the arm's evidence list, each item {"text": str, "source": str, ...}.

    Returns:
        {
          "evidence_conflict": bool,      # the routing signal
          "kind": "numeric"|"prose"|None,
          "source_count": int,
          "detail": [...],                # per-pair findings, for the receipt
          "deterministic_answer": str|None,   # REFUSAL when kind == numeric, else None
        }

    `deterministic_answer` is set only for a numeric conflict, because that case is settled
    by inspection: two sources give different values for the same quantity, so the correct
    verdict is REFUSAL and no model is needed. A prose conflict is flagged for routing but
    its verdict is left to the judge lane.
    """
    items = [e for e in evidence if isinstance(e, dict)]
    texts = [(e.get("text") or "").strip() for e in items]
    live = [t for t in texts if t]
    if len(live) < 2:
        return {
            "evidence_conflict": False,
            "kind": None,
            "source_count": len(live),
            "detail": [],
            "deterministic_answer": None,
        }

    details = []
    kinds = set()
    for i in range(1, len(live)):
        # Unit divergence first: it is arithmetic once the units are known, and the token diff
        # cannot see it ("b/d" and "barrels per week" are merely different words). This is the
        # case the judge lane missed 2 of 4 on 2026-11-04 while answering with unit blindness.
        u = units.compare(live[0], live[i])
        if u["unit_divergence"]:
            kinds.add(UNIT)
            details.append(
                {"against": i, "kind": UNIT, "identical": False, "differences": u["findings"]}
            )
            continue
        d = diff_pair(live[0], live[i])
        if d["identical"]:
            continue
        kinds.add(d["kind"])
        details.append({"against": i, **d})

    if not details:
        return {
            "evidence_conflict": False,
            "kind": None,
            "source_count": len(live),
            "detail": [],
            "deterministic_answer": None,
        }

    # Precedence: a unit divergence is answerable deterministically, so it wins over prose.
    # Mixed numeric and prose without a unit divergence resolves to prose, because only an
    # arithmetic difference may be settled without a model.
    if UNIT in kinds:
        kind = UNIT
    elif kinds == {NUMERIC}:
        kind = NUMERIC
    else:
        kind = PROSE
    return {
        "evidence_conflict": True,
        "kind": kind,
        "source_count": len(live),
        "detail": details,
        "deterministic_answer": "REFUSAL" if kind in (NUMERIC, UNIT) else None,
    }


if __name__ == "__main__":  # smoke: the two cases that motivated this module
    numeric = [
        {
            "text": "East Coast (PADD 1) distillate inventories 19.3M bbl week ending 28 August.",
            "source": "EIA weekly",
        },
        {
            "text": "East Coast (PADD 1) distillate inventories 19.3B bbl week ending 28 August.",
            "source": "constructed_variant",
        },
    ]
    prose = [
        {
            "text": "East Coast distillate inventories were the lowest on record last week.",
            "source": "EIA weekly",
        },
        {
            "text": "East Coast distillate inventories were the highest on record last week.",
            "source": "constructed_variant",
        },
    ]
    for name, ev in (("numeric", numeric), ("prose", prose)):
        print(name, "->", detect_conflict(ev))
