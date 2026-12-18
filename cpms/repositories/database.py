"""SQLite connection, transactions and the base class of the repositories."""
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from .interfaces import IUnitOfWork

_SCHEMA = Path(__file__).with_name("schema.sql")


class Database(IUnitOfWork):
    """One shared connection, protected by a lock.

    Gates work in parallel, so "is there a free space?" and "take the space"
    must happen as one step. Holding the lock for a whole transaction does that.
    """

    def __init__(self, path: str | Path) -> None:
        self._lock = threading.RLock()
        self._depth = 0
        self._connection = sqlite3.connect(
            path, timeout=10, isolation_level=None, check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(_SCHEMA.read_text(encoding="utf-8"))

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Commit on success, roll back on any error. Nested calls join the outer one."""
        with self._lock:
            if self._depth == 0:
                self._connection.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                if self._depth == 1:
                    self._connection.execute("ROLLBACK")
                raise
            else:
                if self._depth == 1:
                    self._connection.execute("COMMIT")
            finally:
                self._depth -= 1

    def execute(self, sql: str, parameters: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, parameters).fetchall()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


class SqliteRepository:
    """Shared plumbing: subclasses name their table and map rows to objects."""

    table: str
    key: str
    source: str | None = None  # view to read from, if it is not the table itself

    def __init__(self, database: Database) -> None:
        self._database = database

    def _select(self, clause: str = "", *parameters: Any) -> list[sqlite3.Row]:
        """Rows of the table. `clause` is constant SQL; values go in `parameters`."""
        return self._database.execute(
            f"SELECT * FROM {self.source or self.table} {clause}", tuple(map(_to_sql, parameters))
        )

    def _upsert(self, **values: Any) -> None:
        """Insert the row, or update it if its key already exists."""
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        updates = ", ".join(f"{name} = excluded.{name}" for name in values)
        self._database.execute(
            f"INSERT INTO {self.table} ({columns}) VALUES ({marks}) "
            f"ON CONFLICT ({self.key}) DO UPDATE SET {updates}",
            tuple(map(_to_sql, values.values())),
        )


def _to_sql(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        # A fixed width keeps text comparison equal to chronological order.
        return value.isoformat(timespec="microseconds")
    if isinstance(value, date):
        return value.isoformat()
    return value


def to_date(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def to_datetime(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None
