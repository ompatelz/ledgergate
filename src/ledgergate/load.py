"""Load the operator's own payments and invoices CSV files in place of the synthetic ledger.

All rows are validated before anything is written; a rejected file leaves the old ledger intact.
"""

import csv
import hashlib
import json
import unicodedata
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import service, store
from .detect import features, rule_reasons
from .generate import Ledger

PAYMENT_COLUMNS = ("counterparty", "direction", "paid_at", "amount", "invoice_ref", "account_ref")
INVOICE_COLUMNS = ("customer", "number", "issued", "due", "amount", "paid_on")
MAX_ROWS = 200_000
# What a payment's id is made from. The memo is a note, not part of what was paid.
IDENTITY = ("counterparty_id", "direction", "paid_at", "amount_cents", "invoice_ref", "account_ref")


# Cyrillic and Greek letters that look like Latin ones, then what each looks like.
# shortcut: not the full Unicode confusables table (nor 0/O, l/1); extend if names need it.
_LOOKALIKES = str.maketrans(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u0501\u04bb"
    "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0423\u0425\u0406\u0408\u0405"
    "\u03b1\u03b9\u03bd\u03bf\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7",
    "aeopcyxijsdhABEKMHOPCTYXIJSaivoABEZHIKMNOPTYX",
)


class CsvError(ValueError):
    pass


def _key(name: str) -> str:
    """What makes two spellings one party: not case, spacing or look-alike letters."""
    squeezed = "".join(name.split())
    folded = squeezed.translate(_LOOKALIKES)
    # A real Cyrillic or Greek name keeps some letter without a Latin twin: leave it alone.
    return (folded if folded.isascii() else squeezed).casefold()


def _stable_id(*parts) -> int:
    """An id from the record's content, so reloading a file does not renumber it (48 bits)."""
    return int(hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:12], 16)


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

    parties: dict[tuple[str, str], dict] = {}

    def party(name: str, kind: str) -> int:
        # A new spelling must not make a new vendor, which would start a clean history.
        key = (_key(name), kind)
        if key not in parties:
            # Shown as first spelled.
            parties[key] = {"id": _stable_id(*key), "name": name, "kind": kind}
        return parties[key]["id"]

    payments.sort(key=lambda p: p["paid_at"])
    seen: Counter = Counter()  # tells identical rows apart
    for p in payments:
        kind = "vendor" if p["direction"] == "out" else "customer"
        p["counterparty_id"] = party(p.pop("name"), kind)
        content = [p[k] for k in IDENTITY]
        seen[tuple(content)] += 1
        p["id"] = _stable_id(*content, seen[tuple(content)])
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
    summary = {
        "payments": len(payments),
        "invoices": len(invoices),
        "flagged": len(flags),
        "payments_sha256": hashlib.sha256(payments_csv.read_bytes()).hexdigest(),
    }
    ledger = Ledger(list(parties.values()), invoices, payments, {})
    # Logged first: if the audit log cannot be written, the ledger is not replaced.
    store.append_audit("cli", "operator", "load_csv", json.dumps(summary), "ok", [])
    path = store.data_dir() / "ledger.db"
    store.write_ledger(path, ledger, flags, loaded=True)
    return (
        f"loaded {summary['payments']} payments and {summary['invoices']} invoices, "
        f"{summary['flagged']} flagged by the rules -> {path}"
    )
