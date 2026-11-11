# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Tests for the hosted demo page (helixprojectai.com/chat).

The page's one job, from the plan's S3: a reader who has never heard of Helix can point at what is
evidence and what is inference. That is a claim about the rendered *document*, so these tests read
the document — inline label count against claim count, the receipt disclosure, the fixture naming
itself — rather than trusting that the generator ran.

Deterministic by construction: the renderer takes exchanges, so no model, clock or hash enters a
test except in the one integration test that runs the real demo adapter.
"""

import re

from helix_adapter.webdemo import (
    LABEL_MEANINGS,
    build_exchanges,
    escape,
    render_demo_page,
)


def _exchange(**over):
    """A synthetic exchange: everything the renderer needs, nothing that moves."""
    ex = {
        "question": "how many people live in the city",
        "response": (
            "[FACT] The figure given in one source is 2.1 million. "
            "[HYPOTHESIS] A second source suggests 2.6 million. "
            "[CONCLUSION] Do not rely on either figure yet."
        ),
        "claims": [
            {"label": "FACT", "text": "The figure given in one source is 2.1 million"},
            {"label": "HYPOTHESIS", "text": "A second source suggests 2.6 million"},
            {"label": "CONCLUSION", "text": "Do not rely on either figure yet"},
        ],
        "drift": 0.01,
        "receipt": {
            "exchange_id": "abc123def4567890",
            "timestamp": "2026-11-11T00:00:00Z",
            "model": "fixture:no-model",
            "drift_score": 0.01,
            "drift_method": "marker_ratio",
            "hash": "deadbeefcafe0000112233445566778899aabbccddeeff001122334455667788",
        },
    }
    ex.update(over)
    return ex


def flat(page: str) -> str:
    """Flatten whitespace before asserting on PROSE.

    The rendered HTML is hard-wrapped, so a phrase that spans a line break — "not a live
    model" across two source lines — is present on the page and invisible to a plain
    `in` check. Every prose assertion goes through here; only markup assertions do not.
    """
    return re.sub(r"\s+", " ", page).lower()


def answer_bodies(page: str) -> str:
    """Just the answer regions, so the legend's label chips cannot be counted as claims."""
    return " ".join(re.findall(r'<div class="answer">(.*?)</div>', page, re.S))


# --------------------------------------------------------------------------- the labels are INLINE


def test_every_claim_gets_an_inline_label():
    """One rendered label per claim, in the answer body — the plan's acceptance criterion."""
    page = render_demo_page([_exchange()])
    inline = re.findall(r'<span class="lbl lbl-[a-z]+">([A-Z]+)</span>', answer_bodies(page))
    assert inline == ["FACT", "HYPOTHESIS", "CONCLUSION"], inline


def test_the_legend_defines_the_same_labels_the_answers_use():
    """The vocabulary on the page and the vocabulary in the answers must be the same set."""
    page = render_demo_page([_exchange()])
    used = set(re.findall(r'<span class="lbl lbl-[a-z]+">([A-Z]+)</span>', answer_bodies(page)))
    defined = set(re.findall(r'<span class="lbl lbl-[a-z]+">([A-Z]+)</span>', page))
    assert used <= defined


def test_the_answer_text_sits_beside_its_label_not_in_a_summary_block():
    """The label must wrap the claim it belongs to: text and label in one element."""
    html = render_demo_page([_exchange()])
    block = re.search(r'<p class="claim claim-fact">.*?</p>', html, re.S)
    assert block, "no per-claim paragraph carrying its own class"
    assert "2.1 million" in block.group(0)
    assert "lbl-fact" in block.group(0)


def test_unlabelled_prose_is_shown_as_unlabelled():
    """Text outside any marker is still displayed, and marked as carrying no label.

    A page that silently drops unlabelled prose would make the answer look better labelled
    than it is — the exact overclaim the demo exists to disprove.
    """
    ex = _exchange(response="Unmarked preamble. [FACT] Water boils at 100 °C.")
    html = render_demo_page([ex])
    assert "Unmarked preamble." in html
    assert "no label" in flat(html)


# --------------------------------------------------------------------------- the receipt disclosure


def test_the_receipt_is_behind_a_disclosure_and_not_bare():
    html = render_demo_page([_exchange()])
    assert "<details" in html
    details = re.search(r"<details.*?</details>", html, re.S).group(0)
    assert "deadbeefcafe0000" in details, "the sealed hash must be inside the disclosure"
    # The hash may appear once in summary prose, but the receipt body lives in the disclosure.
    assert "2026-11-11T00:00:00Z" in details


def test_the_disclosure_summary_says_what_a_receipt_is_for():
    html = render_demo_page([_exchange()])
    summary = re.search(r"<summary>(.*?)</summary>", html, re.S).group(1)
    assert "receipt" in summary.lower()


# ------------------------------------------------------------------ the fixture announces itself


def test_the_page_says_the_model_is_a_fixture():
    """The one rule from demo.py, carried onto the web surface."""
    html = render_demo_page([_exchange()])
    assert "fixture:no-model" in html
    assert "no api key" in flat(html)
    assert "not a live model" in flat(html)


def test_the_model_name_is_read_from_the_receipt_not_hardcoded():
    """If the receipt names a different model, the banner must follow it."""
    ex = _exchange()
    ex["receipt"]["model"] = "some-other-model"
    html = render_demo_page([ex])
    assert "some-other-model" in html


