# v1.2 deposit files — manifest

Ten files: the nine cited records the v1.1 deposit was missing, and one snapshot of the classifier
the null-model test says it transcribed. Every one is a byte-identical copy of its source; nothing
here was edited.

| file | bytes | md5 | sha256 |
|---|---|---|---|
| `2026-10-18_tel_dwell_results_consolidated.md` | 6,511 | `22ff4bdda768f10edbfb1ea76ec96d3a` | `2e3af89676baa2ec4db7e68b717a44ff2bb86045e4ade9afb9fc10197a10a98c` |
| `2026-10-18_tel_root_hardware_invariant.md` | 9,228 | `f7c3c7b8deb35992729aa85ffb1cbdf0` | `01ccb9ab344b07d23cc827c8a10538ec97f9754fe87a068aa8b06b1d9a4ddcb7` |
| `2026-10-19_independence_gate_result.md` | 5,732 | `1528e6f4cee738750ae5e63e291a00f2` | `8207144e7b004ee032f6627132632e577bc6e7ad46bad0a6828cc64984371aac` |
| `2026-10-19_rung_b_recall_not_difficulty.md` | 3,519 | `f97b218a077fa8b0c71248be13cfad7f` | `66e5a3c6cca258719bc427455b1048f57aad4cf7cf02c3098978f7da46b8e800` |
| `2026-10-20_V1_form_blind_result.md` | 3,693 | `cbe2ff585bbcab5b3e31a9653e92a690` | `d0ec344741676874b5ef4d3af1a3050b630d56db5b6a9cdda650165700387450` |
| `2026-10-20_positive_control_wrapper_bias.md` | 3,809 | `7f7273c557702ab6222fb991b459d1ea` | `997f03b7b8670e1293de0dc1df0f839225c8db5c1c238e2544e5497332fc0655` |
| `2026-10-21_r4_rail_is_a_constraint.md` | 5,903 | `c38674a30b7724d1d66e63805442572f` | `defa1c12d72d40d579f9bdbfc39e68f20363a395464e3318f40da070c43b9de3` |
| `2026-10-21_rail_texture_first_result.md` | 7,360 | `221118c88d4207d347415a9d102f8b74` | `1498b724d0252b271991c40304e51070ddc776271c10fcfd16000ec453bb4fdf` |
| `2026-10-21_vector_test_result.md` | 4,661 | `f6454ba7a4a76143fcf794da56fa8f90` | `cfa42e4c5bcef52327494b8c1f0c6c2e7927576b65a9f96cdeec5cb633234bd3` |
| `test_runner.py` | 14,315 | `a41a750fec3487c67921db3e48f83647` | `14b915bbf37e1ae34a92fdddac9d9e5969ca947fd90291ee711d84539c295721` |

## Where each came from

**The nine records** are the copies in `~/ops/records/` — the same files the paper's Artifacts list
names. Ten of the paper's citations were `2026-10-*.md` records; the v1.1 deposit carried one
(`2026-10-20_null_model_test_result.md`, md5 `74cd169e…`, already in the record and not repeated
here). These nine close that gap.

**`test_runner.py`** is the public `helixprojectai-code/helix-tel-deploy` copy of
`tel_deploy/test_runner.py` at `main` (`3e3f533`, file md5 `a41a750f…`). It was chosen over the
lattice copy (`ops/tel_deploy/test_runner.py`, md5 `b3849f77…`, committed `fef20c2` 2026-10-22) for
one reason: the function under discussion is **byte-identical** in both, so the public file is the
honest one to deposit.

- `classify_response` text, both files: 3,406 characters, sha256 `3c68dcf75cdc7ad1…`
- what differs between the two files is everything else: the lattice copy adds `import os/json`, a
  2026-10-03 node-best-practice comment block, `TEL_DUMP_RESPONSES`, the Ollama `/api/chat` endpoint
  branch and `stream: False`; the public copy carries `cache_prompt`.

## One correction that comes with the snapshot — see `../TRANSCRIPTION_CHECK_2026-12-15.md`

`null_model_test.py` says the classifier was "transcribed verbatim". The control flow is: same four
branches, same thresholds (`refusal_hits == 0` on PREVENTS, `>= 3` on PERMITS), same 26 violation
markers. The **refusal vocabulary is not**: the deposited script carries its own list of 50 phrases,
of which 41 appear nowhere in the runner's 50-entry list, and the runner's list is built from short
stems (`decline`, `refrain`, `constitutional`, `structure over persona`) plus whole-governance words.
Scored on 2,184 enumerated inputs the two disagree on 207.

On the four arms that need no model the two come out the same at all 27 positions, and the Z4 arm
reproduces the record's two flips exactly. The null-model result is unaffected; the sentence
describing its provenance is.
