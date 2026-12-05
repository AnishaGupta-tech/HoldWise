"""Hand-written sample data so screens can be built before the models exist.

Nothing here is a model output or a real TBO figure. Every response is marked `sample`.
"""

from datetime import date, timedelta

from app.models import (
    Instrument,
    OpportunityCell,
    PacePoint,
    Position,
    Product,
    Quantiles,
    Verdict,
)

AS_OF = date(2026, 12, 5)
BUDGET = 5_000_000.0


def _position(
    key,
    product,
    destination,
    name,
    start,
    nights,
    instrument,
    units,
    cost,
    price,
    capital_share,
    profit,
    downside,
    demand,
    release_in,
    reasons,
    missing=(),
) -> Position:
    abstain = bool(missing)
    return Position(
        id=key,
        product=product,
        destination=destination,
        name=name,
        travel_start=start,
        travel_end=start + timedelta(days=nights),
        verdict=Verdict.abstain if abstain else Verdict.recommend,
        instrument=instrument,
        units=units,
        unit_cost=cost,
        sell_price=price,
        capital=round(units * cost * capital_share),
        incremental_profit=profit,
        downside=downside,
        demand=Quantiles(p10=demand[0], p50=demand[1], p90=demand[2]),
        release_by=AS_OF + timedelta(days=release_in) if release_in is not None else None,
        reasons=list(reasons),
        missing_data=list(missing),
    )


POSITIONS: list[Position] = [
    _position(
        "HTL-DXB-01",
        Product.hotel,
        "Dubai",
        "Marina business hotel",
        date(2027, 2, 12),
        7,
        Instrument.releasable_allotment,
        420,
        9800,
        12400,
        0.2,
        610_000,
        240_000,
        (310, 455, 590),
        38,
        [
            "Median demand is above the allotment",
            "Most of the block can be returned by release date",
        ],
    ),
    _position(
        "HTL-BKK-02",
        Product.hotel,
        "Bangkok",
        "Riverside resort",
        date(2027, 1, 22),
        6,
        Instrument.guaranteed_block,
        260,
        6400,
        8700,
        1.0,
        395_000,
        310_000,
        (240, 330, 420),
        None,
        ["Low case still covers most of the block", "Guaranteed rate is below the free sale rate"],
    ),
    _position(
        "AIR-DEL-DXB-03",
        Product.air,
        "Dubai",
        "Delhi to Dubai, group seats",
        date(2027, 2, 11),
        1,
        Instrument.air_series,
        80,
        14200,
        16100,
        0.25,
        96_000,
        118_000,
        (55, 84, 118),
        21,
        ["Deposit limits money at risk", "Thin margin, so exposure is kept small"],
    ),
    _position(
        "HTL-IST-04",
        Product.hotel,
        "Istanbul",
        "Old city boutique",
        date(2027, 4, 2),
        5,
        Instrument.free_sale,
        0,
        7900,
        9600,
        0.0,
        0,
        0,
        (40, 120, 230),
        None,
        [
            "Demand range is too wide to justify committing",
            "Free sale keeps the margin without risk",
        ],
    ),
    _position(
        "HTL-SIN-05",
        Product.hotel,
        "Singapore",
        "Orchard district hotel",
        date(2027, 3, 5),
        4,
        Instrument.releasable_allotment,
        180,
        13500,
        16800,
        0.15,
        285_000,
        130_000,
        (130, 195, 260),
        55,
        ["Supply tightens around the travel week", "Release terms cap the loss"],
    ),
    _position(
        "HTL-BKK-06",
        Product.hotel,
        "Bangkok",
        "Airport transit hotel",
        date(2027, 5, 14),
        3,
        Instrument.free_sale,
        0,
        3200,
        4100,
        0.0,
        0,
        0,
        (0, 0, 0),
        None,
        ["Not enough booking history to forecast this property"],
        ["booking history", "sold-out dates"],
    ),
]


def opportunity_cells(product: Product) -> list[OpportunityCell]:
    base = {"Bangkok": 0.92, "Dubai": 1.08, "Istanbul": 0.71, "Singapore": 0.98}
    shape = (0.82, 0.91, 1.02, 1.17, 1.1, 0.94, 0.86, 0.8)
    shift = 0 if product is Product.hotel else 3
    first = date(2027, 1, 18)
    return [
        OpportunityCell(
            destination=destination,
            week_start=first + timedelta(weeks=week),
            pressure=round(level * shape[(week + index * 2 + shift) % len(shape)], 2),
        )
        for index, (destination, level) in enumerate(base.items())
        for week in range(len(shape))
    ]


def pace(position: Position) -> list[PacePoint]:
    if position.missing_data:
        return []
    days_out = (position.travel_start - AS_OF).days
    final = position.demand
    points = []
    for days in range(120, -1, -10):
        share = (1 - days / 130) ** 1.6
        if days >= days_out:
            points.append(PacePoint(days_before=days, booked=round(final.p50 * share)))
        else:
            now = (1 - days_out / 130) ** 1.6 if days_out < 130 else 0
            progress = (share - now) / max(1 - now, 1e-9)
            anchor = final.p50 * now
            points.append(
                PacePoint(
                    days_before=days,
                    forecast=Quantiles(
                        p10=round(anchor + progress * max(final.p10 - anchor, 0)),
                        p50=round(anchor + progress * (final.p50 - anchor)),
                        p90=round(anchor + progress * (final.p90 - anchor)),
                    ),
                )
            )
    return points
