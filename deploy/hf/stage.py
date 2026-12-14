"""Write the Hugging Face Space folder: Dockerfile, README and only what the engine reads.

Run from the repository root, after `make data`, the synthetic world and engine.backtest:
    (cd frontend && npm run build)
    uv run python deploy/hf/stage.py build/hf-space
Then upload that folder to the Space (deploy/hf/README.md is the Space card).

Included: backend/app, engine/, ml/ (code and reports; no tests), contracts/schema.md (the
canonical tables), the synthetic world seed 0 and the plan (data/processed), and the built web
app (frontend/dist). Not included: raw data (licences; the fare outlook reports it missing),
other synthetic worlds, user and ledger databases.
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COPY = [
    "backend/app",
    "engine",
    "ml",
    "contracts/schema.md",
    "data/processed/synthetic/seed0",
    "data/processed/engine/plan_seed0.parquet",
    "frontend/dist",
]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "catboost_info")


def stage(out: Path) -> None:
    missing = [p for p in COPY if not (ROOT / p).exists()]
    if missing:
        raise SystemExit(f"missing (build or generate first): {missing}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("Dockerfile", "README.md", "requirements.txt"):
        shutil.copy(HERE / name, out / name)
    for rel in COPY:
        src, dst = ROOT / rel, out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=SKIP)
        else:
            shutil.copy(src, dst)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"staged {out} ({size / 1e6:.0f} MB)")


if __name__ == "__main__":
    stage(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "hf-space")
