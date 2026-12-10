"""Write contracts/api.yaml and sample responses from the live models.

`make contracts` writes the schema and the sample-engine fixtures. With `--live` it also writes
the model-engine fixtures (stress, terms, negotiation, pricing, monitor, data hub, a solved
allocation); that needs the back-test output (`uv run python -m engine.backtest`).
"""

import json
import sys
import tempfile
from pathlib import Path

import yaml
from app.engine import ModelEngine, SampleEngine
from app.main import create_app
from app.models import OfferRequest, Product, StressRequest

OUT = Path(__file__).resolve().parents[1] / "contracts"
FIXTURES = OUT / "fixtures"


def write(name: str, value) -> None:
    text = (
        value.model_dump_json(indent=2)
        if hasattr(value, "model_dump_json")
        else json.dumps([v.model_dump(mode="json") for v in value], indent=2)
    )
    (FIXTURES / f"{name}.json").write_text(text + "\n")


def live() -> None:
    from engine import service
    from ml.data import hotel

    engine = ModelEngine()
    engine.warm_up()
    held = [p for p in engine.portfolio().positions if p.instrument.value != "free_sale"]
    lot = held[0]
    write("allocation_model", engine.allocate(30_000_000))
    write(
        "stress",
        engine.stress(
            StressRequest(
                destination=lot.destination,
                starts_on=lot.travel_start,
                ends_on=lot.travel_end,
                demand_shock=0.6,
            )
        ),
    )
    write("terms", engine.term_value(lot.id))
    key = engine.impl.ctx()["lots"].table.set_index("lot_id").loc[lot.id, "product_key"]
    offer = {
        "week_start": lot.travel_start,
        "instrument": lot.instrument,
        "qty_per_night": max(1, lot.units // 7),
        "unit_cost": lot.unit_cost,
    }
    write("offer", engine.evaluate_offer(OfferRequest(**offer, product_key=key)))
    write(
        "offer_unclear",
        engine.evaluate_offer(
            OfferRequest(
                **offer,
                destination=lot.destination,
                product_type="air" if lot.product == Product.air else "hotel",
            ).model_copy(update={"week_start": lot.travel_start.replace(year=2001)})
        ),
    )
    write("negotiation", engine.negotiation(lot.id))
    write("pricing", engine.pricing(lot.id))
    write("monitor", engine.monitor())
    write("offers", engine.evaluate_offers([OfferRequest(**offer, product_key=key)]))
    write("release_advice", engine.release_advice(lot.id))
    write("direct_contracts", engine.direct_contract_candidates())
    write("sensitivity", engine.sensitivity(None))
    write("explanation", engine.explain(lot.id))
    write("risk_events", engine.risk_events())
    write("fare_outlook", engine.fare_outlook("DFW-ORD"))
    write("track_record", engine.track_record())
    write("replan", engine.replan())
    write("pledges", engine.pledges())
    with tempfile.TemporaryDirectory() as scratch:
        service.UPLOADS = Path(scratch) / "uploads"
        frame = hotel.load()
        bookings = hotel.to_bookings(frame[frame["hotel"] == "Resort Hotel"])
        broken = bookings.head(50).copy()
        broken.loc[broken.index[3], "product_type"] = "car"
        broken.to_parquet(Path(scratch) / "bookings_broken.parquet")
        write(
            "ingest_rejected",
            engine.ingest(str(Path(scratch) / "bookings_broken.parquet"), "bookings", None),
        )
        bookings.to_parquet(Path(scratch) / "bookings.parquet")
        write(
            "ingest", engine.ingest(str(Path(scratch) / "bookings.parquet"), "bookings", "resort")
        )
        write("datasets", engine.datasets())
        write("rebuild", ModelEngine().rebuild("resort"))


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
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, value in fixtures.items():
        write(name, value)
    if "--live" in sys.argv:
        live()


if __name__ == "__main__":
    main()
