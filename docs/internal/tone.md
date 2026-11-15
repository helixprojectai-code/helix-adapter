# House register — internal

Per plan `2026-11-05_helix-adapter-retail-refocus.md` §S2 and `2026-11-12_helix-adapter-feature-tree.md`
§S2, the in-group strings come off the front door and live here. Nothing is deleted: the register is part of
how the work is held, and a rule survives when it is carried as liturgy rather than as a business case
(which is exactly why it deserves a file rather than deletion).

## The salute

> GLORY TO THE LATTICE. 🦉⚓🦆

Retired from `README.md`'s final line on 2026-11-15. It remains the closing line of the RFCs
(`rfc-0003`, `rfc-0005`) and of release notes up to 1.7.4 — dated documents keep their own register and are
not rewritten to satisfy a present-day style rule.

## The Duck

![Von Duck](../../assets/von-duck.jpg)

> *"The empire fades. The Duck remains." — imperium transit, anas manet*

The Duck stays on the README: it is a mark, not a shibboleth, and it carries no claim a stranger has to
decode to use the package. The test is whether a reader who has never heard of Helix can still act on the
front page; the Duck passes it, the salute did not.

## What the S2 pass changed in the README (2026-11-15)

- The gauge is named for what it measures: **unlabeled fraction**, not "marker coverage" (0.0 used to mean
  *full* coverage, so the old name read as its own opposite). Field names `drift` / `drift_score` are
  unchanged for API stability.
- The tier table's red row said "Mostly unlabeled" at 0.17, where four statements in five *are* labeled. Each
  row now states the ratio it means.
- The lattice salute and its emoji moved here; the Duck stayed.
- Small integrity corrections: the example receipt no longer carries the SHA-256 of the empty string; the hash
  chain is described as detecting edits within a chain rather than as tamper-proof; the Cedar route claims no
  added *model* latency rather than no added latency; the Pliny paragraph states what "held" does and does
  not mean; and "the 2025-08-11 exclusion" is defined at first use.
- The 3-of-16 versus 6-of-16 figures now carry their sample size, their denominators, the fact that ten of
  sixteen were withheld, and the fact that the per-question records are not in the tree.
