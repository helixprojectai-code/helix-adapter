"""The demo output is the first thing a stranger reads, so it must survive being checked.

Two defects lived here. The receipt excerpt was printed as `json.dumps(receipt)[:1200]` — a character slice —
so the block ended mid-string, did not parse, and was dominated by the served prompt. And the demo called
`adapter.chat(question)` with no system prompt, which inherits the adapter's canon default: the one path the
front door tells a reader to run first demonstrated the *pre-2.0* behaviour (canon served) while the front
door claimed the opposite (short lane instruction served). Both are pinned below.
"""

from __future__ import annotations

import contextlib
import io
import json

from helix_adapter import CONSTITUTIONAL_PROMPT, LANE_SYSTEM_PROMPT
from helix_adapter.demo import abridged_receipt, run_demo


def _captured() -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run_demo()
    return buf.getvalue()


def _receipt_block(text: str) -> str:
    start = text.index("the sealed receipt behind the last answer")
    open_brace = text.index("{", start)
    close_brace = text.rindex("}")
    return text[open_brace:close_brace + 1]


def test_the_receipt_excerpt_is_valid_json():
    """A block a reader is invited to copy must parse. Values are abridged; the document is not."""
    block = _receipt_block(_captured())
    parsed = json.loads(block)          # raises if the excerpt is a truncated slice
    assert "model" in parsed
    assert parsed["model"].startswith("fixture:")


def test_the_excerpt_does_not_dump_the_served_prompt():
    """The prompt is summarised by its length, so the page shows the receipt rather than one long string."""
    parsed = json.loads(_receipt_block(_captured()))
    shown = parsed["constitutional_prompt"]
    assert shown.startswith("<") and "chars" in shown
    assert LANE_SYSTEM_PROMPT not in shown
    assert parsed["_omitted_fields"], "the excerpt must say what it left out"


def test_the_demo_serves_the_lane_instruction_not_the_canon():
    """The demo has to demonstrate the behaviour the front door describes.

    Before this, the demo inherited HelixAdapter's default (`CONSTITUTIONAL_PROMPT`), so the receipt of the
    very run the README advertises recorded the canon — 8,316 chars — while the README said the canon is no
    longer what the model receives.
    """
    parsed = json.loads(_receipt_block(_captured()))
    served_note = parsed["constitutional_prompt"]
    assert str(len(LANE_SYSTEM_PROMPT)) in served_note, (
        f"expected the served prompt to be the {len(LANE_SYSTEM_PROMPT)}-char lane instruction; "
        f"excerpt said {served_note!r}"
    )
    assert LANE_SYSTEM_PROMPT != CONSTITUTIONAL_PROMPT


def test_abridged_receipt_abridges_values_not_the_document():
    """Unit-level guard: long strings shrink, structure survives, omissions are named."""
    receipt = {
        "exchange_id": "abc123",
        "user_message": "x" * 500,
        "constitutional_prompt": "y" * 900,
        "hash": "z" * 64,
        "claims": [{"label": "FACT", "text": "…"}],
    }
    out = abridged_receipt(receipt)
    json.dumps(out)                      # valid by construction
    assert len(out["hash"]) < 64
    assert out["constitutional_prompt"].startswith("<900 chars")
    assert "user_message" in out["_omitted_fields"]
    assert "claims" in out["_omitted_fields"]
