from ledgergate.detect import features, rule_reasons
from ledgergate.generate import KINDS, generate


def payment(i, day, cents, ref=None, account="SYNTH-ACCT-1", hour=10):
    return {
        "id": i,
        "counterparty_id": 1,
        "direction": "out",
        "amount_cents": cents,
        "paid_at": f"2025-03-{day:02d}T{hour:02d}:00",
        "invoice_ref": ref or f"INV-{i}",
        "account_ref": account,
    }


def reasons(*history):
    return rule_reasons(features(list(history))[1][-1])


# 2025-03-03 is a Monday.
BASE = [payment(1, 3, 1000), payment(2, 10, 1100), payment(3, 17, 900)]


def test_rules_catch_each_kind():
    assert reasons(*BASE, payment(4, 24, 1050)) == []
    assert reasons(*BASE, payment(4, 19, 900)) == ["duplicate"]
    assert reasons(*BASE, payment(4, 24, 5000, ref="inv 1")) == ["duplicate", "unusual_amount"]
    assert reasons(*BASE, payment(4, 24, 1000, account="SYNTH-ACCT-2")) == ["bank_change"]
    assert reasons(*BASE, payment(4, 22, 1050, hour=22)) == ["unusual_time"]


def test_features_only_look_backwards():
    ledger = generate(1, "train")
    half = ledger.payments[: len(ledger.payments) // 2]
    full = dict(zip(*features(ledger.payments), strict=True))
    for i, row in zip(*features(half), strict=True):
        assert (full[i] == row).all()


def test_generator_is_seeded_and_variants_differ():
    assert generate(5, "train") == generate(5, "train")
    assert generate(5, "train").payments != generate(6, "train").payments
    assert generate(5, "train").payments != generate(5, "holdout").payments
    ledger = generate(5, "holdout")
    assert set(ledger.labels.values()) == set(KINDS)
    assert all(p["account_ref"].startswith("SYNTH-ACCT-") for p in ledger.payments)
