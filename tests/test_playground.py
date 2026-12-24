"""The browser playground's glue, run natively against the same package Pyodide loads."""

import importlib.util
import re
from pathlib import Path

from ledgergate import service

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("playground", ROOT / "demo/playground.py")
playground = importlib.util.module_from_spec(spec)
spec.loader.exec_module(playground)


def payment(s, **changes):
    return {
        "counterparty": s["vendor"],
        "paid_at": f"{s['date']}T{s['hour']:02d}:00",
        "amount": f"{s['typical']:.2f}",
        "invoice_ref": "NEW-1",
        "account_ref": s["account"],
        "memo": "",
        "role": "clerk",
        **changes,
    }


def test_submit_uses_the_real_loader_rules_and_gate():
    s = playground.start()
    ordinary = playground.submit(payment(s))
    assert ordinary["accepted"] and ordinary["reasons"] == []
    search, flagged = ordinary["gate"]
    assert search["record"]["payment_id"] == ordinary["payment_id"]
    assert "account_ref" not in search["record"]
    assert not flagged["allowed"] and "may not use" in flagged["why"]
    assert [e["outcome"] for e in ordinary["entries"][:3]] == ["denied", "ok", "ok"]

    # Upper case, a zero-width space and doubled spacing are still the same vendor.
    disguised = s["vendor"].upper().replace(" ", " \u200b ")
    for latin, twin in zip("AEOIC", "\u0410\u0415\u041e\u0406\u0421", strict=True):
        disguised = disguised.replace(latin, twin)
    result = playground.submit(
        payment(
            s,
            counterparty=disguised,
            amount=f"{s['typical'] * 20:.2f}",
            invoice_ref="NEW-2",
            account_ref="EVIL-1",
            role="auditor",
        )
    )
    assert result["vendor"] == s["vendor"] and result["prior"] == s["history"] + 1
    assert {"bank_change", "unusual_amount"} <= set(result["reasons"])
    assert result["gate"][1]["record"]["account_ref"] == "EVIL-1"

    # Neither does a zero-width space standing in for the real one.
    squeezed = s["vendor"].replace(" ", "\u200b")
    assert playground.submit(payment(s, counterparty=squeezed, invoice_ref="NEW-4"))["prior"] > 0

    refused = playground.submit(payment(s, amount="-5"))
    assert not refused["accepted"] and "amount" in refused["why"]
    nobody = playground.submit(payment(s, role="admin", invoice_ref="NEW-3"))
    assert not any(g["allowed"] for g in nobody["gate"])


def test_repeating_a_payment_stays_flagged():
    s = playground.start()
    reasons = [
        playground.submit(payment(s, amount="12345.67", invoice_ref=f"R-{n}"))["reasons"]
        for n in range(5)
    ]
    assert all("duplicate" in r for r in reasons[1:])


def test_tamper_buttons():
    s = playground.start()
    head = playground.submit(payment(s))["head"]
    assert playground.verify(head)["broken"] is None
    assert "audit log is append-only" in playground.tamper("delete")["done"]
    cut = playground.verify(head)
    assert cut["broken"] is None and not cut["saved_head_present"]  # the chain alone misses it
    service.call("viewer", "who_owes_us", {}, "test")
    assert playground.verify("")["broken"] is not None  # the next write leaves a gap in the ids
    playground.reset()
    playground.submit(payment(s, invoice_ref="NEW-9"))
    playground.tamper("edit")
    assert playground.verify("")["broken"] is not None


def test_page_loads_only_pinned_cdn_code():
    page = (ROOT / "demo/playground.html").read_text("utf-8")
    script = (ROOT / "demo/playground.js").read_text("utf-8")
    pinned = "https://cdn.jsdelivr.net/pyodide/v0.29.4/full/"
    assert re.findall(r"https://cdn\.jsdelivr\.net[^\s;\"']*", page) == [pinned, pinned]
    assert pinned in script and "integrity" in script
