"""Database adapters: one small interface over SQLite and PostgreSQL (ADR 0015).

`SqlStorage` (storage.py) writes its SQL once, with `?` placeholders. An adapter runs it:
`SqliteDatabase` on the standard library, `PostgresDatabase` on psycopg 3 with a connection
pool. Everything here is blocking; storage calls it from worker threads.
"""

from __future__ import annotations

import sqlite3
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import unquote, urlsplit

Row = dict[str, Any]
SQLITE = "sqlite"
POSTGRESQL = "postgresql"
# How long to wait for the first PostgreSQL connection before giving up (seconds).
CONNECT_TIMEOUT_S = 15.0


class DatabaseUnavailableError(RuntimeError):
    """The database can't be reached or its driver isn't installed. The message is safe to show."""


@dataclass
class Result:
    rows: list[Row]
    # Rows changed by an INSERT, UPDATE or DELETE.
    rowcount: int


class Transaction(ABC):
    """One transaction. `execute` takes `?` placeholders on every backend."""

    @abstractmethod
    def execute(self, sql: str, params: Sequence[Any] = ()) -> Result: ...

    @abstractmethod
    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        """Run one INSERT or UPDATE once for each row of parameters."""


class Database(ABC):
    dialect: str
    # Raised when a unique or primary key is violated.
    integrity_error: type[Exception]

    @abstractmethod
    def transaction(self) -> AbstractContextManager[Transaction]:
        """Commits when the block ends, rolls back when it raises."""

    @abstractmethod
    def close(self) -> None: ...

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Result:
        """Run one statement in its own transaction."""
        with self.transaction() as tx:
            return tx.execute(sql, params)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        """Run one statement in its own transaction and return its rows."""
        return self.execute(sql, params).rows


def upsert(
    table: str, values: Mapping[str, Any], key: Sequence[str], keep: Sequence[str] = ()
) -> tuple[str, tuple[Any, ...]]:
    """INSERT that replaces the row with the same key. Both backends take this form."""
    columns = list(values)
    marks = ", ".join("?" for _ in columns)
    # `keep` columns are written for a new row and left alone on an existing one.
    fixed = {*key, *keep}
    updates = ", ".join(f"{name} = excluded.{name}" for name in columns if name not in fixed)
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})"
        f" ON CONFLICT ({', '.join(key)}) DO UPDATE SET {updates}"
    )
    return sql, tuple(values.values())


# -- SQLite ------------------------------------------------------------------


class _SqliteTransaction(Transaction):
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Result:
        cursor = self._conn.execute(sql, tuple(params))
        return Result([dict(row) for row in cursor.fetchall()], cursor.rowcount)

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        self._conn.executemany(sql, [tuple(row) for row in rows])


class SqliteDatabase(Database):
    """One connection shared by all threads, one transaction at a time (SQLite has one writer)."""

    dialect = SQLITE
    integrity_error = sqlite3.IntegrityError

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.Lock()

    @contextmanager
    def transaction(self) -> Iterator[Transaction]:
        with self.lock:
            try:
                yield _SqliteTransaction(self.connection)
            except BaseException:
                self.connection.rollback()
                raise
            self.connection.commit()

    def close(self) -> None:
        with self.lock:
            self.connection.close()


# -- PostgreSQL ---------------------------------------------------------------


def translate_placeholders(sql: str) -> str:
    """`?` -> `%s` for psycopg, and a literal `%` -> `%%`. Quoted text is left alone."""
    out: list[str] = []
    quoted = False
    for char in sql:
        if char == "'":
            quoted = not quoted
            out.append(char)
        elif quoted:
            out.append("%%" if char == "%" else char)
        elif char == "?":
            out.append("%s")
        elif char == "%":
            out.append("%%")
        else:
            out.append(char)
    return "".join(out)


class _PostgresTransaction(Transaction):
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Result:
        cursor = self._conn.execute(translate_placeholders(sql), tuple(params))
        rows = [dict(row) for row in cursor.fetchall()] if cursor.description else []
        return Result(rows, cursor.rowcount)

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        with self._conn.cursor() as cursor:
            cursor.executemany(translate_placeholders(sql), [tuple(row) for row in rows])


class PostgresDatabase(Database):
    """A pool of connections: independent requests run at the same time."""

    dialect = POSTGRESQL

    def __init__(self, url: str, *, min_size: int = 1, max_size: int = 10) -> None:
        psycopg = require_psycopg()
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        self.integrity_error = psycopg.errors.IntegrityError
        self._pool = ConnectionPool(
            url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
            open=False,
        )
        try:
            self._pool.open(wait=True, timeout=CONNECT_TIMEOUT_S)
        except Exception as error:
            self._pool.close()
            # psycopg messages can repeat the connection string; show only the reason.
            raise DatabaseUnavailableError(describe_connection_error(error, url)) from None

    @contextmanager
    def transaction(self) -> Iterator[Transaction]:
        with self._pool.connection() as conn:
            yield _PostgresTransaction(conn)

    def close(self) -> None:
        self._pool.close()


def require_psycopg() -> ModuleType:
    """The psycopg module, or an error that says how to install it."""
    try:
        import psycopg

        # The pool is a separate package; check it here, not at the first query.
        import psycopg_pool  # noqa: F401
    except ImportError as error:
        raise DatabaseUnavailableError(
            "PostgreSQL support needs the psycopg package. "
            'Install it with: pip install "psycopg[binary,pool]>=3.2,<4"'
        ) from error
    return psycopg


def scrub_password(text: str, url: str) -> str:
    """`text` with the password from `url` (as written and percent-decoded) replaced."""
    password = urlsplit(url).password
    for secret in {password, unquote(password or "")}:
        if secret:
            text = text.replace(secret, "***")
    return text


def describe_connection_error(error: BaseException, url: str) -> str:
    """A reason for a failed connection that never includes the password."""
    text = " ".join(str(error).split())
    # Pool timeouts carry no detail; the last connection error is in the cause.
    cause = error.__cause__ or error.__context__
    if not text and cause is not None:
        text = " ".join(str(cause).split())
    reason = scrub_password(text or type(error).__name__, url)
    return f"Could not connect to the PostgreSQL database: {reason}"
