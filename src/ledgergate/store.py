"""SQLite storage: the ledger (read-only when serving) and the append-only audit log."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .generate import Ledger

LEDGER_SCHEMA = """
CREATE TABLE counterparty(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL);
CREATE TABLE invoice(id INTEGER PRIMARY KEY, counterparty_id INTEGER NOT NULL, number TEXT NOT NULL,
  issued TEXT NOT NULL, due TEXT NOT NULL, amount_cents INTEGER NOT NULL, paid_on TEXT);
CREATE TABLE payment(id INTEGER PRIMARY KEY, counterparty_id INTEGER NOT NULL,
  direction TEXT NOT NULL, paid_at TEXT NOT NULL, amount_cents INTEGER NOT NULL,
  invoice_ref TEXT NOT NULL, account_ref TEXT NOT NULL, memo TEXT NOT NULL);
CREATE TABLE flag(payment_id INTEGER PRIMARY KEY, score REAL, reasons TEXT NOT NULL);
"""

AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
  channel TEXT NOT NULL, role TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL,
  outcome TEXT NOT NULL, record_ids TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""

FIELDS = ("at", "channel", "role", "tool", "args", "outcome", "record_ids")


def data_dir() -> Path:
    return Path(os.environ.get("LEDGERGATE_DATA", "data"))


def write_ledger(
    path: Path, ledger: Ledger, flags: list[tuple[int, float | None, str]], loaded: bool = False
) -> None:
    """Build beside the target and swap in, so a failed write keeps the old ledger."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with closing(sqlite3.connect(tmp)) as db, db:
        db.executescript(LEDGER_SCHEMA)
        db.execute(f"PRAGMA user_version = {int(loaded)}")
        db.executemany("INSERT INTO counterparty VALUES(:id,:name,:kind)", ledger.counterparties)
        db.executemany(
            "INSERT INTO invoice VALUES(:id,:counterparty_id,:number,:issued,:due,:amount_cents,"
            ":paid_on)",
            ledger.invoices,
        )
        db.executemany(
            "INSERT INTO payment VALUES(:id,:counterparty_id,:direction,:paid_at,:amount_cents,"
            ":invoice_ref,:account_ref,:memo)",
            ledger.payments,
        )
        db.executemany("INSERT INTO flag VALUES(?,?,?)", flags)
    os.replace(tmp, path)


def data_source() -> str:
    """'synthetic' for the generated demo ledger, 'loaded' for the operator's CSV files."""
    with closing(open_ledger()) as db:
        return "loaded" if db.execute("PRAGMA user_version").fetchone()[0] else "synthetic"


def open_ledger() -> sqlite3.Connection:
    path = data_dir() / "ledger.db"
    if not path.exists():
        raise RuntimeError(f"no ledger at {path}; run `ledgergate setup` first")
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _open_audit() -> sqlite3.Connection:
    path = data_dir() / "audit.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    # Bytes that are not UTF-8 must show up as a broken entry, not crash verification.
    db.text_factory = lambda raw: raw.decode("utf-8", "replace")
    db.executescript(AUDIT_SCHEMA)
    return db


def _digest(prev: str, values: list[str]) -> str:
    return hashlib.sha256(json.dumps([prev, *values], default=repr).encode()).hexdigest()


def append_audit(
    channel: str, role: str, tool: str, args: str, outcome: str, record_ids: list[str]
) -> None:
    values = [
        datetime.now(UTC).isoformat(timespec="seconds"),
        channel,
        role,
        tool,
        args,
        outcome,
        ",".join(record_ids),
    ]
    with closing(_open_audit()) as db:
        db.execute("BEGIN IMMEDIATE")  # serialises writers so the hash chain cannot fork
        last = db.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else ""
        db.execute(
            "INSERT INTO audit(at,channel,role,tool,args,outcome,record_ids,prev_hash,hash)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            [*values, prev, _digest(prev, values)],
        )
        db.execute("COMMIT")


def read_audit(limit: int) -> list[dict]:
    with closing(_open_audit()) as db:
        rows = db.execute(
            "SELECT id,at,channel,role,tool,args,outcome,record_ids,prev_hash,hash FROM audit"
            " ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]


def check_audit() -> tuple[int, int | None, str]:
    """(entries, id of the first broken one, "id:hash" of the newest).

    On its own this misses a cut-off tail or a fully rebuilt chain: keep the newest "id:hash"
    somewhere else and check it later with :func:`has_checkpoint`.
    """
    prev, count, broken, head = "", 0, None, ""
    with closing(_open_audit()) as db:
        for row in db.execute("SELECT * FROM audit ORDER BY id"):
            count += 1
            # Ids are not hashed, but they are issued 1, 2, 3...: a gap means renumbered or removed.
            if broken is None and (
                row["id"] != count
                or row["prev_hash"] != prev
                or row["hash"] != _digest(prev, [row[f] for f in FIELDS])
            ):
                broken = row["id"]
            prev = row["hash"]
            head = f"{row['id']}:{prev}"
    return count, broken, head


def has_checkpoint(checkpoint: str) -> bool:
    """True if the entry saved earlier as "id:hash" is still there with that hash."""
    number, _, digest = checkpoint.partition(":")
    with closing(_open_audit()) as db:
        row = db.execute("SELECT hash FROM audit WHERE id = ?", (number,)).fetchone()
    return row is not None and row["hash"] == digest
