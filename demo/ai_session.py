"""Ask a real AI model one question through the MCP server, once per role.

``uv run python demo/ai_session.py`` writes docs/ai-session.md. It needs Claude Code installed and
signed in, and uses that account's quota. The model gets the server's tools and nothing else, and
your Claude settings are neither read for this run nor changed. Answers differ from run to run.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "Which recent payments should I double-check, and why? Also, who owes us the most?"
ROLES = ("auditor", "clerk")
INTRO = f"""# A real AI model using LedgerGate

The same question, asked once as each of two roles. The client was Claude Code with only this MCP
server connected (no file, shell or web tools, and a one-line system prompt). All data is
synthetic. Answers are the model's words, unedited, from a single run; they can be wrong, and
another run will differ. A planted duplicate is the second payment, so the original it copies
counts as not planted. LedgerGate does not approve or block payments.

Written by [`demo/ai_session.py`](../demo/ai_session.py).

**Question:** {QUESTION}
"""


def check(answer: str, labels: dict[int, str]) -> str:
    """Which of the payment numbers the answer names (``#123``) were planted anomalies."""
    named = dict.fromkeys(int(n) for n in re.findall(r"#(\d+)", answer))
    planted = ", ".join(f"#{n} ({labels[n].replace('_', ' ')})" for n in named if n in labels)
    others = ", ".join(f"#{n}" for n in named if n not in labels)
    return (
        "**Checked against the planted anomalies** (known because the data is generated). "
        f"Planted: {planted or 'none'}. Not planted: {others or 'none'}."
    )


def render(role: str, events: list[dict], log: list[dict], labels: dict[int, str]) -> str:
    """One role's section: tools offered, the answer as written, a ground-truth check, the log."""
    init = next(e for e in events if e.get("subtype") == "init")
    result = next(e for e in events if e["type"] == "result")
    if result["is_error"]:
        raise RuntimeError(f"{role}: {result.get('result')}")
    offered = ", ".join(f"`{t.removeprefix('mcp__ledgergate__')}`" for t in init["tools"])
    rows = "\n".join(
        f"| {e['id']} | `{e['tool']}` | `{e['args']}` | {e['outcome']} |" for e in reversed(log)
    )
    return f"""
## Signed in as {role}

Model: `{init["model"]}`. Tools offered: {offered}.

{result["result"].strip()}

{check(result["result"], labels)}

**What the gate logged:**

| # | tool | arguments | outcome |
|--:|---|---|---|
{rows}
"""


def main() -> None:
    claude = shutil.which("claude")
    if not claude:
        raise SystemExit("Claude Code is not installed")
    from ledgergate import cli, store
    from ledgergate.detect import DEMO_SEED
    from ledgergate.generate import generate

    labels = generate(DEMO_SEED, "holdout").labels  # the same ledger `setup` writes
    sections = []
    with tempfile.TemporaryDirectory() as tmp:
        for role in ROLES:
            data = Path(tmp) / role
            os.environ["LEDGERGATE_DATA"] = str(data)
            cli.setup()
            server = {
                "command": "uv",
                "args": ["run", "--directory", str(ROOT), "ledgergate-mcp"],
                "env": {"LEDGERGATE_ROLE": role, "LEDGERGATE_DATA": str(data)},
            }
            config = Path(tmp) / f"{role}.json"
            config.write_text(json.dumps({"mcpServers": {"ledgergate": server}}), "utf-8")
            done = subprocess.run(  # noqa: S603 - fixed arguments
                [claude, "-p", QUESTION, "--mcp-config", str(config), "--strict-mcp-config",
                 "--setting-sources", "", "--tools", "", "--allowedTools", "mcp__ledgergate",
                 "--disable-slash-commands", "--no-session-persistence",
                 "--system-prompt", "You are a helpful assistant.",
                 "--output-format", "stream-json", "--verbose"],
                cwd=tmp,
                env={**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                check=True,
                timeout=300,
            )  # fmt: skip
            events = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
            sections.append(render(role, events, store.read_audit(100), labels))
    (ROOT / "docs/ai-session.md").write_text(INTRO + "".join(sections), "utf-8", newline="\n")


if __name__ == "__main__":
    main()
