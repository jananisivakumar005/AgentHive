# AgentHive — Interface Design

This document records how the dashboard looks and why, so that new pages stay consistent. It complements `PROJECT_BLUEPRINT.md` (architecture) and is the reference for anything under `frontend/src`.

Last updated: 2026-12-11 (redesign, v1.1 of the dashboard).

---

## 1. What the interface is for

AgentHive is a control room for supervising AI agents doing business analysis. The people using it are analysts and administrators. Their jobs, in order of frequency:

1. Hand a business question to the agents and follow the run.
2. Decide on anything the agents want to send outside the system (approvals).
3. Read the evidence-backed report and judge whether it can be trusted.
4. (Admins) watch cost, failures, guardrails, evaluation results and routing.

The design follows from job 3: **every claim must be traceable**. So the one piece of the product that gets visual emphasis is the **run timeline** on the task page, which shows which agent did what, when, which tools it called, and where it failed or waited. Everything else is kept quiet and plain.

## 2. Design principles

| Principle | What it means in practice |
|---|---|
| One bold element | The swimlane run timeline is the only expressive graphic. Pages otherwise use type, space and rules, not decoration. |
| Plain words | Labels describe what the user sees, not how it is built: "Waiting for you", "Jobs that gave up", "Sent back", "Partly done". Raw enum values are passed through `humanize()` / `statusLabel()`. |
| Never colour alone | Status is shape + text (square, half square, breathing dot, diamond, hollow square). Agent hues always come with the agent's name. Failed runs are hatched, not just red. |
| Honest numbers | Every figure comes from the API; empty states say what will make data appear. Simulated data (routing) carries a visible notice on the page. |
| Sections, not cards | Content sits in unboxed sections separated by a rule and a heading. Surfaces with a border are reserved for things that are objects in their own right: the report sheet, a pending approval, collapsible audit records, inputs. |
| Left aligned, readable measure | Prose is capped around 65–75 characters; the report body at 68ch. |

## 3. Tokens

All tokens live in `frontend/src/index.css` inside Tailwind 4's `@theme` block, so they are available as utilities (`bg-paper`, `text-graphite`, `border-rule`, …).

### 3.1 Colour

| Token | Hex | Use |
|---|---|---|
| `paper` | `#E8EBE5` | Page background (cool sage-grey, chosen to sit between "warm cream" and "dark console" defaults) |
| `sheet` | `#F6F7F3` | Raised surfaces: inputs, report sheet, approvals, audit records |
| `ink` | `#16262B` | Primary text, primary buttons, table header rule |
| `graphite` | `#4B5752` | Secondary text (6.3:1 on paper) |
| `mist` | `#606C66` | Tertiary text, axis labels (4.55:1 on paper, the AA minimum) |
| `rule` / `rule-soft` | `#CBD1C9` / `#DDE1DA` | Section rules / row dividers and grid lines |
| `signal` | `#B7791F` | Reserved for "a person must decide": approvals badge, waiting status, unverified-figure notices |
| `good` / `bad` / `busy` | `#2A7349` / `#B3261E` / `#1F5F7A` | Status only; never used as series colours |

### 3.2 Agent identities

Each agent keeps one hue everywhere (timeline, Overview chart, plan list). Defined once in `frontend/src/lib/agents.ts` and mirrored as `--color-agent-*` tokens.

| Order | Agent | Hex |
|---|---|---|
| 1 | Supervisor | `#3B4A9E` |
| 2 | Data analyst | `#0A9A82` |
| 3 | Critic | `#B4562F` |
| 4 | Database | `#3F86C4` |
| 5 | Report writer | `#8C7A1E` |
| 6 | Researcher | `#9A4FB0` |

The palette was checked with the dataviz skill's `validate_palette.js` against the `sheet` surface: lightness band, chroma floor, colour-blind separation of adjacent pairs (worst deutan ΔE 10.5), normal-vision floor (worst ΔE 22.1) and 3:1 contrast all pass. If you add an agent, append it (never reorder) and re-run the validator.

The Routing page's simulation chart uses its own fixed order: baseline (grey, dashed), ε-greedy, LinUCB, Linear Thompson sampling. Lines are also identified by a legend with the final value next to each name.

### 3.3 Type

| Role | Face | Notes |
|---|---|---|
| Interface | **Schibsted Grotesk** (variable, self-hosted via `@fontsource-variable`) | 15px base, 1.5 line height. Headings use weights 600–700 with slight negative tracking. |
| Reports | **Source Serif 4** (variable, optical sizes) | Only inside `.report`; the generated report reads as a document, so it gets a book face at 17px / 1.65. Report headings and tables switch back to the sans. |

Fonts are bundled with the app (no external requests), which keeps the nginx CSP `default-src 'self'` intact.

Schibsted's tabular figures widen punctuation (`39 ,240`), so tables use proportional lining figures and right-align numeric columns instead.

Type scale: page title 28px, task objective 25.6px, section heading 16.8px, body 15px, metadata 13px.

