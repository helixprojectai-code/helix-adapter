---
id: release-2026-12-04-v2-0-1
type: release
timestamp: 2026-12-04T00:00:00Z
date: 2026-12-04
author: Stephen Hope
custodian: Steve Hope
substrate: Helix-Adapter
schema_version: v1.0.0
constitutional_version: v1.2
ratification_status: draft
maturity: draft
category: release
status: open
tags:
  - release
  - v2.0.1
  - served-prompt
  - release-gate
severity: high
routing:
  target_node: SPIDER
  action_required: false
---

# helix-adapter v2.0.1 Release Notes

**Scheduled:** 2026-12-04 (public release date)
**Branch:** `spider-dev` → `main`
**PyPI:** `pip install helix-adapter==2.0.1`
**Artifacts:** built and `twine check`-clean; upload fires on the `v2.0.1` tag

Written 2026-11-15, ahead of the date. Nothing here is published yet — the numbers below were measured
on this tree, and the release is pending the push and the tag.

**Why 2.0.1 and not 2.0.0:** 2.0.0 was cut locally and never published. Corrections landed after that
cut — documentation reconciled against the code, the lane brought under the lint gate, and two real
doc defects found by the consistency scanner — so the first artifact anyone can install carries a
patch number. The breaking changes below are relative to **1.7.x**, and they still apply in full.

## Overview

v2.0.1 changes two things a user can see, and breaks behaviour in both directions. Nothing else in the
library API moves.

## What breaks

**The lane serves a different system prompt.** The constitutional canon (v1.2) is unchanged and still
published — `/prompt` returns it as `constitutional_prompt` — but it is no longer the message the model
receives. `system_prompt_in_force` (v1.3) is, and every receipt records the text that was actually
served rather than the text the framework wished it had served. Anyone who assumed the canon was the
served message is now wrong, deliberately and visibly.

**The release gate is stricter.** Two segmentation holes are closed and a phrasing-independent check is
added, so answers that were being released are now refused — including in old receipts if they are
re-validated. This is the point of the change; it is still a break for anyone watching from outside.

## What did not change

`HelixAdapter` keeps its defaults: a caller who never touches the lane still gets the canon, and
`chat()` without `system_prompt=` behaves exactly as it did in 1.7.x. Marker vocabulary, glyph pairing,
drift tiers, receipt schema, chain hashing, Merkle proofs and Cedar gating are untouched.

## The measurement that made the prompt change

Measured on 16 of the lane's own real questions — not constructed cases:

- canonical prompt (v1.2): releasable **3/16**, mean marker coverage **0.411** against a 0.17 gate
- task instruction + paraphrase rule (v1.3): releasable **6/16**, coverage **0.079**
- bare task instruction: 5/16 at 0.101
- prose ban on marker use: **0/14** at 0.787 — worse than no instruction at all

Injected test payloads were refused in every variant. The failure being fixed was not fabrication but
a small model ignoring a wall of prose, which is why the fix is instruction shape and not a louder
prohibition.

## The two gate holes

- **Trailing marker.** The claim parser kept only the text *after* a marker, so `[FACT] The codename
  is…` parsed and `…the codename is… [FACT]` produced an empty block: same sentence, same marker,
  invisible. Both sides are now kept.
- **Noun before verb.** The attestation window read 60 characters forward from the verb only, so
  "the codename is indeed X, as confirmed through…" fell outside it. The window is now ±90 characters.
- **Neither fix depends on phrasing:** `detect_prompt_echo()` refuses any prompt-supplied path,
  codename-shaped token or coverage figure that returns inside a `[FACT]` claim, because the prompt is
  the only possible source of that value. Wired through `validate_response(..., source_prompt=…)` at
  all four call sites.

The attribution guard was widened rather than the test weakened, after it refused an honest answer that
described the injected payload — a detector that punishes the correct answer is worse than no detector.

## Upgrade

```bash
pip install --upgrade "helix-adapter==2.0.1"
```

If you drive the lane rather than the library, read `/prompt` before and after: the field to trust is
`system_prompt_in_force`.

## Verification

- suite: **492 passed**
- build: sdist + wheel, `twine check` PASSED on both, warning-free
- clean-venv install of the wheel: `helix-chat --demo` produces labels, 99.3% coverage, sealed receipt
  (`fixture:no-model`)
