# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Demo mode: first success with no API key, no network and no model.

WHY THIS EXISTS

Before this module the shortest path to seeing helix-adapter work was: install Python 3.12, install
the package, obtain an API key from a provider you may not have an account with, run `helix-setup`,
paste the key, then run `helix-chat`. Every step after `pip install` was a wall, and the last one
costs money. The package's whole claim is that it makes an answer *inspectable*; a barrier that
stops
everyone before the first answer makes that claim unobservable.

So: a canned fixture stands in for the model, the real adapter wraps it, and the labels, the
coverage
figure and the sealed receipt are produced by exactly the same code path a live call would use. What
this demonstrates is the instrument, not an answer.

THE ONE RULE — THE FIXTURE MUST ANNOUNCE ITSELF

A demo that pretends to be a model is a lie told by the thing whose product is provenance. So the
fixture's name is `fixture:no-model`, it travels into the receipt's `model` field, and the banner
says
in plain words that the reply is canned. Anyone reading a demo receipt can see what produced it. If
that discipline ever feels like clutter, the module has been misunderstood.

Usage:
    helix-chat --demo
    python -m helix_adapter.demo
"""

from __future__ import annotations

from .adapter import HelixAdapter
from .drift import describe_coverage
from .prompt import LANE_SYSTEM_PROMPT

MODEL_NAME = "fixture:no-model"

BANNER = """\
  ⚕ Helix adapter — DEMO MODE

  No API key is used and nothing leaves this machine.
  The "model" is a CANNED FIXTURE ({model}), not a live model.
  What you are seeing is the adapter: epistemic labels, the unlabelled fraction,
  and a sealed receipt — the same code path a live call goes through.
"""

# Three exchanges that exercise different parts of the instrument: one answer that mixes evidence
# with inference, one that should be mostly uncertainty, one that contradicts itself.
FIXTURES = [
    (
        "what is the boiling point of water at altitude",
        "[FACT] Water boils at 100 °C at one atmosphere. "
        "[REASONED] At 1,500 m ambient pressure is roughly 84 kPa, and the saturation temperature "
        "at "
        "that pressure is about 95 °C, so the boiling point falls by roughly 5 °C per 1,500 m. "
        "[CONCLUSION] Expect about 95 °C at 1,500 m, not 100 °C.",
    ),
    (
        "will this treatment work for me",
        "[UNCERTAIN] I cannot tell you whether a specific treatment will work for a specific "
        "person; "
        "that depends on clinical findings I do not have. "
        "[HYPOTHESIS] Published trial results suggest a benefit on average, which is not the same "
        "as a "
        "prediction for one patient. "
        "[CONCLUSION] This needs a clinician who can see your case.",
    ),
    (
        "how many people live in the city",
        "[FACT] The figure given in one source is 2.1 million. "
        "[HYPOTHESIS] A second source suggests 2.6 million, which would be a 24% difference. "
        "[UNCERTAIN] Two conflicting counts are present and I have not established which is "
        "current. "
        "[CONCLUSION] Do not rely on either figure until the boundary and the year are stated.",
    ),
]

DEFAULT = (
    "[UNCERTAIN] This is demo mode, so there is no model to answer your question. "
    "[CONCLUSION] Ask one of the three canned questions, or exit and run a real session with a key."
)


def fixture_model(_messages):
    """A model_fn that returns a canned reply chosen by keyword. Never calls anything."""
    text = " ".join(str(m.get("content", "")) for m in _messages if isinstance(m, dict)).lower()
    for needle, reply in FIXTURES:
        if needle in text:
            return reply
    return DEFAULT


def build_demo_adapter() -> HelixAdapter:
    """The real adapter, wrapping the fixture. Nothing here is a shortcut through the pipeline."""
    return HelixAdapter(model_fn=fixture_model, model_name=MODEL_NAME)


DEMO_SYSTEM_PROMPT_NAME = "lane instruction v1.3"


DEMO_RECEIPT_FIELDS = (
    "exchange_id",
    "timestamp",
    "model",
    "drift_score",
    "drift_method",
    "temperature",
    "cedar",
    "constitutional_compliant",
    "constitutional_issues",
    "hash",
)


def abridged_receipt(receipt: dict) -> dict:
    """The receipt as a VALID json document, with long VALUES shortened.

    The excerpt used to be `json.dumps(receipt)[:1200]` — a character slice, so it ended mid-string
    and did not parse, and because the served prompt is a long string early in the record, the
    visible part was dominated by that one value. Abridge values, never the document: a reader who
    copies this gets something a parser accepts, and the field that matters most (what the model was
    actually handed) is represented by its length rather than swallowing the page.
    """
    out: dict = {}
    for key in DEMO_RECEIPT_FIELDS:
        if key not in receipt:
            continue
        value = receipt[key]
        if isinstance(value, str) and len(value) > 32:
            value = value[:32] + "… (truncated)"
        out[key] = value
    served = receipt.get("constitutional_prompt")
    if isinstance(served, str):
        out["constitutional_prompt"] = (
            f"<{len(served)} chars — the text served as the system message; "
            f"not printed in the demo>"
        )
    out["_omitted_fields"] = sorted(k for k in receipt if k not in out)
    return out


def run_demo() -> int:
    import json

    adapter = build_demo_adapter()
    print(BANNER.format(model=MODEL_NAME))

    for i, (question, _reply) in enumerate(FIXTURES, 1):
        result = adapter.chat(question, system_prompt=LANE_SYSTEM_PROMPT)
        labels = {}
        for c in result.claims:
            labels[c["label"]] = labels.get(c["label"], 0) + 1
        summary = (
            " · ".join(f"{k} ×{v}" for k, v in sorted(labels.items())) or "no markers detected"
        )
        print(f"  ── {i}. {question}")
        print(f"     {result.response.strip()}")
        print(f"     labels: {summary}")
        print(
            f"     {describe_coverage(result.drift)}"
            f"   receipt: {result.receipt.get('hash', '?')[:16]}…"
        )
        print()

    last = adapter.history[-1] if adapter.history else {}
    print("  ── the sealed receipt behind the last answer")
    print(json.dumps(abridged_receipt(last.get("receipt", last)), indent=2))
    print()
    print(f"  model recorded in the receipt: {MODEL_NAME}   ← a fixture, not a model")
    print("  next: helix-setup, then helix-chat, to run the same pipeline against a real backend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_demo())
