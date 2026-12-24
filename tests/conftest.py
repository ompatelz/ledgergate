import pytest

from ledgergate import store
from ledgergate.detect import features, rule_reasons
from ledgergate.generate import generate


@pytest.fixture(scope="session")
def ledger():
    return generate(7, "holdout")


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch, ledger):
    """A fresh ledger (rule flags only, so no model training) and empty audit log per test."""
    monkeypatch.setenv("LEDGERGATE_DATA", str(tmp_path))
    ids, rows = features(ledger.payments)
    flags = [
        (i, 0.5, ",".join(r)) for i, row in zip(ids, rows, strict=True) if (r := rule_reasons(row))
    ]
    store.write_ledger(tmp_path / "ledger.db", ledger, flags)
    return tmp_path
