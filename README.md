# LedgerGate

**Let an AI assistant answer questions about a company's accounts without handing it the database.**

[![CI](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml/badge.svg)](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

![Demo: the gate allows one call and refuses another, an MCP client calls a tool, an auditor reviews case files, and chain verification catches an edited audit entry](docs/demo.gif)

[Watch the demo as MP4](docs/demo.mp4). It records the app running locally. The MCP call is made
by the official Python SDK client, and no AI model is in the recording. The tampering at the end is
a script editing the audit database directly.

**All data is synthetic**, produced by a seeded generator. There are no real companies, people or
bank numbers in this project (account references look like `SYNTH-ACCT-123456`).

## Highlights

**Features**

- A few read-only, parameterised [MCP](https://modelcontextprotocol.io) tools, plus a web page and CLI
- A payment anomaly detector that flags payments, with reasons, for a human to check
- Measured against a rules baseline on shifted holdout data, which **no ML model beat**
  ([results](#anomaly-detection))

**Security**

- Default-deny roles (`viewer`, `clerk`, `auditor`), no free-form SQL tool
- Append-only, hash-chained audit log; data is not returned if logging fails
- Ledger text treated as untrusted; [limits are written down](#threat-model)

![The web page signed in as auditor: the gate after an allowed call, then case files for flagged payments](docs/screenshot.png)

The page is plain HTML, CSS and JavaScript with no external requests. Fonts are
[Archivo](https://github.com/Omnibus-Type/Archivo) and IBM Plex Mono, both under the
[SIL Open Font License](src/ledgergate/static/fonts).

## The problem

Connecting an assistant to accounting data with a generic "run SQL" tool means it can read
anything, nobody knows what it read, and any text stored in a record can try to steer it.
LedgerGate narrows that: no free-form queries, default-deny roles, and a log of what was returned.

## Architecture

```mermaid
flowchart LR
    AI[AI client] -- stdio --> MCP[MCP server<br/>role from env]
    Browser -- bearer token --> Web[FastAPI + HTML/JS]
    CLI[CLI]
    MCP --> Gate
    Web --> Gate
    CLI --> Gate
    Gate[service.call<br/>role check, validation] -- read-only --> Ledger[(ledger.db)]
    Gate -- every attempt --> Audit[(audit.db<br/>append-only)]
    Setup[ledgergate setup<br/>generate, train, score] --> Ledger
```

Scoring happens once, in `ledgergate setup`, and the flags are stored with the ledger. The server
loads no model and unpickles nothing.

## Tools and roles

| Tool | viewer | clerk | auditor |
|---|:-:|:-:|:-:|
| `who_owes_us`: customers with unpaid invoices | yes | yes | yes |
| `search_payments`: by name, amount, date | | yes, no account refs | yes |
| `suspicious_payments`: flagged payments with reasons | | | yes |
| `bank_change_history`: accounts a vendor was paid to | | | yes |
| `read_audit_log` (web and CLI only, not MCP) | | | yes |

The web page can also verify the audit hash chain (`POST /api/audit/verify`, auditor only; the
check is itself logged).

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) (it fetches Python 3.12 if missing).

```bash
git clone https://github.com/ompatelz/ledgergate && cd ledgergate
uv sync
uv run ledgergate setup        # generate synthetic data, train, score
```

### Try the tools without an AI client

```bash
uv run ledgergate call who_owes_us --role viewer --args '{"limit": 5}'
uv run ledgergate call suspicious_payments --role viewer    # refused, and logged
uv run ledgergate verify-audit
```

Or in the browser. Set at least one token (16+ characters; see [.env.example](.env.example)):

```bash
export LEDGERGATE_TOKEN_AUDITOR="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
echo "$LEDGERGATE_TOKEN_AUDITOR"   # paste this into the page
uv run ledgergate serve            # http://127.0.0.1:8000
```

PowerShell: `$env:LEDGERGATE_TOKEN_AUDITOR = python -c "import secrets; print(secrets.token_urlsafe(32))"`.

### Connect an MCP client

The server speaks stdio. Add this to your client's MCP configuration (the exact file depends on
the client), with the absolute path to your clone:

```json
{
  "mcpServers": {
    "ledgergate": {
      "command": "uv",
      "args": ["run", "--directory", "/absolute/path/to/ledgergate", "ledgergate-mcp"],
      "env": { "LEDGERGATE_ROLE": "clerk" }
    }
  }
}
```

With Claude Code:

```bash
claude mcp add ledgergate -e LEDGERGATE_ROLE=clerk -- uv run --directory /absolute/path/to/ledgergate ledgergate-mcp
```

The role comes from the environment set by whoever configures the client; the model has no way to
change it. Only the tools that role may use are listed. The server has been tested with the SDK's
own client (in memory and over stdio), not with every desktop client.

## Anomaly detection

Four planted anomaly types: duplicate payments, changed bank details, unusual amounts and unusual
timing. Features are computed only from a vendor's *earlier* payments. The ledger also contains
innocent look-alikes (subscriptions, instalments, real bank changes, large one-off purchases,
off-hours runs).

- **Train:** seeds 101-103. **Threshold tuning:** seed 201, same kind of anomalies.
- **Holdout:** seeds 901-905, with *different* variations: duplicates later and with altered
  references, smaller amount jumps, bank changes without a big amount, evening rather than
  weekend-night payments.

Mean over the five holdout seeds (11,514 outgoing payments, 265 planted anomalies):

| Detector | Precision | Recall | F1 | F1 range | Validation F1 |
|---|--:|--:|--:|--:|--:|
| Rules only (baseline) | 0.379 | 0.922 | 0.536 | 0.500-0.560 | 0.584 |
| Isolation forest | 0.301 | 0.292 | 0.293 | 0.207-0.413 | 0.527 |
| Random forest (supervised) | 0.674 | 0.121 | 0.204 | 0.136-0.269 | **0.931** |
| Rules or random forest (deployed) | 0.379 | 0.922 | 0.536 | 0.500-0.560 | 0.584 |

**What this shows:** no model beat the rules baseline on shifted anomalies. The random forest
looked excellent on validation data that resembled its training data and then missed most of the
holdout anomalies. Picking by validation score would have shipped it.

The app flags with *rules or random forest*. On the holdout seeds the forest adds nothing to the
rules; it supplies the `score` column, a learned "resembles the training anomalies" value that can
be low for a payment the rules flag. The choice to keep the rules was made after seeing the
holdout results, so that row is not an unbiased estimate for the deployed system. The rules were
also written by the same person as the generator, which favours them.

**Synthetic results do not predict real-world performance.**

Reproduce (writes [docs/metrics.json](docs/metrics.json); small differences are possible across
platforms or library versions):

```bash
uv run ledgergate evaluate
```

## Threat model

| Threat | What is done | What is left |
|---|---|---|
| Assistant reads more than it should | Fixed parameterised queries, no SQL tool, default-deny role table, account references only for `auditor` | A role sees everything its tools cover; there is no per-row permission |
| Prompt injection in ledger text | Treated as untrusted data: returned in `untrusted_*` fields with a warning, control characters stripped, length capped, rendered with `textContent` | **Labels do not stop a model from obeying text.** The real limit is that tools are read-only and role-capped. Other tools connected to the same assistant could be abused or used to send data out |
| Injection via arguments | Typed validation, unknown fields rejected, bound SQL parameters, ledger opened read-only | |
| Unauthenticated web access | Bearer token per role, constant-time comparison, short or unset tokens disabled, body size limit, CSP | No rate limiting, expiry, rotation or per-user identity; use TLS in front |
| Hiding what was read | Each call that reaches the gate (ok, denied, invalid, error) is logged before data is returned; if logging fails nothing is returned. Triggers block update/delete; a hash chain exposes edits | Anyone who can write the file can drop triggers and rebuild the chain or cut off the tail. Ship logs elsewhere for real assurance |

Also not logged: failed web authentication; web request bodies that are too large or not a JSON
object; and MCP calls the SDK rejects before they reach the gate (tools the role was never offered,
wrongly typed arguments). Over MCP, unknown argument names are dropped by the SDK rather than
rejected, so they never reach a query or the log. The demo ledger includes one hostile memo on
purpose.

## Limitations

- Synthetic data, one currency, four anomaly types, no accounting system integration.
- The CLI takes `--role` as given: anyone with shell access to the files is already trusted.
- Roles are shared tokens, so the log records a role, not a person.
- Detection is a batch step; there is no live scoring of new payments.
- On a free host with an ephemeral disk the audit log is lost on restart.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

[`render.yaml`](render.yaml) and the [`Dockerfile`](Dockerfile) (non-root) are provided; the
project has not been deployed. CI builds the image and smoke-tests the container.

MIT licensed.
