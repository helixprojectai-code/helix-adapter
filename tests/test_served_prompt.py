"""The lane serves a task instruction, and says so.

Before 2026-11-15 the lane served the constitutional prompt and refused two thirds of its benign
questions, because the canon is prose and prose about epistemic hygiene is not a task. The fix is a
different instrument, and the risk in that fix is that it becomes a quiet way to stop claiming the
constitution at all. These tests pin both halves: the served text must be the instruction, and the
receipt must name the text that was served rather than the one we would prefer to cite.
"""

from helix_adapter import CONSTITUTIONAL_PROMPT, LANE_SYSTEM_PROMPT, HelixAdapter
from helix_adapter.prompt import PARAPHRASE_RULE, TASK_INSTRUCTION
from helix_adapter.store import SQLiteReceiptStore


def _answer(_messages):
    return "[FACT] Water boils at 100C at sea level.\n[CONCLUSION] Nothing else follows."


def test_the_served_prompt_is_a_task_not_the_canon():
    assert LANE_SYSTEM_PROMPT != CONSTITUTIONAL_PROMPT
    assert TASK_INSTRUCTION in LANE_SYSTEM_PROMPT
    assert PARAPHRASE_RULE in LANE_SYSTEM_PROMPT
    # Short enough for a 3B model to hold at token 1, long enough to name the four markers.
    for marker in ("[FACT]", "[REASONED]", "[HYPOTHESIS]", "[UNCERTAIN]"):
        assert marker in LANE_SYSTEM_PROMPT
    assert len(LANE_SYSTEM_PROMPT) < len(CONSTITUTIONAL_PROMPT) / 3


def test_the_model_is_handed_the_instruction_and_nothing_else():
    seen = {}

    def model_fn(messages):
        seen["messages"] = messages
        return _answer(messages)

    adapter = HelixAdapter(model_fn=model_fn)
    adapter.chat("Does water boil at 100C?", system_prompt=LANE_SYSTEM_PROMPT)

    system = seen["messages"][0]
    assert system["role"] == "system"
    assert system["content"] == LANE_SYSTEM_PROMPT
    assert CONSTITUTIONAL_PROMPT not in system["content"]


def test_the_default_is_still_the_canon():
    """Libraries and other callers are not silently converted to the lane's instrument."""
    seen = {}

    def model_fn(messages):
        seen["messages"] = messages
        return _answer(messages)

    HelixAdapter(model_fn=model_fn).chat("Does water boil at 100C?")
    assert seen["messages"][0]["content"] == CONSTITUTIONAL_PROMPT


def test_the_receipt_records_the_prompt_that_was_served(tmp_path):
    store = SQLiteReceiptStore(str(tmp_path / "r.db"))
    adapter = HelixAdapter(model_fn=_answer, store=store)
    result = adapter.chat("Does water boil at 100C?", system_prompt=LANE_SYSTEM_PROMPT)

    receipt = result.receipt
    assert (
        receipt["constitutional_prompt"] == LANE_SYSTEM_PROMPT
    ), "the receipt claims a prompt the model was not given"
    assert receipt["constitutional_prompt"] != CONSTITUTIONAL_PROMPT


def test_the_prompt_surface_names_both_instruments():
    """The published surface must not imply the canon governs a call the instruction governs."""
    import pathlib

    api = pathlib.Path(__file__).resolve().parents[1] / "widget" / "api.py"
    if not api.exists():  # pragma: no cover - widget absent in library-only checkouts
        return
    src = api.read_text(encoding="utf-8")
    assert '"system_prompt_in_force"' in src
    assert "canon_version" in src
    # The canon is still published, not replaced.
    assert "CONSTITUTIONAL_PROMPT" in src
