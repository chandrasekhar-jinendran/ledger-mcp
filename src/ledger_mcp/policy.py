"""The policy engine — the heart of "governed" agent tools.

Every write the agent attempts is run through :func:`evaluate` first. The
decision (allow / deny + a human-readable reason + the rule that fired) is
returned to the caller AND recorded in the audit log, so a denied attempt is
just as traceable as an allowed one. This mirrors the "agent wallet policy
layer" pattern the market is asking for — budget caps, category allowlists,
and an emergency stop — applied to a no-real-funds domain.
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    rule: str  # which guardrail fired: "ok" | "frozen" | "per_txn_cap" | ...


def evaluate(
    *,
    amount: float,
    category: str,
    month_total_before: float,
    frozen: bool,
    settings: Settings,
) -> Decision:
    """Decide whether an expense may be recorded. Pure function, easy to test."""
    category = (category or "").strip().lower()

    if frozen:
        return Decision(False, "Spending is frozen (emergency stop active).", "frozen")

    if amount <= 0:
        return Decision(False, "Amount must be a positive number.", "non_positive")

    if amount > settings.per_txn_cap:
        return Decision(
            False,
            f"Amount {amount:.2f} exceeds the per-transaction cap "
            f"of {settings.per_txn_cap:.2f} {settings.currency}.",
            "per_txn_cap",
        )

    if category not in settings.categories:
        allowed = ", ".join(settings.categories)
        return Decision(
            False,
            f"Category '{category}' is not on the allowlist. Allowed: {allowed}.",
            "category_allowlist",
        )

    projected = month_total_before + amount
    if projected > settings.monthly_cap:
        remaining = max(0.0, settings.monthly_cap - month_total_before)
        return Decision(
            False,
            f"Would push this month's total to {projected:.2f}, over the "
            f"monthly cap of {settings.monthly_cap:.2f} {settings.currency}. "
            f"Only {remaining:.2f} of headroom remains.",
            "monthly_cap",
        )

    return Decision(True, "Within all policy limits.", "ok")
