"""Offline tests for the policy gate + SQLite ledger.

No MCP client, no network, no API key — the core is transport-agnostic by
design, so these run free and fast (the same discipline as JobSignal).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ledger_mcp.config import Settings
from ledger_mcp.policy import evaluate
from ledger_mcp.store import Ledger


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        db_path=tmp_path / "ledger.db",
        per_txn_cap=500.0,
        monthly_cap=1000.0,
        categories=("groceries", "transport", "misc"),
        currency="USD",
    )


@pytest.fixture()
def ledger(tmp_path: Path) -> Ledger:
    led = Ledger(make_settings(tmp_path))
    yield led
    led.close()


def test_allowed_expense_is_recorded(ledger: Ledger):
    res = ledger.add_expense(42.0, "groceries", "weekly shop")
    assert res.decision.allowed
    assert res.transaction_id == 1
    assert ledger.month_total(_month()) == pytest.approx(42.0)


def test_per_txn_cap_blocks(ledger: Ledger):
    res = ledger.add_expense(600.0, "groceries")
    assert not res.decision.allowed
    assert res.decision.rule == "per_txn_cap"
    assert res.transaction_id is None
    # nothing persisted
    assert ledger.list_expenses() == []


def test_category_allowlist_blocks(ledger: Ledger):
    res = ledger.add_expense(10.0, "gambling")
    assert not res.decision.allowed
    assert res.decision.rule == "category_allowlist"


def test_monthly_cap_blocks_when_breached(ledger: Ledger):
    assert ledger.add_expense(400.0, "transport").decision.allowed
    assert ledger.add_expense(400.0, "transport").decision.allowed
    # third would push 1200 > 1000 cap
    res = ledger.add_expense(400.0, "transport")
    assert not res.decision.allowed
    assert res.decision.rule == "monthly_cap"
    assert ledger.month_total(_month()) == pytest.approx(800.0)


def test_freeze_blocks_then_unfreeze_allows(ledger: Ledger):
    ledger.freeze("trip over budget")
    assert ledger.frozen
    res = ledger.add_expense(5.0, "misc")
    assert not res.decision.allowed
    assert res.decision.rule == "frozen"
    ledger.unfreeze("new month")
    assert not ledger.frozen
    assert ledger.add_expense(5.0, "misc").decision.allowed


def test_denied_attempts_are_audited(ledger: Ledger):
    ledger.add_expense(9999.0, "groceries")   # denied: per_txn_cap
    ledger.add_expense(10.0, "groceries")      # allowed
    log = ledger.audit_log()
    actions = [(r["action"], bool(r["allowed"]), r["rule"]) for r in log]
    assert ("add_expense", False, "per_txn_cap") in actions
    assert ("add_expense", True, "ok") in actions


def test_evaluate_is_pure(tmp_path: Path):
    s = make_settings(tmp_path)
    d = evaluate(amount=0, category="misc", month_total_before=0,
                 frozen=False, settings=s)
    assert not d.allowed and d.rule == "non_positive"


def _month() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m")