### 3.4 Shape and motion

- Radius: 6px on controls and surfaces, 3px on timeline bars, 2px on legend swatches.
- One ambient animation only: the breathing dot that marks live work (`.breathe`). Everything else moves only in response to the user (the `<details>` chevron). `prefers-reduced-motion` disables all of it.
- Focus: 2px `busy` outline with offset on every focusable element; a skip link jumps to the main content.

## 4. Components (`frontend/src/components`)

| Component | Purpose |
|---|---|
| `PageHeader` | Page title, one-sentence explanation of the page, optional actions |
| `Section` | Rule + heading + optional right-hand note; the main layout unit |
| `Facts` | Row of label/value pairs (task header, Overview, Routing) |
| `Status` | Shape + label for any status value; maps every backend enum to one of five tones |
| `Button` | `primary` (ink), `quiet` (outlined), `danger` (red text) |
| `Field`, `inputClass` | Labelled inputs with optional hint |
| `Table` | Ink header rule, soft row dividers, right-aligned numeric columns via `{ label, num: true }` |
| `Notice`, `ErrorNote`, `Empty`, `Loading` | Feedback. Errors say what happened; empty states say what to do next |
| `RunTimeline` | The swimlane chart (below) |
| Formatters | `fmtUsd` (4 decimals under one cent, otherwise 2), `fmtMs`, `fmtSec`, `fmtTime`, `fmtNum`, `humanize`, `statusLabel` |

### 4.1 Run timeline

`RunTimeline.tsx` plots the recorded trace from `GET /tasks/{id}/trace`:

- One lane per agent that ran, in the fixed agent order.
- A bar per agent run from `started_at` to `ended_at` (or "now" while running).
- Runs of the same agent that overlap in time are packed into separate rows inside the lane, so nothing is hidden.
- Under each bar, a thin mark per MCP tool call made by that run, placed from the call's recorded end time and latency (width = duration). Tool calls are linked to runs by `agent_run_id`.
- Failed runs are hatched red; runs waiting for approval have an amber outline; failed tool calls are red.
- Hover or keyboard focus shows a tooltip with agent, subtask, attempt, status, duration and summary. Each mark has an `aria-label`; the same data is available as tables under **Records**.
- The time axis picks a step so that labels never collide, and drops the last label if it would overflow.

Nothing is interpolated or invented: if the trace is empty the component says so.

## 5. Page anatomy

| Page | Structure |
|---|---|
| Sign in | Left: product statement with a static lane preview (decorative). Right: form. Single column on narrow screens. |
| Tasks | Summary sentence ("2 in progress, 1 waiting for your approval"), status filter, table (desktop) or stacked list (mobile). |
| New task | Large question box, starting examples that match the seeded demo data, files and options in a side column. |
| Task | Back link, objective as the page title, status + facts, notices, **Run** timeline, Plan and live Activity side by side, Report sheet with downloads and rating, collapsible **Records** (evidence, agent runs, tool calls, model calls, guardrail events). |
| Approvals | Pending requests as amber-edged blocks with expiry and an optional note; decided history below. |
| Memory | Stored summaries with expiry and delete; "Erase everything" with an inline two-step confirmation (no browser dialog). |
| Overview (admin) | Summary sentence, facts row, tasks per day (stacked: succeeded / everything else), runs per agent (agent hues), tool, guardrail, model and security-evaluation tables. |
| Evaluations (admin) | Runs table; selecting a run lists its cases with readable measurements and a failed-only filter. |
| Routing (admin) | Mode explained in words, strategies table, trained policies with OPE intervals, simulation section behind a notice. |

## 6. Accessibility checklist

- Text contrast on `paper`: ink 13:1, graphite 6.3:1, mist 4.55:1, bad 5.4:1, busy 5.9:1, good 4.8:1, waiting text 5.7:1. Every text colour meets WCAG AA for body text.
- All interactive elements are native buttons, links, inputs or `<details>`; the rating is a `radiogroup`; filters use `aria-pressed`.
- Live activity is an `aria-live="polite"` region.
- Charts have text equivalents (tables on the same page or under Records).
- Layout works from 360px wide: navigation scrolls horizontally, the tasks table becomes a list, the timeline's label column narrows.

## 7. How the redesign was checked

- `npm run typecheck`, `npm test` (7 tests, including formatters and agent identities), `npm run build`, `npm audit` (0 vulnerabilities).
- Every page was rendered with Playwright at 1360px and 390px wide against a mocked API with representative data, and reviewed from screenshots. The mock data and script are QA-only and are not part of the repository.

## 8. Adding a page

1. Start with `PageHeader` (title + one sentence on what the page is for).
2. Use `Section` for each block; only box something if it is an object the user acts on.
3. Use `Status` for any state, `Table` for tabular data, and the formatters for numbers.
4. Write empty and error states that tell the user what to do.
5. If you plot agents, use `agentColor()`; for any other categorical series, pick a fixed order and run the palette validator.
