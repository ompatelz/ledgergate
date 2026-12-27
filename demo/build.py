"""Build the static demo for GitHub Pages: ``uv run python demo/build.py site``.

The real web app answers every request here, for each role, on freshly generated synthetic data.
The page replays those answers; nothing in ``demo.json`` is written by hand.

``playground.html`` is the live part: it gets copies of the package's own modules and the
synthetic ledger, and runs them in the visitor's browser.
"""

import json
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from ledgergate import cli, service, store, web

HERE = Path(__file__).parent
MODULES = ("__init__", "generate", "store", "service", "detect", "load")
REPO = "https://github.com/ompatelz/ledgergate"
CSP = "default-src 'self'; base-uri 'none'; form-action 'none'"
BANNER = """<aside class="demo-banner" aria-label="About this demo">
  <strong>Static demo with recorded responses.</strong> Made-up data; nothing you click
  is sent.</aside>"""
ROLES = f"""<div id="roles" class="row" role="group" aria-label="Try the demo as">
  <button type="button" data-role="auditor">Show me flagged payments (auditor)</button>
  <button type="button" class="ghost" data-role="clerk">As a clerk (sees less)</button>
  <button type="button" class="ghost" data-role="viewer">As a viewer (sees least)</button>
</div>
<p><a class="own" href="playground.html">Make up your own payment (live, in your browser)</a></p>
<p><a class="own" href="video.html">Watch the 2-minute video (no sound, captioned)</a></p>
<p><a class="own" href="{REPO}/blob/main/docs/ai-session.md">Read what a real AI model answered
  through it, as auditor and as clerk</a></p>
<p class="hint">A build ran the real server on synthetic data and saved what it answered to each
  role. Your clicks are not added to any log. Real enforcement happens in the server:
  <a href="{REPO}/blob/main/src/ledgergate/service.py">read the gate's code</a>.</p>
"""


def record(client: TestClient) -> dict:
    """``{role: {"path body": [status, response]}}`` for every request the page can make."""
    tokens = {role: secrets.token_urlsafe(32) for role in service.ROLE_TOOLS}
    for role, token in tokens.items():
        os.environ[f"LEDGERGATE_TOKEN_{role.upper()}"] = token

    def ask(role: str, path: str, args: dict | None = None):
        # Same text as JSON.stringify, so the page can look an answer up by what it would send.
        body = "" if args is None else json.dumps(args, separators=(",", ":"))
        headers = {"Authorization": f"Bearer {tokens[role]}", "Content-Type": "application/json"}
        method = "GET" if path == "api/me" else "POST"
        response = client.request(method, "/" + path, content=body, headers=headers)
        if response.status_code not in (200, 403):
            raise RuntimeError(f"{role} {path}: {response.status_code} {response.text}")
        answers[role][f"{path} {body}".strip()] = [response.status_code, response.json()]
        return response.json()

    answers = {role: {} for role in tokens}
    # Auditor goes last, so its audit log shows what the other two roles were allowed and refused.
    for role in ("viewer", "clerk", "auditor"):
        ask(role, "api/me")
        vendor = "vendor name"
        if "suspicious_payments" in service.ROLE_TOOLS[role]:
            cases = ask(role, "api/tools/suspicious_payments", {"limit": 25})
            vendor = cases["records"][0]["counterparty"]
        # The arguments app.js sends for each tool button.
        ask(role, "api/tools/who_owes_us", {"limit": 5})
        ask(role, "api/tools/search_payments", {"limit": 5})
        ask(role, "api/tools/suspicious_payments", {"limit": 5})
        ask(role, "api/tools/bank_change_history", {"vendor": vendor})
        if "read_audit_log" in service.ROLE_TOOLS[role]:
            ask(role, "api/tools/read_audit_log", {"limit": 25})
        ask(role, "api/tools/read_audit_log", {"limit": 10})
    ask("auditor", "api/audit/verify")
    text = json.dumps(answers)
    if any(token in text for token in tokens.values()):
        raise RuntimeError("a token reached the recorded responses")
    return answers


def page() -> str:
    html = (web.STATIC / "index.html").read_text("utf-8")
    meta = f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
    for old, new in (
        ('<meta charset="utf-8">', f'<meta charset="utf-8">\n  {meta}'),
        # The token form stays, hidden: a role button fills it in and submits it.
        ('<form id="login">', ROLES + '        <form id="login" hidden>'),
        ("Sign in, then make a call.", "Pick a role, then make a call."),
        ("A token decides the role: viewer, clerk or auditor.", "Pick a role. No sign-up."),
        ('<header class="bar wrap">', BANNER + '\n  <header class="bar wrap">'),
        ('"style.css">', '"style.css">\n  <link rel="stylesheet" href="demo.css">'),
        ('<script src="app.js">', '<script src="demo.js"></script>\n  <script src="app.js">'),
    ):
        if old not in html:
            raise RuntimeError(f"index.html no longer contains {old!r}")
        html = html.replace(old, new, 1)
    return html


def build(out: Path) -> None:
    saved = dict(os.environ)
    with tempfile.TemporaryDirectory() as data:
        os.environ["LEDGERGATE_DATA"] = data
        try:
            cli.setup()
            answers = record(TestClient(web.app))
            out.mkdir(parents=True, exist_ok=True)
            shutil.copy(store.data_dir() / "ledger.db", out / "ledger.db")
        finally:
            os.environ.clear()
            os.environ.update(saved)
    shutil.copytree(web.STATIC, out, dirs_exist_ok=True)
    (out / "index.html").write_text(page(), encoding="utf-8")
    (out / "py/ledgergate").mkdir(parents=True, exist_ok=True)
    for name in MODULES:
        shutil.copy(web.STATIC.parent / f"{name}.py", out / "py/ledgergate")
    shutil.copy(HERE / "playground.py", out / "py")
    for name in ("demo.js", "demo.css", "playground.html", "playground.js", "playground.css"):
        shutil.copy(HERE / name, out / name)
    for name in ("video.html", "video.vtt", "poster.jpg"):
        shutil.copy(HERE / name, out / name)
    shutil.copy(HERE.parent / "docs/demo.mp4", out / "demo.mp4")
    (out / "demo.json").write_text(json.dumps(answers, separators=(",", ":")), encoding="utf-8")
    print(f"static demo -> {out}")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "site"))
