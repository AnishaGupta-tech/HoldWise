# Travel inventory investment desk (working name: Holdwise)

VoyageHack, TBO.com, Inventory Optimization.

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

The UI currently runs on hand-written sample data.

Integration: `docs/INTEGRATION.md`. Container demo: `deploy/README.md`.

Plan: `docs/PLAN.md`. Sources: `docs/SOURCES.md`. Data licences: `docs/DATA_LICENSES.md`.

## Reproduce the model outputs

From a fresh clone, after `make setup` and `make data`:

```bash
uv run python scripts/build_expedia_legs.py           # full Expedia table (about 6 min)
uv run python -m ml.eda
for s in 0 1 2; do uv run python -m ml.synth $s; done
for s in 0 1 2 3 4 5 6 7 8 9; do uv run python -m ml.synth $s stress; done
uv run python -m engine.backtest                      # writes data/processed/engine/plan_seed0.parquet
```

Then the model comparisons and the other reports: see `ml/README.md`.

