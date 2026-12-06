# Holdwise (working name): inventory investment desk for TBO

Team BlackBox. VoyageHack, TBO.com, Inventory Optimization. Revised 5 Dec 2026.
Submission closes 24 Dec 2026, 11:59 PM IST. Internal target: submit 23 Dec.

Deliverables: 10-slide deck, code, supporting documents and/or video.

Built from the problem statement and new research. Round 1 material is not an input.

## Status (5 Dec 2026)

```
Phase                  5-6     6-8     8-12    12-15   15-19   19-21   21-23
0 Setup                ████
1 Data                         ░░░░
2 Models                               ░░░░
3 Decisions                                    ░░░░
4 Product                                              ░░░░
5 Hardening                                                    ░░░░
6 Submission                                                           ░░░░
                       ████ done     ░░░░ pending
```

Done: research, source register, market scan, TBO questions (not sent), phase 0 (CI not yet run, nothing committed).

| Dataset | Status |
|---|---|
| Portugal hotel bookings 2015-17; India fares; India domestic traffic | Downloaded, loader written |
| India international traffic; US airfares 2026; FreshRetailNet-50K; Inside Airbnb (Bangkok, Singapore, Istanbul) | Downloaded, loader pending |
| Expedia Flight Prices slice (section 3.4) | Pending |
| Portugal hotels 2023-26 (Zenodo) | Access request pending |
| Holidays, weather, FX; synthetic TBO-like data | Phase 1 |

Licences and caveats: `DATA_LICENSES.md`. Not used: `DATASET_SEARCH.md`.

## 0. Concept

Every block of rooms or seats is an **investment position** with a cost, an expected return, a downside and an exit date. TBO manages a portfolio of them against a fixed budget.

| Stage | Question | Output |
|---|---|---|
| Discover | Where will demand outrun bookable supply? | Ranked opportunities |
| Underwrite | What can this position earn and lose? | Demand range, profit range, exits |
| Allocate | How should the budget be split? | Portfolio within the budget |
| Contract | On what terms, with which supplier? | Free sale, releasable allotment, guaranteed block, air series/group block, or direct contract |
| Price | What selling price, and when does it change? | Price schedule |
| Manage | What changed since we bought? | Hold, top up, reprice, release, liquidate |
| Learn | Were we right? | Realised against forecast, overrides, retraining |

Signature feature, **season replay**: a simulated clock steps through a season week by week. Bookings arrive, shocks hit, the system acts, and profit is compared with other buying policies on the same events.

Free sale (do not pre-buy) is always a valid answer.

## 1. What the brief asks for

| Brief | Product feature | Proof shown to judges |
|---|---|---|
| Predict demand from bookings, searches, external signals | Probabilistic demand forecast, hotels and air | Backtest against baselines |
| Handle sold-outs and look-to-book | Demand unconstraining | Error against known true demand |
| Identify destinations, periods, good procurement prices | Opportunity radar | Ranked list with reasons |
| Allocate a given maximum budget | Risk-aware optimiser | Budget never exceeded, efficient frontier |
| Purchase timing, quantity, selling price | Buy plan per lot | Profit against naive policies |
| Cancellations, price changes, unsold risk | Scenario simulation, CVaR limit, release dates | Stress tests |
| Pre-buy, supplier integration, pricing | Supplier adapter layer, contract choice, price engine | Live demo |

## 2. Research and differentiation

- Facts, grades and page numbers: [docs/SOURCES.md](docs/SOURCES.md)
- Competitors, differentiators, integration levels, engineering targets: [docs/MARKET_AND_DIFFERENTIATION.md](docs/MARKET_AND_DIFFERENTIATION.md)
- Questions for TBO: [docs/TBO_QUESTIONS.md](docs/TBO_QUESTIONS.md)

Core objective: **incremental** risk-adjusted profit over free sale, within the maximum budget.

## 3. Data

We found no public dataset containing B2B searches, sold-outs, supplier rates and bookings together. We use three layers.

### 3.1 Real data, to measure model accuracy

