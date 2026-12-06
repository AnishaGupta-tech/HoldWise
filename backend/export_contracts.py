"""Write contracts/api.yaml and sample responses from the live models."""

import json
import tempfile
from pathlib import Path

import yaml
from app.engine import SampleEngine
from app.main import create_app
from app.models import Product

OUT = Path(__file__).resolve().parents[1] / "contracts"


def main() -> None:
    engine = SampleEngine()
    with tempfile.TemporaryDirectory() as scratch:
        spec = create_app(
            engine, Path(scratch) / "ledger.sqlite", Path(scratch) / "users.sqlite", Path(scratch)
        ).openapi()
    (OUT / "api.yaml").write_text(yaml.safe_dump(spec, sort_keys=False, width=100))
    (OUT / "openapi.json").write_text(json.dumps(spec, indent=2) + "\n")
    fixtures = {
        "portfolio": engine.portfolio(),
        "position": engine.position("HTL-DXB-01"),
        "opportunities": engine.opportunities(Product.hotel),
        "allocation": engine.allocate(2_000_000),
    }
    (OUT / "fixtures").mkdir(parents=True, exist_ok=True)
    for name, value in fixtures.items():
        (OUT / "fixtures" / f"{name}.json").write_text(value.model_dump_json(indent=2) + "\n")


if __name__ == "__main__":
    main()
