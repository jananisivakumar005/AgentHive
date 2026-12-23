# AgentHive

Multi-agent business-intelligence platform. A LangGraph supervisor plans the work; specialist agents (database, data analyst, research) reach data **only** through five permission-enforcing MCP servers. A critic verifies every number and URL against recorded evidence, a report writer produces evidence-locked Markdown/PDF reports, and a contextual bandit chooses execution strategies under off-policy evaluation.

> **The authoritative technical document is [`docs/PROJECT_BLUEPRINT.md`](docs/PROJECT_BLUEPRINT.md)**: architecture, decisions, measured results, and an honest list of what is and isn't verified (§0).

## Highlights of the project - AgentHive

- **Deterministic-first safety:** read-only DB role + AST-validated SQL; SSRF-safe fetching; server-side scope checks on every MCP tool; numbers in reports are placeholders resolved from evidence, so the model cannot invent them.
- **Reliability:** Postgres job queue with leases and a dead-letter queue, LangGraph checkpoints (crash → resume without re-planning), retries, circuit breakers, provider fallback, budgets, loop detection, cancellation.
- **Traceable UI:** every task page shows a swimlane timeline of agent runs and tool calls plotted from the recorded trace, the plan, live activity, the report and the evidence behind it.
- **Human-in-the-loop:** external report delivery pauses the graph (`interrupt`) until a human approves; the notification server re-verifies the approval and payload digest itself.
- **Measured, not claimed:** 184 tests against real Postgres/Redis/MCP over HTTP; security benchmark baseline 31/32 (one documented miss); bandit results are explicitly labelled *simulation*.

## Quick start (Docker)

```powershell
copy .env.example .env                              # set CHANGE_ME values (URL-safe) + GEMINI_API_KEY
docker compose build
docker compose --profile setup run --rm keys        # signing keys -> .\secrets
docker compose up -d
docker compose --profile setup run --rm seed        # synthetic business data
docker compose --profile setup run --rm admin create-user --email you@example.com --role admin
```

Dashboard http://localhost:8080 · API docs http://localhost:8000/docs

## Development

```powershell
uv sync ; uv run ruff check . ; uv run mypy ; uv run pytest tests/unit
cd frontend ; npm ci ; npm run dev        # proxies /api to localhost:8000
```

Full test setup, evaluation and routing commands: blueprint §27–28. Interface design system and page anatomy: [`docs/UI_DESIGN.md`](docs/UI_DESIGN.md).
