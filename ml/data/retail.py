"""FreshRetailNet-50K (CC BY 4.0): real daily sales with hourly stock-out labels.

Used only to test sold-out correction: days with no stock-out hour are fully observed, so their
sales can be capped artificially and the true value is known.
"""

from pathlib import Path

import duckdb
import pandas as pd

RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "freshretail"


def load_daily(split: str = "train", series: int | None = None) -> pd.DataFrame:
    """One row per store-product-day: sales, stock-out hours (6:00-22:00), discount, holiday.

    `series` keeps only the first n store-product series (by id) to bound memory.
    """
    path = RAW / f"{split}.parquet"
    keep = ""
    if series is not None:
        keep = f"""where (store_id, product_id) in (
            select distinct store_id, product_id from '{path}'
            order by store_id, product_id limit {int(series)})"""
    query = f"""
        select store_id, product_id, first_category_id, dt::date as date, sale_amount,
               stock_hour6_22_cnt as stockout_hours, discount, holiday_flag, activity_flag
        from '{path}' {keep}
    """
    frame = duckdb.sql(query).df()
    frame["date"] = pd.to_datetime(frame["date"])
    return frame
