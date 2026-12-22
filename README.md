# HoldWise: inventory investment desk for TBO

**VoyageHack · TBO.com · Inventory Optimization · Team BlackBox**

HoldWise treats every block of hotel rooms or flight seats as an **investment position**: a cost, an expected return, a downside and an exit date. Given a maximum budget, it recommends what to pre-buy, on which contract, in what quantity and at what selling price. It values each buy only by the profit it adds **over free sale** (not buying at all), and it limits the bad tail with a CVaR risk constraint. "Do not pre-buy" is always a valid answer.

> **Proven on public and simulated markets, ready for TBO's own data.** Every number on every screen is labelled SYNTHETIC (simulated market), REAL (public data) or UPLOADED (your own files), so you always know what you are looking at. Drop in TBO data through the Data hub and the same engine runs on it.

## Links

| | |
|---|---|
| Live demo | https://holdwise-tbo.vercel.app (web app on Vercel; API on Railway at `https://inventory-desk-production.up.railway.app`, health check `/api/health`) |
| Demo video | **TODO: paste link** |
| 10-slide deck | **TODO: paste link or path** |
| Code | https://github.com/AnishaGupta-tech/HoldWise |
| Demo sign-in | **TODO: state the viewer / buyer / approver password you set as `DEMO_PASSWORD`, or how judges get one.** Self-service sign-up is off on the hosted demo |

## What the brief asks for, and where it is answered

| Brief | Product feature | Proof |
|---|---|---|
| Predict demand from bookings, searches and external signals | Probabilistic demand forecast (hotels and air) | Rolling-origin backtests against baselines: `ml/reports/demand_*.md` |
| Handle sold-outs and look-to-book | Demand unconstraining (sold-out correction) | Error against known true demand: `ml/reports/unconstrain_*.md` |
| Identify destinations, periods and good procurement prices | Opportunity radar | Ranked list with reasons |
| Allocate a given maximum budget | Risk-aware optimiser (scenario MILP with CVaR, solved by HiGHS) | Budget never exceeded; `ml/reports/allocation_*.md` |
| Purchase timing, quantity, selling price | Buy plan per lot, price grid inside the optimiser, weekly re-plan | Profit against naive policies |
| Cancellations, price changes, unsold risk | Cancellation model, scenario simulation, disruption desk, release dates | Stress tests: `ml/reports/allocation_stress.md` |
| Pre-buy, supplier integration, pricing | Contract choice, supplier desk, pricing desk, TBO Hotel API adapter (mock-tested) | Live demo |

## The idea

| Stage | Question | Output |
|---|---|---|
| Discover | Where will demand outrun bookable supply? | Ranked opportunities |
| Underwrite | What can this position earn and lose? | Demand range, profit range, exits |
| Allocate | How should the budget be split? | Portfolio within the budget |
| Contract | On what terms, with which supplier? | Free sale, releasable allotment, guaranteed block, air series or group block, or direct contract |
| Price | What selling price, and when does it change? | Price schedule |
| Manage | What changed since we bought? | Hold, top up, reprice, release, liquidate |
| Learn | Were we right? | Realised against forecast, overrides, retraining |

**Season replay** steps a simulated clock through a season week by week: bookings arrive, shocks hit, the system acts, and profit is compared with other buying policies on the same events.

Differentiators (details in `docs/MARKET_AND_DIFFERENTIATION.md`): incremental profit over free sale as the objective; working capital cost in every verdict; a capital autonomy ladder (shadow, approve-every-buy, capped auto-approval); a decision ledger that makes each recommendation auditable and re-runnable; a disruption desk and negotiation brief for human supply teams; direct-contract candidates; an MCP server so assistants can query results.

## Screens

Portfolio, position monitor, contracts register, opportunity radar, allocator, disruption desk, pricing desk, supplier desk (contract terms, supplier-offer evaluator, negotiation brief), fare outlook, season replay, model lab, decision ledger, data hub, and an in-app guide page.

## Architecture

| Layer | Choice |
|---|---|
| Frontend | React 19, TypeScript, Vite, plain CSS tokens, hand-built SVG charts. Light theme, left sidebar |
| API | FastAPI, Pydantic; OpenAPI contract in `contracts/openapi.json` |
| Data | Parquet and DuckDB for training; SQLite for users and the decision ledger |
| ML | Python 3.12 (uv), LightGBM, CatBoost, statsforecast, Chronos-2 (optional), conformal calibration |
| Optimiser | HiGHS (scenario MILP with CVaR) |
| Quality | pytest, ruff, pandera validation, GitHub Actions (`.github/workflows/ci.yml`) |
| Run | Docker (`deploy/Dockerfile`), Render blueprint (`render.yaml`), Vercel frontend with API rewrite to Railway (`frontend/vercel.json`), Hugging Face Space variant (`deploy/hf/`) |

