"""SQLite-backed ledger + audit log.

This is the whole persistence layer and it is deliberately transport-agnostic:
nothing here imports the MCP SDK, so the policy + storage can be unit-tested
offline without standing up an MCP client. The MCP server (``server.py``) is a
thin wrapper that calls these methods.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone

from .config import Settings
from .policy import Decision, evaluate

_SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,            -- ISO-8601 UTC
    month     TEXT NOT NULL,            -- 'YYYY-MM' for fast monthly rollups
    amount    REAL NOT NULL,
    category  TEXT NOT NULL,
    note      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    action   TEXT NOT NULL,             -- 'add_expense', 'freeze', ...
    allowed  INTEGER NOT NULL,          -- 1 / 0
    rule     TEXT NOT NULL,
    detail   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class AddResult:
    decision: Decision
    transaction_id: int | None  # set only when allowed


class Ledger:
    """Owns the SQLite connection, the policy gate, and the audit trail."""

    def __init__(self, settings: Settings):
        self.settings = settings
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(settings.db_path))
        self._conn.row_factory = sqlite3.Row
        with closing(self._conn.cursor()) as cur:
            cur.executescript(_SCHEMA)
        self._conn.commit()

    # ---- internal helpers -------------------------------------------------
    def _audit(self, action: str, decision: Decision, detail: str) -> None:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "INSERT INTO audit (ts, action, allowed, rule, detail) "
                "VALUES (?, ?, ?, ?, ?)",
                (_now().isoformat(), action, int(decision.allowed),
                 decision.rule, detail),
            )
        self._conn.commit()

    def _get_state(self, key: str, default: str) -> str:
        with closing(self._conn.cursor()) as cur:
            cur.execute("SELECT value FROM state WHERE key = ?", (key,))
            row = cur.fetchone()
        return row["value"] if row else default

    def _set_state(self, key: str, value: str) -> None:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "INSERT INTO state (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        self._conn.commit()

    # ---- emergency stop ---------------------------------------------------
    @property
    def frozen(self) -> bool:
        return self._get_state("frozen", "0") == "1"

    def freeze(self, reason: str = "") -> None:
        self._set_state("frozen", "1")
        self._audit("freeze", Decision(True, reason or "frozen", "freeze"), reason)

    def unfreeze(self, reason: str = "") -> None:
        self._set_state("frozen", "0")
        self._audit("unfreeze", Decision(True, reason or "unfrozen", "unfreeze"), reason)

    # ---- reads ------------------------------------------------------------
    def month_total(self, month: str) -> float:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "SELECT COALESCE(SUM(amount), 0.0) AS t FROM transactions "
                "WHERE month = ?",
                (month,),
            )
            return float(cur.fetchone()["t"])

    def summary_by_category(self, month: str) -> list[dict]:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "SELECT category, COUNT(*) AS n, SUM(amount) AS total "
                "FROM transactions WHERE month = ? "
                "GROUP BY category ORDER BY total DESC",
                (month,),
            )
            return [dict(r) for r in cur.fetchall()]

    def list_expenses(self, limit: int = 50) -> list[dict]:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "SELECT id, ts, amount, category, note FROM transactions "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    def audit_log(self, limit: int = 50) -> list[dict]:
        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "SELECT id, ts, action, allowed, rule, detail FROM audit "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    # ---- the one governed write ------------------------------------------
    def add_expense(self, amount: float, category: str, note: str = "") -> AddResult:
        """Run the policy gate, then persist only if allowed. Always audited."""
        now = _now()
        month = now.strftime("%Y-%m")
        decision = evaluate(
            amount=amount,
            category=category,
            month_total_before=self.month_total(month),
            frozen=self.frozen,
            settings=self.settings,
        )
        detail = f"amount={amount} category={category!r} note={note!r}"
        self._audit("add_expense", decision, detail)

        if not decision.allowed:
            return AddResult(decision, None)

        with closing(self._conn.cursor()) as cur:
            cur.execute(
                "INSERT INTO transactions (ts, month, amount, category, note) "
                "VALUES (?, ?, ?, ?, ?)",
                (now.isoformat(), month, float(amount),
                 category.strip().lower(), note),
            )
            txn_id = cur.lastrowid
        self._conn.commit()
        return AddResult(decision, txn_id)

    def close(self) -> None:
        self._conn.close()
