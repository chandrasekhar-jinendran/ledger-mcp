"""Environment-driven settings for Ledger MCP.

Every limit that governs the agent's behaviour lives here, not buried in
code, so the policy can be tuned per deployment without touching logic.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _categories_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return tuple(c.strip().lower() for c in raw.split(",") if c.strip())


@dataclass(frozen=True)
class Settings:
    """Resolved configuration. Build with :meth:`from_env`."""

    data_dir: Path = field(default_factory=lambda: Path("./data"))
    db_path: Path = field(default_factory=lambda: Path("./data/ledger.db"))
    # Policy knobs — the "guardrails" the market asks for.
    per_txn_cap: float = 500.0          # reject any single expense above this
    monthly_cap: float = 3000.0         # reject if it would breach the month's total
    categories: tuple[str, ...] = (
        "groceries", "transport", "rent", "utilities",
        "dining", "health", "entertainment", "misc",
    )
    currency: str = "USD"

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("LEDGER_MCP_DATA_DIR", "./data"))
        return cls(
            data_dir=data_dir,
            db_path=data_dir / "ledger.db",
            per_txn_cap=_float_env("LEDGER_MCP_PER_TXN_CAP", 500.0),
            monthly_cap=_float_env("LEDGER_MCP_MONTHLY_CAP", 3000.0),
            categories=_categories_env(
                "LEDGER_MCP_CATEGORIES",
                (
                    "groceries", "transport", "rent", "utilities",
                    "dining", "health", "entertainment", "misc",
                ),
            ),
            currency=os.environ.get("LEDGER_MCP_CURRENCY", "USD"),
        )
