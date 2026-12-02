"""Cola persistente (SQLite WAL) para store-and-forward."""
from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Row:
    id: int
    topic: str
    payload: str
    qos: int
    attempts: int
    created: float


class Outbox:
    """Cola durable: se escribe antes de publicar y se borra tras el PUBACK."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10.0)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS outbox (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                topic    TEXT NOT NULL,
                payload  TEXT NOT NULL,
                qos      INTEGER NOT NULL DEFAULT 1,
                attempts INTEGER NOT NULL DEFAULT 0,
                created  REAL NOT NULL
            )
            """
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_outbox_id ON outbox(id)")
        self._db.commit()

    def enqueue(self, topic: str, payload: str, qos: int = 1) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO outbox(topic,payload,qos,created) VALUES(?,?,?,?)",
                (topic, payload, qos, time.time()),
            )
            self._db.commit()
            return int(cur.lastrowid)

    def peek(self, limit: int = 50) -> list[Row]:
        with self._lock:
            cur = self._db.execute(
                "SELECT id,topic,payload,qos,attempts,created FROM outbox ORDER BY id LIMIT ?",
                (limit,),
            )
            return [Row(*r) for r in cur.fetchall()]

    def ack(self, row_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM outbox WHERE id=?", (row_id,))
            self._db.commit()

    def nack(self, row_id: int) -> int:
        with self._lock:
            self._db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?", (row_id,))
            self._db.commit()
            cur = self._db.execute("SELECT attempts FROM outbox WHERE id=?", (row_id,))
            r = cur.fetchone()
            return int(r[0]) if r else 0

    def size(self) -> int:
        with self._lock:
            cur = self._db.execute("SELECT COUNT(*) FROM outbox")
            return int(cur.fetchone()[0])

    def purge_older_than(self, seconds: float) -> int:
        cutoff = time.time() - seconds
        with self._lock:
            cur = self._db.execute("DELETE FROM outbox WHERE created < ?", (cutoff,))
            self._db.commit()
            return int(cur.rowcount)

    def checkpoint(self) -> None:
        with self._lock:
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        with self._lock:
            self._db.close()
