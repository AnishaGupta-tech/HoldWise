# Track A: data, models and decisions

Everything here runs from the repository root with `uv`. Results are written to `ml/reports/`
(JSON for the product screens, one decision note `.md` per task) and to `data/processed/`
(large intermediate files, not committed). Same data and seed give the same output.

## Order of a full run

| Step | Command | Runtime measured | Writes |
|---|---|---|---|
| 1 Download data (once) | `make data` | about 10 min first time (5.9 GB Expedia zip) | `data/raw/`, `data/manifest.lock.json` |
| 2 Expedia leg table | `uv run python scripts/build_expedia_legs.py` | 6 min | `data/processed/expedia/legs.parquet` |
| 3 Exploration | `uv run python -m ml.eda` | 3 s | `ml/reports/eda.json`, `eda.md` |
| 4 Synthetic worlds | `for s in 0 1 2; do uv run python -m ml.synth $s; done` | 4 s each | `data/processed/synthetic/seed*/`, `ml/reports/synthetic_assumptions.md` |
| 5 Stress worlds | `for s in 0 1 2 3 4 5 6 7 8 9; do uv run python -m ml.synth $s stress; done` | 4 s each | `data/processed/synthetic/stress*/`, `ml/reports/synthetic_stress.md` |
| 6 Model comparisons | see below | see below | `ml/reports/<task>.json` and `.md`, `leaderboard.json` |
| 7 Decision backtest (synthetic) | `uv run python -m engine.backtest` | 15-25 min | `allocation_synthetic.*`, `replay.json`, sensitivity table, `data/processed/engine/plan_seed0.parquet` |
| 8 Stress backtest | `uv run python -m engine.backtest stress` | 1.5-2 h (4 worker processes) | `allocation_stress.*` |
| 9 Decision backtest (real hotels) | `uv run python -m engine.real_backtest` | a few minutes | `allocation_real_hotels.*` |
| 9b Track record | `uv run python -m engine.track_record` | about 2 min | `track_record.*` |
| 9c Weekly re-plan | `uv run python -m engine.replan` | about 15 min | `replan.*`, adds a policy to `replay.json` |
| 9d Agent pledges | `uv run python -m ml.pledges` | about 3 min | `pledges.*` |
| 10 Unseen-data proof | `uv run --group chronos python -m ml.unseen` | 15-25 min | `unseen.*`, a new synthetic world `unseen42` |
| 11 Dataset use table | `uv run python -m ml.datasets_report` | seconds | `datasets.json`, `datasets.md` |
| 12 Index for the Model lab | `uv run python -m ml.bench` | seconds | `index.json` |

Steps 4-5 need step 3 (the synthetic world reads its fitted parameters from `eda.json`).
Runtimes were measured on one laptop with other jobs running; expect less on an idle machine.

## Model comparisons (step 6)

Every task scores all candidates on rolling-origin folds (the first fold tunes only), applies
the choice rule in `ml/bench.py` and the champion/challenger step in `ml/pipeline.py`.

| Task | Command | Data | Runtime |
|---|---|---|---|
| Demand (hotels) | `uv run --group chronos python -m ml.tasks.demand hotel` | REAL | 3-5 min |
| Demand (synthetic) | `uv run --group chronos python -m ml.tasks.demand synthetic` | SYNTHETIC | 10-15 min |
| Cancellation | `uv run python -m ml.tasks.cancel` | REAL | 3-5 min |
| Sold-out correction | `uv run python -m ml.tasks.unconstrain` | SYNTHETIC and REAL | 2-3 min |
| Fare movement | `uv run python -m ml.tasks.fares us` and `... fares expedia` | REAL | 2 min / 20-40 min |
| Price sensitivity | `uv run python -m ml.tasks.elasticity` | SYNTHETIC | 5 min |
| Air demand (`demand_air`) | `uv run --group chronos python -m ml.tasks.air_demand` | REAL (DGCA) | 10-20 min |

Without `--group chronos`, Chronos-2 is skipped and the report says so. Chronos-2 runs in a
separate process (PyTorch and LightGBM each load OpenMP; together they crash on macOS).

## Selection step and leaderboard

`ml/pipeline.py` keeps one champion per task and dataset in
`data/processed/champions/<task>__<dataset>.json` and writes all leaderboards to
`ml/reports/leaderboard.json` (format described at the top of `ml/pipeline.py`). A challenger
replaces the champion only if it is significantly better on the same folds.

## Uploaded data

`ml/data/canonical.py` defines the five canonical tables from `contracts/schema.md`.
`canonical.readiness(table, frame)` returns the readiness report ("ready" or "cannot recommend"
with reasons). `ml/unseen.py` shows the full path for an uploaded bookings table: readiness,
then the demand comparison and selection.

## Engine for the product

`engine/service.py` (`ModelEngine`) serves the screens from these outputs: `portfolio`,
`position` (with booked-to-date pace), `opportunities`, `allocate`, `replay`, `models`,
`stress`, `term_value`, `evaluate_offer`, `negotiation`, `pricing`, `monitor`, `ingest`, `datasets`, `rebuild`. Every response carries `source`.

## Tests

`make test` and `make lint`. Data-dependent tests skip when the data has not been downloaded or
the reports have not been generated.
