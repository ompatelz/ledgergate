import asyncio
import os
import sys

import pytest
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from ledgergate import store
from ledgergate.mcp_server import build
from ledgergate.web import app

TOKENS = {role: f"test-{role}-token-0123456789" for role in ("viewer", "clerk", "auditor")}


@pytest.fixture
def web(monkeypatch):
    for role, token in TOKENS.items():
        monkeypatch.setenv(f"LEDGERGATE_TOKEN_{role.upper()}", token)
    return TestClient(app)


def bearer(role):
    return {"Authorization": f"Bearer {TOKENS[role]}"}


def test_web_requires_a_valid_token(web, monkeypatch):
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Bearer "}):
        assert web.post("/api/tools/who_owes_us", json={}, headers=headers).status_code == 401
    monkeypatch.setenv("LEDGERGATE_TOKEN_VIEWER", "short")
    response = web.get("/api/me", headers={"Authorization": "Bearer short"})
    assert response.status_code == 401


def test_web_enforces_roles_and_logs(web):
    url = "/api/tools/read_audit_log"
    assert web.post(url, json={}, headers=bearer("viewer")).status_code == 403
    log = web.post(url, json={}, headers=bearer("auditor"))
    assert log.status_code == 200
    assert log.json()["records"][0]["outcome"] == "denied"
    bad = web.post("/api/tools/who_owes_us", json={"limit": 0}, headers=bearer("viewer"))
    assert bad.status_code == 422


def test_web_limits_body_and_sets_headers(web):
    big = {"counterparty": "a" * 5000}
    url = "/api/tools/search_payments"
    assert web.post(url, json=big, headers=bearer("clerk")).status_code == 413
    page = web.get("/")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["content-security-policy"]


def test_mcp_exposes_only_the_roles_tools():
    async def run(role, call):
        async with Client(build(role)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            return names, await client.call_tool(*call)

    names, result = asyncio.run(run("viewer", ("search_payments", {})))
    assert names == {"who_owes_us"}
    assert result.is_error
    names, result = asyncio.run(run("auditor", ("suspicious_payments", {"limit": 2})))
    assert "bank_change_history" in names and "read_audit_log" not in names
    assert result.structured_content["count"] == 2
    assert store.read_audit(1)[0]["channel"] == "mcp"


def test_mcp_refuses_a_missing_role():
    with pytest.raises(ValueError):
        build("")


def test_mcp_server_works_over_stdio(data):
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "ledgergate.mcp_server"],
            env={**os.environ, "LEDGERGATE_ROLE": "clerk", "LEDGERGATE_DATA": str(data)},
        )
        async with Client(stdio_client(params)) as client:
            return await client.call_tool("who_owes_us", {"limit": 1})

    result = asyncio.run(run())
    assert not result.is_error
    assert result.structured_content["count"] == 1
