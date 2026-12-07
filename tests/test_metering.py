"""Tests for per-tenant usage metering and allowance enforcement.

The meter decides how much compute a client has bought, so these tests pin the four properties that
matter commercially: it accumulates, it isolates tenants, it survives a restart, and it refuses at
boundary rather than one call late.
"""

import importlib
from datetime import datetime, timezone

import pytest

# foundry/ is an application tree: clone-to-run, not part of the distribution.
metering = pytest.importorskip(
    "foundry.metering",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)


@pytest.fixture
def db(tmp_path, monkeypatch):
    """A meter file that belongs to this test only."""
    path = tmp_path / "usage.db"
    monkeypatch.setenv("HELIX_USAGE_DB", str(path))
    monkeypatch.delenv("HELIX_ALLOWANCE_DECISIONS", raising=False)
    monkeypatch.delenv("HELIX_ALLOWANCE_TOKENS", raising=False)
    monkeypatch.delenv("HELIX_METER_PERIOD", raising=False)
    importlib.reload(metering)
    return path


def test_usage_accumulates_across_calls(db):
    metering.record(
        "client-a", {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    )
    metering.record(
        "client-a", {"prompt_tokens": 300, "completion_tokens": 40, "total_tokens": 340}
    )

    used = metering.read("client-a")
    assert used["decisions"] == 2
    assert used["model_calls"] == 2
    assert used["prompt_tokens"] == 400
    assert used["completion_tokens"] == 60
    assert used["total_tokens"] == 460


def test_deterministic_decision_counts_but_spends_nothing(db):
    metering.record("client-a", usage=None, model_call=False)

    used = metering.read("client-a")
    assert used["decisions"] == 1
    assert used["model_calls"] == 0
    assert used["total_tokens"] == 0


def test_tenants_do_not_share_a_meter(db):
    metering.record("client-a", {"total_tokens": 500})
    metering.record("client-b", {"total_tokens": 50})

    assert metering.read("client-a")["total_tokens"] == 500
    assert metering.read("client-b")["total_tokens"] == 50
    assert metering.read("client-c")["decisions"] == 0


def test_meter_survives_a_new_connection(db):
    metering.record("client-a", {"total_tokens": 10})
    # no shared state to lean on: the second call opens its own connection
    assert metering.read("client-a")["total_tokens"] == 10


def test_unlimited_by_default(db):
    metering.record("client-a", {"total_tokens": 10_000_000})
    verdict = metering.check("client-a")
    assert verdict["allowed"] is True
    assert verdict["reason"] == ""


def test_decision_allowance_refuses_at_the_boundary(db, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "3")
    for _ in range(3):
        assert metering.check("trial")["allowed"] is True
        metering.record("trial", {"total_tokens": 100})

    verdict = metering.check("trial")
    assert verdict["allowed"] is False
    assert verdict["reason"] == "decisions"
    assert verdict["remaining"]["decisions"] == 0
    assert verdict["used"]["decisions"] == 3


def test_token_allowance_refuses_when_tokens_run_out(db, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_TOKENS", "1000")
    metering.record("trial", {"total_tokens": 999})
    assert metering.check("trial")["allowed"] is True

    metering.record("trial", {"total_tokens": 1})
    verdict = metering.check("trial")
    assert verdict["allowed"] is False
    assert verdict["reason"] == "tokens"


def test_whichever_limit_bites_first_wins(db, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "10")
    monkeypatch.setenv("HELIX_ALLOWANCE_TOKENS", "100")
    metering.record("trial", {"total_tokens": 100})

    verdict = metering.check("trial")
    assert verdict["allowed"] is False
    assert verdict["reason"] == "tokens"


def test_month_rollover_restores_the_allowance(db, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "1")
    november = datetime(2026, 11, 30, 23, 59, tzinfo=timezone.utc)
    december = datetime(2026, 12, 1, 0, 1, tzinfo=timezone.utc)

    metering.record("trial", {"total_tokens": 10}, at=november)
    assert metering.check("trial", at=november)["allowed"] is False
    assert metering.check("trial", at=december)["allowed"] is True
    assert metering.read("trial", at=november)["period"] == "2026-11"
    assert metering.read("trial", at=december)["period"] == "2026-12"


def test_quarter_period_is_calendar_quarter(db, monkeypatch):
    monkeypatch.setenv("HELIX_METER_PERIOD", "quarter")
    importlib.reload(metering)

    october = datetime(2026, 10, 1, tzinfo=timezone.utc)
    december = datetime(2026, 12, 31, tzinfo=timezone.utc)
    january = datetime(2027, 1, 1, tzinfo=timezone.utc)

    assert metering.period_key(at=october) == "2026-Q4"
    assert metering.period_key(at=december) == "2026-Q4"
    assert metering.period_key(at=january) == "2027-Q1"


def test_unknown_period_is_rejected(db):
    with pytest.raises(ValueError):
        metering.period_key("fortnight")


def test_anonymous_tenant_is_rejected(db):
    with pytest.raises(ValueError):
        metering.record("", {"total_tokens": 1})


def test_reset_clears_one_tenant_only(db):
    metering.record("client-a", {"total_tokens": 10})
    metering.record("client-b", {"total_tokens": 10})

    metering.reset("client-a")
    assert metering.read("client-a")["decisions"] == 0
    assert metering.read("client-b")["decisions"] == 1


def test_usage_carries_the_period_for_the_invoice(db):
    metering.record("client-a", {"total_tokens": 5})
    used = metering.read("client-a")
    assert used["period"] == metering.period_key()
    assert used["first_seen"] and used["updated"]
