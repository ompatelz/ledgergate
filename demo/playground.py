"""Glue for demo/playground.html: the page's buttons to the real package, run by Pyodide.

No policy lives here. Validation and flags are ``load.load_csv``, access and logging are
``service.call``, the chain check is ``store.check_audit``. This file only moves data between them
and plays the attacker for the two tamper buttons.
"""

import csv
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from statistics import median

from ledgergate import load, service, store

COLUMNS = (*load.PAYMENT_COLUMNS, "memo")


def _query(sql: str, *args) -> list:
    with closing(store.open_ledger()) as db:
        return db.execute(sql, args).fetchall()


def start() -> dict:
    """A regular vendor from the synthetic ledger, to prefill the form and build examples from."""
    vendor = _query(
        """SELECT c.id, c.name FROM counterparty c JOIN payment p ON p.counterparty_id = c.id
           WHERE c.kind = 'vendor' GROUP BY c.id ORDER BY COUNT(*) DESC, c.id LIMIT 1"""
    )[0]
    paid = _query("SELECT * FROM payment WHERE counterparty_id = ? ORDER BY paid_at", vendor["id"])
    day = date.fromisoformat(_query("SELECT MAX(paid_at) FROM payment")[0][0][:10])
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    names = _query("SELECT name FROM counterparty WHERE kind = 'vendor' ORDER BY name")
    return {
        "vendors": [r["name"] for r in names],
        "vendor": vendor["name"],
        "history": len(paid),
        "typical": round(median(p["amount_cents"] for p in paid) / 100, 2),
        "account": paid[-1]["account_ref"],
        "last_invoice": paid[-1]["invoice_ref"],
        "last_amount": paid[-1]["amount_cents"] / 100,
        "date": day.isoformat(),
        "hour": int(median(datetime.fromisoformat(p["paid_at"]).hour for p in paid)),
    }


def _load_with(payment: dict) -> None:
    """Write the ledger's payments plus this one to CSV and load it with the real loader."""
    rows = _query(
        """SELECT c.name AS counterparty, p.* FROM payment p
           JOIN counterparty c ON c.id = p.counterparty_id ORDER BY p.id"""
    )
    path = store.data_dir() / "payments.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        out = csv.DictWriter(handle, COLUMNS)
        out.writeheader()
        for r in rows:
            cents = r["amount_cents"]
            row = {k: r[k] for k in COLUMNS if k != "amount"}
            out.writerow({**row, "amount": f"{cents // 100}.{cents % 100:02d}"})
        out.writerow(payment)
    load.load_csv(path)


def _ask(role: str, tool: str, args: dict, payment_id: int) -> dict:
    try:
        records = service.call(role, tool, args, "browser")["records"]
    except (service.Denied, ValueError) as error:
        return {"tool": tool, "allowed": False, "why": str(error)}
    mine = next((r for r in records if r["payment_id"] == payment_id), None)
    return {"tool": tool, "allowed": True, "record": mine}


def submit(fields: dict) -> dict:
    role = str(fields.get("role", ""))
    payment = {k: str(fields.get(k, "")) for k in COLUMNS}
    payment["direction"] = "out"
    try:
        _load_with(payment)
    except load.CsvError as error:
        # The message names a line of the temporary file; the reason is what matters here.
        return {"accepted": False, "why": str(error).split(": ", 1)[-1], **audit()}
    # Ids come from content, so work ours out as the loader did: the last of any identical rows.
    mine = load._payment(payment)
    mine["counterparty_id"] = load._stable_id(load._key(mine.pop("name")), "vendor")
    content = [mine[k] for k in load.IDENTITY]
    where = " AND ".join(f"{k} = ?" for k in load.IDENTITY)
    copies = _query(f"SELECT COUNT(*) FROM payment WHERE {where}", *content)[0][0]
    paid_at = mine["paid_at"]
    new = _query(
        """SELECT p.*, c.name, f.reasons FROM payment p
           JOIN counterparty c ON c.id = p.counterparty_id
           LEFT JOIN flag f ON f.payment_id = p.id
           WHERE p.id = ?""",
        load._stable_id(*content, copies),
    )[0]
    amount = new["amount_cents"] / 100
    search = {
        "counterparty": new["name"],
        "min_amount": amount,
        "max_amount": amount,
        "date_from": paid_at[:10],
        "date_to": paid_at[:10],
        "limit": 100,
    }
    prior = _query(
        """SELECT COUNT(*) FROM payment WHERE counterparty_id = ? AND direction = 'out'
           AND paid_at <= ? AND id != ?""",
        new["counterparty_id"],
        paid_at,
        new["id"],
    )[0][0]
    return {
        "accepted": True,
        "role": role,
        "payment_id": new["id"],
        "vendor": new["name"],
        "prior": prior,
        "reasons": new["reasons"].split(",") if new["reasons"] else [],
        "gate": [
            _ask(role, "search_payments", search, new["id"]),
            _ask(role, "suspicious_payments", {"limit": 100}, new["id"]),
        ],
        **audit(),
    }


def audit() -> dict:
    """The newest entries, read directly by the page (through the gate only auditors may)."""
    return {"entries": store.read_audit(8), "head": store.check_audit()[2]}


def verify(saved_head: str) -> dict:
    count, broken, head = store.check_audit()
    return {
        "entries": count,
        "broken": broken,
        "head": head,
        "saved_head_present": not saved_head or store.has_checkpoint(saved_head),
    }


def tamper(kind: str) -> dict:
    """Attack the log as someone with access to the file would. ``kind``: "edit" or "delete"."""
    if not store.read_audit(1):
        return {"done": "Nothing to attack yet: submit a payment first.", **audit()}
    target = "(SELECT MAX(id) FROM audit)"
    if kind == "edit":
        denied = "(SELECT MAX(id) FROM audit WHERE outcome = 'denied')"
        target = f"coalesce({denied}, {target})"
        sql = f"UPDATE audit SET role = 'auditor', outcome = 'edited' WHERE id = {target}"
        trigger = "audit_no_update"
    else:
        sql = f"DELETE FROM audit WHERE id = {target}"
        trigger = "audit_no_delete"
    with closing(sqlite3.connect(store.data_dir() / "audit.db")) as db, db:
        number = db.execute(f"SELECT {target}").fetchone()[0]
        try:
            db.execute(sql)
            refusal = "nothing"
        except sqlite3.DatabaseError as error:
            refusal = str(error)
            db.execute(f"DROP TRIGGER {trigger}")
            db.execute(sql)
    verb = "Rewrote" if kind == "edit" else "Deleted"
    return {
        "done": f"SQLite first refused ({refusal}). The trigger was then dropped, as anyone who "
        f"can write the file could. {verb} entry #{number}. Now press Verify.",
        **audit(),
    }


def reset() -> None:
    (store.data_dir() / "audit.db").unlink(missing_ok=True)