Repository layout:

| Folder | Contents |
|---|---|
| `backend/` | FastAPI app, auth, decision ledger, MCP server, TBO adapter and mock (`backend/app/tbo/`), tests |
| `frontend/` | React app (`src/pages` has one file per screen) |
| `engine/` | Optimiser, backtests, weekly re-plan, track record, upload and rebuild, the `ModelEngine` that serves the screens |
| `ml/` | Data loaders, synthetic world generator, model comparisons, selection pipeline, reports in `ml/reports/` |
| `contracts/` | `schema.md` (canonical tables), `api.yaml`, `openapi.json`, response fixtures |
| `scripts/` | Data download, Expedia table builder, demo upload |
| `deploy/` | Dockerfile, deployment notes, Hugging Face Space staging |
| `docs/` | Plan, sources, licences, integration, market scan, TBO questions, team plan |

## Prerequisites

| Need | Version / note |
|---|---|
| Python | 3.12, managed by [uv](https://docs.astral.sh/uv/) |
| Node.js | 22 (frontend) |
| make | any recent version |
| Docker | optional, for the one-container demo |
| macOS only | `brew install libomp` (LightGBM runtime) |
| Disk and time | `make data` downloads about 6 GB of public data (about 10 minutes); the hosted demo needs none of this |

The fastest way to see the product is the live demo above. To run it locally without any download, use `make api` (sample data) or the Docker command below.

## Quick start

```bash
make setup   # Python 3.12 environment via uv (macOS also needs: brew install libomp)
make data    # download public datasets and verify checksums
make test
make lint
make user NAME=you ROLE=approver   # create your sign-in
make api     # API on :8000, sample data
make api-live  # API on :8000 with the model engine (first: for s in 0 1 2; do uv run python -m ml.synth $s; done; uv run python -m engine.backtest, about 10 minutes)
cd frontend && npm install && cd ..
make web     # UI on :5173, in a second terminal
```

`make api` serves hand-written sample data: the portfolio, radar and allocator work, and the model desks answer "needs the model engine". `make api-live` serves the model engine, and every screen then labels its numbers SYNTHETIC (the simulated market) or UPLOADED (your own data).

One-container demo:

```bash
docker build -f deploy/Dockerfile -t inventory-desk .
docker run --rm -p 8000:8000 -e DEMO_PASSWORD='choose-a-long-one' -e COOKIE_SECURE=0 inventory-desk
```

Open http://localhost:8000 and sign in as `viewer`, `buyer` or `approver`. More in `deploy/README.md`.

### Settings (environment)

| Variable | Meaning |
|---|---|
| `ENGINE=model` | Use the model engine instead of sample data |
| `SIGNUP=0` | Turn off self-service accounts (the container sets this; locally it is on and a new account chooses its own role) |
| `DEMO_PASSWORD` | Creates a viewer, buyer and approver with this password (at least 10 characters) |
| `COOKIE_SECURE` | `1` (image default) sends the session cookie over HTTPS only; use `0` for plain local HTTP |
| `FORWARDED_ALLOW_IPS` | Set to `*` only behind a host's own proxy, so failed sign-ins are counted per caller |
| `LEDGER_PATH`, `USERS_PATH` | Move the SQLite databases |

### Roles

| Role | Can |
|---|---|
| viewer | Read portfolio, positions, radar, ledger |
| buyer | Also run allocations |
| approver | Also record decisions |

Passwords are stored as scrypt hashes; tokens as SHA-256 digests; five failed sign-ins lock a name and caller for 15 minutes. Details: `docs/INTEGRATION.md`.

## Guided demo (5 minutes)

1. **Sign in** as `approver` (see Links) and land on the **Portfolio**: capital deployed, expected return, downside and the actions due today.
2. **Opportunity radar:** destinations by travel week, demand against supply, each with reasons. Open one to see its **position**: demand range, hidden demand recovered by sold-out correction, booking curve, cancellation risk and profit range.
3. **Allocator:** enter a maximum budget and a risk limit. The optimiser returns the lots to buy, the contract type, quantity and price, and the efficient frontier. The budget is never exceeded.
4. **Supplier desk:** compare supplier offers, price contract terms and generate a negotiation brief.
5. **Pricing desk:** price schedule and what-if on elasticity.
6. **Disruption desk:** apply a shock (event cancellation, airline disruption, Ramadan shift, FX move) and see the portfolio respond.
7. **Season replay:** step a simulated season week by week and compare policies on the same events.
8. **Record a decision** as approver, then open the **Decision ledger** to see it stored with the data snapshot, model and solver versions, and constraints.
9. **Model lab:** leaderboards, calibration and the reason each model was chosen. **Data hub:** upload your own files and rebuild.

The in-app **Guide** page explains each screen.

## How to read the results

| Term | Meaning |
|---|---|
| Free sale | Selling inventory without committing in advance. The benchmark every buy is measured against |
| Incremental profit | Profit a buy adds beyond free sale |
| Allotment, block, series, direct contract | Contract types: releasable room allotment, guaranteed block, air series or group block, supplier direct contract |
| Release date | Last day a committed block can be handed back |
| CVaR95 | Average outcome in the worst 5% of scenarios; the optimiser keeps it within the risk limit |
| Pinball loss, WAPE, coverage | Forecast accuracy measures: quantile error, percentage error, and how often outcomes fall inside the stated range |
| Unconstraining | Estimating the demand hidden by sold-out days |
| SYNTHETIC / REAL / UPLOADED | Source of the numbers on a screen |

## Troubleshooting

| Symptom | Fix |
|---|---|
| Model desks say "needs the model engine" | You started `make api`. Use `make api-live` (generate the synthetic worlds and backtest first, see the Quick start) |
| Crash on macOS when loading LightGBM and PyTorch together | `brew install libomp`; Chronos-2 runs in its own process by design (`--group chronos`) |
| Cannot sign in locally | Create a user with `make user NAME=you ROLE=approver`, or set `DEMO_PASSWORD` |
| Session cookie not kept on plain HTTP | Set `COOKIE_SECURE=0` |
| Hosted demo users or ledger reset after a restart | The demo stores SQLite inside the container; mount a disk for persistence |
| Data-dependent tests skipped | Run `make data` first |

## Try your own data

```bash
PYTHONPATH=. uv run python scripts/demo_upload.py
```

In the Data hub, upload `data/processed/demo/resort_bookings.csv` as bookings and `data/processed/demo/resort_supplier_terms_inr.csv` as supplier terms under one dataset, then rebuild (about 30 seconds). The supplier terms are assumed, not real. The app takes and shows money in rupees; the demo files are converted from euros at an assumed ₹100. The canonical tables are `searches`, `bookings`, `inventory_snapshots`, `supplier_terms` and `events` (`contracts/schema.md`). A readiness report returns "ready" or "cannot recommend" with the reasons; thin history falls back to pooled or zero-shot models.

## Data

We found no public dataset containing B2B searches, sold-outs, supplier rates and bookings together, so we use three layers.

1. **Real public data, to measure model accuracy:** Hotel Booking Demand (Portugal, 119,390 bookings, 2015-17), Expedia Flight Prices (82M itineraries, 235 routes, 2022, has `seatsRemaining`), US airfares 2026, India DGCA city-pair traffic, EaseMyTrip India fares, FreshRetailNet-50K (real stock-out labels, used to test sold-out correction), Inside Airbnb and Open-Meteo (exploration only), ECB FX rates, python-holidays.
2. **A synthetic TBO-like world, to measure decision quality:** a seeded generator whose parameters are fitted from the real data. Only here is true demand known, so unconstraining error, elasticity error and profit against the best possible decision can be measured. Labelled SYNTHETIC everywhere.
3. **Judge or TBO data:** upload path with column mapping, validation and a readiness report. Acceptance test: `ml/unseen.py` loads a world kept untouched during development.

Raw data is not committed. Licences, caveats and exactly how each dataset is used (and why some are unused): `docs/DATA_LICENSES.md`, `ml/reports/datasets.md`. Some sets are research and education use only (US airfares); read the licence log before reusing anything.

## Models and how they were chosen

No algorithm is chosen on reputation. Each task has a baseline, challengers and one deciding metric on rolling-origin backtests; a more complex model must beat a simpler one by a stated margin (rule in `ml/bench.py`).

| Task | Baseline | Challengers | Deciding metric | Chosen (measured) |
|---|---|---|---|---|
| Demand forecast | Seasonal naive, pickup | ETS, LightGBM, CatBoost quantile, Chronos-2 | Pinball loss, with a p10-p90 coverage guard | `lightgbm_cqr` (conformalised), coverage 80.8% on hotels |
| Cancellation | Logistic regression | LightGBM, CatBoost | Log loss | `catboost` |
| Sold-out correction | Sales treated as demand | Drop sold-out rows, EM, Tobit, censored quantile | Error against true demand | `em` (bias -8.9% against -10.9% for the naive treatment) |
| Fare movement | Last price | LightGBM quantile | Pinball loss | `lightgbm_cqr`; last price is 14.4% worse |
| Price elasticity | Log-log | With calendar controls, double machine learning | Bias against known elasticity | `loglog_controls` (bias +0.03 against +1.41 without controls) |
| Allocation | Last year plus growth, mean forecast, greedy | Newsvendor, scenario MILP with CVaR | Incremental profit over free sale | `milp_cvar` |

Allocation results: on the synthetic world, `milp_cvar` earns about ₹68.6m expected profit per plan over free sale, against ₹52.6m for greedy and ₹43.4m for newsvendor. On the real hotel data, `milp_cvar` realised EUR 54,768 per plan over free sale on EUR 135,709 capital, with no plan losing money (0 of 4), against EUR 36,679 for greedy. Planning forecast p10-p90 range covered 79.0% of actual rooms sold.

Profit levels follow the stated contract-term assumptions, and the sensitivity tables show how they move. Full decision notes, assumptions and stress results: `ml/reports/allocation_*.md`, `synthetic_assumptions.md`, `synthetic_stress.md`.

Other design points: correlated destination-wide shock scenarios (independent lots would understate tail risk), pricing solved inside the optimiser, weekly re-planning, and leakage controls (hotel fields that reveal the outcome or change after booking are excluded; `country` and `deposit_type` stay out until their recording time is confirmed).

There is no single "accuracy %" for demand forecasting. We report WAPE, pinball loss, coverage and skill over baseline.

## Reproduce the model outputs

From a fresh clone, after `make setup` and `make data`:

```bash
uv run python scripts/build_expedia_legs.py           # full Expedia table (about 6 min)
uv run python -m ml.eda
for s in 0 1 2; do uv run python -m ml.synth $s; done
for s in 0 1 2 3 4 5 6 7 8 9; do uv run python -m ml.synth $s stress; done
uv run python -m engine.backtest                      # writes data/processed/engine/plan_seed0.parquet
```

Then the model comparisons and the other reports: see `ml/README.md` (every command, runtime and output file).

## Integration with TBO

- **Hotel API adapter** (`backend/app/tbo/`): shaped on TBO Holidays Hotel API 7.0 (revision Feb 2018, possibly not current): booking history by date, booking detail, cancellation policy, availability and pricing. Read-only: it sends no booking or cancellation calls and does not read guest details. Tested only against our mock (`make mock`, port 8100). The air interface is not built.
- **MCP server** (`backend/app/mcp_server.py`): nineteen read-only tools (portfolio, position, opportunities, allocation plan, ledger, monitor, disruption stress test, contract terms, offer evaluation and comparison, negotiation brief, price grid, release advice, forecast explanation, direct-contract candidates, sensitivity, past events, fare outlook, track record). None records a decision or changes data.
- Gaps found: no cancelled-on date field (booking pace needs it); the list method has no stay dates; searches, sold-outs and look-to-book are not covered.

Details: `docs/INTEGRATION.md`.

## API contract

`contracts/openapi.json`, generated by `make contracts`. After changing an engine output, run `make contracts-live` (rewrites the fixtures from the live engine) and `make test`.

## Tests and CI

`make test` (pytest) and `make lint` (ruff). CI runs both plus the frontend build on every push. Tests that need the downloaded data or the backtest output skip themselves when those are absent.

## Production readiness and rollout

Built in: tests and CI, input validation, role-based login, an audit ledger of approvals and overrides, model versioning, drift checks, error and empty states, documented deployment.

Rollout path (the capital autonomy ladder): **shadow** (recommendations only, no money) → **approve every buy** → **capped auto-approval**, with measured gates for promotion and automatic demotion on a breach. A TBO deployment would swap in TBO single sign-on and a persistent database.

Scope of this submission: validated on public and simulated markets, with an upload path and a read-only TBO Hotel API adapter ready for TBO data. Hotels are the most thoroughly evidenced product; the air desk is built on public fare and traffic data and is the natural first extension once TBO air data is available. The hosted demo uses a container-local database, so it resets on redeploy.

## Documentation index

| File | Contents |
|---|---|
| `docs/PLAN.md` | Concept, brief mapping, data plan, algorithm selection rules, system, phases, risks |
| `docs/SOURCES.md` | Facts, grades and page numbers behind every claim |
| `docs/DATA_LICENSES.md` | Licence log and how each dataset is used |
| `docs/MARKET_AND_DIFFERENTIATION.md` | Competitor scan (vendor pages only) and differentiators |
| `docs/INTEGRATION.md` | Roles, TBO API adapter, MCP tools |
| `docs/TBO_QUESTIONS.md` | Questions drafted for TBO (not sent) |
| `docs/TEAM_PLAN.md` | Team tracks and schedule |
| `docs/DATASET_SEARCH.md` | Datasets considered and not used |
| `ml/README.md` | Full model-run guide |
| `deploy/README.md` | Container demo |
| `contracts/schema.md` | Canonical data tables |

## Team

Team BlackBox.
