# Team plan: two parallel tracks

Team BlackBox. Written 5 Dec 2026. Submission closes 24 Dec, 11:59 PM IST; we submit on 23 Dec.

Read first: `PLAN.md`, `SOURCES.md`, `DATA_LICENSES.md`, `MARKET_AND_DIFFERENTIATION.md`.

## Owners

| Track | Owner | Scope | Folders |
|---|---|---|---|
| A. Intelligence | Vibhor | Data, simulation, models, optimiser, backtest | `ml/`, `engine/`, `scripts/` |
| B. Product | Anisha | API, database, screens, integrations, deployment | `backend/`, `frontend/`, `deploy/` |
| Shared | Both | `contracts/`, deck, video, TBO contact | `contracts/`, `docs/` |

Edit only your own folders. Anything in `contracts/` changes only through a pull request both approve.

## Step 1, before parallel work (6 Dec, together)

| File | Content | Drafts | Reviews |
|---|---|---|---|
| `contracts/schema.md` | Tables: searches, bookings, inventory snapshots, supplier terms, events | Vibhor | Anisha |
| `contracts/api.yaml` | Endpoints, request and response shapes | Anisha | Vibhor |
| `contracts/fixtures/` | Sample JSON for every response | Anisha | Vibhor |

The product track builds against fixtures, so it never waits for models.

## Schedule

| Dates | Track A (Vibhor) | Track B (Anisha) | Checkpoint |
|---|---|---|---|
| 6-8 Dec | Remaining loaders, data exploration, holidays/weather/FX, simulated world | Contracts, API skeleton on fixtures, database, UI design system, app shell, Expedia slice via Kaggle notebook | 8 Dec: contracts frozen, shell runs |
| 9-11 Dec | Demand forecast, sold-out correction, cancellations, leaderboards | Portfolio, opportunity radar, position view, data hub with upload and mapping | 11 Dec: first real forecast shown in UI |
| 12-14 Dec | Optimiser, profit over free sale, contract choice, pricing | Allocator, supplier desk, pricing desk, role-based login, decision ledger | 14 Dec: budget in, plan out, end to end |
| 15-17 Dec | Backtest, season replay engine, disruption stress test, contract term pricing | Season replay, position monitor, disruption desk, model lab, negotiation brief | 17 Dec: full demo journey |
| 18-20 Dec | Unseen-data test, leakage and reproducibility tests, model notes | Public API adapters and mock, MCP server, load and security tests, hosted demo | 20 Dec: feature freeze |
| 21-22 Dec | Deck slides 4-7 (data, models, decisions, results) | Deck slides 1-3 and 8-10, video recording | 22 Dec: rehearsal |
| 23 Dec | Submit | Submit | Done |

Extras (alerts, supplier scorecard, agent demand pledges, buyer copilot) are picked up after 17 Dec only if both checkpoints are green.

## Handoffs

| From A to B | Needed by |
|---|---|
| Forecast output matching `api.yaml` | 11 Dec |
| `optimise(budget, risk, lots)` returning a plan | 14 Dec |
| Replay engine returning weekly states | 16 Dec |

| From B to A | Needed by |
|---|---|
| Expedia route slice | 8 Dec |
| Uploaded dataset in canonical schema | 17 Dec |
| Recorded approvals and overrides | 17 Dec |

## Working rules

- Branches: `a/<topic>` and `b/<topic>`. Merge to `main` by pull request, reviewed by the other person.
- Pull `main` at the start of every session. Keep pull requests small.
- Lint and tests pass before merge.
- Never commit raw data, keys or tokens.
- Each person commits under their own GitHub account.
- Every factual claim gets a row in `SOURCES.md`.
- Each person must be able to explain their own code to judges, and the other track's design.
- 15-minute sync daily: done, next, blocked.

## Setup

```bash
git clone https://github.com/AnishaGupta-tech/prebuy-iq.git && cd prebuy-iq
brew install libomp   # macOS only
make setup && make data && make test
```

## Starter briefs for each person's coding assistant

**Track A**

> Read docs/PLAN.md, docs/TEAM_PLAN.md, docs/SOURCES.md and docs/DATA_LICENSES.md. I own Track A. Edit only ml/, engine/ and scripts/; propose contract changes, do not make them silently. Start with contracts/schema.md, then loaders for the remaining datasets. Test everything, prevent data leakage, report measured results only.

**Track B**

> Read docs/PLAN.md, docs/TEAM_PLAN.md, docs/MARKET_AND_DIFFERENTIATION.md and docs/SOURCES.md. I own Track B. Edit only backend/, frontend/ and deploy/; propose contract changes, do not make them silently. Start with contracts/api.yaml and fixtures, then a FastAPI skeleton and a React app shell on fixtures. Label simulated data in the UI.
