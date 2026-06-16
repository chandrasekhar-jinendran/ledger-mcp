"""The MCP server: a thin tool layer over the governed Ledger.

Run it as an MCP server over stdio (how Claude Desktop / Claude Code launch
it):

    python -m ledger_mcp.server          # from the src/ dir, or
    mcp run src/ledger_mcp/server.py:mcp

Each tool returns plain text designed to be read back to the user by Claude.
The policy decision (allow/deny + the rule that fired) is surfaced in the
text so the model — and the human — can see *why* a write was refused.
"""
from __future__ import annotations

from datetime import datetime, timezone

from mcp.server.fastmcp import FastMCP

from .config import Settings
from .store import Ledger

settings = Settings.from_env()
ledger = Ledger(settings)

mcp = FastMCP("ledger-mcp")


def _this_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


@mcp.tool()
def add_expense(amount: float, category: str, note: str = "") -> str:
    """Record an expense. Subject to the policy layer: per-transaction cap,
    monthly cap, category allowlist, and the freeze switch. Returns whether it
    was accepted and, if not, exactly which rule blocked it."""
    result = ledger.add_expense(amount, category, note)
    d = result.decision
    if d.allowed:
        return (
            f"Recorded #{result.transaction_id}: "
            f"{amount:.2f} {settings.currency} on {category.strip().lower()}"
            f"{f' — {note}' if note else ''}. {d.reason}"
        )
    return f"DENIED [{d.rule}]: {d.reason}"


@mcp.tool()
def budget_status() -> str:
    """Show this month's spend against the monthly cap, plus headroom and
    whether spending is currently frozen."""
    month = _this_month()
    total = ledger.month_total(month)
    cap = settings.monthly_cap
    remaining = max(0.0, cap - total)
    pct = (total / cap * 100.0) if cap else 0.0
    frozen = "FROZEN" if ledger.frozen else "active"
    return (
        f"{month}: spent {total:.2f} / {cap:.2f} {settings.currency} "
        f"({pct:.0f}%). Headroom {remaining:.2f}. Per-txn cap "
        f"{settings.per_txn_cap:.2f}. Status: {frozen}."
    )


@mcp.tool()
def monthly_summary() -> str:
    """Break this month's spending down by category, highest first."""
    month = _this_month()
    rows = ledger.summary_by_category(month)
    if not rows:
        return f"No expenses recorded for {month}."
    lines = [f"{month} by category:"]
    for r in rows:
        lines.append(f"  {r['category']:<14} {r['total']:>10.2f}  ({r['n']} txns)")
    lines.append(f"  {'TOTAL':<14} {ledger.month_total(month):>10.2f}")
    return "\n".join(lines)


@mcp.tool()
def list_expenses(limit: int = 20) -> str:
    """List the most recent expenses (default 20)."""
    rows = ledger.list_expenses(limit=limit)
    if not rows:
        return "No expenses recorded yet."
    lines = ["Recent expenses (newest first):"]
    for r in rows:
        note = f" — {r['note']}" if r["note"] else ""
        lines.append(
            f"  #{r['id']:<4} {r['ts'][:10]}  {r['amount']:>9.2f}  "
            f"{r['category']}{note}"
        )
    return "\n".join(lines)


@mcp.tool()
def audit_log(limit: int = 20) -> str:
    """Show the audit trail — every attempted write, allowed or denied, with
    the rule that fired. This is what makes the tool layer 'governed'."""
    rows = ledger.audit_log(limit=limit)
    if not rows:
        return "Audit log is empty."
    lines = ["Audit log (newest first):"]
    for r in rows:
        verdict = "ALLOW" if r["allowed"] else "DENY "
        lines.append(
            f"  {r['ts'][:19]}  {verdict} {r['action']:<12} "
            f"[{r['rule']}] {r['detail']}"
        )
    return "\n".join(lines)


@mcp.tool()
def freeze_spending(reason: str = "") -> str:
    """Emergency stop: block all new expenses until unfrozen."""
    ledger.freeze(reason)
    return f"Spending FROZEN. {reason}".strip()


@mcp.tool()
def unfreeze_spending(reason: str = "") -> str:
    """Lift the emergency stop and allow expenses again."""
    ledger.unfreeze(reason)
    return f"Spending resumed. {reason}".strip()


def main() -> None:
    mcp.run()  # stdio transport — what MCP clients launch


if __name__ == "__main__":
    main()
