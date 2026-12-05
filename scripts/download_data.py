"""Download public datasets, verify checksums, record them in data/manifest.lock.json."""

import hashlib
import json
import shutil
import ssl
import sys
import urllib.request
import zipfile
from pathlib import Path

import certifi

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LOCK = ROOT / "data" / "manifest.lock.json"
DGCA_COMMIT = "48d20c281f16ba9ce12319dbccc8d592e6299211"
DGCA = f"https://raw.githubusercontent.com/Vonter/india-aviation-traffic/{DGCA_COMMIT}/aggregated"
KAGGLE = "https://www.kaggle.com/api/v1/datasets/download"

FRN_COMMIT = "c374e85975c82816c495acfa904cc55ab14a47d3"
FRN = f"https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K/resolve/{FRN_COMMIT}/data"
AIRBNB = "https://data.insideairbnb.com"
AIRBNB_CITIES = {
    "bangkok": "thailand/central-thailand/bangkok/2026-09-22",
    "singapore": "singapore/sg/singapore/2026-09-23",
    "istanbul": "turkey/marmara/istanbul/2026-09-25",
}

SOURCES = {
    "hotel_bookings": {"url": f"{KAGGLE}/jessemostipak/hotel-booking-demand", "file": "data.zip"},
    "india_fares": {"url": f"{KAGGLE}/shubhambathwal/flight-price-prediction", "file": "data.zip"},
    "dgca_domestic_city": {"url": f"{DGCA}/domestic/city.csv", "file": "city.csv"},
    "dgca_international_city": {"url": f"{DGCA}/international/city.csv", "file": "city.csv"},
    "us_fares_2026": {
        "url": f"{KAGGLE}/pooyanayebi/airfare-time-machine-us-flight-prices",
        "file": "data.zip",
    },
    "freshretail_train": {
        "url": f"{FRN}/train.parquet",
        "folder": "freshretail",
        "file": "train.parquet",
    },
    "freshretail_eval": {
        "url": f"{FRN}/eval.parquet",
        "folder": "freshretail",
        "file": "eval.parquet",
    },
}
# Weather near the two Portuguese hotels. Locations follow the dataset documentation and are
# not yet verified against the article (docs/SOURCES.md, D8). Used for exploration only.
OPEN_METEO = (
    "https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
    "&start_date=2015-06-01&end_date=2017-09-30"
    "&daily=temperature_2m_mean,precipitation_sum&timezone=Europe%2FLisbon&format=csv"
)
WEATHER_SITES = {"lisbon": (38.72, -9.14), "faro": (37.02, -7.93)}
SOURCES.update(
    {
        f"weather_{site}": {
            "url": OPEN_METEO.format(lat=lat, lon=lon),
            "folder": "weather",
            "file": f"{site}.csv",
        }
        for site, (lat, lon) in WEATHER_SITES.items()
    }
)
# Full Expedia one-way fares, searches Apr-Oct 2022 (docs/SOURCES.md, D4). The 31 GB CSV inside the
# 5.9 GB zip is converted once to Parquet and then removed; the zip stays as the locked source.
SOURCES["expedia_flights"] = {
    "url": f"{KAGGLE}/dilwong/flightprices",
    "file": "data.zip",
    "parquet": "itineraries.parquet",
}
SOURCES["ecb_fx"] = {
    "url": "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip",
    "file": "data.zip",
}
SOURCES.update(
    {
        f"airbnb_{city}_{table}": {
            "url": f"{AIRBNB}/{path}/data/{table}.csv.gz",
            "folder": f"airbnb_{city}",
            "file": f"{table}.csv.gz",
        }
        for city, path in AIRBNB_CITIES.items()
        for table in ("calendar", "listings")
    }
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "dataset-fetcher"})
    partial = target.with_suffix(target.suffix + ".part")
    context = ssl.create_default_context(cafile=certifi.where())  # system store lacks some CAs
    with (
        urllib.request.urlopen(request, timeout=300, context=context) as response,
        partial.open("wb") as out,
    ):
        while chunk := response.read(1 << 20):
            out.write(chunk)
    partial.rename(target)


def extract_tables(archive: Path, folder: Path) -> None:
    """Extract only flat CSV and Parquet members, so an archive cannot write outside its folder."""
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            name = Path(member.filename).name
            if member.is_dir() or not name.lower().endswith((".csv", ".parquet")):
                continue
            with bundle.open(member) as source, (folder / name).open("wb") as out:
                shutil.copyfileobj(source, out)


def csv_to_parquet(folder: Path, out: Path) -> None:
    """Convert the single extracted CSV to Parquet, then delete the CSV (rebuildable from the zip)."""
    import duckdb

    (csv,) = folder.glob("*.csv")
    partial = out.with_suffix(".part")
    duckdb.sql(
        f"copy (select * from read_csv('{csv}', header=true)) to '{partial}' "
        "(format parquet, compression zstd)"
    )
    partial.rename(out)
    csv.unlink()


def main() -> int:
    locked = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    for key, source in SOURCES.items():
        folder = RAW / source.get("folder", key)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / source["file"]
        if not target.exists():
            print(f"downloading {key}")
            fetch(source["url"], target)
        digest = sha256(target)
        if key in locked and locked[key]["sha256"] != digest:
            print(f"checksum mismatch for {key}: file changed since it was locked", file=sys.stderr)
            return 1
        if "parquet" in source:
            if not (folder / source["parquet"]).exists():
                extract_tables(target, folder)
                csv_to_parquet(folder, folder / source["parquet"])
        elif target.suffix == ".zip":
            extract_tables(target, folder)
        locked[key] = {"url": source["url"], "sha256": digest, "bytes": target.stat().st_size}
        print(f"ok {key} {target.stat().st_size} bytes")
    LOCK.write_text(json.dumps(locked, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
