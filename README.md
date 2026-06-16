# Ledger MCP — governed expense tools for Claude

An **MCP (Model Context Protocol) server** that gives Claude — in Claude
Desktop or Claude Code — a set of *governed* tools to track personal expenses.
"Governed" is the whole point: every write the model attempts passes through a
**policy layer** first — a per-transaction cap, a monthly budget cap, a
category allowlist, and an emergency-stop freeze — and **every attempt, allowed
or denied, is written to an audit log**. The model can spend on your behalf,
but only inside rules you set, and you can always see exactly what it tried.

**Why this project:** per the portfolio-project-finder market baseline
(`../../references/market-signals.md`), **MCP is the single most-signalled
uncovered gap** in the portfolio (`../../references/project-log.md`) and the
highest-leverage skill for Claude-developer roles — Claude Code specialist
demand surged ~938% and MCP is "rising fast and explicitly named, including in
Anthropic-ecosystem roles." The same doc highlights the *agent-wallet policy
layer* pattern employers ask for — budget caps, allowlists, audit logs,
emergency stops — which this project demonstrates in a safe, no-real-funds
domain. It also leans on the user's safety-engineering background (the
deterministic safety controller from the drowsiness project).

## Architecture

```
Claude (Desktop / Code)  ──MCP/stdio──▶  server.py  (7 tools)
                                            │ thin wrapper
                                            ▼
                              store.py  ── policy.py (the gate)
                                            │
                                            ▼
                                    SQLite: transactions + audit + state
```

| Module | Role |
|---|---|
| `src/ledger_mcp/config.py` | env-driven settings — every guardrail value lives here, not in code |
| `src/ledger_mcp/policy.py` | **pure** decision function: allow/deny + reason + which rule fired |
| `src/ledger_mcp/store.py`  | SQLite ledger + audit log; runs the policy gate on every write |
| `src/ledger_mcp/server.py` | FastMCP server — the 7 tools Claude calls |

The core (config + policy + store) **never imports the MCP SDK**, so it is
fully unit-testable offline — no client, no network, no API key (the same
discipline as JobSignal).

### The 7 tools

| Tool | What it does |
|---|---|
| `add_expense(amount, category, note)` | the one governed write — gated by policy |
| `budget_status()` | month-to-date spend vs. cap, headroom, freeze state |
| `monthly_summary()` | spend broken down by category |
| `list_expenses(limit)` | recent transactions |
| `audit_log(limit)` | every attempted write, allowed or denied, with the rule |
| `freeze_spending(reason)` | emergency stop — blocks all new expenses |
| `unfreeze_spending(reason)` | lift the freeze |

---

## How-to guides

### 1. Setup (Windows PowerShell)

```powershell
cd Project2\ledger_mcp
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

(Optional) tune the guardrails — copy the example env and edit, or set them in
your shell / MCP client config:

```powershell
copy .env.example .env
```

### 2. Run the test suite (fully offline)

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```

7 tests cover each policy rule (per-txn cap, monthly cap, allowlist, freeze),
the audit trail, and that denied writes persist nothing.

### 3. Connect it to Claude Desktop

Add Ledger MCP to your Claude Desktop config
(`%APPDATA%\Claude\claude_desktop_config.json`), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "ledger": {
      "command": "C:\\Users\\chand\\AI_projects\\V2\\portfolio\\portfolio_project_finder\\Project2\\ledger_mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "ledger_mcp.server"],
      "env": {
        "PYTHONPATH": "C:\\Users\\chand\\AI_projects\\V2\\portfolio\\portfolio_project_finder\\Project2\\ledger_mcp\\src",
        "LEDGER_MCP_DATA_DIR": "C:\\Users\\chand\\AI_projects\\V2\\portfolio\\portfolio_project_finder\\Project2\\ledger_mcp\\data",
        "LEDGER_MCP_MONTHLY_CAP": "3000",
        "LEDGER_MCP_PER_TXN_CAP": "500"
      }
    }
  }
}
```

Then in Claude: *"Log 42 dollars of groceries."* · *"What's my budget status?"*
· *"Show me this month by category."* · *"Try to log 800 on dining"* (watch it
get denied by the per-transaction cap) · *"Show the audit log."*

### 4. Connect it to Claude Code

```powershell
claude mcp add ledger --env PYTHONPATH=.\src -- .\.venv\Scripts\python.exe -m ledger_mcp.server
```

Run from the `Project2\ledger_mcp` directory. Verify with `claude mcp list`.

### 5. Run / inspect the server directly

```powershell
# launch over stdio (what a client does)
$env:PYTHONPATH = ".\src"
.venv\Scripts\python.exe -m ledger_mcp.server

# or inspect interactively with the MCP Inspector
npx @modelcontextprotocol/inspector .venv\Scripts\python.exe -m ledger_mcp.server
```

### 6. Run it as a Docker container (free, reproducible)

Packages the server and its one runtime dep into an image any MCP client can
launch — no local Python or venv needed. Requires
[Docker Desktop](https://www.docker.com/products/docker-desktop/) (free for
personal use). The server speaks the **stdio** transport, so the container is
run with `-i` (interactive stdin) and **without** `-t`.

```powershell
# build once
docker build -t ledger-mcp .

# the SQLite ledger lives in a named volume so it survives --rm and rebuilds
docker run -i --rm -v ledger-data:/data ledger-mcp
```

Then point Claude Desktop at the container instead of a venv — restart Claude
Desktop after editing `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "ledger": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-v", "ledger-data:/data", "ledger-mcp"]
    }
  }
}
```

Guardrails are tuned with `-e`, e.g. `... -e LEDGER_MCP_MONTHLY_CAP=2000 ...`.
The image installs only `mcp>=1.6` (pytest is dev-only); data persists in the
`ledger-data` volume, never in the image.

---

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `LEDGER_MCP_DATA_DIR` | `./data` | where the SQLite ledger + audit log persist |
| `LEDGER_MCP_PER_TXN_CAP` | `500` | reject any single expense above this |
| `LEDGER_MCP_MONTHLY_CAP` | `3000` | reject if it would breach the month's total |
| `LEDGER_MCP_CATEGORIES` | groceries,transport,rent,utilities,dining,health,entertainment,misc | comma-separated allowlist |
| `LEDGER_MCP_CURRENCY` | `USD` | display only |

## Deploy / share story (the production-ready bar)

MCP servers run locally next to the client, so "deploy" here means **packaged
and reproducible** — and it ships three ways, all free: (1) the venv +
`claude_desktop_config.json` snippet above, (2) the **`Dockerfile`** (how-to
step 6) for a one-command, dependency-isolated image with a persistent data
volume, and (3) (stretch) publish to PyPI so `uvx ledger-mcp` just works. Demo
it in a 60-second screen recording: ask Claude to log a few expenses, watch one
get denied by a cap, then show the audit log.

## Safety note

This tracks *records of* spending — it never moves real money. The policy
layer and audit log are the point: they are the same controls a real
"agent wallet" needs (budget caps, allowlists, audit, emergency stop), proven
in a domain where a mistake costs nothing. The SQLite file is unencrypted;
treat it as personal data and don't commit `data/`.

## Resume bullet (once demoed)

> Built Ledger MCP, a Model Context Protocol server (Python · FastMCP ·
> SQLite) exposing 7 governed expense-tracking tools to Claude behind a policy
> layer — per-transaction/monthly caps, a category allowlist, an emergency-stop
> freeze, and a full audit trail of every allowed and denied write; 7 offline
> tests green.
