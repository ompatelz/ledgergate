import json
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ledgergate import service, store, web
from ledgergate.load import CsvError, load_csv

PAYMENTS = """counterparty,direction,paid_at,amount,invoice_ref,account_ref,memo
Acme,out,2025-03-03,100.00,A-1,acct-1,
Acme,out,2025-03-10,110,A-2,acct-1,hello
Acme,out,2025-03-17,90.5,A-3,acct-1,
Acme,out,2025-03-24,105.00,A-4,acct-2,
Globex,in,2025-03-04T09:30,250.00,S-1,acct-9,
"""
INVOICES = """customer,number,issued,due,amount,paid_on
Globex,S-1,2025-02-01,2025-03-03,250.00,2025-03-04
Globex,S-2,2025-02-10,2025-03-12,75.25,
"""


def write(directory, name, text):
    path = directory / name
    path.write_text(text, encoding="utf-8-sig")
    return path


def test_loaded_csv_replaces_the_demo_ledger_and_stays_read_only(data):
    assert store.data_source() == "synthetic"
    load_csv(write(data, "p.csv", PAYMENTS), write(data, "i.csv", INVOICES))
    assert store.data_source() == "loaded"
    assert TestClient(web.app).get("/health").json()["data"] == "loaded"
    owed = service.call("viewer", "who_owes_us", {}, "test")["records"]
    assert [(r["customer"], r["amount_outstanding"]) for r in owed] == [("Globex", 75.25)]
    flagged = service.call("auditor", "suspicious_payments", {}, "test")["records"]
    # Date-only payments are not "unusual time", and no synthetic-trained score is attached.
    assert [(r["invoice_ref"], r["reasons"], r["score"]) for r in flagged] == [
        ("A-4", ["bank_change"], None)
    ]
    assert service.call("auditor", "suspicious_payments", {"min_score": 0.5}, "t")["count"] == 0
    db = store.open_ledger()
    with pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM payment")
    db.close()
    logged = [e for e in store.read_audit(20) if e["tool"] == "load_csv"]
    assert json.loads(logged[0]["args"])["payments"] == 5


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("100.00", "-5", "line 2: amount"),
        ("100.00", "1.005", "line 2: amount"),
        ("100.00", "NaN", "line 2: amount"),
        ("100.00", '"1,000"', "line 2: amount"),
        ("2025-03-03,", "03/03/2025,", "line 2: paid_at"),
        ("2025-03-04T09:30", "2025-03-04T09:30+02", "line 6: paid_at"),
        (",out,", ",sideways,", "line 2: direction"),
        ("Acme,", ",", "line 2: counterparty"),
        ("account_ref", "iban", "header must be"),
        ("A-1,acct-1,", "A-1,acct-1,,extra", "more values"),
    ],
)
def test_bad_csv_is_rejected_and_the_old_ledger_survives(data, old, new, message):
    before = (data / "ledger.db").read_bytes()
    with pytest.raises(CsvError, match=message):
        load_csv(write(data, "p.csv", PAYMENTS.replace(old, new, 1)))
    assert (data / "ledger.db").read_bytes() == before


def test_loaded_account_refs_are_cleaned(data):
    load_csv(write(data, "p.csv", PAYMENTS.replace("acct-2", "acct\u202e-2")))
    history = service.call("auditor", "bank_change_history", {"vendor": "acme"}, "test")
    assert [r["account_ref"] for r in history["records"]] == ["acct-1", "acct-2"]


def test_readme_csv_examples_load(data):
    readme = (Path(__file__).parents[1] / "README.md").read_text("utf-8")
    payments, invoices = re.findall(r"```csv\n(.*?)```", readme, re.S)
    load_csv(write(data, "p.csv", payments), write(data, "i.csv", invoices))
    assert service.call("viewer", "who_owes_us", {}, "t")["records"][0]["amount_outstanding"] == 950


def test_reloading_keeps_record_ids(data):
    def ids(text):
        load_csv(write(data, "p.csv", text))
        records = service.call("auditor", "search_payments", {"limit": 100}, "t")["records"]
        return {(r["invoice_ref"], r["payment_id"]) for r in records}

    before = ids(PAYMENTS)
    # An earlier row added and a memo edited: every old record keeps its id.
    after = ids(PAYMENTS.replace(",hello", ",changed") + "Initech,out,2025-01-01,5,I-1,a,\n")
    assert before < after and len(after) == len(before) + 1
    # Identical rows are still two records.
    assert len(ids(PAYMENTS + "Acme,out,2025-03-03,100.00,A-1,acct-1,\n")) == len(before) + 1


@pytest.mark.parametrize("disguised", ["\u0410cme", "Acm\u0435", "\u0391CM\u0395"])
def test_lookalike_letters_are_the_same_vendor(data, disguised):
    load_csv(write(data, "p.csv", PAYMENTS + f"{disguised},out,2025-03-31,100,A-5,evil,\n"))
    history = service.call("auditor", "bank_change_history", {"vendor": "Acme"}, "t")["records"]
    assert [r["account_ref"] for r in history] == ["acct-1", "acct-2", "evil"]


def test_genuine_non_latin_names_are_not_folded(data):
    # Cyrillic with letters that have no Latin twin stays itself.
    rows = "\u043c\u0438\u0440,out,2025-03-31,100,M-1,a,\nMup,out,2025-03-31,100,M-2,b,\n"
    load_csv(write(data, "p.csv", PAYMENTS + rows))
    found = service.call("clerk", "search_payments", {"limit": 100}, "t")["records"]
    assert {"\u043c\u0438\u0440", "Mup"} <= {r["counterparty"] for r in found}
