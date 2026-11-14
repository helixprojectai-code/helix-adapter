#!/usr/bin/env python3
# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Monthly rotation drill: prove the seal still tracks the rules, against the deployed build.

The unit test seals under A, rotates to B and checks the ledger. That test cannot catch the thing
most likely to rot, because it re-derives both hashes from the same code: if the hashing function
itself changes, A and B both move together and the test stays green while every receipt sealed last
month now names a policy identity that no build can reproduce.

So the drill compares two different vintages:

* the **live ledger's** newest `policy_hash` — sealed by whatever code was running at the time;
* a **fresh load** of the deployed policy — hashed by the code running now.

If they disagree, the identity of the rules changed underneath the record, and the receipts from
before the change can no longer be tied to a policy anyone can reload. That is the failure this
exists to catch, and it is invisible to the suite.

It then does the full rotation on a scratch ledger — allowed under A, denied under B, old rows still
replaying — so the semantic half is proven against the deployed build too, not just in CI.

Silence when it holds. A compact report and exit 1 when it does not.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

REPORT: list[str] = []


def fail(summary: str, *detail: str) -> None:
    REPORT.append(summary)
    REPORT.extend(detail)


def main() -> int:
    from helix_adapter.adapter import HelixAdapter
    from helix_adapter.cedar.policy import DEFAULT_POLICY_DIR, CedarPolicy
    from helix_adapter.health import check_ledger
    from helix_adapter.receipt import verify_chain
    from helix_adapter.session import HelixSession
    from helix_adapter.store import SQLiteReceiptStore

    live_ledger = os.path.expanduser(os.environ.get("HELIX_LEDGER_DB") or "~/.helix/ledger.db")
    policy_file = DEFAULT_POLICY_DIR / "helix-tools.cedar"
    schema_file = DEFAULT_POLICY_DIR / "helix-tools.schema"

    for path in (policy_file, schema_file, Path(live_ledger)):
        if not path.exists():
            fail(
                "DRILL DID NOT RUN — missing input",
                f"  {path} does not exist; nothing was verified this month",
            )
            return report()

    live = CedarPolicy(policy_file=policy_file, schema_file=schema_file, strict=True)
    if not live.is_available:
        fail(
            "POLICY DOES NOT LOAD — the rules on this host are not the rules being enforced",
            f"  {live._validation_error}",
        )
        return report()

    # --- 1. the identity of the rules has not moved underneath the record ------ #
    store = SQLiteReceiptStore(live_ledger)
    sealed_hashes = set()
    for session_id in store.list_sessions():
        sealed_hashes.update(
            row.get("policy_hash")
            for row in store.get_session(session_id)
            if row.get("policy_hash")
        )

    if not sealed_hashes:
        fail(
            "DRILL DID NOT RUN — the live ledger has no sealed policy hash",
            f"  {live_ledger} carries nothing to compare against; absence is not agreement",
        )
        return report()

    if live.policy_hash not in sealed_hashes:
        fail(
            "POLICY IDENTITY MOVED — old receipts can no longer be reconstructed",
            f"  fresh load of {policy_file.name} hashes to {live.policy_hash}",
            f"  the ledger's sealed hashes are {', '.join(sorted(sealed_hashes))}",
            "  either the rules changed without a rotation, or the hashing changed — both make the",
            "  old rows unattributable. Rotate deliberately, or restore the hasher.",
        )

    # --- 2. rotation on a scratch ledger, against this build ------------------- #
    rotated_dir = Path(tempfile.mkdtemp(prefix="rotation-drill-"))
    scratch = Path(tempfile.mkdtemp(prefix="rotation-ledger-"))
    try:
        for name in (policy_file.name, schema_file.name):
            shutil.copy(DEFAULT_POLICY_DIR / name, rotated_dir / name)
        text = (rotated_dir / policy_file.name).read_text()
        (rotated_dir / policy_file.name).write_text(text + """
// Drill: appended at run time to force a semantic rotation.
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when { context.command == "echo" || context.command like "echo *" };
""")
        rotated = CedarPolicy(
            policy_file=rotated_dir / policy_file.name,
            schema_file=rotated_dir / schema_file.name,
            strict=True,
        )
        if not rotated.is_available:
            fail(
                "DRILL COULD NOT ROTATE — the appended forbid did not validate",
                f"  {rotated._validation_error}",
            )
            return report()

        if rotated.policy_hash == live.policy_hash:
            fail(
                "HASH IS DECORATIVE — a semantic change left the policy identity untouched",
                f"  both load as {live.policy_hash}; every receipt would name a policy",
                "  that decided nothing distinguishable from any other",
            )
            return report()

        scratch_store = SQLiteReceiptStore(str(scratch / "drill.db"))
        session = HelixSession.attach("rotation_drill", scratch_store, model_name="drill")

        def seal(policy, ran: list[str]) -> None:
            def echo(command: str, timeout: int = 30) -> str:
                ran.append(command)
                return command + "\n"

            adapter = HelixAdapter(
                model_fn=lambda messages: "",
                model_name="drill",
                session=session,
                cedar_policy=policy,
            )
            adapter.register_tool(
                "helix_run_command", context_fn=lambda kw: {"command": kw["command"]}
            )(echo)
            adapter.get_tool("helix_run_command")(command="echo drill", timeout=30)

        ran_before: list[str] = []
        seal(live, ran_before)
        ran_after: list[str] = []
        try:
            seal(rotated, ran_after)
        except Exception:  # noqa: BLE001 - the denial is the expected outcome
            pass

        rows = scratch_store.get_session("rotation_drill")
        verdicts = [row.get("verdict") for row in rows]
        hashes = [row.get("policy_hash") for row in rows]

        if ran_after:
            fail(
                "ROTATION DID NOT BITE — the appended forbid ran anyway",
                f"  commands executed under the rotated policy: {ran_after}",
            )
        elif verdicts != ["proposed", "executed", "proposed", "denied"]:
            fail(
                "ROTATION SHAPE WRONG — expected proposed/executed/proposed/denied", f"  {verdicts}"
            )
        elif hashes[:2] != [live.policy_hash] * 2 or hashes[2:] != [rotated.policy_hash] * 2:
            fail(
                "ROTATION NOT VISIBLE — the sealed hashes did not follow the policy in force",
                f"  sealed {hashes}",
                f"  policies A={live.policy_hash} B={rotated.policy_hash}",
            )
        elif verify_chain(rows) is not True:
            fail(
                "REPLAY BROKE ACROSS ROTATION — rows sealed under the old policy no longer verify",
                "  whoever edits the policy could retire a rule and the record with it",
            )
        elif check_ledger(scratch_store)["healthy"] is not True:
            fail("DRILL LEDGER UNHEALTHY — the rotation ledger failed its own health check")
    finally:
        shutil.rmtree(rotated_dir, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)

    return report()


def report() -> int:
    if not REPORT:
        return 0  # silence: the seal still tracks the rules
    print("HELIX ROTATION DRILL FAILED")
    for line in REPORT:
        print(line)
    return 1


if __name__ == "__main__":
    sys.exit(main())
