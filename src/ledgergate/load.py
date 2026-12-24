"""Load the operator's own payments and invoices CSV files in place of the synthetic ledger.

All rows are validated before anything is written; a rejected file leaves the old ledger intact.
"""

import csv
import hashlib
import json
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import service, store
from .detect import features, rule_reasons
from .generate import Ledger

PAYMENT_COLUMNS = ("counterparty", "direction", "paid_at", "amount", "invoice_ref", "account_ref")
INVOICE_COLUMNS = ("customer", "number", "issued", "due", "amount", "paid_on")
MAX_ROWS = 200_000


class CsvError(ValueError):
    pass


def _text(row: dict, column: str, limit: int, required: bool = True) -> str:
    value = (row.get(column) or "").strip()
    if required and not value:
        raise ValueError(f"{column} is empty")
    if len(value) > limit:
        raise ValueError(f"{column} is longer than {limit} characters")
    return value


def _name(row: dict, column: str) -> str:
    """The name as shown: odd forms folded, hidden characters and extra spacing removed."""
    spaced = " ".join(unicodedata.normalize("NFKC", _text(row, column, 80)).split())
    name = " ".join(service._clean(spaced).split())
    if not name:
        raise ValueError(f"{column} has no visible characters")
    return name


def _cents(row: dict) -> int:
    value = _text(row, "amount", 20)
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("amount must be a plain number such as 1234.50") from None
    if not amount.is_finite() or not 0 < amount <= 10**12 or amount.as_tuple().exponent < -2:
        raise ValueError("amount must be positive, at most 1e12, with at most 2 decimals")
    return int(amount * 100)


def _day(row: dict, column: str, required: bool = True) -> str | None:
    value = _text(row, column, 10, required)
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError(f"{column} must be YYYY-MM-DD") from None


def _moment(row: dict) -> str:
    value = _text(row, "paid_at", 19)
    if len(value) <= 10:
        return _day(row, "paid_at")
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        when = None
    if when is None or when.tzinfo:
        raise ValueError("paid_at must be YYYY-MM-DD or YYYY-MM-DDTHH:MM, without a time zone")
    return when.isoformat(timespec="minutes")


def _read(path: Path, columns: tuple[str, ...], optional: tuple[str, ...], parse) -> list:
    rows, problems = [], []
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            header = reader.fieldnames or []
            missing = [c for c in columns if c not in header]
            unknown = [c for c in header if c not in columns + optional]
            if missing or unknown or len(set(header)) != len(header):
                raise CsvError(
                    f"{path.name}: header must be {','.join(columns + optional)}"
                    f" (missing: {missing}, unexpected: {unknown})"
                )
            for number, row in enumerate(reader, 1):
                if number > MAX_ROWS:
                    raise CsvError(f"{path.name}: more than {MAX_ROWS} rows")
                try:
                    if None in row:
                        raise ValueError("more values than columns")
                    rows.append(parse(row))
                except ValueError as error:
                    problems.append(f"{path.name} line {reader.line_num}: {error}")
                    if len(problems) == 10:
                        break
    except (csv.Error, UnicodeDecodeError) as error:
        raise CsvError(f"{path.name}: not a valid UTF-8 CSV file ({error})") from None
    if problems:
        raise CsvError("\n".join(problems))
    return rows


def _payment(row: dict) -> dict:
    direction = _text(row, "direction", 3).lower()
    if direction not in ("in", "out"):
        raise ValueError("direction must be in or out")
    return {
        "name": _name(row, "counterparty"),
        "direction": direction,
        "paid_at": _moment(row),
        "amount_cents": _cents(row),
        "invoice_ref": _text(row, "invoice_ref", 100),
        "account_ref": _text(row, "account_ref", 64),
        "memo": _text(row, "memo", 1000, required=False),
    }


def _invoice(row: dict) -> dict:
    return {
        "name": _name(row, "customer"),
        "number": _text(row, "number", 100),
        "issued": _day(row, "issued"),
        "due": _day(row, "due"),
        "amount_cents": _cents(row),
        "paid_on": _day(row, "paid_on", required=False),
    }


def load_csv(payments_csv: Path, invoices_csv: Path | None = None) -> str:
    payments = _read(payments_csv, PAYMENT_COLUMNS, ("memo",), _payment)
    if not payments:
        raise CsvError(f"{payments_csv.name}: no rows")
    invoices = _read(invoices_csv, INVOICE_COLUMNS, (), _invoice) if invoices_csv else []

    parties: dict[tuple[str, str], int] = {}

    names: list[str] = []

    def party(name: str, kind: str) -> int:
        # Case and spacing do not make a new vendor, which would start a clean history.
        key = ("".join(name.split()).casefold(), kind)
        if key not in parties:
            names.append(name)  # shown as first spelled
            parties[key] = len(names)
        return parties[key]

    payments.sort(key=lambda p: p["paid_at"])
    for number, p in enumerate(payments, 1):
        p["id"] = number
        kind = "vendor" if p["direction"] == "out" else "customer"
        p["counterparty_id"] = party(p.pop("name"), kind)
    for number, i in enumerate(invoices, 1):
        i["id"] = number
        i["counterparty_id"] = party(i.pop("name"), "customer")

    # Rules only: the forest is trained on synthetic data and did not beat them, so no score.
    ids, rows = features(payments)
    flags = [
        (i, None, ",".join(hit))
        for i, row in zip(ids, rows, strict=True)
        if (hit := rule_reasons(row))
    ]
    counterparties = [{"id": i, "name": names[i - 1], "kind": k} for (_, k), i in parties.items()]
    summary = {
        "payments": len(payments),
        "invoices": len(invoices),
        "flagged": len(flags),
        "payments_sha256": hashlib.sha256(payments_csv.read_bytes()).hexdigest(),
    }
    ledger = Ledger(counterparties, invoices, payments, {})
    # Logged first: if the audit log cannot be written, the ledger is not replaced.
    store.append_audit("cli", "operator", "load_csv", json.dumps(summary), "ok", [])
    path = store.data_dir() / "ledger.db"
    store.write_ledger(path, ledger, flags, loaded=True)
    return (
        f"loaded {summary['payments']} payments and {summary['invoices']} invoices, "
        f"{summary['flagged']} flagged by the rules -> {path}"
    )
