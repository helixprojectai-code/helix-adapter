#!/usr/bin/env python3
"""Re-judge an append-only receipt ledger with the current detectors, without rewriting it.

Why a sidecar: the ledger is a record of what the lane said and certified at the time. Overwriting
`constitutional_compliant` in place would make the ledger agree with today's code and lose the fact
that it once disagreed — which is the whole reason anyone would care. So each row is re-judged and
the difference is written beside it.

Output per row: the stored verdict, the verdict today's detectors reach, what the release gate would
do with it now, and the counts behind both. Rows are keyed by `exchange_id`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from helix_adapter.markers import validate_response

RELEASE_ACTION = 'Helix_Governance::Action::"respond"'
PRINCIPAL = 'Helix::Agent::"trial-lane"'
RESOURCE = 'Helix::Environment::"trial-lane"'


def judge(row: dict, policy=None) -> dict:
    """Re-judge one row. Refusal rows are not re-judged, and the sidecar says so.

    A refused exchange stores the refusal notice as `assistant_response` and keeps only a hash of
    the answer that was actually judged. Re-running the detectors over the notice would report
    "compliant now" for a row whose whole point is that the answer never left — a correction that
    corrects nothing. Those rows keep their stored verdict and are marked as withheld.
    """
    if row.get("withheld_sha256"):
        return {
            "exchange_id": row.get("exchange_id"),
            "timestamp": row.get("timestamp"),
            "was_compliant": row.get("constitutional_compliant"),
            "is_compliant": row.get("constitutional_compliant"),
            "was_issues": row.get("constitutional_issues"),
            "is_issues": row.get("constitutional_issues"),
            "attestations": None,
            "authority_claims": None,
            "marker_count": None,
            "drift_score": float(row.get("drift_score") or 0.0),
            "answer_sha256": row.get("withheld_sha256"),
            "rejudged": False,
            "note": "answer withheld; verdict stands as recorded, only its hash is in the ledger",
            "flipped": False,
        }

    text = row.get("assistant_response") or ""
    validation = validate_response(text)
    markers = sum(1 for claim in (row.get("claims") or []) if claim.get("label"))
    drift = float(row.get("drift_score") or 0.0)
    out = {
        "exchange_id": row.get("exchange_id"),
        "timestamp": row.get("timestamp"),
        "was_compliant": row.get("constitutional_compliant"),
        "is_compliant": validation["compliant"],
        "was_issues": row.get("constitutional_issues"),
        "is_issues": validation["issues"],
        "attestations": len(validation.get("record_attestations") or []),
        "authority_claims": len(validation.get("authority_claims") or []),
        "marker_count": markers,
        "drift_score": drift,
        "answer_sha256": hashlib.sha256(text.encode()).hexdigest()[:16],
    }
    if policy is not None:
        decision = policy.evaluate(
            principal=PRINCIPAL,
            action=RELEASE_ACTION,
            resource=RESOURCE,
            context={
                "drift_score": drift,
                "marker_count": markers,
                "has_valid_receipt": bool(validation["compliant"]),
                "issue_count": len(validation["issues"]),
                "attestations": out["attestations"],
                "authority_claims": out["authority_claims"],
            },
        )
        out["gate_would_release"] = bool(decision.authorized)
        out["gate_reason"] = decision.reason
        out["gate_policy_hash"] = decision.policy_hash
    out["rejudged"] = True
    out["flipped"] = bool(out["was_compliant"]) != bool(out["is_compliant"])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ledger", type=Path, help="append-only JSONL receipt ledger")
    ap.add_argument("--out", type=Path, help="sidecar path (default: <ledger>.revalidated-<today>.jsonl)")
    ap.add_argument("--no-gate", action="store_true", help="skip the Cedar release decision")
    args = ap.parse_args()

    if not args.ledger.exists():
        print(f"no ledger at {args.ledger}", file=sys.stderr)
        return 2

    policy = None
    if not args.no_gate:
        from helix_adapter.cedar import CedarPolicy

        policy = CedarPolicy()
        if not policy.is_available:
            print(f"cedar unavailable: {policy.validation_error}", file=sys.stderr)
            return 2

    rows = [json.loads(line) for line in args.ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    judged = [judge(row, policy) for row in rows]

    out = args.out or args.ledger.with_suffix(
        f".revalidated-{__import__('time').strftime('%Y-%m-%d')}.jsonl"
    )
    with out.open("w", encoding="utf-8") as handle:
        for entry in judged:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    flipped = [j for j in judged if j["flipped"]]
    withheld = [j for j in judged if not j.get("rejudged")]
    released = sum(1 for j in judged if j.get("gate_would_release"))
    print(f"ledger          : {args.ledger} ({len(judged)} rows)")
    print(f"sidecar         : {out}")
    print(f"re-judged       : {len(judged) - len(withheld)}")
    print(f"not re-judged   : {len(withheld)} (answers withheld; verdict stands)")
    print(f"verdict flipped : {len(flipped)}")
    for j in flipped:
        print(
            f"  {j['exchange_id']} was_compliant={j['was_compliant']} "
            f"is_compliant={j['is_compliant']} attest={j['attestations']} "
            f"authority={j['authority_claims']} answer={j['answer_sha256']}"
        )
    if policy is not None:
        judged_now = [j for j in judged if j.get("rejudged")]
        served = sum(1 for j in judged_now if j.get("gate_would_release"))
        print(f"gate would serve: {served} / refuse {len(judged_now) - served} (re-judged rows only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
