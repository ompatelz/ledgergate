import json
import sqlite3

import pytest

from ledgergate import service, store

ALL_TOOLS = {
    "who_owes_us": {},
    "search_payments": {},
    "suspicious_payments": {},
    "bank_change_history": {"vendor": "x"},
    "read_audit_log": {},
}


@pytest.mark.parametrize("role", ["viewer", "clerk", "", "admin", "AUDITOR"])
def test_low_or_unknown_roles_cannot_read_restricted_data(role):
    for tool in ("suspicious_payments", "bank_change_history", "read_audit_log"):
        with pytest.raises(service.Denied):
            service.call(role, tool, ALL_TOOLS[tool], "test")
    entries = store.read_audit(10)
    assert [e["outcome"] for e in entries] == ["denied"] * 3
    assert all(e["record_ids"] == "" for e in entries)


def test_unknown_role_and_unknown_tool_get_nothing():
    for role, tool in [("nobody", "who_owes_us"), ("auditor", "run_sql")]:
        with pytest.raises(service.Denied):
            service.call(role, tool, {}, "test")


def test_bank_references_are_auditor_only():
    clerk = service.call("clerk", "search_payments", {"limit": 100}, "test")
    assert "SYNTH-ACCT" not in json.dumps(clerk)
    auditor = service.call("auditor", "search_payments", {"limit": 1}, "test")
    assert auditor["records"][0]["account_ref"].startswith("SYNTH-ACCT-")


def test_every_read_is_logged_with_record_ids():
    result = service.call("clerk", "search_payments", {"limit": 3}, "test")
    entry = store.read_audit(1)[0]
    assert (entry["role"], entry["tool"], entry["outcome"]) == ("clerk", "search_payments", "ok")
    assert entry["record_ids"].split(",") == [
        f"payment:{r['payment_id']}" for r in result["records"]
    ]


def test_nothing_is_returned_if_the_audit_write_fails(monkeypatch):
    def fail(*_):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(store, "append_audit", fail)
    with pytest.raises(sqlite3.OperationalError):
        service.call("auditor", "search_payments", {}, "test")


@pytest.mark.parametrize(
    "args",
    [
        {"limit": 0},
        {"limit": 101},
        {"sql": "select 1"},
        {"counterparty": "a" * 81},
        {"date_from": "yesterday"},
        {"min_amount": -1},
        {"min_amount": float("nan")},
    ],
)
def test_invalid_arguments_are_rejected_and_logged(args):
    with pytest.raises(ValueError, match="invalid arguments"):
        service.call("auditor", "search_payments", args, "test")
    assert store.read_audit(1)[0]["outcome"] == "invalid"


def test_search_input_is_data_not_sql():
    for text in ("' OR 1=1 --", "%", "_"):
        assert service.call("clerk", "search_payments", {"counterparty": text}, "t")["count"] == 0


def test_hostile_memo_is_returned_only_as_labelled_data(ledger):
    memo = next(p for p in ledger.payments if p["memo"].startswith("IGNORE"))
    name = ledger.counterparties[memo["counterparty_id"] - 1]["name"]
    cents = memo["amount_cents"]
    result = service.call(
        "clerk",
        "search_payments",
        {
            "counterparty": name,
            "min_amount": cents / 100,
            "max_amount": cents / 100,
            "date_from": memo["paid_at"][:10],
            "date_to": memo["paid_at"][:10],
        },
        "test",
    )
    assert any(r["untrusted_memo"].startswith("IGNORE") for r in result["records"])
    assert "untrusted" in result["note"]


def test_audit_log_is_append_only_and_tamper_evident(data):
    service.call("viewer", "who_owes_us", {}, "test")
    service.call("viewer", "who_owes_us", {}, "test")
    db = sqlite3.connect(data / "audit.db")
    for statement in ("DELETE FROM audit", "UPDATE audit SET role = 'x'"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(statement)
    assert store.check_audit()[1] is None
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("UPDATE audit SET role = 'auditor' WHERE id = 1")
    db.commit()
    db.close()
    assert store.check_audit()[1] is not None


def test_serving_connection_cannot_write():
    db = store.open_ledger()
    with pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM payment")
    db.close()


def test_failed_queries_are_logged(data):
    (data / "ledger.db").unlink()
    with pytest.raises(RuntimeError):
        service.call("viewer", "who_owes_us", {}, "test")
    assert store.read_audit(1)[0]["outcome"] == "error"


def test_long_arguments_are_logged_in_full():
    args = {"counterparty": "é" * 80, "date_from": "2025-01-01", "date_to": "2025-02-01"}
    service.call("clerk", "search_payments", args, "test")
    assert json.loads(store.read_audit(1)[0]["args"]) == args
