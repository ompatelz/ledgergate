import pytest

from ledgergate import store
from ledgergate.detect import flag_payments
from ledgergate.generate import generate


@pytest.fixture(scope="session")
def ledger():
    return generate(7, "holdout")


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch, ledger):
    """A fresh flagged ledger and empty audit log per test."""
    monkeypatch.setenv("LEDGERGATE_DATA", str(tmp_path))
    store.write_ledger(tmp_path / "ledger.db", ledger, flag_payments(ledger.payments))
    return tmp_path
