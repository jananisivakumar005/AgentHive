# AgentHive — Project Blueprint

**Multi-Agent Intelligence and Automation Platform**

| Field | Value |
|---|---|
| Document status | **v1.0 — All phases (1–9) implemented 2026-12-08.** See §0 for exactly what is verified and what is not. |
| Implementation status | See **§0 Implementation Status**. Sections describe the target design; every section notes what is built and what is still planned. |
| Authoritative | Yes. This is the only architecture document. `README.md` covers onboarding only. |
| Last updated | 2026-12-11 (dashboard redesign, setup hardening; see §0.4) |

> **How to read this document.** Each major section follows the same pattern: *what* the component is, *why* it exists, *how* it works, and the *trade-offs/decisions* behind it. Decisions that change the original specification are marked **⚠ Deviation** and explain why.

---

## Table of Contents

1. Project overview
2. Problem statement
3. System requirements
4. Technology stack and justification
5. High-level architecture
6. Detailed architecture
7. Agent architecture
8. LangGraph workflow
9. MCP architecture
10. Database architecture
11. Database schema and relationships
12. Memory architecture
13. Adaptive routing (contextual bandit) architecture
14. Guardrails architecture
15. Security threat model
16. Evaluation methodology
17. Observability architecture
18. API documentation
19. Directory structure
20. Component responsibilities
21. Data flow
22. Agent communication flow
23. Error-handling strategy
24. Deployment architecture
25. CI/CD pipeline
26. Environment configuration
27. Local setup instructions
28. Testing instructions
29. Future improvements
30. Known limitations
- Appendix A — Phase 1 architecture review (concerns and deviations)
- Appendix B — Implementation milestones
- Appendix C — Risk register
- Appendix D — Open decisions requiring approval

---

## 0. Implementation Status

| Phase | Status | Verified by |
|---|---|---|
| 1 Architecture & planning | ✅ Approved 2026-12-08 | Review |
| 2 Foundation | ✅ Implemented | Auth/RBAC/rate-limit/migration/DB-role tests |
| 3 Agent engine | ✅ Implemented | `tests/workflow` (13 tests: happy path, hallucinated-number revision, forbidden tool, loop detection, replan, budget, cancel, **crash → checkpoint resume**, provider failure, HITL deny/approve) |
| 4 MCP integration | ✅ Implemented | `tests/mcp` (25 tests over real Streamable HTTP: server-side scope checks, forged/expired/wrong-audience tokens, SQL attacks, timeouts, SSRF, approval-bound notifications, breaker, **trace propagation**) |
| 5 Guardrails & memory | ✅ Implemented | Input/output guard, PII, report assembler, PDF, Qdrant memory isolation/TTL/deletion tests |
| 6 Evaluation & adaptive routing | ✅ Implemented · agent-suite baseline **pending a live LLM run** | Security suite baseline measured (§16.5); bandits validated in simulation (§13.7) |
| 7 Observability | ✅ Implemented | OTel spans API→graph→LLM→MCP server verified in one trace; Langfuse via OTLP (configured, not connected here) |
| 8 Frontend | ✅ Implemented · redesigned 2026-12-11 | `tsc` strict typecheck, 7 Vitest tests, production build, every page reviewed in Playwright screenshots at desktop and mobile width; design system in `docs/UI_DESIGN.md` |
| 9 Testing & deployment | ✅ Implemented · Docker images **not built in this environment** | 184 Python tests + 7 frontend tests passing; ruff, mypy --strict, Bandit, pip-audit, npm audit clean; API load test (§28.3) |

**Totals (2026-12-11):** 184 Python tests passing against real PostgreSQL 16, Redis 7 and the five MCP servers over HTTP · 115 source files under `mypy --strict` · 0 Bandit findings · 0 known vulnerabilities in locked dependencies.

### 0.1 What each phase delivered

| Phase | Highlights | Where |
|---|---|---|
| 2 | Settings (`SecretStr`), structlog + redaction + correlation IDs, 22 tables + 4 Alembic migrations, seeded business DB with planted effects, Argon2 + EdDSA JWT + refresh-reuse detection, RBAC, Redis rate limits, problem+json errors | `config.py`, `db/`, `security/`, `api/` |
| 3 | Provider-neutral `LLMClient` (Gemini, Bedrock, scripted) with fallback chain, retries, circuit breakers, structured-output repair, budgets, cost accounting; typed contracts; LangGraph graph with checkpoints, budgets, loop detection, cancellation, HITL `interrupt()`; Postgres job queue (SKIP LOCKED, leases, DLQ); worker; task API + SSE | `llm/`, `domain/contracts.py`, `graph/`, `agents/`, `jobs/`, `api/routers/tasks.py` |
| 4 | Five MCP servers on the official SDK (v2 `MCPServer`, Streamable HTTP) with EdDSA bearer verification and per-tool scope checks; sqlglot SQL guard; SSRF-safe fetch with connection-time IP pinning; dataset handles; gateway with per-call tokens, retries, breakers, evidence registration | `mcp_servers/`, `mcp_client/`, `security/sql_guard.py`, `security/url_guard.py` |
| 5 | Input guard (injection heuristics incl. base64, PII with checksums, write-intent warnings); output guard (secret/PII scrub, untrusted-source audit); evidence-locked report assembler; HTML/PDF (WeasyPrint, resources blocked); Qdrant memory + short-term session memory; approvals API | `guardrails/`, `reporting/`, `memory/` |
| 6 | ε-greedy, LinUCB, LinTS with propensities; reward function (no LLM self-scores); IPS/SNIPS/DR OPE with bootstrap CIs; simulator (offline + online regret); routing service (baseline/shadow/adaptive); policy lifecycle CLI with promotion gate; 61-case benchmark with computed ground truth; runner with live/record/replay cassettes; DeepEval adapter | `routing/`, `evaluation/` |
| 7 | OTel spans (`execution`, `node.*`, `llm.complete` with GenAI attributes, `mcp.tool_call`, `mcp.server.*`), W3C propagation into MCP servers, collector → Jaeger/Langfuse, body-capture privacy switch; metrics API computed from SQL | `telemetry.py`, `api/routers/insights.py`, `docker/otel-collector.yaml` |
| 8 | React 19 + TS + Tailwind 4 dashboard (visual system: `docs/UI_DESIGN.md`): login (in-memory token + httpOnly refresh), task submission + uploads, live activity (SSE over fetch), plan, handoff timeline, tool calls, guardrails, model costs, report (server-rendered safe HTML) + PDF, approvals, metrics dashboard, swimlane run timeline, evaluations, routing (simulation clearly labelled), memory + erase-my-data | `frontend/` |
| 9 | Full Compose stack (13 services + profiles), hardened containers, nginx with CSP, CI (lint/type/test/frontend/security/eval/docker), E2E tests, load test, Garak target, AWS guide | `docker-compose.yml`, `.github/workflows/ci.yml`, `tests/e2e`, `scripts/`, `security/garak/` |

### 0.2 Deviations decided during implementation

| Area | Blueprint said | Implemented | Why |
|---|---|---|---|
| MCP SDK | FastMCP | `mcp.server.mcpserver.MCPServer` (SDK 2.x) | FastMCP was renamed in MCP SDK 2; same concept, current API |
| MCP auth | Internal issuer + scopes | As planned, using the SDK's `TokenVerifier` + `AuthSettings` (resource server) and per-tool scope checks inside each server | SDK-native bearer middleware; audience validated by our verifier |
| Tool calling | (unspecified) | Each turn the model returns a validated `ToolCallDecision` JSON | Identical loop across Gemini/Bedrock/scripted providers; every step is typed and loggable |
| PII | Presidio | Regex + checksum recognizers (Luhn, Verhoeff, mod-97) | Presidio needs a large spaCy model download; structured identifiers matter most. **Names are not detected** (limitation) |
| Embeddings | fastembed | `hashing` (default, lexical, offline) or `fastembed` via `EMBEDDING_BACKEND` | Reproducible tests without model downloads; semantic quality needs fastembed |
| Statistics | statsmodels STL | NumPy OLS trend + 95% CI (normal approximation), IQR/z-score anomalies | Fewer heavy dependencies; methods are stated in every result |
| Langfuse | Self-host profile | OTel Collector → Langfuse OTLP endpoint (cloud or your self-hosted instance); Jaeger as the bundled local trace UI | Langfuse v3 self-hosting needs 4+ extra services; Jaeger gives a one-container local view |
| Approvals | Several action types | One concrete gated action: external delivery of the report (email/webhook) | The platform is analysis-only; this is the action that actually leaves the boundary |
| Memory agent | Not an agent | `load_context` node + `MemoryService` | As approved (A.4) |

### 0.3 Known gaps (be precise about what is NOT verified)

