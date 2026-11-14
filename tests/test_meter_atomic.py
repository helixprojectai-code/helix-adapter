# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""A ceiling that is read in one statement and spent in another is not a ceiling.

The trial gate used to read the counter, call the model, and record afterwards — so the window it
left open was the whole model call, seconds wide, and a burst of concurrent questions all fitted
under the same cap. Measured with a cap of 1 and 24 concurrent callers: 24 admitted, 23 over.

These tests hold the fix: the decision is taken up front, in the same statement as the read, and
handed back if the call fails. ``begin`` is the admission, ``settle`` adds what the call spent,
``abandon`` returns a reservation whose work never happened.
"""

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from helix_adapter import meter, trialgate  # noqa: E402

CALLERS = 24


@pytest.fixture
def usage_db(tmp_path, monkeypatch):
    db = tmp_path / "usage.db"
    monkeypatch.setenv("HELIX_USAGE_DB", str(db))
    monkeypatch.setenv("HELIX_TRIAL_COOKIE_SECRET", "test-secret-not-a-real-one")
    monkeypatch.setenv("HELIX_TRIAL_VISITOR_DECISIONS", "1")
    monkeypatch.delenv("HELIX_TRIAL_GLOBAL_DECISIONS", raising=False)
    return db


def _decisions(db: Path, tenant: str = "visitor") -> int:
    return meter.read(tenant, period=trialgate.VISITOR_PERIOD, path=db)["decisions"]


def test_a_cap_of_one_admits_one_of_a_concurrent_burst(usage_db):
    admitted: list[int] = []
    lock = threading.Lock()
    start = threading.Barrier(CALLERS)

    def caller(n: int) -> None:
        start.wait()
        verdict = trialgate.begin("visitor")
        if verdict["allowed"]:
            with lock:
                admitted.append(n)

    threads = [threading.Thread(target=caller, args=(n,)) for n in range(CALLERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert (
        len(admitted) == 1
    ), f"{len(admitted)} of {CALLERS} concurrent callers were admitted against a cap of 1"
    assert _decisions(usage_db) == 1, "the counter disagrees with the admissions"


def test_the_global_ceiling_is_atomic_too(usage_db, monkeypatch):
    monkeypatch.delenv("HELIX_TRIAL_VISITOR_DECISIONS", raising=False)
    monkeypatch.setenv("HELIX_TRIAL_GLOBAL_DECISIONS", "1")

    admitted: list[int] = []
    lock = threading.Lock()
    start = threading.Barrier(CALLERS)

    def caller(n: int) -> None:
        start.wait()
        verdict = trialgate.begin(f"visitor-{n}")  # 24 distinct visitors, one shared global cap
        if verdict["allowed"]:
            with lock:
                admitted.append(n)

    threads = [threading.Thread(target=caller, args=(n,)) for n in range(CALLERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert len(admitted) == 1


def test_settle_adds_the_spend_without_counting_a_second_question(usage_db):
    verdict = trialgate.begin("visitor")
    assert verdict["allowed"]
    assert verdict["visitor_remaining"] == 0

    trialgate.settle("visitor", {"prompt_tokens": 11, "completion_tokens": 7})

    row = meter.read("visitor", period=trialgate.VISITOR_PERIOD, path=usage_db)
    assert row["decisions"] == 1, "settling counted the question again"
    assert row["model_calls"] == 1
    assert row["total_tokens"] == 18


def test_a_failed_call_hands_the_reservation_back(usage_db):
    verdict = trialgate.begin("visitor")
    assert verdict["allowed"]
    trialgate.abandon("visitor")

    assert _decisions(usage_db) == 0
    # And the question can be asked again: the refusal above spent nothing.
    assert trialgate.begin("visitor")["allowed"] is True


def test_a_refused_question_does_not_consume_the_next_visitor_s_allowance(usage_db):
    """Over the cap, both ceilings are handed back: a refusal spends nothing."""
    assert trialgate.begin("visitor")["allowed"] is True
    refused = trialgate.begin("visitor")
    assert refused["allowed"] is False
    assert refused["reason"] == "visitor"
    assert _decisions(usage_db) == 1
