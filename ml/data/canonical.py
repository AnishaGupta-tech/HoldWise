"""Validators for the canonical tables, built by parsing contracts/schema.md (single source of truth)."""

import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import pandera.pandas as pa

SCHEMA_MD = Path(__file__).resolve().parents[2] / "contracts" / "schema.md"
HEADER = "| column | type | required | role | meaning |"
ROLES = {"key", "known_at", "feature", "outcome"}

# Nullable pandas dtypes, so optional columns can hold missing values.
DTYPES = {
    "string": "string",
    "int": "Int64",
    "float": "Float64",
    "bool": "boolean",
    "date": "datetime64[ns]",
    "timestamp": "datetime64[ns, UTC]",
}


class Field(NamedTuple):
    name: str
    type: str
    required: bool
    role: str


@cache
def tables(path: Path = SCHEMA_MD) -> dict[str, tuple[Field, ...]]:
    """Parse every `## <table>` section that contains a column table."""
    result: dict[str, tuple[Field, ...]] = {}
    for section in re.split(r"^## ", path.read_text(), flags=re.MULTILINE)[1:]:
        name, _, body = section.partition("\n")
        lines = body.splitlines()
        if HEADER not in lines:
            continue
        fields = []
        for line in lines[lines.index(HEADER) + 2 :]:
            if not line.startswith("|"):
                break
            column, kind, required, role, _ = (cell.strip() for cell in line.strip("|").split("|"))
            if role not in ROLES or required not in {"yes", "no"}:
                raise ValueError(f"{name}.{column}: bad role {role!r} or required {required!r}")
            fields.append(Field(column, kind, required == "yes", role))
        result[name.strip()] = tuple(fields)
    return result


def _column(field: Field) -> pa.Column:
    if field.type.startswith("enum("):
        dtype, checks = "string", pa.Check.isin(field.type[5:-1].split(","))
    else:
        dtype, checks = DTYPES[field.type], None
    return pa.Column(
        dtype, checks, nullable=not field.required, required=field.required, coerce=True
    )


@cache
def schema(table: str) -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {field.name: _column(field) for field in tables()[table]}, strict=True, name=table
    )


def validate(table: str, frame: pd.DataFrame) -> pd.DataFrame:
    """Coerce types and check the frame against the contract. Raises on any violation."""
    return schema(table).validate(frame, lazy=True)


def known_at(table: str) -> str:
    return next(field.name for field in tables()[table] if field.role == "known_at")


def columns_with_role(table: str, role: str) -> tuple[str, ...]:
    return tuple(field.name for field in tables()[table] if field.role == role)


def as_of(table: str, frame: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """Rows known strictly before `origin`, with outcome columns removed. Use for model inputs."""
    known = frame[frame[known_at(table)] < origin]
    return known.drop(columns=list(columns_with_role(table, "outcome")), errors="ignore")


def readiness(table: str, frame: pd.DataFrame) -> dict:
    """Data readiness report for an uploaded table (the Data hub's "cannot recommend" check).

    Returns {"table", "rows", "verdict": "ready" | "cannot recommend", "reasons": [...],
    "missing_required": [...], "missing_optional": [...], "switched_off": [...],
    "unexpected_columns": [...], "errors": [...]} where `switched_off` lists optional columns
    whose features are turned off because they are absent, and `errors` lists validation
    failures (type, allowed values, nulls in required columns).
    """
    fields = tables()[table]
    present = set(frame.columns)
    missing_required = [f.name for f in fields if f.required and f.name not in present]
    missing_optional = [f.name for f in fields if not f.required and f.name not in present]
    known = {f.name for f in fields}
    unexpected = sorted(present - known)
    errors: list[str] = []
    if not missing_required:
        try:
            schema(table).validate(frame[[c for c in frame.columns if c in known]], lazy=True)
        except pa.errors.SchemaErrors as exc:
            cases = exc.failure_cases
            for (column, check), part in cases.groupby(["column", "check"], dropna=False):
                errors.append(f"{column}: {check} ({len(part)} rows)")
    reasons = [f"required column missing: {c}" for c in missing_required]
    reasons += [f"invalid values: {e}" for e in errors]
    if len(frame) == 0:
        reasons.append("no rows")
    return {
        "table": table,
        "rows": len(frame),
        "verdict": "cannot recommend" if reasons else "ready",
        "reasons": reasons,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "switched_off": missing_optional,
        "unexpected_columns": unexpected,
        "errors": errors,
    }