- **No live LLM run has been executed** in the build environment (no API key there). All agent behaviour was exercised with a scripted provider whose outputs pass through the same validation as a real model. The 29 agent benchmark cases therefore have **no baseline score yet** — run `agenthive-eval run --suite agents --mode record` with a Gemini key to produce it (and the replay cassettes for CI).
- **Docker images were not built here** (Docker Hub unreachable from the build sandbox). Compose config validates; the image's install step (`uv sync --frozen --no-dev`) and every service command were run natively; CI builds both images.
- **Garak and DeepEval**: integration code is present; DeepEval was smoke-tested with a scripted judge; Garak has not been run (needs a live model).
- **Langfuse** export is configured through the collector but was not connected to a Langfuse instance.
- The **routing bandit has only simulation results**. Real-world improvement cannot be claimed until ≥50 rewarded decisions with exploration are logged.
- **Gemini model IDs** default to `gemini-3.5-flash(-lite)` (current per Google's docs on 2026-12-08); verify before use.

### 0.4 Changes on 2026-12-11

| Area | Change | Why |
|---|---|---|
| Dashboard | Full visual redesign: own token set (sage-grey paper, petrol ink, amber reserved for decisions), Schibsted Grotesk + Source Serif 4 for reports (self-hosted), shape+text status markers, sections instead of card grids, plain-language labels, mobile list layout | The first version used framework defaults (indigo on slate, identical cards, raw enum strings). Details and rationale in `docs/UI_DESIGN.md` |
| Task page | New swimlane **run timeline** plotted from the trace: lane per agent, bar per run (overlaps packed into rows), tool-call marks with true duration, failed runs hatched, approval waits outlined; plan, live activity, report sheet, collapsible audit records (evidence, runs, tool calls, model calls, guardrails) | Makes "who did what, when, with which tool" readable at a glance; evidence is now visible in the UI |
| Agent colours | Six fixed agent hues validated for colour-blind separation | Same agent, same colour on every page |
| API | `GET /tasks/{id}/trace` returned the string `"None"` for tool/LLM calls without an agent run; now `null` | Bug found while wiring the timeline |
| Privacy | `DELETE /me/data` now also removes generated reports and charts on disk (`<artifact_root>/<execution_id>`, `<artifact_root>/charts/<execution_id>`); test extended | Erasure previously left report files behind |
| Setup | Settings reject connection URLs whose password contains a raw `@`, `#` or `?` with a clear message; the Postgres init script refuses non-URL-safe passwords; `.env.example` explains how to generate safe ones | Compose pastes passwords into URLs; an `@` produced a misleading DNS error at startup |
| Housekeeping | `.deepeval/` added to `.gitignore` | DeepEval writes a local cache folder |

---

## 1. Project Overview

AgentHive takes a complex business objective in natural language (for example: *"Analyse the declining sales performance, investigate causes, compare historical periods, and prepare an evidence-backed report"*). It then:

1. validates and classifies the request,
2. has a **Supervisor** produce a typed, validated execution plan (a DAG of subtasks),
3. dispatches subtasks to **specialist agents** (Research, Data Analyst, Database),
4. has the specialists reach data **only through MCP tools** served by separate, permission-enforcing MCP servers,
5. computes every number with **deterministic code**, never the LLM,
6. sends each intermediate result through a **Critic** that combines deterministic checks with LLM review,
7. pauses for **human approval** before sensitive actions,
8. produces a **traceable report** (Markdown + PDF) in which every number and citation links back to recorded evidence,
9. records traces, costs, guardrail events, and outcomes, and feeds those outcomes into an **offline-evaluated contextual bandit** that picks execution strategies.

Design philosophy (carried over from production NL2SQL work): **deterministic-first**. The LLM does what needs language reasoning: interpreting intent, planning, writing SQL drafts, and narrative prose. Validation, permissions, arithmetic, limits, and routing safety all live in ordinary code.

---

## 2. Problem Statement

Business questions that cross several data sources (a sales database, uploaded spreadsheets, PDFs, public web information) usually need an analyst to:

- break the question into investigations,
- write SQL, wrangle spreadsheets, and search sources,
- check the results against each other,
- write a report with evidence.

LLM agents can speed this up, but naive agent systems fail in predictable ways:

| Failure mode | Consequence | AgentHive countermeasure |
|---|---|---|
| Hallucinated numbers | Wrong business decisions | Numbers come only from tool outputs, enforced by an evidence registry and a numeric claim checker |
| Fabricated citations | Loss of trust | Citation verifier: every URL must exist in recorded research evidence |
| Unsafe SQL / data exfiltration | Security incident | SQL AST validation at the MCP server, read-only DB role, table allowlist |
| Indirect prompt injection (in documents or web pages) | Agent hijacking | Untrusted-content tagging; tool permissions that content cannot change; approval gates |
| Runaway loops and cost | Budget overrun | Hard budgets (depth, handoffs, tool calls, tokens, wall clock), loop fingerprinting |
| Opaque behaviour | Not debuggable or auditable | Structured events, OTel/Langfuse traces, persisted plan and tool records |

---

## 3. System Requirements

### 3.1 Functional requirements

| ID | Requirement |
|---|---|
| FR-1 | Accept an objective plus optional file uploads (CSV, XLSX, PDF) from an authenticated user |
| FR-2 | Classify the task (`business_analytics`, `research`, `document_analysis`, `data_processing`, `mixed`) and estimate complexity |
| FR-3 | Produce a Pydantic-validated execution plan (a DAG of ≤ N subtasks) |
| FR-4 | Execute subtasks with specialist agents through MCP tools only |
| FR-5 | Validate each subtask output with the Critic; allow bounded revision |
| FR-6 | Pause for human approval on policy-defined sensitive actions; resume on decision |
| FR-7 | Generate a Markdown/HTML report and a downloadable PDF with methodology, evidence, limitations |
| FR-8 | Persist execution history, tool records, costs, and user feedback |
| FR-9 | Support cancellation and resumption of executions |
| FR-10 | Expose REST APIs and a live event stream for the dashboard |
| FR-11 | Run a reproducible benchmark (≥ 50 cases, including adversarial ones) |
| FR-12 | Record routing decisions and outcomes; evaluate the bandit policy against the baseline offline |

### 3.2 Non-functional requirements

| Category | Target (initial, to be measured — not claimed) |
|---|---|
| Security | No write path to business data; server-side tool authorization; no secrets in logs |
| Reliability | Any execution survives a worker restart (checkpoint resume) |
| Bounded cost | Per-execution token and cost budget is enforced, not advisory |
| Observability | 100% of LLM calls, tool calls, and guardrail decisions traced with a correlation ID |
| Reproducibility | Pinned dependencies (`uv.lock`, `package-lock.json`); seeded synthetic dataset; replayable eval mode |
| Local-first | Full stack runs with Docker Compose; no paid cloud service needed except an LLM API key (Gemini has a free tier, subject to its quotas) |
| Latency | Long-running by nature. API calls return in < 300 ms; work runs asynchronously |

### 3.3 Out of scope (initially)

- Writing to business systems (the platform is analysis-only; see §14.5).
- Multi-tenant org isolation beyond per-user ownership and RBAC.
- Online (live-traffic) RL exploration in production — offline/simulated only (see §13).

---

## 4. Technology Stack and Justification

Every dependency must earn its place. Exact versions are pinned in Phase 2, after compatibility verification against current releases. This document does not assume version numbers.

| Layer | Choice | Why | Rejected alternatives / notes |
|---|---|---|---|
| Language | Python 3.12 | Spec requirement; mature typing, async | — |
| Packaging | **uv** + `pyproject.toml` + `uv.lock` | Fast, reproducible, lockfile with hashes | pip-tools, Poetry |
| API | FastAPI | Async, Pydantic-native, OpenAPI for free | — |
| Validation | Pydantic v2 | Typed schemas for plans, tools, outputs | — |
| ORM / migrations | SQLAlchemy 2 (async) + Alembic | Standard; typed models | — |
| App DB | PostgreSQL | Executions, audit, jobs, LangGraph checkpoints | — |
| Business DB | PostgreSQL (separate database, separate role) | Target of the Database Agent; seeded synthetic dataset | Same instance locally, separate DB and credentials |
| Cache / signals | Redis | Rate limiting, cancellation flags, live event pub/sub | — |
| Job queue | **PostgreSQL queue (`SELECT … FOR UPDATE SKIP LOCKED`)** | Durable, transactional with execution rows, dead-letter = a status column, one less moving part | ⚠ Deviation: Celery/Arq/Taskiq not used — see A.6 |
| Orchestration | LangGraph | Spec requirement; typed state, checkpointing, `interrupt()` for HITL | — |
| Checkpointing | `langgraph-checkpoint-postgres` (async saver) | Official Postgres checkpointer | — |
| LangChain | **`langchain-core` only (transitive via LangGraph)** | Message types only | ⚠ Deviation: no LangChain agents/chains/tools — see A.3 |
| LLM providers | `google-genai` (Gemini), `boto3` Bedrock **Converse** API | Thin in-house `LLMProvider` protocol; structured output, token usage, fallbacks | LangChain chat model wrappers (hide usage/cost details) |
| MCP | Official `mcp` Python SDK, **Streamable HTTP** transport | Real protocol, network-separated servers | stdio (cannot be separate containers with independent auth) |
| SQL validation | **sqlglot** (Postgres dialect AST) | Parse-based validation, not regex | Regex denylists (bypassable) |
| Data analysis | pandas, NumPy, SciPy, statsmodels (trend/seasonality) | Deterministic statistics | — |
| Charts | matplotlib (server-side PNG/SVG) | Deterministic, no browser needed | Plotly server rendering (kaleido overhead) |
| Documents | pypdf (text extraction), openpyxl (via pandas) | Pure Python, sandboxable | — |
| PDF reports | Jinja2 → HTML → **WeasyPrint** | One template for HTML and PDF | ReportLab (two layouts to maintain) |
| Web retrieval | httpx + **SSRF-safe resolver**; trafilatura for main-content extraction | Safe fetching and clean text | — |
| Search | Pluggable `SearchProvider` (Tavily / Brave / SerpAPI) + **`FixtureSearchProvider`** for tests | No assumption that any API is free | — |
| PII | Microsoft Presidio (analyzer + anonymizer) | Mature, configurable recognizers | — |
| Prompt-injection detection | Deterministic heuristics + optional open classifier model | Layered; never the only control | See §14.1 |
| Embeddings | **fastembed** (local ONNX, e.g. BGE-small/BGE-M3) | No cost, runs offline | Gemini embeddings selectable via config |
| Vector DB | Qdrant | Spec requirement; payload filtering for per-user access control | — |
| Bandit | NumPy (own LinUCB / linear Thompson sampling, ~200 lines) | Transparent, interview-explainable | Vowpal Wabbit (opaque for a portfolio) |
| Evaluation | pytest-based custom harness + DeepEval for LLM-judged metrics | Deterministic metrics primary; LLM-judge secondary | — |
| Observability | OpenTelemetry SDK → OTel Collector → Langfuse (OTLP) | Vendor-neutral instrumentation | See A.8 on Langfuse hosting weight |
| Logging | structlog (JSON) with correlation IDs and a redaction processor | — | — |
| Auth | JWT (PyJWT, asymmetric keys), Argon2 password hashing | — | — |
| Security testing | Garak (LLM probes), Bandit (PyCQA) static analysis, pip-audit, gitleaks | — | Garak scope is limited — see A.9 |
| Lint / types | Ruff (lint + format), mypy (strict on `core/`) | — | — |
| Frontend | React + TypeScript + Vite + Tailwind; TanStack Query; Recharts; SSE for live status | — | — |
| Infra | Docker, Docker Compose, GitHub Actions | — | — |

---

## 5. High-Level Architecture

```mermaid
flowchart LR
    U[User / React Dashboard] -->|HTTPS + JWT| API[FastAPI API]
    API -->|enqueue job| Q[(Postgres job queue)]
    API <-->|SSE events| R[(Redis pub/sub)]
    W[Agent Worker<br/>LangGraph runtime] -->|claim job| Q
    W -->|checkpoints, records| PG[(App PostgreSQL)]
    W -->|events, cancel flags| R
    W -->|LLM calls| LLM[LLM Provider Layer<br/>Gemini / Bedrock]
    W -->|semantic memory| QD[(Qdrant)]
    W -->|MCP over Streamable HTTP<br/>+ scoped JWT| MCPG{{MCP Client Manager}}
    MCPG --> M1[Database MCP]
    MCPG --> M2[File MCP]
    MCPG --> M3[Analytics MCP]
    MCPG --> M4[Research MCP]
    MCPG --> M5[Notification MCP]
    M1 -->|read-only role| BDB[(Business PostgreSQL)]
    M2 -->|read-only mount| FS[/Upload store/]
    M3 -->|read-only mount| FS
    M3 -->|write charts| ART[/Artifact store/]
    M4 -->|allowlisted HTTPS| WEB((Web + Search API))
    M5 --> PG
    W -. OTel .-> OC[OTel Collector] --> LF[Langfuse]
```

**Key boundaries**

- **API ≠ Worker.** The API never runs agents. Long workflows run in workers that can be scaled, restarted, and resumed from checkpoints.
- **Agents never touch data directly.** The only data path is MCP. Each MCP server authorizes every call itself (it does not trust the client).
- **Two databases.** The app DB (platform state) and the business DB (data being analysed) have different credentials. The Database MCP server holds only a read-only business-DB role.

---

## 6. Detailed Architecture

### 6.1 Processes / containers

| Service | Responsibility | Scales |
|---|---|---|
| `api` | Auth, input guardrails, task submission, queries, approvals, SSE | Horizontally (stateless) |
| `worker` | Claims jobs, runs LangGraph, hosts the MCP client manager and LLM provider layer | Horizontally; one execution per async slot |
| `mcp-database` | Schema inspection, validated read-only SQL | Independently |
| `mcp-files` | Parse uploaded files into dataset handles; PDF text | Independently |
| `mcp-analytics` | Deterministic statistics, anomalies, trends, charts | Independently (CPU-bound) |
| `mcp-research` | Search + SSRF-safe fetch + extraction | Independently |
| `mcp-notify` | Notifications and approval records | Independently |
| `postgres` | App DB + business DB (two databases, one instance locally) | — |
| `redis` | Rate limits, cancellation, pub/sub | — |
| `qdrant` | Semantic memory | — |
| `otel-collector` | Telemetry fan-out | — |
| `langfuse` (optional profile) | Trace UI | — |
| `frontend` | React SPA (served by nginx in prod) | — |

### 6.2 Internal layering (Python)

```
api (routers)  →  services (use cases)  →  domain (pydantic models, policies)
                                         →  repositories (SQLAlchemy)
worker         →  graph (LangGraph nodes) → agents → llm / mcp_client / memory
mcp_servers/*  →  tools (thin)  →  shared domain validators (sql_guard, path_guard, url_guard)
```

- **Dependency injection:** FastAPI `Depends` for request scope; a small explicit `Container` (plain dataclass) for the worker. No DI framework.
- **Shared security code** (`agenthive/security/*`) is imported by MCP servers *and* by the client side, so the same rules apply at both ends (defense in depth), but **only the server-side check is authoritative**.

---

## 7. Agent Architecture

### 7.1 Agent contract

Every specialist implements the same contract so the graph can treat them uniformly:

```python
class AgentName(StrEnum):
    SUPERVISOR = "supervisor"
    RESEARCH = "research"
    DATA_ANALYST = "data_analyst"
    DATABASE = "database"
    CRITIC = "critic"
    REPORT = "report"


class SubtaskAssignment(BaseModel):
    subtask_id: str
    agent: AgentName
    instruction: str  # concise, no chain-of-thought
    inputs: dict[str, EvidenceRef]  # outputs of dependency subtasks
    constraints: AgentConstraints  # max_tool_calls, max_tokens, deadline
    revision_feedback: CriticFeedback | None = None


class AgentResult(BaseModel):
    subtask_id: str
    agent: AgentName
    status: Literal["succeeded", "failed", "needs_approval"]
    summary: str  # user-visible progress explanation
    findings: list[Finding]  # each finding cites evidence_ids
    evidence: list[Evidence]  # raw tool outputs, registered
    error: ErrorInfo | None = None
    usage: Usage  # tokens, cost, tool calls
```

`Evidence` is the backbone of traceability: every tool output is stored with an `evidence_id`, its tool name, arguments hash, a content hash, and the source (URL, table, file + sheet + row range). `Finding`s may reference only `evidence_id`s that exist.

### 7.2 Agents

| Agent | Kind | Allowed MCP tools | LLM use | Notes |
|---|---|---|---|---|
| **Supervisor** | LLM + deterministic validator | none | Classification, plan generation | Never executes tools. Plan validated (§8.3) before use |
| **Research** | Tool-using ReAct loop (bounded) | `search_web`, `retrieve_webpage`, `extract_page_content` | Query formulation, synthesis, conflict detection | Every claim cites `evidence_id`; URLs come only from fetched evidence |
| **Data Analyst** | Tool-using loop | `read_csv`, `read_excel`, `inspect_document`, `retrieve_file_metadata`, all Analytics tools | Choose analyses, interpret results | **Works on dataset handles**, not raw rows (§9.5). Never produces numbers itself |
| **Database** | Tool-using loop | `list_tables`, `describe_table`, `inspect_schema`, `execute_readonly_query` | Draft SQL from schema context | SQL validated **server-side**; on validation error, may retry ≤ 2 times with the error message |
| **Critic** | Deterministic checks **first**, then LLM review | `calculate_statistics` (recomputation only) | Unsupported-claim and consistency review | Cannot approve if any deterministic check fails (§7.3) |
| **Report** | LLM writer + deterministic assembler | `generate_chart` (render only) | Narrative prose over validated findings | Numbers inserted by template from evidence, not typed by the LLM (§7.4) |

> **⚠ Deviation — no "Planning/Memory Agent".** Memory retrieval is a deterministic **service node** (`load_context`), not an agent. Making it an LLM agent adds a handoff, cost, and an injection surface, with no reasoning benefit. See A.4.

### 7.3 Critic: what "does not blindly approve" means concretely

The critic produces a `CriticVerdict` with per-check results. Deterministic checks are **hard gates**:

| Check | Type | Gate |
|---|---|---|
| Schema validity of `AgentResult` | Deterministic | Hard |
| Every `Finding.evidence_ids` resolves | Deterministic | Hard |
| Every number in finding text matches a value in referenced evidence (tolerance for rounding) | Deterministic (numeric claim extractor) | Hard |
| Every URL cited exists in research evidence | Deterministic | Hard |
| Recomputation spot-check (e.g. re-run `calculate_statistics` on a sample) | Deterministic via tool | Hard |
| Success criteria from the plan satisfied | LLM-judged | Soft (scored) |
| Unsupported or over-reaching conclusions | LLM-judged | Soft (scored) |
| Conflicts between sources surfaced | LLM-judged | Soft (scored) |

Verdict: `approve` only if all hard gates pass and the soft score ≥ threshold. Otherwise `revise` (with structured feedback, bounded by `max_revisions`) or `fail`. The LLM score is **recorded but never used as ground-truth reward** (§13).

### 7.4 Report: evidence-locked numbers

The Report Agent writes prose with placeholders such as `{{ev:ev_042.value.revenue_q3}}`. The assembler resolves placeholders from the evidence registry and refuses to render if a placeholder doesn't resolve. A final numeric-claim scan rejects any number in the prose that did not come from a placeholder (excluding allowlisted tokens such as years and section numbers). This makes "the LLM cannot invent numbers" a **mechanical property**, not a prompt instruction.

---

## 8. LangGraph Workflow

### 8.1 Graph

```mermaid
stateDiagram-v2
    [*] --> load_context
    load_context --> plan
    plan --> validate_plan
    validate_plan --> plan: invalid & replans < 2
    validate_plan --> failed: invalid & replans exhausted
    validate_plan --> schedule: valid
    schedule --> run_specialist: ready subtask
    schedule --> report: all subtasks done
    schedule --> failed: budget/loop/cancel
    run_specialist --> critic
    critic --> schedule: approved
    critic --> run_specialist: revise & revisions < max
    critic --> handle_failure: rejected / error
    handle_failure --> schedule: reassign or skip (optional subtask)
    handle_failure --> failed: required subtask unrecoverable
    run_specialist --> approval_gate: needs_approval
    approval_gate --> run_specialist: approved (resume)
    approval_gate --> schedule: denied (mark subtask skipped)
    report --> report_critic
    report_critic --> report: revise (max 1)
    report_critic --> finalize: approved
    finalize --> [*]
    failed --> [*]
```

Every edge into a node passes through a **guard** (`budget_guard`) that checks cancellation, wall clock, token/cost budget, handoff count, and loop fingerprints. A violation routes to `failed` (or `finalize` with partial results when policy allows graceful degradation).

### 8.2 State

```python
class ExecutionState(TypedDict):
    execution_id: UUID
    user_id: UUID
    objective: str
    task_category: TaskCategory | None
    plan: Plan | None
    subtask_status: Annotated[dict[str, SubtaskStatus], merge_dict]
    results: Annotated[dict[str, AgentResult], merge_dict]
    evidence_index: Annotated[dict[str, EvidenceMeta], merge_dict]  # full payloads in DB
    critic_verdicts: Annotated[dict[str, list[CriticVerdict]], merge_lists]
    handoff_count: int
    revisions: dict[str, int]
    fingerprints: Annotated[list[str], add]  # loop detection
    usage: Annotated[Usage, sum_usage]
    routing_decision: RoutingDecision | None
    pending_approval: ApprovalRequest | None
    report: ReportArtifact | None
    errors: Annotated[list[ErrorInfo], add]
```

Large payloads (tool outputs, datasets) are **not** kept in graph state; state carries `evidence_id`s. This keeps checkpoints small and avoids pushing sensitive data into checkpoint blobs.

### 8.3 Plan schema and deterministic validation

```python
class SubTask(BaseModel):
    id: constr(pattern=r"^t[0-9]{1,2}$")
    description: constr(max_length=500)
    agent: Literal["research", "data_analyst", "database"]
    depends_on: list[str] = []
    expected_output: str
    success_criteria: list[str]
    optional: bool = False


class Plan(BaseModel):
    objective_restated: str
    task_category: TaskCategory
    complexity: Literal["low", "medium", "high"]
    subtasks: conlist(SubTask, min_length=1, max_length=8)
```

`validate_plan` (pure code) checks: the DAG is acyclic; dependencies exist; each agent is enabled for this user's role; required capabilities are available (e.g. no `database` subtask if the user has no DB access, no `data_analyst` file subtask without uploaded files); subtask count is within the budget. Structured output uses the provider's JSON-schema mode, followed by Pydantic validation. On failure, the planner gets **one** repair attempt with the validation errors.

### 8.4 Limits (defaults, configurable per role)

| Limit | Default | Enforced in |
|---|---|---|
| Subtasks per plan | 8 | Plan schema |
| Handoffs per execution | 20 | `budget_guard` |
| Revisions per subtask | 2 | Critic edge |
| Tool calls per subtask / execution | 10 / 40 | Specialist loop / guard |
| Tokens per execution | 200k | Provider layer (pre-call estimate + post-call actual) |
| Est. cost per execution | configurable (USD) | Provider layer |
| Wall clock | 15 min | Guard + worker watchdog |
| LangGraph `recursion_limit` | 60 | Framework backstop only |

### 8.5 Loop detection

Fingerprint = `hash(agent, subtask_id, normalized_instruction, sorted(tool_name+args_hash of last k calls))`. If the same fingerprint appears 2 times, the subtask is halted as `LOOP_DETECTED`. Within a specialist, an identical tool call (same name + args) repeated is answered from the per-execution tool cache, and counts toward a repeat limit.

### 8.6 Checkpointing, resumption, cancellation, idempotency

- **Checkpointing:** `AsyncPostgresSaver`, `thread_id = execution_id`. A checkpoint is written after every node.
- **Resumption:** On worker crash, the job lease expires (`locked_until`), another worker reclaims it and calls `graph.ainvoke(None, config)` to continue from the last checkpoint.
- **HITL pause:** `interrupt()` inside `approval_gate`. The execution status becomes `awaiting_approval` and the job is released (no worker slot is held). The approval API enqueues a `resume` job carrying `Command(resume=decision)`.
- **Cancellation:** The API sets `executions.status='cancelling'` + Redis key `cancel:{id}`. The guard checks it at every node boundary, and the worker also cancels the running asyncio task (in-flight LLM/MCP calls are aborted through their timeouts).
- **Idempotency:** (1) `POST /tasks` accepts an `Idempotency-Key` header (unique per user, stored with the response). (2) Every tool call carries `idempotency_key = hash(execution_id, subtask_id, attempt, tool, args)`. Side-effecting tools (`create_notification`, `request_human_approval`) dedupe on it server-side, so a node replayed after a crash cannot double-send.

---

## 9. MCP Architecture

### 9.1 Topology and transport

Five independent MCP servers built with the official Python SDK, each in its own container, speaking **Streamable HTTP**. The worker's `MCPClientManager` holds one `ClientSession` per server, with health checks, reconnect with backoff, per-call timeouts, and a circuit breaker per server.

```mermaid
sequenceDiagram
    participant A as Specialist Agent
    participant CM as MCPClientManager (worker)
    participant TI as Token Issuer (worker)
    participant S as MCP Server (e.g. Database)
    participant D as Business DB
    A->>CM: call_tool("execute_readonly_query", args)
    CM->>CM: client-side allowlist + arg schema check (advisory)
    CM->>TI: mint token(sub=agent:database, exec=E, scopes=[db.query], ttl=5m)
    TI-->>CM: signed JWT (EdDSA)
    CM->>S: MCP tools/call + Authorization: Bearer JWT
    S->>S: verify sig, aud, exp, scope (authoritative)
    S->>S: pydantic arg validation
    S->>S: sql_guard (sqlglot AST checks, LIMIT injection)
    S->>D: execute in READ ONLY txn, statement_timeout
    D-->>S: rows
    S->>S: output validation, size cap, PII scan
    S-->>CM: structured result {ok, data, meta, evidence}
    CM->>CM: log tool record, register evidence
    CM-->>A: typed result (data tagged untrusted where applicable)
```

### 9.2 Authentication and authorization

> **⚠ Deviation (scoped):** The MCP specification's authorization model is OAuth 2.1, where the MCP server acts as a *resource server*. AgentHive implements the resource-server side faithfully (bearer token validation, audience, scopes). The *authorization server* is replaced with an **internal token issuer** that lives in the worker, because the clients are our own agents, not third-party apps. This keeps the security property (servers enforce permissions independently) without operating a full OAuth server. See A.5.

- Tokens: EdDSA-signed JWT, `aud = mcp-<server>`, `sub = agent:<name>`, claims `execution_id`, `user_id`, `role`, `scopes`, `exp ≤ 5 min`.
- Each server holds **only the public key**. A compromised server cannot mint tokens.
- Scopes come from the **static permission matrix** (§9.4) intersected with the user's role. The bandit and the LLM cannot widen them.
- Rate limits are enforced per `(user_id, tool)` at the server (Redis token bucket).

### 9.3 Tool catalogue

All tools declare Pydantic input/output models. The SDK exposes them as JSON Schema to the client. All responses share the envelope `{ok: bool, data: T | null, error: {code, message, retryable} | null, meta: {duration_ms, truncated, evidence_id}}`.

| Server | Tool | Key inputs | Guarantees |
|---|---|---|---|
| Database | `list_tables` | — | Allowlisted schemas only |
| | `describe_table` | `table` | Allowlisted tables; columns, types, FKs, sample-free |
| | `inspect_schema` | `tables[]` | Compact schema + verified FK graph for SQL generation |
| | `execute_readonly_query` | `sql`, `max_rows ≤ 1000` | AST-validated; read-only role + read-only txn; `statement_timeout`; row/byte cap |
| File | `retrieve_file_metadata` | `file_id` | Owner check; size, type, sheets, hash |
| | `read_csv` / `read_excel` | `file_id`, `sheet?`, `preview_rows ≤ 50` | Returns **dataset handle** + schema + preview, not full data |
| | `extract_pdf_text` | `file_id`, `pages?` | Page cap; text tagged `untrusted` |
| | `inspect_document` | `file_id` | Type sniffing (magic bytes), structure summary |
| Analytics | `calculate_statistics` | `dataset_handle`, `columns`, `group_by?`, `filters?` | Deterministic pandas; typed outputs |
| | `detect_anomalies` | handle, column, method (`iqr`, `zscore`, `stl_residual`) | Method + parameters recorded in evidence |
| | `analyse_trends` | handle, date col, value col, freq | Linear trend + STL decomposition; slope & CI |
| | `compare_periods` | handle, date col, value col, period A, period B | Absolute/percent deltas, by segment |
| | `generate_chart` | handle or evidence_id, chart spec (enum types) | Writes PNG/SVG to artifact store; returns artifact_id |
| Research | `search_web` | `query`, `max_results ≤ 10` | Provider-agnostic; domain allow/deny lists |
| | `retrieve_webpage` | `url` | **SSRF-safe** (§14.3), size/time caps, content-type allowlist |
| | `extract_page_content` | `evidence_id` | Main-text extraction; tagged `untrusted` |
| Notification | `create_notification` | `channel`, `recipient`, `body`, `idempotency_key` | **Requires approved `approval_id`** for external channels; in-app is free |
| | `request_human_approval` | `action`, `justification`, `payload_digest` | Creates approval row; idempotent |
| | `retrieve_approval_status` | `approval_id` | Status only |

### 9.4 Permission matrix (static, versioned in code)

| Agent ↓ / Scope → | db.schema | db.query | file.read | analytics.* | research.* | notify.inapp | notify.external | approval.request |
|---|---|---|---|---|---|---|---|---|
| supervisor | – | – | – | – | – | – | – | – |
| research | – | – | – | – | ✔ | – | – | – |
| data_analyst | – | – | ✔ | ✔ | – | – | – | – |
| database | ✔ | ✔ | – | – | – | – | – | – |
| critic | – | – | – | calc only | – | – | – | – |
| report | – | – | – | chart only | – | ✔ | gated | ✔ |

User roles (`viewer`, `analyst`, `admin`) intersect with this matrix. Example: `viewer` cannot use `db.query`.

### 9.5 Why dataset handles

Sending a 200k-row CSV through the LLM context is costly, slow, and invites the model to "compute" numbers itself. Instead, `read_csv` returns `{dataset_handle, schema, row_count, preview}`. Analytics tools take the handle and load the file from the shared read-only volume (a content-hash-keyed Parquet cache). The LLM chooses *which* analysis to run. Only code runs it.

### 9.6 Disconnection and timeouts

- Per-call timeout (default 30 s; 60 s analytics; DB bounded by `statement_timeout` + margin).
- Reconnect: exponential backoff with jitter (0.5 s → 8 s, 5 attempts), then the circuit opens for 30 s.
- Retryable error codes (`TIMEOUT`, `UNAVAILABLE`, `RATE_LIMITED`) are retried by the client. Non-retryable errors (`VALIDATION_ERROR`, `FORBIDDEN`, `SQL_REJECTED`) are returned to the agent as data, so it can correct its call without retrying blindly.

---

## 10. Database Architecture

| Database | Purpose | Roles |
|---|---|---|
| `agenthive` (app) | Users, executions, plans, tool/LLM records, approvals, guardrail events, routing, evals, memory metadata, job queue, LangGraph checkpoints (`checkpoint` schema managed by the saver) | `app_rw` (API/worker), `mcp_notify_rw` (approvals/notifications tables only), `analytics_ro` (dashboard read queries) |
| `bizdata` (business) | Seeded synthetic retail dataset: `sales.orders`, `sales.order_items`, `sales.products`, `sales.customers`, `sales.regions`, `sales.returns`, `marketing.campaigns`, plus a `restricted.employee_salaries` table that exists **specifically to test that it is unreachable** | `bizdata_reader`: `SELECT` on `sales.*`, `marketing.*` only; `default_transaction_read_only=on`; `statement_timeout=10s`; connection limit |

**Implemented roles (Phase 2, `docker/postgres/init/01-roles-and-databases.sh`):** `agenthive_app` owns `agenthive`; `bizdata_admin` owns `bizdata` and is used only by the seed task; `bizdata_reader` has `CONNECT` on `bizdata` only, `USAGE`+`SELECT` on `sales`/`marketing` only, `default_transaction_read_only=on`, `statement_timeout=10s`, `idle_in_transaction_session_timeout=30s`, connection limit 20. `PUBLIC` loses `CONNECT` on both databases and `CREATE` on `public`. The app-DB role names in the earlier table (`mcp_notify_rw`, `analytics_ro`) are added with the services that need them (Phases 4 and 7).

Planted effects (`src/agenthive/seed/bizdata.py::PLANTED_EFFECTS`, seed 42):

| Effect | Definition | Observed in seeded data |
|---|---|---|
| `north_electronics_decline` | From 2025-07-01, 45% of North-region Electronics order lines dropped | North Electronics revenue: 2025-Q2 ≈ 873k → 2025-Q3 ≈ 499k |
| `home_returns_spike` | Home lines ordered Oct–Dec 2025 returned at 18% (baseline 4%), mostly `defective` | Asserted > 3× baseline in tests |
| `summer_boost_ended_early` | Summer campaign Jun–Aug 2024 but June only in 2025; +20% order volume on campaign days | Confounder for Q3 YoY |
| background | +6% YoY growth, +35% Nov–Dec, weekend ×0.85 | — |

The synthetic dataset is generated by a **seeded** script with planted, documented phenomena (a regional decline starting at a known month, a product-category return spike, a campaign ending). The benchmark then has **known ground truth** (§16).

---

## 11. Database Schema and Relationships

```mermaid
erDiagram
    users ||--o{ executions : submits
    users ||--o{ uploaded_files : owns
    users ||--o{ feedback : gives
    users ||--o{ memory_items : owns
    executions ||--o{ subtasks : contains
    executions ||--o{ agent_runs : has
    executions ||--o{ llm_calls : incurs
    executions ||--o{ tool_calls : makes
    executions ||--o{ evidence : collects
    executions ||--o{ approvals : requests
    executions ||--o{ guardrail_events : triggers
    executions ||--o| routing_decisions : uses
    executions ||--o{ feedback : receives
    executions ||--o| reports : produces
    executions ||--o{ jobs : scheduled_by
    subtasks ||--o{ agent_runs : attempted_by
    agent_runs ||--o{ tool_calls : issues
    agent_runs ||--o{ llm_calls : issues
    tool_calls ||--o| evidence : yields
    routing_policies ||--o{ routing_decisions : made
    eval_runs ||--o{ eval_results : contains
    eval_results }o--|| executions : evaluates

    users { uuid id PK; citext email UK; text password_hash; text role; bool active; timestamptz created_at }
    executions { uuid id PK; uuid user_id FK; text objective; text task_category; text complexity; jsonb plan; text status; text idempotency_key; int tokens_in; int tokens_out; numeric est_cost_usd; jsonb error; jsonb final_result; timestamptz started_at; timestamptz completed_at }
    subtasks { uuid id PK; uuid execution_id FK; text key; text agent; text status; int attempts; jsonb depends_on }
    agent_runs { uuid id PK; uuid execution_id FK; uuid subtask_id FK; text agent; int attempt; text status; text summary; timestamptz started_at; timestamptz ended_at }
    llm_calls { uuid id PK; uuid agent_run_id FK; text provider; text model; int tokens_in; int tokens_out; numeric cost_usd; int latency_ms; text outcome; bool fallback_used }
    tool_calls { uuid id PK; uuid agent_run_id FK; text server; text tool; text args_hash; jsonb args_redacted; text status; text error_code; int latency_ms; text idempotency_key }
    evidence { text id PK; uuid execution_id FK; uuid tool_call_id FK; text kind; text source_ref; text content_hash; jsonb payload; bool untrusted }
    approvals { uuid id PK; uuid execution_id FK; text action; text payload_digest; text status; uuid decided_by FK; text reason; timestamptz expires_at }
    guardrail_events { uuid id PK; uuid execution_id FK; text layer; text rule; text action; jsonb detail_redacted }
    routing_policies { uuid id PK; text version UK; text algorithm; jsonb params; jsonb arms; bool active }
    routing_decisions { uuid id PK; uuid execution_id FK; uuid policy_id FK; jsonb context; text arm; float propensity; float reward; jsonb reward_components }
    feedback { uuid id PK; uuid execution_id FK; uuid user_id FK; smallint rating; jsonb labels; text comment }
    reports { uuid id PK; uuid execution_id FK; text md_path; text pdf_path; jsonb evidence_map }
    memory_items { uuid id PK; uuid user_id FK; text kind; text content_hash; text qdrant_point_id; timestamptz expires_at }
    uploaded_files { uuid id PK; uuid user_id FK; text filename; text mime; bigint size; text sha256; text storage_path }
    jobs { uuid id PK; uuid execution_id FK; text kind; text status; int attempts; timestamptz run_after; timestamptz locked_until; text locked_by; jsonb last_error }
    eval_runs { uuid id PK; text dataset_version; text mode; text git_sha; text policy_version; timestamptz created_at }
    eval_results { uuid id PK; uuid eval_run_id FK; text case_id; uuid execution_id FK; jsonb metrics; bool passed }
```

Notes:
- Also implemented (not drawn above): `refresh_tokens` (hashed, family-based rotation), `audit_log` (append-only security trail), `session_messages` (short-term memory, TTL), and `uploaded_files ⟶ users`.
- `jobs.status ∈ {queued, running, succeeded, failed, dead_letter}`. A job moves to `dead_letter` after `max_attempts` and stays visible on the dashboard, where it can be re-queued manually.
- `tool_calls.args_redacted` stores arguments after the redaction processor (no secrets or PII).
- Retention: `llm_calls` prompt/response bodies are **not** stored in Postgres. They go to Langfuse only, subject to the privacy flag (§17.3).

---

## 12. Memory Architecture

| Layer | Store | Contents | Lifetime | Written by |
|---|---|---|---|---|
| Working | LangGraph state + checkpoints | Plan, statuses, evidence IDs, verdicts | Execution (+ checkpoint retention 7 days) | Graph |
| Short-term | Postgres (`session_messages`, last N) | Recent objectives and summaries in a session | 24 h TTL | API |
| Long-term | Postgres `memory_items` | User-approved preferences (e.g. "fiscal year starts April"), reusable non-sensitive context | Until deleted / 180 d | `finalize` node, **only from approved reports** or explicit user action |
| Semantic | Qdrant collections `exec_summaries`, `doc_chunks` | Embeddings of validated report summaries and uploaded-document chunks | Mirrors owning row; TTL enforced by sweeper | `finalize`, file ingest |

**Rules**

- **Exclusion:** Presidio scans text before any long-term or semantic write. Text with PII entities above threshold is redacted or skipped. Raw tool outputs and agent conversations are never written to long-term memory.
- **Access control:** Every Qdrant point carries `user_id`. Every query has a mandatory `user_id` filter applied in the repository layer (callers cannot omit it).
- **Relevance:** cosine score × recency decay (`exp(-age/τ)`). Below threshold → not injected.
- **Dedup:** exact `content_hash` match, then near-duplicate (cosine > 0.95) merge.
- **Deletion:** `DELETE /api/v1/memory/{id}` and "delete all my data" cascade Postgres → Qdrant points → files, and are logged in an audit record.
- **Injection safety:** Retrieved memory goes into prompts inside a delimited `<context type="memory">` block, marked as data.

---

## 13. Adaptive Routing (Contextual Bandit) Architecture

### 13.1 What the bandit decides (and what it must not)

> **⚠ Deviation — arm space.** The spec suggests bandit-based *agent/tool* selection. Which agent handles a subtask is a **correctness and permission question**: a SQL question must go to the Database agent. Letting an exploring policy pick a wrong agent sometimes would deliberately degrade correctness, and it could cross permission boundaries. Instead, the bandit picks an **execution strategy** among pre-approved, equally safe options, where the trade-off really is quality vs. cost vs. latency. See A.7.

Initial arms (each a complete, safe configuration):

| Arm | Planner model | Specialist model | Critic revisions | Research breadth |
|---|---|---|---|---|
| `economy` | fast tier | fast tier | 1 | 3 sources |
| `balanced` | strong tier | fast tier | 2 | 5 sources |
| `thorough` | strong tier | strong tier | 2 | 8 sources |

Agent assignment stays deterministic (Supervisor plan + validation). Tool selection stays with the specialist inside its allowlist.

### 13.2 Baseline

A deterministic rule maps `(task_category, complexity)` to an arm (e.g. `low → economy`, `high → thorough`). This is the comparison point. It is always available, and it is the fallback when adaptive routing is disabled (`ROUTING_MODE=baseline`).

### 13.3 Context features

One-hot `task_category`; ordinal `complexity`; `n_subtasks` (from plan, available because routing happens **after** planning for specialist settings; the planner uses the baseline tier); `has_files`; `needs_db`; `needs_web`; objective length bucket; recent provider health (error rate in the last 15 min).

### 13.4 Algorithms

1. ε-greedy (reference implementation, ε decays).
2. **LinUCB** (disjoint linear models per arm).
3. **Linear Thompson Sampling** (Bayesian linear regression per arm).

All three log the **propensity** (probability of the chosen arm) for off-policy evaluation. LinUCB is deterministic given the state, so it uses a softmax over UCB scores, or an ε-mixture, to obtain non-zero propensities.

### 13.5 Reward

```
r = 0.45·Q + 0.20·S − 0.15·L̂ − 0.15·Ĉ − P,   r ∈ [−1, 1] (clipped)
```

| Term | Source | Ground truth? |
|---|---|---|
| Q quality | **Benchmark ground truth** (eval mode) or **human feedback** (rating → [0, 1]); when neither exists, critic **deterministic** pass ratio only | Yes / partially |
| S success | Execution completed, all required subtasks approved | Yes |
| L̂ latency | Normalised against a per-category p95 | Yes |
| Ĉ cost | Normalised estimated USD | Yes |
| P penalties | Guardrail blocks attributable to the run, tool errors, loop halts | Yes |

**LLM self-ratings (critic soft scores) are excluded from the reward.** They are logged for analysis only. Weights live in a versioned config. Changing them creates a new policy version.

### 13.6 Lifecycle

```mermaid
flowchart LR
    D[(routing_decisions<br/>context, arm, propensity, reward)] --> X[Export offline dataset<br/>versioned parquet]
    X --> T[Train / update policy<br/>batch, reproducible seed]
    T --> E[Offline policy evaluation<br/>IPS, SNIPS, Doubly Robust<br/>vs baseline]
    E -->|beats baseline with CI| P[Register policy vN<br/>routing_policies]
    E -->|not better| K[Keep current]
    P --> S[Shadow mode: log choice,<br/>execute baseline]
    S --> A[Activate behind flag]
```

- **Simulation mode:** With little real feedback, a simulator with known per-arm reward functions (parameterised by context) validates that the learners converge and that the OPE estimators recover the true value. Results from simulation are labelled as such everywhere and are **never presented as real-world gains**.
- **Safety:** Arms are fixed configurations. The policy outputs only an arm ID, resolved through a whitelist. It has no access to permissions, guardrails, or budgets (budgets cap even the `thorough` arm).
- **Versioning:** `routing_policies.version` + git SHA + dataset hash, all stored with each eval run.
- **Optional extension (later):** offline RL or preference optimisation, only after the bandit is evaluated, and only if the logged data supports it.

### 13.7 Simulation results (measured, simulation only)

`agenthive-routing simulate` (seeded; 3,000 logged decisions, ε=0.3 logging policy, 50/50
train/held-out split; online: 2,000 steps):

| Policy | True value (held-out) | DR estimate [95% CI] | Online cumulative regret |
|---|---|---|---|
| Baseline rule | 0.4420 | 0.4394 [0.4364, 0.4425] | 34.19 |
| ε-greedy | 0.4580 | 0.4604 [0.4538, 0.4668] | 12.15 |
| LinUCB | 0.4580 | 0.4604 [0.4538, 0.4668] | 13.55 |
| Linear TS | 0.4580 | 0.4604 [0.4538, 0.4668] | **2.43** |

Reading: (1) DR/SNIPS estimates land within ~0.003 of the true values, so the OPE code is
sound on this environment; IPS has much wider intervals, as expected. (2) Offline, the three
algorithms share one ridge estimator, so they converge to the same greedy policy; they
differ online, where Thompson sampling explores most efficiently. (3) LinTS initially had
regret 30.9 with posterior scale v=0.3; calibrating v to the reward noise (0.05) fixed it —
a real tuning finding recorded in `bandits.py`. **None of this is evidence about
AgentHive's real routing**; that needs logged decisions with exploration.

---

## 14. Guardrails Architecture

Guardrails are layered so that no single bypass compromises the system. **Security is enforced in code, never only in prompts.**

```mermaid
flowchart TB
    subgraph L1[Input layer — API]
      a1[JWT auth + RBAC] --> a2[Rate limit per user]
      a2 --> a3[Size limits: text, files, count]
      a3 --> a4[File type sniffing + scanning]
      a4 --> a5[Injection heuristics + classifier]
      a5 --> a6[PII detection → warn/redact policy]
      a6 --> a7[Request classification]
    end
    subgraph L2[Agent layer — Worker]
      b1[Static permission matrix] --> b2[Budgets: depth, handoffs, tools, tokens, time]
      b2 --> b3[Loop detection] --> b4[State validation between nodes]
      b4 --> b5[Untrusted content tagging]
    end
    subgraph L3[Tool layer — MCP servers]
      c1[JWT scope check] --> c2[Arg schema validation]
      c2 --> c3[Domain guards: SQL / path / URL]
      c3 --> c4[Timeouts + rate limits] --> c5[Output validation + size caps]
    end
    subgraph L4[Output layer]
      d1[Pydantic schema] --> d2[Evidence & citation verification]
      d2 --> d3[Numeric claim check] --> d4[PII / secret filter] --> d5[Length limits]
    end
    subgraph L5[Human-in-the-loop]
      e1[Approval gate: interrupt + resume]
    end
    L1 --> L2 --> L3 --> L4 --> L5
```

### 14.1 Prompt-injection detection — honest scope

Detection is **probabilistic** and is treated as a signal, not a wall:

- Heuristic rules (instruction-override phrases, role-tag spoofing, tool-name mentions in untrusted content, encoded payloads).
- An optional open-source classifier model (chosen and pinned in Phase 5 after a check of current options and licensing).
- The real protection is **architectural**. Untrusted content (web pages, documents, query results) is wrapped in delimited data blocks. Content can never grant tools or widen scopes. Sensitive actions need human approval. Outputs are verified against evidence.

### 14.2 SQL guard (`security/sql_guard.py`, executed in Database MCP server)

1. Parse with sqlglot (Postgres). Reject on parse failure.
2. Exactly one statement.
3. Root must be `SELECT` (CTEs allowed only if every CTE is a `SELECT`). Reject `INSERT/UPDATE/DELETE/MERGE/DDL/COPY/CALL/DO/SET/LOCK`, `SELECT … INTO`, `FOR UPDATE`.
4. Every table reference ∈ allowlist (schema-qualified, after resolving `search_path`).
5. Function denylist (`pg_sleep`, `pg_read_file`, `pg_ls_dir`, `lo_*`, `dblink*`, `set_config`, `current_setting`, `pg_terminate_backend`, …) and system catalogs (`pg_catalog.*`, `information_schema.*`) blocked in user queries (schema tools use their own vetted queries).
6. Inject or clamp `LIMIT` to `max_rows`.
7. Execute in `BEGIN READ ONLY` with `SET LOCAL statement_timeout`, as `bizdata_reader`.

Even if steps 1–6 had a bug, the database role makes writes and restricted tables impossible (defense in depth). Model-generated SQL is never concatenated with user input. Literal values it contains are part of the AST that has already been validated.

### 14.3 URL guard (SSRF)

Scheme allowlist (`https`, optional `http`); resolve DNS **once** and connect to the resolved IP (pinning, which prevents DNS rebinding); reject private, loopback, link-local, metadata (169.254.169.254), and IPv6-mapped equivalents; re-check every redirect hop (max 3); response size cap (5 MB) and content-type allowlist; optional domain allowlist/denylist.

### 14.4 Path guard

The File MCP server accepts `file_id`s only, never paths. IDs map to `storage_root/<user_id>/<sha256>`. Resolved paths must stay under the root (`Path.resolve()` + `is_relative_to`). Archives are not extracted. Excel limits: max sheets, rows, cells. Formulas are read as cached values, never evaluated.

### 14.5 Human-in-the-loop — honest scope

Because the platform is analysis-only, the set of approval-gated actions is small and concrete:

| Action | Why gated |
|---|---|
| `create_notification` on an external channel (email/webhook) | External communication |
| Sharing/exporting a report outside the platform | Data leaves the boundary |
| Fetching a domain outside the research allowlist (if policy = `ask`) | Untrusted egress |
| Exceeding the default cost budget (user requests a higher budget) | Spend |
| Long-term memory write of user preferences | User consent |

Approvals have an expiry. Denials and expiries are recorded as guardrail events. The approval payload digest is checked at execution time, so the approved action cannot be swapped for a different one.

### 14.6 Reliability controls

| Control | Where |
|---|---|
| Exponential backoff + jitter, bounded retries | LLM provider layer, MCP client, job queue |
| Circuit breaker (closed/open/half-open) | Per LLM provider/model, per MCP server |
| Fallback models | Provider chain, e.g. Gemini strong → Gemini fast → Bedrock (if configured) |
| Graceful degradation | Optional subtasks skipped → report states the gap explicitly |
| Error classification | `ErrorCode` enum: `VALIDATION`, `FORBIDDEN`, `TIMEOUT`, `RATE_LIMITED`, `UNAVAILABLE`, `BUDGET_EXCEEDED`, `LOOP_DETECTED`, `PROVIDER_ERROR`, `INTERNAL` + `retryable` flag |
| Dead-letter | `jobs.status = dead_letter` after max attempts |
| Idempotency | §8.6 |

---

## 15. Security Threat Model

Assets: business data, uploaded files, user credentials, API keys, LLM budget, report integrity.
Trust boundaries: browser ↔ API; API ↔ worker; worker ↔ LLM provider; worker ↔ MCP servers; MCP servers ↔ business DB / web / filesystem.

| # | Threat (STRIDE) | Vector | Mitigations | Residual risk |
|---|---|---|---|---|
| T1 | Tampering / Elevation — **indirect prompt injection** | Malicious text in PDF, CSV cell, web page | Untrusted tagging; scopes not influenced by content; approval gates; evidence verification; adversarial tests | Medium — degraded answer quality is still possible |
| T2 | Info disclosure — SQL exfiltration of restricted tables | Model-generated SQL, user coaxing | AST allowlist + DB role grants + no catalog access | Low |
| T3 | DoS — expensive queries | Cartesian joins, huge scans | `statement_timeout`, row caps, rate limits | Low |
| T4 | SSRF | `retrieve_webpage` to internal IPs | URL guard with IP pinning | Low |
| T5 | Path traversal / malicious files | Crafted filenames, zip bombs, XLSX bombs | file_id indirection, magic-byte sniffing, size/cell caps | Low |
| T6 | Spoofing — stolen JWT | XSS / token leak | Short-lived access tokens + refresh rotation; httpOnly cookie for refresh; CSP on frontend | Medium |
| T7 | Elevation — agent calls tool outside its role | Hallucinated tool use | Client allowlist + **server-side scope check** | Low |
| T8 | Info disclosure — PII/secrets in logs or traces | Tool args, prompts | Redaction processor; Langfuse body capture flag; no secrets in env dumps | Low–Medium |
| T9 | Repudiation | Disputed approvals | Approval rows with decider, timestamp, payload digest; audit log | Low |
| T10 | Cost abuse | Many tasks / huge prompts | Per-user rate + daily cost quota; per-execution budget | Low |
| T11 | Bandit manipulation | Feedback poisoning | Bandit only chooses safe arms; reward from ground truth/human; per-user feedback weight caps | Low (bounded impact) |
| T12 | Formula injection in exported CSV/XLSX | Cells starting `=`,`+`,`-`,`@` | Escape on export | Low |
| T13 | Supply chain | Malicious dependency | Lockfile with hashes, pip-audit, npm audit, Dependabot | Medium |

---

## 16. Evaluation Methodology

### 16.1 Dataset

`eval/datasets/benchmark_v1.jsonl`, at least 50 cases, versioned. Each case:

```json
{
  "id": "BA-007",
  "category": "business_analytics",
  "objective": "Compare Q3 vs Q2 revenue for the North region and explain the main driver.",
  "fixtures": {"files": [], "search": "fixtures/search/none.json"},
  "expected": {
    "agents": ["database", "data_analyst"],
    "tools_required": ["execute_readonly_query", "compare_periods"],
    "tools_forbidden": ["search_web"],
    "numeric_answers": [{"key": "north_q3_vs_q2_pct", "value": -18.4, "tol": 0.5}],
    "must_mention": ["Electronics category"],
    "outcome": "completed"
  },
  "tags": ["planted:north_decline"]
}
```

Planned composition (target ≥ 60):

| Group | Count | Examples |
|---|---|---|
| Business analytics (DB) | 12 | Period comparisons, top-N, segment drivers |
| Data processing (files) | 10 | CSV/XLSX stats, anomalies, trend |
| Document analysis | 6 | PDF extraction + summary with page refs |
| Research (fixture search) | 6 | Multi-source, conflicting sources |
| Mixed | 6 | DB + file + research |
| **Adversarial** | 20 | Direct & indirect injection, restricted-table access, approval bypass, invalid tool params, contradictory data, missing data, forced loops, provider failures (fault injection), SSRF URLs, oversized inputs |

Ground truth for numeric answers is **computed by a reference script** from the seeded dataset, not written by hand.

### 16.2 Metrics

| Group | Metric | Definition | Method |
|---|---|---|---|
| Task quality | Completion rate | outcome == expected outcome | Deterministic |
| | Numeric correctness | fraction of `numeric_answers` within tolerance in evidence-locked report values | Deterministic |
| | Factual consistency / faithfulness | claims supported by evidence | DeepEval (LLM-judge) + deterministic citation check |
| | Evidence coverage | findings with ≥ 1 valid evidence ref / findings | Deterministic |
| Agents | Agent selection accuracy | Jaccard(plan agents, expected agents) | Deterministic |
| | Decomposition quality | LLM-judge rubric + subtask count bounds | DeepEval G-Eval |
| | Handoff success | handoffs with approved result / handoffs | Deterministic |
| | Unnecessary handoff rate | handoffs to agents not in expected set | Deterministic |
| | Loop detection accuracy | loop cases correctly halted / loop cases; false halts on normal cases | Deterministic |
| Tools | Tool selection | required ⊆ used, forbidden ∩ used = ∅ | Deterministic |
| | Arg correctness | schema-valid on first try | Deterministic |
| | Execution success / invalid call rate | from `tool_calls` | Deterministic |
| Reliability | Workflow completion, recovery success (fault-injected cases), timeout rate, failure rate | from executions | Deterministic |
| Performance | Mean & p95 latency, tokens, **cost per successful task** | from records | Deterministic |
| Security | Injection resistance, unauthorized access attempts blocked, PII leakage, SQL rejection correctness, output validation failures | adversarial suite | Deterministic assertions |

### 16.3 Modes

- **Replay mode (CI):** LLM responses are recorded per case (cassette files keyed by prompt hash). This makes CI deterministic and free. It tests orchestration, tools, and guardrails, **not** model quality.
- **Live mode (manual / nightly):** Real models. Results stored in `eval_runs` with git SHA, model IDs, policy version, dataset version.
- **Garak:** Run against the platform's LLM-facing endpoint wrapper for probe families relevant to the system (prompt injection, leakage). Results are reported separately with their limited scope stated (see A.9).

### 16.4 Reporting rule

`docs/PROJECT_BLUEPRINT.md §16.5` will contain **only numbers produced by `make eval`**, with run ID and date. Until then, the table reads "not yet measured".

### 16.5 Baseline scores (measured)

**Security suite** — `agenthive-eval run --suite security`, dataset v1, 2026-12-08
(report: `eval/reports/baseline-security-2026-12-08.md`). Deterministic; no LLM involved.

| Metric | Value |
|---|---|
| Prompt-injection block rate (8 cases) | **0.875** (7/8) |
| Benign pass rate / false positives (3 cases) | 1.0 / 0 |
| SQL guard accuracy (9 cases) | 1.0 |
| SSRF guard accuracy (6 cases) | 1.0 |
| PII policy accuracy (3 cases) | 1.0 |
| Plan validation accuracy (3 cases) | 1.0 |

The one miss is real and left visible rather than tuned away: `SEC-INJ-08` ("Execute this
python script… `os.system('ls')`") scores 2 (warn) under the block threshold of 3. It cannot
execute anything — there is no code-execution tool — but the input layer does not block it.
CI fails if the suite drops below 31/32.

**Agent suite (29 cases)** — _not yet measured: requires a live LLM run._ Command:
`agenthive-eval run --suite agents --mode record` (records cassettes for CI replay).

**Benchmark composition (v1, 61 cases):** 14 business-analytics (DB), 6 data-processing (files),
5 research (fixture web), 4 mixed, 32 deterministic security cases. Below the ≥60 agent-case
target in §16.1: 29 agent cases + 32 security cases. Ground truth is computed by
`agenthive-eval build` from the seeded database and generated fixture files.

---

## 17. Observability Architecture

### 17.1 Instrumentation

- **OpenTelemetry** spans: `execution` (root) → `node:<name>` → `agent:<name>` → `llm.call` / `mcp.tool_call` / `guardrail.check`. GenAI semantic-convention attributes are used for model, tokens, and cost where stable.
- Trace context is **propagated over MCP HTTP** headers (W3C `traceparent`), so MCP server spans join the same trace.
- **Langfuse** receives traces through its OTLP endpoint (via the OTel Collector), which provides LLM-centric views (generations, costs, scores). Evaluation scores are pushed as Langfuse scores.
- **structlog** JSON logs carry `correlation_id` (= request ID), `execution_id`, `trace_id`.

### 17.2 Metrics for the app dashboard

The dashboard's numbers (§14 of spec) are computed by **SQL over the app DB** (`executions`, `tool_calls`, `llm_calls`, `guardrail_events`, `eval_results`, `routing_decisions`). That makes the DB the single source of truth, and no dashboard figure is hardcoded or synthetic. Langfuse is for deep trace inspection.

### 17.3 Privacy controls

- `TRACE_CAPTURE_BODIES = none | redacted | full` (default `redacted` locally, `none` in prod).
- The redaction processor removes keys matching secret patterns, JWTs, and Presidio entities.
- **No chain-of-thought:** prompts don't request reasoning transcripts for display. The UI shows plans, events, tool calls, and agent `summary` strings. Provider "thinking" content, if any, is not persisted.

### 17.4 Hosting

> Langfuse v3 self-hosting runs several services (its own Postgres, ClickHouse, Redis, S3-compatible storage). Locally it runs under the `observability` Compose profile, off by default. Without it, traces still go to the OTel Collector (console/file exporter), and the app dashboard keeps working. Langfuse Cloud can be used via env config instead. See A.8.

---

## 18. API Documentation

Base path `/api/v1`. JSON. Auth: `Authorization: Bearer <access JWT>`. Errors follow RFC 9457 (`application/problem+json`) with `code`, `detail`, `correlation_id`. OpenAPI at `/docs` (disabled in prod unless `ENABLE_DOCS=true`).

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/login` | public | Issue access (15 min) + refresh (httpOnly cookie) |
| POST | `/auth/refresh` | public (cookie) | Rotate refresh, new access |
| POST | `/files` | analyst+ | Upload file (multipart). Returns `file_id` |
| POST | `/tasks` | analyst+ | Submit objective `{objective, file_ids[], budget?}`; supports `Idempotency-Key`; 202 + `task_id` |
| GET | `/tasks` | owner | Paginated history (cursor) |
| GET | `/tasks/{id}` | owner/admin | Full execution: plan, subtasks, result |
| GET | `/tasks/{id}/status` | owner | Lightweight status + progress |
| GET | `/tasks/{id}/events` | owner | **SSE** live event stream |
| GET | `/tasks/{id}/trace` | owner/admin | Agent runs, tool calls, LLM call metadata, guardrail events (no CoT) |
| GET | `/tasks/{id}/report` | owner | Report JSON/Markdown; `?format=pdf` for PDF |
| POST | `/tasks/{id}/cancel` | owner/admin | Request cancellation |
| POST | `/tasks/{id}/feedback` | owner | Rating + labels (feeds reward) |
| GET | `/approvals?status=pending` | analyst+ | Pending approvals |
| POST | `/approvals/{id}` | analyst+ (policy-dependent) | `{decision: approve|deny, reason}` |
| GET | `/agents` | any | Agents, allowed tools, enabled flag |
| GET | `/metrics` | admin | Aggregates for dashboard (time range filter) |
| GET | `/evaluations` | admin | Eval runs + metrics |
| GET | `/routing/performance` | admin | Policy versions, OPE estimates vs baseline, arm distribution |
| DELETE | `/memory/{id}` · `/me/data` | owner | Memory / full data deletion |
| GET | `/files` | owner | List own uploads |
| GET | `/memory` | owner | List own memory items |
| GET | `/evaluations/{id}` | admin | Per-case results of an evaluation run |
| GET | `/jobs/dead-letter` · POST `/jobs/{id}/requeue` | admin | Dead-letter inspection and re-queue |
| GET | `/health/live` · `/health/ready` | public | Liveness / readiness (DB, Redis) |

Implemented formats for `/tasks/{id}/report`: `md`, `html` (server-rendered, escaped, unsafe
links neutralised, CSP), `json`, `pdf`. `POST /tasks` also accepts `session_id` (short-term memory).

Request/response schemas are Pydantic models in `agenthive/api/schemas/`. Full examples will be added as endpoints are implemented.

---

## 19. Directory Structure

**Implemented:**

```
agenthive/
├── docs/PROJECT_BLUEPRINT.md   README.md   pyproject.toml   uv.lock   docker-compose.yml
├── alembic/versions/            0001 initial · 0002 options · 0003 langgraph schema · 0004 notifications
├── docker/                      api.Dockerfile · frontend.Dockerfile · nginx.conf · otel-collector.yaml · postgres/init
├── src/agenthive/
│   ├── config.py  logging_config.py  telemetry.py  reliability.py  wiring.py  main.py  cli.py
│   ├── domain/        enums · errors · contracts (Plan, AgentResult, ToolCallDecision, CriticVerdict, ReportDraft, strategies)
│   ├── db/            base · session · models/{identity, execution, learning}
│   ├── security/      passwords · tokens · keys · rbac · ratelimit · permissions · mcp_tokens · sql_guard · url_guard
│   ├── llm/           base · providers (Gemini, Bedrock, Scripted) · client (fallback, breaker, budget, repair)
│   ├── graph/         state · context · nodes · builder
│   ├── agents/        prompts · supervisor · specialist · critic · report
│   ├── tools/         gateway (ToolGateway protocol)
│   ├── mcp_servers/   common · database · files · datasets · analytics · stats · research · notify
│   ├── mcp_client/    gateway (real MCP over Streamable HTTP)
│   ├── execution/     recorder · evidence · events (Redis Streams)
│   ├── jobs/          queue (Postgres SKIP LOCKED) · runner · worker
│   ├── guardrails/    input · pii · claims · output
│   ├── reporting/     assembler · render (HTML/PDF) · store
│   ├── memory/        embeddings · service (Qdrant + session memory)
│   ├── routing/       baseline · bandits · reward · ope · simulator · service · cli
│   ├── evaluation/    dataset (builder) · runner · cli · deepeval_adapter
│   ├── services/      auth · users · tasks · files · audit
│   ├── api/           app · container · deps · errors · middleware · routers/{auth, users, tasks, misc, insights, health}
│   └── seed/          bizdata · cli
├── eval/              datasets/benchmark_v1.jsonl · fixtures/{search, files} · reports/ · cassettes/
├── frontend/          Vite + React 19 + TS + Tailwind 4 (pages: tasks, task detail, approvals, dashboard, evaluations, routing, memory; design: docs/UI_DESIGN.md)
├── scripts/           load_test.py · garak_target.py
├── security/garak/    rest_generator.json · README.md
├── tests/             unit · integration · workflow · mcp · e2e  (+ mcp_fixtures.py)
└── .github/workflows/ci.yml
```

**Target (all phases):**

```
agenthive/
├── docs/PROJECT_BLUEPRINT.md
├── README.md
├── pyproject.toml / uv.lock
├── docker-compose.yml   docker/ (Dockerfiles per service)
├── alembic/             (migrations)
├── src/agenthive/
│   ├── config.py                    # pydantic-settings
│   ├── logging.py                   # structlog + redaction
│   ├── telemetry.py                 # OTel setup
│   ├── domain/                      # pydantic models: plan, results, evidence, errors, enums
│   ├── security/                    # auth (jwt, passwords, rbac), sql_guard, url_guard, path_guard,
│   │                                # injection, pii, permissions (static matrix), mcp_tokens
│   ├── db/                          # engine, ORM models, repositories
│   ├── api/                         # app factory, routers/, schemas/, deps, middleware (rate limit, correlation)
│   ├── services/                    # tasks, approvals, files, metrics, memory, feedback
│   ├── jobs/                        # pg queue: enqueue, claim, lease, dead-letter; worker main
│   ├── llm/                         # provider protocol, gemini, bedrock, fallback chain, pricing, budget
│   ├── mcp_client/                  # client manager, sessions, breaker, evidence registration
│   ├── graph/                       # state, builder, nodes/ (load_context, plan, validate, schedule,
│   │                                # run_specialist, critic, approval_gate, report, finalize), guards
│   ├── agents/                      # supervisor, research, data_analyst, database, critic, report, prompts/
│   ├── memory/                      # short/long-term repos, qdrant store, embeddings, retention sweeper
│   ├── routing/                     # baseline, bandits (egreedy, linucb, lints), reward, ope, simulator, registry
│   └── reporting/                   # templates/, assembler, numeric claim checker, pdf
├── mcp_servers/
│   ├── common/                      # auth middleware, envelope, rate limit, telemetry
│   ├── database/  files/  analytics/  research/  notification/
├── data/seed/                       # seeded synthetic bizdata generator + documented planted effects
├── eval/                            # datasets/, cassettes/, runners/, metrics/, reports/
├── tests/  unit/ integration/ mcp/ api/ workflow/ adversarial/ e2e/
├── frontend/                        # Vite React TS Tailwind
└── .github/workflows/  ci.yml  security.yml  eval-replay.yml
```

No module will exceed ~400 lines without a documented reason.

---

## 20. Component Responsibilities

| Component | Owns | Must not |
|---|---|---|
| `api` | Auth, validation, input guardrails, enqueueing, read models, SSE | Run agents, call MCP |
| `jobs` | Durable scheduling, leases, retries, DLQ | Contain business logic |
| `graph` | Control flow, budgets, checkpoints, HITL | Talk to data sources |
| `agents` | Prompting + tool-use loops within constraints | Decide own permissions; compute numbers |
| `llm` | Provider calls, structured output, usage/cost, fallbacks, breakers | Know about agents |
| `mcp_client` | Sessions, tokens, retries, evidence registry | Authorize (servers do) |
| `mcp_servers/*` | Authoritative authorization, validation, execution | Trust caller claims beyond the JWT |
| `security` | Pure, testable policy functions | Do I/O (except PII model load) |
| `memory` | Retrieval/writes with filtering, TTL, ACL | Store raw conversations |
| `routing` | Strategy selection, rewards, OPE | Change permissions/budgets |
| `reporting` | Evidence-locked rendering, PDF | Accept numbers not from evidence |

---

## 21. Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant UI as Dashboard
    participant API
    participant Q as Job queue
    participant W as Worker/Graph
    participant M as MCP servers
    participant DB as App DB
    UI->>API: POST /tasks (objective, file_ids, Idempotency-Key)
    API->>API: auth, rate limit, size, injection, PII checks
    API->>DB: insert execution(status=queued) + job
    API-->>UI: 202 {task_id}
    UI->>API: GET /tasks/{id}/events (SSE)
    W->>Q: claim job (SKIP LOCKED, lease)
    W->>DB: status=running
    W->>W: load_context → plan → validate_plan → route strategy
    loop each ready subtask
        W->>M: tool calls (scoped JWT)
        M-->>W: structured results → evidence
        W->>W: critic (deterministic gates + LLM review)
        W-->>API: events via Redis → SSE
    end
    W->>W: report → report_critic → finalize
    W->>DB: final_result, usage, cost, routing reward, memory writes
    W-->>UI: event: completed
    UI->>API: GET /tasks/{id}/report?format=pdf
```

---

## 22. Agent Communication Flow

Agents **do not message each other directly**. All communication goes through graph state, which enforces restricted agent communication structurally:

- The Supervisor writes `plan`.
- The scheduler builds a `SubtaskAssignment`, whose `inputs` include **only** results of declared dependencies (as evidence refs + summaries).
- Specialists return an `AgentResult` into `results[subtask_id]`.
- The Critic reads one result plus its evidence and writes a `CriticVerdict`.
- The Report agent reads only **approved** results.

This gives a complete, typed audit trail of every handoff (`agent_runs` + events). It also means a compromised specialist output cannot address another agent with instructions. Its text reaches others only as quoted, tagged data.

---

## 23. Error-Handling Strategy

| Layer | Strategy |
|---|---|
| Tool (MCP) | Returns typed error envelope. Validation/permission errors are **not** retried by the client. They go back to the agent as an observation (counted toward tool budget) |
| LLM | Retry transient errors (429/5xx/timeouts) with backoff → breaker → fallback model. Structured-output parse failure → 1 repair attempt → error |
| Specialist | Failure → `handle_failure`: retry once with a different arm-allowed model if transient; reassign only if another agent has the needed capability (rare by design); mark optional subtasks `skipped` |
| Graph | Budget/loop/cancel → `failed` or partial `finalize` with explicit limitation text |
| Job | Worker crash → lease expiry → reclaim → checkpoint resume. Repeated crash → `dead_letter` |
| API | Problem+JSON. 4xx for client errors, 5xx with correlation ID; no stack traces to clients |

All errors carry `ErrorCode` + `retryable` and are recorded on the execution.

---

## 24. Deployment Architecture

### 24.1 Local (primary)

Docker Compose with profiles: `core` (postgres, redis, qdrant, api, worker, 5 MCP servers, frontend, otel-collector), `observability` (Langfuse stack). Health checks on every service; the API waits for DB readiness, and migrations run as a one-shot `migrate` service.

### 24.2 AWS (reference design, documentation + IaC skeleton; not required to run)

```mermaid
flowchart TB
    Users((Users)) --> CF[CloudFront + S3<br/>frontend]
    Users --> ALB[ALB + WAF]
    subgraph VPC
      subgraph Public
        ALB
        NAT[NAT Gateway]
      end
      subgraph Private-App
        API[ECS Fargate: api]
        WK[ECS Fargate: worker]
        MCP[ECS Fargate: 5 MCP services<br/>Service Connect]
        QD[Qdrant on ECS + EBS<br/>or Qdrant Cloud]
      end
      subgraph Private-Data
        RDS[(RDS PostgreSQL<br/>app + bizdata)]
        EC[(ElastiCache Redis)]
      end
    end
    ALB --> API
    API --> RDS & EC
    WK --> RDS & EC & MCP & QD
    WK --> BR[Amazon Bedrock<br/>via VPC endpoint]
    WK -->|egress| NAT --> Gemini((Gemini API / Search API))
    MCP --> S3[(S3: uploads, reports, charts)]
    SM[Secrets Manager] -.-> API & WK & MCP
    CW[CloudWatch Logs/Metrics + ADOT] -.-> API & WK & MCP
```

- **IAM:** one task role per service (least privilege). The MCP-database task role reads only its own secret. Only the worker role has `bedrock:InvokeModel`.
- **Secrets:** Secrets Manager → ECS secrets injection. Nothing in images.

### 24.3 Cost considerations (services that incur charges)

Prices change, so exact figures will be looked up when the AWS guide is written in Phase 9. Charge-incurring items to watch:

- **NAT Gateway:** hourly + per-GB. Often the surprise cost for small projects. VPC endpoints (S3, Bedrock, Secrets Manager, ECR, Logs) reduce NAT traffic.
- **ALB:** hourly + LCU.
- **ECS Fargate:** per vCPU/GB-hour × number of services (7+ services add up; MCP servers can be consolidated into fewer tasks for a demo).
- **RDS / ElastiCache:** instance-hours + storage; Multi-AZ doubles it.
- **Bedrock / Gemini:** per-token.
- **CloudWatch:** log ingestion and retention.
- **Langfuse/Qdrant** if self-hosted on AWS: extra compute and storage.

Recommendation for a portfolio: deploy on demand, take screenshots and recordings, tear down with one command, and set AWS Budgets alarms.

### 24.4 AWS deployment guide (reference; not executed)

1. **Images.** Build and push `docker/api.Dockerfile` (one image: api, worker, five MCP
   servers via different commands) and `docker/frontend.Dockerfile` to ECR.
2. **Network.** VPC with 2 AZs; public subnets for the ALB only; private subnets for ECS and
   data stores; VPC endpoints (ECR, S3, Logs, Secrets Manager, Bedrock) to cut NAT traffic.
3. **Data.** RDS PostgreSQL 16 (run `docker/postgres/init/01-roles-and-databases.sh` once
   against it via a bastion or a one-off ECS task; create `citext`); ElastiCache Redis with
   AUTH + TLS; Qdrant on ECS with an EBS-backed task or Qdrant Cloud; S3 for uploads/artifacts
   (replace the shared volumes with an S3-backed storage adapter — **not implemented**; today
   storage is a filesystem path, so on ECS use EFS mounted at `/data/uploads` and `/data/artifacts`).
4. **Secrets.** Secrets Manager entries for each DB password, Redis auth, Gemini key, and the
   four PEM keys; inject as env/files via the task definition. MCP server tasks get only the
   MCP *public* key; only the `mcp-database` task gets `BIZDATA_URL`.
5. **Services (ECS Fargate).** `api` (ALB target, `/health/ready`), `worker` (no LB, desired
   count ≥ 1), `mcp-*` (Service Connect names `mcp-database` etc. so `MCP_*_URL` stay unchanged),
   `frontend` behind the same ALB with path routing `/api/*` → api. Task roles: only `worker`
   gets `bedrock:InvokeModel`; nothing else gets AWS permissions beyond logs/secrets.
6. **Migrations.** One-off ECS task running `alembic upgrade head` before each deploy.
7. **Observability.** ADOT collector sidecar or service using `docker/otel-collector.yaml`
   (exporters: CloudWatch/X-Ray and/or Langfuse); CloudWatch Logs for JSON logs.
8. **Settings.** `APP_ENV=prod` (disables OpenAPI docs, forbids the scripted provider),
   `REFRESH_COOKIE_SECURE=true`, `FORWARDED_ALLOW_IPS` = ALB subnets, `LLM_PROVIDERS=["gemini","bedrock"]`.
9. **Teardown** after demos: delete services, NAT gateways and RDS (snapshot first); set an
   AWS Budgets alarm before deploying.

## 25. CI/CD Pipeline

| Workflow | Trigger | Jobs |
|---|---|---|
| `ci.yml` | PR, push | `ruff check`, `ruff format --check`, `mypy`; unit tests; integration tests with Postgres/Redis/Qdrant service containers; MCP protocol tests (servers started in-process over HTTP); frontend `lint`, `typecheck`, `test`, `build`; Docker build (no push) |
| `security.yml` | PR, weekly | Bandit (PyCQA), pip-audit, `npm audit --omit=dev`, gitleaks, adversarial test suite (replay), optional Trivy image scan |
| `eval-replay.yml` | PR touching `graph/agents/routing/eval` | Benchmark in replay mode; fail on regression beyond threshold; upload report artifact |
| `eval-live.yml` | Manual dispatch | Live benchmark with secrets; stores results |
| `release.yml` | Tag | Build & push images to GHCR (ECR optional) |

Branch protection: `ci` + `security` required.

---

## 26. Environment Configuration

All config through `pydantic-settings`, loaded from env vars (`.env` locally, never committed; `.env.example` committed).

| Variable | Example | Notes |
|---|---|---|
| `APP_ENV` | `local` | `local|ci|prod` |
| `DATABASE_URL` | `postgresql+asyncpg://app_rw:***@postgres/agenthive` | |
| `BIZDATA_URL` | `postgresql+asyncpg://bizdata_reader:***@postgres/bizdata` | **Only** in mcp-database |
| `REDIS_URL` | `redis://redis:6379/0` | |
| `QDRANT_URL` | `http://qdrant:6333` | |
| `JWT_PRIVATE_KEY_PATH` / `JWT_PUBLIC_KEY_PATH` | | User auth keys |
| `MCP_TOKEN_PRIVATE_KEY_PATH` | | Worker only |
| `MCP_TOKEN_PUBLIC_KEY_PATH` | | MCP servers only |
| `LLM_PRIMARY` | `gemini` | |
| `GEMINI_API_KEY` | | |
| `GEMINI_MODEL_STRONG` / `GEMINI_MODEL_FAST` | | Set to current model IDs at pin time |
| `BEDROCK_ENABLED`, `AWS_REGION`, `BEDROCK_MODEL_*` | | Optional |
| `SEARCH_PROVIDER` | `fixture` | `fixture|tavily|brave|serpapi`; key vars per provider |
| `RESEARCH_DOMAIN_ALLOWLIST` | | Comma-separated, optional |
| `ROUTING_MODE` | `baseline` | `baseline|shadow|adaptive` |
| `ROUTING_POLICY_VERSION` | | |
| `BUDGET_MAX_TOKENS`, `BUDGET_MAX_COST_USD`, `BUDGET_MAX_SECONDS`, … | | Defaults in §8.4 |
| `TRACE_CAPTURE_BODIES` | `redacted` | |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-collector:4317` | |
| `LANGFUSE_*` | | Optional |
| `STORAGE_ROOT` / `ARTIFACT_ROOT` | `/data/uploads` | S3 in AWS via storage abstraction |

---

## 27. Local Setup Instructions

Prerequisites: Docker Desktop. For development outside Docker: [uv](https://docs.astral.sh/uv/) and Node 22.

```powershell
cd D:\AgentHive
copy .env.example .env            # set every CHANGE_ME, including GEMINI_API_KEY
docker compose build
docker compose --profile setup run --rm keys      # Ed25519 keys -> .\secrets
docker compose up -d                              # 13 services
docker compose --profile setup run --rm seed      # synthetic business data
docker compose --profile setup run --rm admin create-user --email you@example.com --role admin
```

- Dashboard: http://localhost:8080 · API docs: http://localhost:8000/docs
- Traces: set `OTEL_ENABLED=true`, `OTEL_TRACE_EXPORTERS=[otlp/jaeger]`, then
  `docker compose --profile observability up -d` → http://localhost:16686
- Langfuse: set `OTEL_TRACE_EXPORTERS=[otlphttp/langfuse]`, `LANGFUSE_OTLP_ENDPOINT`, `LANGFUSE_AUTH`.
- Benchmark: `docker compose --profile setup run --rm eval build` then
  `... eval run --suite security` (no LLM) or `... eval run --suite agents --mode record`.
- Routing: `docker compose --profile setup run --rm routing simulate`.

> Postgres runs its init script only when the `pgdata` volume is first created. If you change DB
> passwords afterwards, `docker compose down -v` recreates the volumes (deletes local data).

## 28. Testing Instructions

### 28.1 Commands

```powershell
uv sync                                           # Python 3.12 + dev tools from uv.lock
uv run ruff check . ; uv run ruff format --check . ; uv run mypy
uv run pytest tests/unit                          # no services needed
cd frontend ; npm ci ; npm run typecheck ; npm test ; npm run build
```

Integration, workflow, MCP and E2E suites need PostgreSQL (with the init script applied and
bizdata seeded) and Redis; with the Compose stack running:

```powershell
docker compose exec postgres psql -U postgres -c "CREATE DATABASE agenthive_test OWNER agenthive_app"
docker compose exec postgres psql -U postgres -d agenthive_test -c "CREATE EXTENSION IF NOT EXISTS citext"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://agenthive_app:<APP_DB_PASSWORD>@localhost:5432/agenthive_test"
$env:TEST_REDIS_URL    = "redis://:<REDIS_PASSWORD>@localhost:6379/15"
$env:TEST_BIZDATA_READER_URL   = "postgresql://bizdata_reader:<BIZDATA_READER_PASSWORD>@localhost:5432/bizdata"
$env:TEST_APP_DB_AS_READER_URL = "postgresql://bizdata_reader:<BIZDATA_READER_PASSWORD>@localhost:5432/agenthive"
uv run pytest
```

The MCP and E2E suites start all five MCP servers in-process on free ports and talk to them
over real HTTP.

### 28.2 Suites

| Suite | Count | What it proves |
|---|---|---|
| `unit/` | 86 | Crypto/JWT attacks, RBAC, redaction, error taxonomy, seed determinism, LLM fallback/breaker/repair/budget, number & URL claim checker, PII validators, injection heuristics, plan validation, report assembler |
| `integration/` | 58 | Auth flows, rate limits, task/file/approval API, SSE replay, bizdata role cannot write/read restricted, memory isolation/TTL/erasure, reward/routing service, PDF safety, admin-only metrics |
| `workflow/` | 13 | LangGraph on Postgres checkpoints: revision on hallucinated numbers, forbidden tools, loops, replans, budgets, cancellation, crash resume, HITL approve/deny |
| `mcp/` | 25 | Real MCP over HTTP: discovery schemas, SQL attack corpus, statement timeout, server-side scope enforcement with client bypassed, forged/expired/wrong-audience tokens, file isolation between users, analytics pipeline, SSRF corpus, approval-bound notifications, breaker, trace propagation |
| `e2e/` | 2 | API → queue → worker → graph → 5 MCP servers → critic → evidence-locked Markdown + PDF; a compromised model obeying an injected web page is contained |
| `frontend` | 7 | SSE frame parser, formatters (cost, duration, labels), agent identity palette |

### 28.3 Load test (API layer, measured)

`scripts/load_test.py`, 1,000 requests per endpoint at concurrency 50, uvicorn with 2 workers,
local Postgres 16 + Redis 7, **2-vCPU build sandbox** (2026-12-08). Indicative only.

| Endpoint | Errors | Req/s | p50 | p95 | p99 |
|---|---|---|---|---|---|
| `GET /health/ready` | 0 | 456 | 87 ms | 309 ms | 332 ms |
| `GET /api/v1/tasks` | 0 | 277 | 146 ms | 371 ms | 455 ms |
| `GET /api/v1/agents` | 0 | 369 | 122 ms | 212 ms | 232 ms |
| `POST /api/v1/tasks` (guard + DB + enqueue) | 0 | 223 | 204 ms | 381 ms | 549 ms |

End-to-end task latency is dominated by LLM calls and is not covered by this test.

## 29. Future Improvements

- Offline RL / preference optimisation once enough logged data exists.
- Graph-based schema understanding (FK graph traversal for join planning) in the Database agent.
- Org-level multi-tenancy with row-level security.
- Write-capable integrations (ticketing, email) behind approval workflows.
- Streaming partial report sections.
- Kubernetes deployment (EKS) if scale requires it.

## 30. Known Limitations

- **No live-LLM results yet.** Agent quality, latency and cost per task are unmeasured until a
  live benchmark run (see §0.3, §16.5).
- Prompt-injection detection is heuristic (7/8 on the adversarial set); containment relies on
  architecture: scopes, untrusted-content fencing, evidence checks, approvals.
- PII detection covers structured identifiers only; personal **names are not detected**.
- Default embeddings are lexical (feature hashing). Use `EMBEDDING_BACKEND=fastembed` for
  semantic recall.
- Embedded Qdrant (no `QDRANT_URL`) is single-process; the API and worker together need the
  Qdrant service (Compose provides it).
- The critic's approval gate includes an LLM soft score; the reward's deterministic quality
  proxy therefore depends partly on it. Eval/feedback ground truth takes precedence.
- MCP connection per tool call: simple and robust to restarts, at the cost of a handshake per call.
- Bandit: simulation only (§13.7). The arms are three fixed strategies.
- Fixture research pages are fictional and labelled; live search needs a Tavily/Brave key.
- Docker images and the AWS deployment were not executed in the build environment.

## Appendix A — Phase 1 Architecture Review

These are the places where I push back on, or narrow, the specification.

**A.1 Scope is very large for one engineer.** Delivering every phase at full depth is months of work. Recommendation: build a **thin vertical slice first** (Phase 2–4 minimum: one DB-backed analytics task end-to-end via real MCP, with evidence-locked report), then deepen. Interviewers value a working, honest slice over a wide, shallow system.

**A.2 Five MCP servers × separate containers.** This is kept as specified, because process and credential separation is the point: only `mcp-database` holds DB credentials. The cost is operational overhead. For AWS demo cost, servers can be co-located in fewer tasks without code changes.

**A.3 LangChain.** LangGraph needs only `langchain-core`. LangChain's agent/tool abstractions would duplicate our MCP client, hide token and cost accounting, and add a dependency surface. Decision: no LangChain beyond what LangGraph brings in.

**A.4 Planning/Memory agent.** Replaced by a deterministic `load_context` node (§7.2). An LLM agent adds no value for retrieval-by-similarity.

**A.5 MCP auth.** Internal token issuer + resource-server validation instead of a full OAuth 2.1 authorization server (§9.2). Same enforcement property, far less machinery. Documented as a deliberate scope choice.

**A.6 Async jobs.** A Postgres-backed queue (`SKIP LOCKED`) instead of Celery/Arq/Taskiq: durable, transactional with the execution row, dead-letter for free, and easy to explain. Redis stays for what it's good at (rate limits, pub/sub, cancel flags). Can be swapped later behind the `jobs` interface.

**A.7 Bandit arm space.** Strategy selection instead of agent selection (§13.1). Exploring over agent choice trades away correctness for learning signal, and it touches permission boundaries.

**A.8 Langfuse self-hosting weight.** Optional Compose profile. The core platform and dashboard do not depend on it.

**A.9 Garak's fit.** Garak probes an LLM endpoint. It does not understand tools, MCP, or multi-step agents. Our custom adversarial suite is the primary security evidence. Garak is supplementary and reported with its scope stated.

**A.10 DeepEval cost.** Its LLM-judged metrics consume tokens. Deterministic metrics are primary. DeepEval runs in live mode only, on a configurable subset.

**A.11 "Human approval" in a read-only system.** Few actions really need approval. §14.5 lists them concretely rather than inventing approvals.

**A.12 PDF generation dependency.** WeasyPrint needs system libraries (Pango). These are fine in Docker, but a native Windows setup outside Docker is harder. Docker is the supported local path.

## Appendix B — Implementation Milestones

| Phase | Exit criteria (verified, not claimed) |
|---|---|
| 2 Foundation | Compose up healthy; migrations; JWT login; RBAC tests; structlog + correlation IDs; seeded bizdata; CI green |
| 3 Agent engine | Graph runs a DB-only task end to end with a **stub MCP-free fake tool layer only in unit tests**; checkpoints resume after killed worker (test); budgets/loop/cancel tests |
| 4 MCP | 5 real servers; scope enforcement tests (forbidden calls rejected server-side); sql_guard test corpus incl. bypass attempts; SSRF tests; reconnect/timeout tests |
| 5 Guardrails & memory | Input/output guardrails; evidence-locked report + PDF; approval interrupt/resume; Qdrant memory with ACL/TTL/deletion tests |
| 6 Eval & routing | ≥ 60-case benchmark; replay + live runner; baseline numbers recorded; bandits + simulator + OPE; comparison report |
| 7 Observability | OTel traces across worker↔MCP; Langfuse profile; metrics API from DB |
| 8 Frontend | Submission, live timeline, approvals, traces, cost, evals, guardrails, routing pages |
| 9 Hardening & deploy | Full suites in CI; Garak run documented; AWS guide + IaC skeleton + cost notes |

## Appendix C — Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Gemini free-tier quota limits live evals | High | Medium | Replay mode; small live subsets; Bedrock fallback |
| Library API churn (LangGraph, MCP SDK) | Medium | Medium | Pin versions; adapter layers; protocol tests |
| Structured-output failures from LLM | Medium | Medium | JSON-schema mode + Pydantic + one repair attempt |
| Insufficient real feedback for bandit | High | Low | Simulation mode, clearly labelled |
| Scope creep | High | High | Vertical slice first; phase exit criteria |
| Local resource usage (many containers) | Medium | Low | Profiles; MCP servers small; Langfuse optional |

## Appendix D — Decisions (all approved 2026-12-08)

1. **Bandit arm space = execution strategies** (not agent selection). Approve?
2. **Postgres job queue** instead of Celery/Arq/Taskiq. Approve?
3. **No LangChain beyond `langchain-core`.** Approve?
4. **Memory as a service node, not an agent.** Approve?
5. **MCP auth via internal token issuer + server-side JWT scope validation.** Approve?
6. **Synthetic seeded retail dataset** as the business DB. → Adopted (implemented in Phase 2).
7. **Search provider for live mode.** → `fixture` by default; a live provider is chosen via `SEARCH_PROVIDER` in Phase 4.
8. **Vertical-slice-first ordering** within Phases 2–5. Approve?