| Dataset | Used for | Why this one | Limits | Licence status |
|---|---|---|---|---|
| [Hotel Booking Demand](https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/) (Antonio et al.), 119,390 bookings, 2015-17 | Hotel demand, booking curves, cancellations, rates | Real, booking level, has lead time and cancellation, peer reviewed | 2 hotels in Portugal, no searches or sold-out flags | Article CC BY; Kaggle mirror declares CC BY 4.0 |
| [US airfares 2026](https://www.kaggle.com/datasets/pooyanayebi/airfare-time-machine-us-flight-prices), 38.6M fares | Fare movement, buy or wait | Recent, 7-180 days ahead | US only, no seats | Research and education only; scraped |
| [FreshRetailNet-50K](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K) | Test sold-out correction | Real hourly stock-out labels | Grocery retail | CC BY 4.0 |
| [Inside Airbnb](https://insideairbnb.com/get-the-data/), 3 cities | Availability signal | Recent, public | Rentals, single forward-looking snapshot | CC BY 4.0 |
| [Expedia Flight Prices](https://www.kaggle.com/datasets/dilwong/flightprices), searches Apr-Oct 2022 | Fare trajectory, seats remaining, sell-outs | Repeated fare observations with seat counts | US only, under a year, 31 GB (we take a route subset) | Declared CC BY 4.0 on Kaggle; collected from Expedia by the uploader |
| [DGCA city-pair traffic](https://github.com/vonter/india-aviation-traffic), mid-2015 onward | India route seasonality and growth | Parsed from official DGCA reports, India, long history | Monthly, no fares | ODbL 1.0 |
| [EaseMyTrip fares](https://www.kaggle.com/datasets/shubhambathwal/flight-price-prediction) | India fare against days to departure | India specific | Short window, scraped | Declared CC0 |
| Holidays library, Open-Meteo, ECB FX rates | External signals | Free, reproducible | Event calendar needs hand curation | Check each |

Optional: Expedia 2013 search logs for search-to-booking behaviour (only if competition rules allow this use); Bodea et al. 2009 five-hotel choice data (manual download).

### 3.2 Synthetic TBO-like world, to measure decision quality

A seeded generator: hotels and air routes, destinations, agencies, searches, bookings, stock caps, sold-outs, cancellations, supplier rates, release dates, events and shocks. Parameters (lead time, cancellation rate, seasonality) are fitted from the real data above.

Reason: only here is true demand known, so unconstraining error, elasticity error and profit against the best possible decision can be measured. It is labelled synthetic everywhere in the UI and deck.

### 3.3 Judge or TBO data

- Canonical schema: `searches`, `bookings`, `inventory_snapshots`, `supplier_terms`, `events`. Spec: [contracts/schema.md](../contracts/schema.md).
- Upload CSV/Parquet, map columns, validate, get a data readiness report.
- Model tier follows the data: rich history trains and compares all models; thin history uses pooled or zero-shot models; missing essentials returns "cannot recommend" with the reason.
- No sold-out flag: infer from inventory snapshots, else switch unconstraining off and say so.
- Acceptance test: one dataset kept untouched during development, loaded end to end in phase 5.

### 3.4 Expedia Flight Prices (31 GB): planned slice

| Item | Detail |
|---|---|
| Dataset | [Expedia Flight Prices](https://www.kaggle.com/datasets/dilwong/flightprices), 31.09 GB, one-way US fares, searches 16 Apr to 5 Oct 2022, 16 airports |
| Why needed | Has `seatsRemaining`; none of the downloaded sets does |
| Licence | Declared CC BY 4.0 on Kaggle; collected from Expedia by the uploader |
| Constraint | About 15 GB free on the build laptop |
| Approach | Filter in a Kaggle notebook to 5-10 routes; keep search date, flight date, origin, destination, total fare, seats remaining; download the result only (size not yet measured) |
| Fallback | External drive; otherwise proceed without seat counts and say so |
| Phase | 1 (6-8 Dec). Script written by us, run under a team member's Kaggle login |
| Status | Pending |

## 4. Algorithms and selection rule

No algorithm is chosen on reputation. Each task has a baseline, challengers and one deciding metric on rolling-origin backtests. A more complex model must beat the simpler one by a stated margin.

| Task | Baseline | Challengers | Deciding metric | Why these |
|---|---|---|---|---|
| Demand forecast | Seasonal naive, pickup method | ETS, LightGBM quantile, CatBoost quantile, Chronos-2 | Pinball loss; also WAPE, bias, P10-P90 coverage | Buying needs a distribution, not one number. Pickup is the revenue-management habit we must beat |
| Calibration | Raw quantiles | Conformalised quantile regression | Coverage error | Over-confident intervals cause over-buying |
| Unconstraining | Sales treated as demand | Drop sold-out rows, EM, Tobit, censored quantile loss | Error against true demand (synthetic, plus artificially capped real days) | Sold-outs bias demand downward |
| Cancellation | Logistic regression | LightGBM, CatBoost | Log loss, Brier; AUC reported | Probabilities feed the optimiser, so calibration matters more than accuracy |
| Fare/rate movement | Last price | LightGBM quantile on days-to-travel | Pinball loss | Drives buy-now or wait |
| Price elasticity | Log-log regression | Double machine learning | Error against known synthetic elasticity | Plain regression confuses high-season price with high demand |
| Allocation | Last year plus growth; mean forecast; greedy margin | Per-lot newsvendor, scenario MILP with CVaR (HiGHS) | Realised profit, CVaR95, unsold %, missed demand | Budget couples lots; CVaR limits the bad tail |
| Explanation | none | SHAP for forecasts, binding constraints for buys | Reviewed by hand | Buyers must be able to challenge a recommendation |

Design points:

- **Correlated scenarios.** A destination-wide shock hits many lots together. Sampling lots independently would understate tail risk.
- **Pricing inside the optimiser.** Each lot chooses from a price grid, so quantity and price are solved together.
- **Timing.** The plan is re-solved weekly: buy now, wait, or release.
- **Leakage.** In the hotel data, `ReservationStatus` and `ReservationStatusDate` reveal the outcome, and values are recorded as of the day before arrival, so fields that can change after booking (assigned room type, booking changes) are excluded from earlier-horizon predictions. Leaky models score higher and fail live.
- **Accuracy claims.** Demand forecasting has no single "accuracy %". We report WAPE, pinball loss, coverage and skill over baseline, whatever they turn out to be.

## 5. System

| Layer | Choice | Reason |
|---|---|---|
| Frontend | React, TypeScript, Vite, plain CSS tokens, hand-built SVG charts | Small bundle, full control of look and chart behaviour |
| API | FastAPI, Pydantic | Same language as the models, typed contract |
| Data | PostgreSQL; DuckDB and Parquet for training | Durable app state, fast analytics on a laptop |
| ML | Python 3.12 via uv, LightGBM, CatBoost, statsforecast, MLflow | Mature libraries, tracked experiments |
| Optimiser | HiGHS | Open source MILP |
| Quality | pytest, pandera, GitHub Actions | Reproducible, validated inputs |
| Run | Docker Compose, one command; hosted demo | Judges can run it |

"Production level" here means: tests, input validation, role-based login, audit log of approvals and overrides, model versioning, drift checks, error and empty states, documented deployment. It has not been run on TBO traffic and we say so.

## 6. Screens

1. **Portfolio:** capital deployed, expected return, downside, actions due today.
2. **Opportunity radar:** destination by travel week, hotels and air, demand against supply.
3. **Underwriting view:** one position: demand range, hidden demand, booking curve, cancellation risk, profit range, reasons.
4. **Allocator:** enter the maximum budget, set risk, get the portfolio and efficient frontier. Approve or override.
5. **Contract and supplier desk:** supplier comparison, terms, reliability, direct-contract candidates.
6. **Pricing desk:** price schedule, elasticity, what-if.
7. **Position monitor:** pace against forecast, release countdowns, recommended actions.
8. **Season replay:** the simulated clock and policy comparison.
9. **Model lab:** leaderboards, calibration, drift.
10. **Data hub:** upload, mapping, readiness report.

## 7. Scope

Every requirement in the problem statement and sections 0 to 6 is in scope.

Differentiators are listed in `docs/MARKET_AND_DIFFERENTIATION.md` and are in scope.

| Addition beyond the brief | Value |
|---|---|
| Season replay | Judges watch decisions play out |
| Working capital cost in every verdict | Fits TBO's cash model |
| Supplier scorecard and direct-contract suggestions | Supplier integration, made concrete |
| Shock simulator (event cancellation, airline disruption, Ramadan shift, FX) | Shows risk handling live |
| Release and action alerts | Turns advice into operations |
| Buyer copilot answering only from computed results | Faster questions, no invented numbers |

## 8. Phases

| Phase | Dates | Output | Done when |
|---|---|---|---|
| 0 Setup | 5-6 Dec | Repo, environment, downloads, licence log | Data loads with one command |
| 1 Data | 6-8 Dec | Schema, pipelines, Expedia slice (3.4), synthetic world, EDA | Validation passes, generator reproducible |
| 2 Models | 8-12 Dec | Forecast, unconstraining, cancellation, fare benchmarks | Leaderboards with chosen model and reason |
| 3 Decisions | 12-15 Dec | Optimiser, pricing, contract choice, backtest | Beats baselines on held-out seasons, or we know why not |
| 4 Product | 15-19 Dec | API and ten screens | Full journey works in browser |
| 5 Hardening | 19-21 Dec | Unseen-data test, tests, deploy | Clean-machine install and hosted demo work |
| 6 Submission | 21-23 Dec | Deck, video, README, model cards | Submitted |

If a phase slips: additions in section 7 move last (copilot first). Brief requirements, the backtest and the unseen-data test stay.

## 9. Ten slides

1. The problem and the cash cost of pre-buying
2. Concept: inventory as a portfolio
3. Decision lifecycle and architecture
4. Data: what, why, limits
5. Forecasting and unconstraining results
6. Allocation, contracts and pricing, with reasons
7. Season replay: profit, risk, unsold
8. Product screens
9. Unseen data, production readiness, rollout
10. Impact, risks, next steps

## 10. Risks

| Risk | Effect | Response |
|---|---|---|
| No TBO data | Profit figures are simulated | State it; keep upload path ready |
| 15 GB free disk on the build laptop | Expedia flight data (31 GB) does not fit | Route slice built in a Kaggle notebook (3.4) |
| Unconfirmed licences | Submission may use data it should not | Licence log in phase 0; drop anything unclear |
| Air data is US, India air data is monthly | Air recommendations less proven than hotels | Say so on the slide |
| 19 days, two people | Scope overrun | Phase gates and cut order |
