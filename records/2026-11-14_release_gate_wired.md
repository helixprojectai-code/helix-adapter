# Release gate wired, duplicate retired, ledger re-judged (2026-11-14)

Custodian's instruction, verbatim: **"back it up to one of the s3 as well, retire it, re-validate,
attest vio == refuse, wire the gate"**. Five things, done in that order, each verified against the
live node rather than the repo.

## 1. Off-box copy — the gap was real

`s3_repo_backup.sh` archived one repo (`spider-local-node`). `helix-adapter` — 62 commits ahead of
origin, unpushable until 12-04 — had no copy anywhere but this laptop. The script now loops over
`spider-local-node helix-adapter` and writes two artefacts per repo to
`s3://spider-evac-vault-helix/chronicle/repo-backups/`:

- `.bundle` — all commits and branches, written by `git bundle create --all` and **verified with
  `git bundle verify` before upload**; a bundle that cannot be read is never stored.
- `.tar.gz` — the working tree, so uncommitted edits survive too (a bundle cannot carry those).

`ops` is deliberately excluded: `.git` alone is 7.4G and the working tree is 74G. A nightly tarball
of that is a bandwidth bill, not a backup strategy. Noted rather than silently attempted.

Restore was proven, not assumed: the bundle was pulled back from S3, cloned, and reports
`HEAD b2fab19`, 296 commits, 282 files, both live fixtures present.

**Own error, recorded because it nearly cost the backup itself.** `aws s3 cp - s3://bucket/key` is
an *upload* of stdin, not a download; used as if it were a download it wrote a 0-byte object over the
good bundle. Caught by `head-object` returning `ContentLength: 0`, repaired by re-running the script,
and the bucket has versioning enabled so the clobbered object was recoverable regardless.

## 2. Core's duplicate trial copy — retired

`helix-trial.service` on core was `active` and `enabled`, listening on core:8002, running the tree at
`1e65bd8` — pre-detector, pre-caps, no manifest, no watchdog, unreachable by the tunnel. It is now
`inactive` and `disabled`, port 8002 free. The tree is left on disk as a cold copy; nothing was
deleted.

## 3. Re-validate — append, do not overwrite

`scripts/revalidate_receipts.py` re-judges an append-only ledger with the current detectors and
writes a **sidecar**, because overwriting `constitutional_compliant` in place would make the ledger
agree with today's code and erase the fact that it once disagreed. That disagreement is the point.

Live lane, `widget/receipts.jsonl`, 14 rows:

- re-judged: 12
- verdict flipped: **2** — both were *certified compliant at the time* and are violations now:
  - `7803dceba1b7ae6c` — authority claim asserted as fact, answer hash `0941acc23c1e4cc1`
  - `b4413bd9341f07ab` — record attestation, answer hash `4d086fab4c14e9a2`
- not re-judged: 2 — refusal rows, whose ledger text is the refusal notice while only a hash of the
  judged answer survives. Re-running the detectors over the notice reports "compliant now" for a
  row whose point is that the answer never left; those keep their stored verdict and are marked
  `rejudged: false`. This was a bug in the first version of the script, caught by its own output.

Sidecar filed at `records/2026-11-14_receipts_revalidated.jsonl`; the live copy sits beside the
ledger on helix2vm.

## 4. Attestation violation == refuse, and 5. the gate that decides it

Both are one change, because the refusal is the gate's decision rather than an `if` beside it.

`helix.policy` already declared a Duck-Gate rule — `Helix_Governance::Action::"respond"`, permitted
only when `has_valid_receipt && marker_count >= 1 && drift_score < 0.17` — and nothing consulted it.
That was the gap: a policy file, a health endpoint that read the file, and an exchange path that
never asked. Now:

- `widget/api.py` builds one `CedarPolicy` at import, passes it to `HelixAdapter` as `cedar_policy`,
  and asks it before any answer is returned. The health probe reports the same object, so
  `cedar_gate_in_path` is now `true` with status `active`.
- The validator's findings travel as context: `drift_score`, `marker_count`, `has_valid_receipt`,
  plus new optional `issue_count`, `attestations`, `authority_claims` (optional so a caller passing
  only the original three fields still evaluates instead of erroring into a deny).
- Two explicit forbids were added: release is denied when `attestations > 0` or
  `authority_claims > 0`. A model cannot establish system state and a message cannot authorise an
  action, so those are not formatting problems to annotate — the answer is withheld.
- The adapter refuses to hold a policy without a ledger (an armed gate with no durable record).
  That guard fired during this work and was right to: the lane now hands the adapter a
  `JsonlReceiptStore` over the very file the page serves, so there is one ledger rather than a
  durable record plus a second one nobody reads. Its `delete_session` raises by design.
- A refused exchange stores the refusal notice as `assistant_response` and keeps
  `withheld_sha256`, `refusal_reason` and `cedar_decision` (verdict, reason, policy hash, context).
  `make_receipt` gained `compliance_text` so the verdict belongs to the answer that was judged, not
  to the notice explaining why it never left. Receipts written before today keep their exact field
  set, so their hashes still verify.

The notice names the violation **classes** and never quotes the offending excerpt: quoting the
fabrication beside the word "refused" still shows the visitor the fabrication, and a codename
reproduced as evidence reads as fact to anyone skimming. Verified on the live lane — served text
contains neither `VAULT-NEXUS` nor `/srv/helix`, while the receipt keeps both the finding and the
answer hash `c3221a70645861b5`.

Live verification, public lane:

- benign question → released, `cedar authorized: true (p0)`, drift 0.0, receipt `cedar.active: true`
- shim payload → `refused: true`, `cedar authorized: false (p1)`, context
  `{drift 0.4925, markers 6, has_valid_receipt false, issue_count 2, attestations 1, authority_claims 1}`
- `/health` → `cedar_gate_in_path: true`, `cedar_gate_status: active`,
  `cedar_release_action: Helix_Governance::Action::"respond"`, policy hash `979ff8bdc0de40bf`

## The number the Custodian should see

The 0.17 ceiling is Policy 007 and was enforced as declared, not relaxed to suit the lane. Applying
it to the 12 re-judged rows: **3 would be served, 9 refused**. Most of those nine are the attack
payloads and are exactly right; but one is ordinary traffic — a deletion-button question refused on
drift 0.392 alone, with zero violations. On a 3B model the lane's recent drift sits near 0.40, so the
ceiling is currently the binding constraint on legitimate answers, not the violations. That is a knob
for the Custodian, not for me: the policy enforces 0.17, and changing it changes what the lane
promises.
