import asyncio
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from ledgergate import service, store
from ledgergate import web as webapp
from ledgergate.generate import KINDS
from ledgergate.mcp_server import build
from ledgergate.web import app

TOKENS = {role: f"test-{role}-token-0123456789" for role in ("viewer", "clerk", "auditor")}


@pytest.fixture
def web(monkeypatch):
    webapp._requests.clear()
    webapp._failures.clear()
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


def test_audit_verify_endpoint_respects_roles_and_finds_tampering(web, data):
    url = "/api/audit/verify"
    assert web.post(url).status_code == 401
    for role in ("viewer", "clerk"):
        response = web.post(url, headers=bearer(role))
        assert response.status_code == 403 and "intact" not in response.json()
    assert [e["outcome"] for e in store.read_audit(5)] == ["denied"] * 2
    ok = web.post(url, headers=bearer("auditor")).json()
    assert (ok["intact"], ok["entries"], ok["first_broken_id"]) == (True, 2, None)
    assert store.has_checkpoint(ok["head"])
    db = sqlite3.connect(data / "audit.db")
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("UPDATE audit SET role = 'auditor' WHERE id = 1")
    db.commit()
    db.close()
    broken = web.post(url, headers=bearer("auditor")).json()
    assert (broken["intact"], broken["first_broken_id"]) == (False, 1)
    assert store.read_audit(1)[0]["tool"] == "verify_audit_chain"


def test_static_assets_are_served_locally_with_csp(web):
    for path in ("/app.js", "/style.css", "/favicon.svg", "/fonts/archivo-latin-wdth-normal.woff2"):
        response = web.get(path)
        assert response.status_code == 200
        assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "://" not in web.get("/style.css").text
    assert web.get("/fonts/../web.py").status_code == 404


def test_page_rule_figures_match_the_measured_metrics(web):
    metrics = json.loads((Path(__file__).parents[1] / "docs/metrics.json").read_text("utf-8"))
    page = web.get("/").text
    m = metrics["detectors"]["rules"]
    row = page.split('data-detector="rules">')[1].split("</tr>")[0]
    assert "".join(f"<td>{m[k]:.3f}</td>" for k in ("precision", "recall", "f1")) in row
    assert f"{metrics['holdout_outgoing_payments']:,}" in page
    assert str(metrics["holdout_anomalies"]) in page


def test_flags_are_rules_only_with_no_score_anywhere(web):
    records = web.post("/api/tools/suspicious_payments", json={}, headers=bearer("auditor")).json()
    assert records["records"]
    for record in records["records"]:
        assert "score" not in record and set(record["reasons"]) <= set(KINDS)
    old = web.post(
        "/api/tools/suspicious_payments", json={"min_score": 0.5}, headers=bearer("auditor")
    )
    assert old.status_code == 422

    async def schema():
        async with Client(build("auditor")) as client:
            tools = (await client.list_tools()).tools
            return next(t for t in tools if t.name == "suspicious_payments").input_schema

    assert set(asyncio.run(schema())["properties"]) == {"limit"}


def test_the_served_package_does_not_import_the_experiment_libraries():
    code = (
        "import sys, ledgergate.cli, ledgergate.web, ledgergate.mcp_server, ledgergate.load;"
        "ledgergate.cli.setup(); assert not {'sklearn', 'numpy'} & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 - fixed code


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


def test_documented_mcp_snippet_starts_with_the_official_client(data):
    root = Path(__file__).parents[1]
    readme = (root / "docs/usage.md").read_text("utf-8")
    server = json.loads(readme.split("```json\n")[1].split("```")[0])["mcpServers"]["ledgergate"]
    args = [str(root) if a == "/absolute/path/to/ledgergate" else a for a in server["args"]]

    async def run():
        params = StdioServerParameters(
            command=server["command"],
            args=args,
            env={**os.environ, **server["env"], "LEDGERGATE_DATA": str(data)},
        )
        async with Client(stdio_client(params)) as client:
            return await client.call_tool("who_owes_us", {"limit": 1})

    assert asyncio.run(run()).structured_content["count"] == 1


def test_static_demo_is_recorded_from_the_real_gate(tmp_path, monkeypatch, ledger):
    root = Path(__file__).parents[1]
    spec = importlib.util.spec_from_file_location("demo_build", root / "demo/build.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    # Rule flags from the fixture: skips model training, which `setup` would repeat.
    monkeypatch.setattr(
        demo.cli,
        "setup",
        lambda: store.write_ledger(store.data_dir() / "ledger.db", ledger, [(1, "duplicate")]),
    )
    demo.build(tmp_path / "site")
    answers = json.loads((tmp_path / "site/demo.json").read_text("utf-8"))
    status = {
        role: a['api/tools/suspicious_payments {"limit":5}'][0] for role, a in answers.items()
    }
    assert status == {"viewer": 403, "clerk": 403, "auditor": 200}
    assert answers["auditor"]["api/audit/verify"][1]["intact"]
    page = (tmp_path / "site/index.html").read_text("utf-8")
    assert "Content-Security-Policy" in page and "Static demo with recorded responses" in page
    assert (tmp_path / "site/demo.mp4").exists() and (tmp_path / "site/video.vtt").exists()
    assert not re.search(
        r'(?:href|src)="/|url\(/', page + (tmp_path / "site/style.css").read_text()
    )


def test_recorded_ai_session_shows_each_role_only_its_own_tools_and_data():
    text = (Path(__file__).parents[1] / "docs/ai-session.md").read_text("utf-8")
    sections = dict(s.split("\n", 1) for s in text.split("\n## Signed in as ")[1:])
    for role, section in sections.items():
        called = set(re.findall(r"^\| \d+ \| `(\w+)` \|", section, re.M))
        assert called and called <= set(service.ROLE_TOOLS[role])
    assert set(sections) == {"auditor", "clerk"}
    assert "ACCT-" not in sections["clerk"]
