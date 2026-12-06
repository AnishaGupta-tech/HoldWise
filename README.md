# Travel inventory investment desk (working name: Holdwise)

VoyageHack, TBO.com, Inventory Optimization.

```bash
make setup   # Python 3.12 environment via uv (macOS also needs: brew install libomp)
make data    # download public datasets and verify checksums
make test
make lint
make user NAME=you ROLE=approver   # create your sign-in
make api     # API on :8000
cd frontend && npm install && cd ..
make web     # UI on :5173, in a second terminal
```

The UI currently runs on hand-written sample data.

Integration: `docs/INTEGRATION.md`. Container demo: `deploy/README.md`.

Plan: `docs/PLAN.md`. Sources: `docs/SOURCES.md`. Data licences: `docs/DATA_LICENSES.md`.
