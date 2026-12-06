"""Append-only decision ledger. Each record is chained to the previous one by hash,
so an edited or deleted row is detected."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from app.models import DecisionRecord, DecisionRequest, Ledger, PositionDetail

GENESIS = "0" * 64


def _digest(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


class DecisionLedger:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute(
                "create table if not exists decisions "
                "(sequence integer primary key, body text not null)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, isolation_level="IMMEDIATE", timeout=10)

    def _records(self, db: sqlite3.Connection) -> list[DecisionRecord]:
        rows = db.execute("select body from decisions order by sequence").fetchall()
        return [DecisionRecord.model_validate_json(row[0]) for row in rows]

    def append(
        self, detail: PositionDetail, request: DecisionRequest, actor: str
    ) -> DecisionRecord:
        with closing(self._connect()) as db, db:
            db.execute("begin immediate")
            existing = self._records(db)
            body = {
                **request.model_dump(mode="json"),
                "actor": actor,
                "sequence": len(existing) + 1,
                "position_id": detail.position.id,
                "recorded_at": datetime.now(UTC).isoformat(),
                "snapshot_hash": _digest(detail.model_dump(mode="json")),
                "previous_hash": existing[-1].record_hash if existing else GENESIS,
            }
            draft = DecisionRecord(**body, record_hash="")
            sealed = draft.model_copy(
                update={
                    "record_hash": _digest(draft.model_dump(mode="json", exclude={"record_hash"}))
                }
            )
            db.execute(
                "insert into decisions (sequence, body) values (?, ?)",
                (sealed.sequence, sealed.model_dump_json()),
            )
        return sealed

    def read(self) -> Ledger:
        with closing(self._connect()) as db:
            records = self._records(db)
        previous, intact = GENESIS, True
        for number, record in enumerate(records, start=1):
            expected = _digest(record.model_dump(mode="json", exclude={"record_hash"}))
            if (
                record.sequence != number
                or record.previous_hash != previous
                or record.record_hash != expected
            ):
                intact = False
                break
            previous = record.record_hash
        return Ledger(intact=intact, records=records)