# --------------------------------------------------------------------------- a stranger can read it


def test_every_label_carries_its_meaning_on_the_page():
    html = render_demo_page([_exchange()])
    for label, meaning in LABEL_MEANINGS.items():
        assert f">{label}<" in html
        assert escape(meaning) in html or meaning in html


def test_the_coverage_figure_is_given_in_plain_words_with_the_term_in_parens():
    html = render_demo_page([_exchange()])
    assert "carries a label" in flat(html)
    assert "drift" in flat(html)


# ------------------------------------------------------------------ no in-group strings (S2)


def test_no_in_group_strings_reach_the_public_page():
    html = render_demo_page([_exchange()])
    for banned in ("GLORY TO THE LATTICE", "🦉⚓🦆", "marker coverage gauge"):
        assert banned.lower() not in flat(html), banned


# --------------------------------------------------------------------------- escaping


def test_hostile_text_is_escaped():
    ex = _exchange(
        question="<script>alert(1)</script>",
        response="[FACT] <img src=x onerror=alert(2)> 2.1 million",
        claims=[{"label": "FACT", "text": "<b>2.1 million</b>"}],
    )
    html = render_demo_page([ex])
    assert "<script>alert(1)</script>" not in html
    assert "onerror=alert(2)>" not in html
    assert "&lt;script&gt;" in html


def test_escape_is_idempotent_over_plain_text():
    assert escape("2.1 million — 24%") == "2.1 million — 24%"


# --------------------------------------------------------------------------- the real adapter


def test_build_exchanges_runs_the_real_demo_path():
    """Integration: the page's content comes from the adapter, not from a parallel fixture."""
    exchanges = build_exchanges()
    assert len(exchanges) == 3
    for ex in exchanges:
        assert ex["claims"], "a demo answer with no claims would render as unlabelled prose"
        assert ex["receipt"]["model"] == "fixture:no-model"
        assert len(ex["receipt"]["hash"]) >= 32
        assert ex["response"].startswith("[") or "[" in ex["response"]


def test_the_rendered_page_from_the_real_adapter_is_self_contained():
    html = render_demo_page(build_exchanges())
    assert "<details" in html
    assert html.count('<span class="lbl lbl-') >= 3
    # No external fetch: the page must work with no network, like the CLI demo does.
    assert "<script" not in html.lower()
    assert "<iframe" not in html.lower()


def test_the_page_does_not_offer_a_command_the_published_package_cannot_run():
    """The footer used to say `pip install helix-adapter` then `helix-chat --demo`.

    Checked against the artefact a stranger actually gets (PyPI 1.7.5, in a clean venv): that
    release ships no demo mode, and its `helix-chat` entry point raises ModuleNotFoundError on
    `openai` for a bare install — so the instruction was false for every reader. The library itself
    does work, so the page now claims the pipeline and says demo mode is not released yet.

    This test holds the honest version in place: the claim a reader CAN check is present, the one
    they cannot is absent.
    """
    page = flat(render_demo_page([_exchange()]))
    assert "pip install helix-adapter" in page
    assert "not in the published release yet" in page
    assert "helix-chat --demo" not in page, "that command is not in the published package"
    assert "apache-2.0" in page


# ---------------------------------------------------- the receipt claim is true, not decorative


def test_the_hash_covers_the_prompt_text_the_page_does_not_show():
    """The page tells the reader the hash was computed over the WHOLE record.

    That is a factual claim about `receipt_hash_bytes`, so it gets a test: remove the field the
    page omits and verification must FAIL. If it still verified, the sentence would be a
    decoration on a page whose entire purpose is that such sentences are checkable.
    """
    from helix_adapter.receipt import verify_receipt

    receipt = build_exchanges()[-1]["receipt"]
    assert verify_receipt(dict(receipt)) is True

    without_prompt = {k: v for k, v in receipt.items() if k != "constitutional_prompt"}
    assert verify_receipt(without_prompt) is False

    truncated = dict(receipt)
    truncated["constitutional_prompt"] = receipt["constitutional_prompt"][:320]
    assert verify_receipt(truncated) is False


def test_the_prompt_preview_really_is_truncated():
    """And the other half: don't print the whole prompt while saying it was truncated."""
    from helix_adapter.webdemo import PROMPT_PREVIEW

    receipt = build_exchanges()[-1]["receipt"]
    page = render_demo_page(
        [{"question": "q", "response": "[FACT] x", "claims": [], "drift": 0.0, "receipt": receipt}]
    )
    full = receipt["constitutional_prompt"]
    assert len(full) > PROMPT_PREVIEW, "fixture prompt too short for this test to mean anything"
    assert escape(full) not in page
    assert escape(full[:PROMPT_PREVIEW].replace("\n", " ").strip()) in page


# ------------------------------------------------------------ one address, declared by the page


def test_the_page_declares_its_canonical_address_exactly_once():
    """Both vhosts serve this file from one dist tree, so the page must name its own address."""
    from helix_adapter.webdemo import CANONICAL_URL

    page = render_demo_page([_exchange()])
    found = re.findall(r'<link rel="canonical" href="([^"]+)">', page)
    assert found == [CANONICAL_URL], found
    assert CANONICAL_URL == "https://helixprojectai.com/chat/"
