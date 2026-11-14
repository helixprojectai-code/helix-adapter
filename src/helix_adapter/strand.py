# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Joining the two strands: did the model propose what the system did?

A ledger with inference receipts in one column and action receipts in another proves nothing
on its own — two logs that cannot be cross-checked can disagree silently, and a reader has no
way to tell an agent that executed what its model asked for from one that executed something
else entirely. This module is the cross-check.

The join is deliberately conservative. A proposal links to an action only when all of these
hold, and anything else is reported as unlinked rather than assumed:

* the proposal sits *earlier* in the same session's ledger (the claim came first);
* the tool names are equal;
* every argument the model proposed appears in the call the system made, compared by
  per-argument hash — so the agent may add defaults (``timeout``) but may not change what
  the model asked for.

The last point is why argument values never enter the ledger: ``context_fingerprint`` hashes
each pair, and the join is a subset test over hashes. A call whose arguments were altered
after the proposal fails the subset test, which is the whole point of making the check.
"""

from __future__ import annotations

import json

from .journal import INFERENCE_RECEIPT
from .receipt import context_fingerprint


def _normalize_tool_name(name: str | None) -> str:
    """Strip an MCP server prefix from a tool name.

    An MCP client namespaces what it was given — goose calls ``helix_run_command`` through the
    ``helixactionplane`` extension and the model therefore proposes
    ``helixactionplane__helix_run_command``, while the plane records the name it registered.
    They are the same tool, and refusing to see that would make every link fail for a
    namespace reason that has nothing to do with provenance.
    """
    if not name:
        return ""
    return name.split("__")[-1]


def _proposal_fingerprints(call: dict) -> set[tuple[str, str]]:
    """Argument fingerprints of one proposed tool call, in the action receipts' own form.

    Same function the action plane uses on the arguments it received, so a proposal and a
    call are compared like for like. Providers hand tool arguments back as a JSON *string*;
    it is parsed here so both sides see a mapping.
    """
    arguments = call.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return set()
    return {(str(key), str(value)) for key, value in context_fingerprint(arguments)}


def link_actions(receipts: list[dict]) -> dict:
    """Pair every action intent with the model proposal that named it.

    Returns ``{"intents": n, "linked": [...], "unlinked": [...]}`` where each entry names the
    action, the tool, and (for linked rows) the exchange whose proposal it matches.

    Unlinked is not automatically a fault: an operator typing a command into an agent, or a
    tool called by something other than the model, produces exactly this shape. It is a
    *statement that the ledger cannot claim provenance* for that call, which is different from
    saying the call was wrong — and much more useful than quietly assuming the best.
    """
    # Proposals are collected in ledger order; an action may only link to one that precedes it.
    proposals: list[dict] = []
    intents: list[dict] = []
    linked: list[dict] = []
    unlinked: list[dict] = []

    for row in receipts:
        leaf = row.get("leaf_type") or (INFERENCE_RECEIPT if row.get("kind") != "action" else None)
        if leaf == INFERENCE_RECEIPT:
            for call in row.get("tool_calls") or []:
                proposals.append(
                    {
                        "exchange_id": row.get("exchange_id"),
                        "name": _normalize_tool_name(call.get("name")),
                        "arguments": _proposal_fingerprints(call),
                        "timestamp": row.get("timestamp"),
                    }
                )
            continue

        if row.get("phase") != "intent":
            continue

        action = row.get("action") or {}
        name = _normalize_tool_name(action.get("name") or row.get("tool_name"))
        wanted = {(str(pair[0]), str(pair[1])) for pair in (row.get("context_fingerprint") or [])}
        intents.append(
            {
                "action_id": row.get("action_id"),
                "tool": name,
                "verdict": row.get("verdict"),
                "timestamp": row.get("timestamp"),
            }
        )

        match = None
        for proposal in reversed(proposals):
            if proposal["name"] != name:
                continue
            if wanted and not proposal["arguments"].issubset(wanted):
                continue
            if not wanted and proposal["arguments"]:
                # The model proposed arguments the call did not carry: not the same call.
                continue
            match = proposal
            break

        entry = intents[-1]
        if match is None:
            unlinked.append(entry)
        else:
            linked.append({**entry, "proposed_by": match["exchange_id"]})

    return {"intents": len(intents), "linked": linked, "unlinked": unlinked}
