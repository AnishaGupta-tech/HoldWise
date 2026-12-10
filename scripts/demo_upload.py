"""Demo files for the Data hub's upload and rebuild, on the Resort Hotel.

Run: uv run python scripts/demo_upload.py
Writes:
  ml/demo/resort_supplier_terms.csv (committed): ASSUMED contract terms for each Resort Hotel
    room type, a releasable allotment and a guaranteed block valid over the planned weeks.
    Unit cost = the synthetic world's cost share (ml/synth.py ASSUMED["terms"]) x the room
    type's median rate per night over the last 365 days of bookings. Not real supplier terms.
  data/processed/demo/resort_bookings.csv (not committed: derived from the raw hotel dataset):
    the Resort Hotel's bookings as the canonical `bookings` table.
  data/processed/demo/resort_bookings.csv and resort_supplier_terms_inr.csv are in rupees, at
    an ASSUMED fixed rate of INR_PER_EUR, because the app shows money in rupees only.
Upload the two files in data/processed/demo in the Data hub (kinds `bookings` and `supplier_terms`, same dataset id), then
rebuild: the plan then buys contracts on uploaded data instead of "cannot recommend".
"""

from pathlib import Path

import pandas as pd

from ml import synth
from ml.data import canonical, hotel

ROOT = Path(__file__).resolve().parents[1]
TERMS = ROOT / "ml" / "demo" / "resort_supplier_terms.csv"
BOOKINGS = ROOT / "data" / "processed" / "demo" / "resort_bookings.csv"
TERMS_INR = BOOKINGS.with_name("resort_supplier_terms_inr.csv")
INR_PER_EUR = 100.0  # ASSUMED fixed rate for the demo; frontend/src/format.ts uses the same


def in_rupees(table: pd.DataFrame, money: str) -> pd.DataFrame:
    return table.assign(**{money: (table[money] * INR_PER_EUR).round(2), "currency": "INR"})


def supplier_terms(bookings: pd.DataFrame) -> pd.DataFrame:
    """Two ASSUMED contracts per room type with a positive rate, valid after the last booking."""
    as_of = bookings["booked_at"].max().tz_localize(None).normalize() + pd.Timedelta(days=1)
    recent = bookings[bookings["travel_date"] >= as_of - pd.Timedelta(days=365)]
    nights = (recent["nights"].fillna(1) * recent["units"].fillna(1)).clip(lower=1)
    rate = (recent["sell_price"] / nights).groupby(recent["product_key"]).median()
    rows = []
    for product, price in rate.items():
        if not price > 0:
            continue
        for kind in ("releasable_allotment", "guaranteed_block"):
            t = synth.ASSUMED["terms"][kind]
            rows.append(
                {
                    "term_id": f"{product}:{kind}",
                    "quoted_at": as_of - pd.Timedelta(days=1),
                    "supplier_id": "DEMO-SUPPLIER",
                    "product_type": "hotel",
                    "product_key": product,
                    "contract_type": kind,
                    "valid_from": as_of.date(),
                    "valid_to": (as_of + pd.Timedelta(days=180)).date(),
                    "unit_cost": round(t["cost_share"] * float(price), 2),
                    "currency": "EUR",
                    "release_days_before": t["release_days_before"],
                    "refund_pct_after_release": t["refund_after_release"],
                }
            )
    frame = pd.DataFrame(rows)
    frame["release_days_before"] = frame["release_days_before"].astype("Int64")
    return frame


def main() -> None:
    frame = hotel.load()
    bookings = hotel.to_bookings(frame[frame["hotel"] == "Resort Hotel"])
    terms = supplier_terms(bookings)
    assert canonical.readiness("supplier_terms", terms)["verdict"] == "ready"
    TERMS.parent.mkdir(parents=True, exist_ok=True)
    BOOKINGS.parent.mkdir(parents=True, exist_ok=True)
    terms.to_csv(TERMS, index=False)
    in_rupees(bookings, "sell_price").to_csv(BOOKINGS, index=False)
    in_rupees(terms, "unit_cost").to_csv(TERMS_INR, index=False)
    print(f"{len(terms)} terms -> {TERMS_INR}\n{len(bookings)} bookings -> {BOOKINGS}")


if __name__ == "__main__":
    main()
