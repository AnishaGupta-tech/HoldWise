"""Users, roles and sessions. Passwords are stored as scrypt hashes, tokens as SHA-256 digests."""

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel

SESSION_SECONDS = 12 * 3600
LOCK_SECONDS = 15 * 60
MAX_FAILURES = 5
MIN_PASSWORD = 10


class Role(StrEnum):
    viewer = "viewer"
    buyer = "buyer"
    approver = "approver"


RANK = {Role.viewer: 0, Role.buyer: 1, Role.approver: 2}


class User(BaseModel):
    name: str
    role: Role


class Locked(Exception):
    pass


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class UserStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(self._connect()) as db, db:
            db.executescript(
                """
                create table if not exists users (
                    name text primary key, role text not null, salt blob not null, hash blob not null);
                create table if not exists sessions (
                    digest text primary key, name text not null, expires real not null);
                create table if not exists failures (name text not null, at real not null);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def save(self, name: str, role: Role, password: str) -> None:
        """Create or replace a user. Existing sessions of that user end."""
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"password needs at least {MIN_PASSWORD} characters")
        salt = secrets.token_bytes(16)
        with closing(self._connect()) as db, db:
            db.execute(
                "insert or replace into users values (?, ?, ?, ?)",
                (name, Role(role).value, salt, _hash(password, salt)),
            )
            db.execute("delete from sessions where name = ?", (name,))

    def create(self, name: str, role: Role, password: str) -> None:
        """Add a new user. Never replaces one: a taken name raises ValueError."""
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"password needs at least {MIN_PASSWORD} characters")
        salt = secrets.token_bytes(16)
        try:
            with closing(self._connect()) as db, db:
                db.execute(
                    "insert into users values (?, ?, ?, ?)",
                    (name, Role(role).value, salt, _hash(password, salt)),
                )
        except sqlite3.IntegrityError:
            raise ValueError("That name is already taken") from None

    def login(self, name: str, password: str, source: str = "") -> tuple[str, User] | None:
        """Failures are counted per name and caller, so a stranger cannot lock out a user."""
        key = f"{name}|{source}"
        now = time.time()
        with closing(self._connect()) as db, db:
            db.execute("delete from failures where at < ?", (now - LOCK_SECONDS,))
            count = db.execute("select count(*) from failures where name = ?", (key,)).fetchone()[0]
            if count >= MAX_FAILURES:
                raise Locked
            row = db.execute(
                "select role, salt, hash from users where name = ?", (name,)
            ).fetchone()
            # Hash even for unknown names so that timing does not reveal which names exist.
            candidate = _hash(password, row[1] if row else bytes(16))
            if not row or not hmac.compare_digest(candidate, row[2]):
                db.execute("insert into failures values (?, ?)", (key, now))
                return None
            db.execute("delete from failures where name = ?", (key,))
        return self.issue(name), User(name=name, role=row[0])

    def issue(self, name: str, seconds: int = SESSION_SECONDS) -> str:
        token = secrets.token_urlsafe(32)
        with closing(self._connect()) as db, db:
            if not db.execute("select 1 from users where name = ?", (name,)).fetchone():
                raise ValueError(f"unknown user {name}")
            db.execute("delete from sessions where expires < ?", (time.time(),))
            db.execute(
                "insert into sessions values (?, ?, ?)",
                (_digest(token), name, time.time() + seconds),
            )
        return token

    def resolve(self, token: str) -> User | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "select u.name, u.role from sessions s join users u on u.name = s.name "
                "where s.digest = ? and s.expires > ?",
                (_digest(token), time.time()),
            ).fetchone()
        return User(name=row[0], role=row[1]) if row else None

    def revoke(self, token: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("delete from sessions where digest = ?", (_digest(token),))
