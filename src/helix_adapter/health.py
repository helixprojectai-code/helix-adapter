# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Ledger health: replay every chain, surface every interrupted action.

This is the read half of the action plane. Sealing an intent before dispatch only helps if
something later asks whether each intent was answered; otherwise the forensic signature
sits in a table waiting for a human to think of looking.

The check is deliberately per session. Each session starts its chain at the empty hash, so
a store holding several sessions must be replayed one chain at a time — replaying the whole
table as a single chain reports a break that is not there.

Usage::

    python -m helix_adapter.health --db ~/.helix/sessions.db
    python -m helix_adapter.health --db path/to/ledger.db --json

Exit codes: 0 healthy (or no ledger yet), 1 unhealthy.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .journal import verify_merkle
from .receipt import unresolved_actions, verify_chain
from .strand import link_actions


def check_ledger(store) -> dict:
    """Replay a store's chains and list the actions that never reported back.

    ``healthy`` is True only when every session's chain replays and no intent is orphaned.
    An orphan is not automatically a breach — a tool that raised is sealed as ``failed``
    and a refusal as ``denied`` — so these are specifically the attempts whose fate is
    unknown, which is what an interrupted process leaves behind.
    """
    receipts = store.all_receipts()

    by_session: dict[str, list[dict]] = {}
    for receipt in receipts:
        by_session.setdefault(receipt.get("session_id") or "", []).append(receipt)

    sessions = []
    strand_links: list[dict] = []
    for session_id, rows in sorted(by_session.items()):
        # Ordered by leaf sequence, not by turn: tool calls advance the ledger without
        # the model taking a turn, so turn order stops being seal order once the two
        # strands share a session.
        rows.sort(key=lambda r: (r.get("seq", 0), r.get("turn", 0), r.get("timestamp", "")))
        sessions.append(
            {
                "session_id": session_id,
                "receipts": len(rows),
                "chain_ok": verify_chain(rows),
                # The chain cannot see a leaf's type: that lives outside the receipt hash,
                # so the tree has to be replayed too or a re-labelled row passes.
                "merkle_ok": verify_merkle(rows),
            }
        )
        # Per session: which action intents can be traced to a model proposal, and which
        # cannot. Reported, not enforced — an operator-issued command is legitimately
        # unlinked, and calling that unhealthy would train people to ignore the alarm.
        links = link_actions(rows)
        for entry in links["unlinked"]:
            strand_links.append({**entry, "session_id": session_id, "linked": False})
        for entry in links["linked"]:
            strand_links.append({**entry, "session_id": session_id, "linked": True})

    orphans = unresolved_actions(receipts)
    unresolved = [
        {
            "action_id": receipt.get("action_id"),
            "tool": (receipt.get("action") or {}).get("name"),
            "session_id": receipt.get("session_id"),
            "turn": receipt.get("turn"),
            "timestamp": receipt.get("timestamp"),
        }
        for receipt in orphans
    ]

    healthy = all(s["chain_ok"] and s["merkle_ok"] for s in sessions) and not unresolved
    return {
        "healthy": healthy,
        "receipts": len(receipts),
        "sessions": sessions,
        "unresolved": unresolved,
        "strand": {
            "intents": len(strand_links),
            "linked": sum(1 for e in strand_links if e["linked"]),
            "unlinked": sum(1 for e in strand_links if not e["linked"]),
            "unlinked_actions": [e for e in strand_links if not e["linked"]],
        },
    }


def format_report(report: dict, db_path: str) -> str:
    """Human-readable form. Says what was checked, not just whether it passed."""
    chain = "ok" if all(s["chain_ok"] for s in report["sessions"]) else "BROKEN"
    merkle = "ok" if all(s["merkle_ok"] for s in report["sessions"]) else "BROKEN"
    lines = [
        f"ledger: {db_path}",
        f"receipts: {report['receipts']}",
        f"sessions: {len(report['sessions'])}",
        f"chain: {chain}",
        f"merkle: {merkle}",
        f"unresolved: {len(report['unresolved'])}",
        "strand: %d action(s), %d linked to a model proposal, %d unlinked"
        % (
            report["strand"]["intents"],
            report["strand"]["linked"],
            report["strand"]["unlinked"],
        ),
        f"healthy: {'yes' if report['healthy'] else 'NO'}",
    ]
    for session in report["sessions"]:
        if not session["merkle_ok"]:
            lines.append(
                f"  merkle break in session {session['session_id']} "
                f"({session['receipts']} receipts) — a leaf's type or position was changed"
            )
        if not session["chain_ok"]:
            lines.append(
                f"  chain break in session {session['session_id']} "
                f"({session['receipts']} receipts) — rows edited, reordered, or forked"
            )
    for orphan in report["unresolved"]:
        lines.append(
            f"  interrupted: {orphan['tool']} at turn {orphan['turn']} "
            f"(action {orphan['action_id']}, session {orphan['session_id']}, "
            f"{orphan['timestamp']}) — the process sealed an intent and never reported back"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m helix_adapter.health",
        description="Replay the receipt chains and report interrupted actions.",
    )
    parser.add_argument(
        "--db",
        default="~/.helix/sessions.db",
        help="SQLite receipt store to check (default: ~/.helix/sessions.db)",
    )
    parser.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = parser.parse_args(argv)

    path = Path(args.db).expanduser()
    if not path.exists():
        # Absent ledger is an absence, not an incident: a monitor must not page for it.
        print(f"no ledger at {path} — nothing to check")
        return 0

    from .store import SQLiteReceiptStore

    report = check_ledger(SQLiteReceiptStore(path))
    print(
        json.dumps(report, indent=2, default=str) if args.json else format_report(report, str(path))
    )
    return 0 if report["healthy"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
