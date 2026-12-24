"""One regression test per finding from attacking a local instance."""

import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from ledgergate import cli, service, store, web

TOKEN = "test-auditor-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LEDGERGATE_TOKEN_AUDITOR", TOKEN)
    web._requests.clear()
    web._failures.clear()
    return TestClient(web.app)


def test_guessing_tokens_gets_blocked(client):
    bad = {"Authorization": "Bearer wrong-wrong-wrong-wrong"}
    codes = [client.get("/api/me", headers=bad).status_code for _ in range(web.MAX_FAILURES + 1)]
    assert codes == [401] * web.MAX_FAILURES + [429]
    # A correct guess is not revealed once the address is blocked.
    assert client.get("/api/me", headers=AUTH).status_code == 429
    web._failures.clear()
    assert client.get("/api/me", headers=AUTH).status_code == 200


def test_request_flood_is_limited(client, monkeypatch):
    monkeypatch.setattr(web, "MAX_REQUESTS", 3)
    responses = [client.get("/api/me", headers=AUTH) for _ in range(4)]
    assert [r.status_code for r in responses] == [200, 200, 200, 429]
    assert responses[-1].headers["retry-after"] == "60"
    assert "content-security-policy" in responses[-1].headers
    assert client.get("/health").status_code == 200


def test_cross_origin_headers(client):
    headers = client.get("/").headers
    assert headers["cross-origin-resource-policy"] == "same-origin"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert "camera=()" in headers["permissions-policy"]


def test_invisible_characters_cannot_smuggle_text():
    hidden = "a\U000e0101\ufe0f\u3164\u034f\u202e\u200b\U000e0041b"
    assert service._clean(hidden) == "ab"


def test_cut_off_tail_is_caught_by_a_saved_checkpoint(data, monkeypatch, capsys):
    for _ in range(3):
        service.call("viewer", "who_owes_us", {}, "test")
    head = store.check_audit()[2]
    service.call("viewer", "who_owes_us", {}, "test")
    assert store.has_checkpoint(head)  # later entries do not invalidate it
    db = sqlite3.connect(data / "audit.db")
    db.execute("DROP TRIGGER audit_no_delete")
    db.execute("DELETE FROM audit WHERE id > 1")
    db.commit()
    db.close()
    assert store.check_audit()[1] is None  # the chain alone cannot see it
    assert not store.has_checkpoint(head)
    monkeypatch.setattr(sys, "argv", ["ledgergate", "verify-audit", "--expect", head])
    with pytest.raises(SystemExit, match="CHECKPOINT MISSING"):
        cli.main()


def test_renumbered_audit_entry_breaks_the_chain(data):
    for _ in range(3):
        service.call("viewer", "who_owes_us", {}, "test")
    db = sqlite3.connect(data / "audit.db")
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("UPDATE audit SET id = 99 WHERE id = 3")
    db.commit()
    db.close()
    assert store.check_audit()[1] == 99


def test_unreadable_bytes_in_the_log_count_as_broken(data):
    service.call("viewer", "who_owes_us", {}, "test")
    db = sqlite3.connect(data / "audit.db")
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("UPDATE audit SET args = CAST(x'ff' AS TEXT)")
    db.commit()
    db.close()
    assert store.check_audit()[1] == 1
    assert store.read_audit(1)[0]["args"] == "\ufffd"
