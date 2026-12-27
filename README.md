# LedgerGate

**Lets an AI assistant answer questions about your accounts while each role sees only what it
should, and every attempt that reaches the gate is logged.**

### [Try the live demo](https://ompatelz.github.io/ledgergate/)

**What it looks like with an AI assistant.** A real model was asked *"Which recent payments should I
double-check, and why? Also, who owes us the most?"* ([full answers and audit log](docs/ai-session.md);
one run, synthetic data):

- **As auditor**, the four payments it said to check first were all anomalies planted in the data:
  three went to a bank account the vendor had never been paid on before or since, one was a duplicate.
- **As clerk**, with no flags and no account references, the same model named eight payments to check.
  Only one was planted.

Pick a role and press a tool: the main page replays answers recorded from the real server.

Or **[make up your own payment](https://ompatelz.github.io/ledgergate/playground.html)**: that page
runs this repository's Python files live in your browser (Pyodide). It shows whether the row is
valid, which rules flag it, what each role may read back and the audit entries, and lets you attack
the log. LedgerGate does not approve or block payments; it flags them and gates who reads them.

[![CI](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml/badge.svg)](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[![The demo signed in as viewer: the gate refuses the suspicious_payments tool](docs/screenshot.png)](https://ompatelz.github.io/ledgergate/)

**Result on payment anomaly detection: simple rules beat the machine learning models** (F1 0.507
against 0.293 and 0.204 on shifted synthetic holdout data). The rules find 93% of planted
anomalies, and 35% of what they flag is a planted one. [Full table and caveats](#anomaly-detection).

[Watch a two-minute video (no sound, captioned)](https://ompatelz.github.io/ledgergate/video.html): the local app, an MCP client call (official
Python SDK, no AI model), a script editing the audit database, which chain verification catches, and
the browser playground. The wait while Pyodide downloads is cut.

**All data in this repository is synthetic**, produced by a seeded generator. There are no real
companies, people or bank numbers in it (account references look like `SYNTH-ACCT-123456`). You
can [load your own CSV files](#use-your-own-data) in its place.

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

The server's page is plain HTML, CSS and JavaScript with no external requests (only the demo's
playground page downloads Pyodide, from jsDelivr, when you press its start button). Fonts are
[Archivo](https://github.com/Omnibus-Type/Archivo) and IBM Plex Mono, both under the
[SIL Open Font License](src/ledgergate/static/fonts). Archivo is trimmed to the weights and widths
the page uses.

## The problem

Connecting an assistant to accounting data with a generic "run SQL" tool means it can read
anything, nobody knows what it read, and any text stored in a record can try to steer it.
LedgerGate narrows that: no free-form queries, default-deny roles, and a log of what was returned.

## Architecture

![Architecture: an AI client (through the MCP server), a browser (through FastAPI) and the CLI all call one gate, service.call. It checks the role and arguments, reads ledger.db read-only and records every attempt in the append-only audit.db. ledgergate setup or load writes ledger.db beforehand.](docs/architecture.svg)

Scoring happens once, in `ledgergate setup` (or `load`), and the flags are stored with the ledger. The server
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

A hash chain alone cannot tell that its newest entries were cut off. (Entry numbers must run 1, 2,
3..., so a cut shows up after the next write unless SQLite's sequence counter was reset too.) `verify-audit` prints the
`head` (entry number and hash); keep it somewhere the server cannot write (an email, a ticket) and
check it later:

```bash
uv run ledgergate verify-audit                  # prints head (store this elsewhere): 12:3f9a...
uv run ledgergate verify-audit --expect 12:...  # fails if that entry was removed or rewritten
```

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

## Use your own data

```bash
uv run ledgergate load --payments payments.csv --invoices invoices.csv
```

This replaces the demo ledger (`data/ledger.db`); `uv run ledgergate setup` brings the demo back.
The audit log is kept and records the load. `--invoices` is optional and only feeds `who_owes_us`.
Both files are UTF-8 with a header row, and only these columns:

`payments.csv` (`memo` may be left out):

```csv
counterparty,direction,paid_at,amount,invoice_ref,account_ref,memo
Example Paper Co,out,2025-03-03,1250.00,INV-1001,vendor-acct-A,office supplies
Example Client Ltd,in,2025-03-04T09:30,4800.00,SI-7,client-acct-B,
```

`invoices.csv` (money customers owe you; leave `paid_on` empty while unpaid):

```csv
customer,number,issued,due,amount,paid_on
Example Client Ltd,SI-7,2025-02-02,2025-03-04,4800.00,2025-03-04
Example Client Ltd,SI-8,2025-02-20,2025-03-22,950.00,
```

- `direction` is `out` (you paid a vendor) or `in` (a customer paid you).
- Vendor and customer names that differ only in capitals, spacing, hidden characters or the common
  Cyrillic and Greek look-alike letters are one and the same, shown as first spelled. This is a
  short list, not every look-alike (`0` for `O` is not on it), and a new name has no history to be
  compared with.
- A payment's id comes from its content (not the memo), so loading the same rows again keeps the ids
  in older audit entries valid. A changed row gets a new id.
- Dates are `YYYY-MM-DD`; `paid_at` may add `THH:MM` local time, with no time zone. A date without
  a time is never flagged for unusual hours.
- Amounts are positive, up to two decimals, no thousands separators or currency symbols.
- Every row is checked first. If any is wrong, you get the line numbers and nothing changes.
- `account_ref` is shown to auditors and, through `bank_change_history`, to their AI client. It only
  has to differ between accounts, so use a masked label (`acct-ending-4421`), not a full number.
- Loaded data is flagged by the **rules only**, with no model score. The rules were measured on
  synthetic data; their precision and recall on your data are unknown. Treat flags as things to check.
- Restrict access to the `data/` folder: the database is not encrypted.

## Connect an AI client

The server speaks stdio. Run `uv sync` and `uv run ledgergate setup` (or `load`) first. Then add this
to your client's MCP configuration with the absolute path to your clone. In Claude Desktop that is
**Settings > Developer > Edit Config** (`claude_desktop_config.json`); restart the app afterwards.
On Windows, write the path with forward slashes (`C:/Users/you/ledgergate`).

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

If the client reports that `uv` cannot be found, give its full path as `command` (from `which uv`,
or `where.exe uv` on Windows).

The role comes from the environment set by whoever configures the client; the model has no way to
change it. Only the tools that role may use are listed. A test reads the JSON block above from this
file and starts exactly that command with the official MCP Python SDK client. The server has also
been [used by a real model in Claude Code](docs/ai-session.md). **It has not been tried inside a
desktop AI app.** Whatever the tools return is sent to that app's model provider.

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
| Rules only (baseline) | 0.350 | 0.929 | 0.507 | 0.437-0.550 | 0.531 |
| Isolation forest | 0.301 | 0.292 | 0.293 | 0.207-0.413 | 0.527 |
| Random forest (supervised) | 0.674 | 0.121 | 0.204 | 0.136-0.269 | **0.931** |
| Rules or random forest (deployed) | 0.350 | 0.929 | 0.507 | 0.437-0.550 | 0.531 |

**What this shows:** no model beat the rules baseline on shifted anomalies. The random forest
looked excellent on validation data that resembled its training data and then missed most of the
holdout anomalies. Picking by validation score would have shipped it.

The app flags with *rules or random forest*. On the holdout seeds the forest adds nothing to the
rules; it supplies the `score` column, a learned "resembles the training anomalies" value that can
be low for a payment the rules flag. The choice to keep the rules was made after seeing the
holdout results, so that row is not an unbiased estimate for the deployed system. The rules were
also written by the same person as the generator, which favours them.

Two rules were later tightened to close evasions, also with the holdout seeds already seen:

- A later account stays flagged for 30 days, not only on its first payment. This **lowered
  precision from 0.376 to 0.350** (F1 0.534 to 0.507). The synthetic data never
  pays a fraudulent account twice, so the table shows that change's cost (extra flags on genuine
  account changes) and none of its benefit.
- An amount is also compared with the vendor's first five payments, so small repeated raises add up.
  This raised recall from 0.922 to 0.929.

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
| Prompt injection in ledger text | Treated as untrusted data: returned in `untrusted_*` fields with a warning, control and invisible characters stripped, length capped, rendered with `textContent` | **Labels do not stop a model from obeying text.** The real limit is that tools are read-only and role-capped. Other tools connected to the same assistant could be abused or used to send data out |
| Injection via arguments | Typed validation, unknown fields rejected, bound SQL parameters, ledger opened read-only | |
| Unauthenticated web access | Bearer token per role, constant-time comparison, short or unset tokens disabled, 4 KB body limit, per-address limits (120 API requests and 10 wrong tokens a minute), CSP and same-origin headers | Limits are in memory and per process (behind a proxy everyone shares one bucket); no token expiry, rotation or per-user identity; no connection timeouts against slow clients. Use TLS and a proxy in front |
| Code on the static demo | Meta-tag CSP limits scripts to the site and one pinned Pyodide folder on jsDelivr; `pyodide.js` has an integrity hash | The other files Pyodide then fetches from that folder have no integrity hash here; GitHub Pages cannot send headers, so the demo can be framed. It holds synthetic data only |
| Hiding what was read | Each call that reaches the gate (ok, denied, invalid, error) is logged before data is returned; if logging fails nothing is returned. Triggers block update/delete; a hash chain exposes edits; a saved head exposes truncation or a rebuild | Anyone who can write the file can drop triggers, then cut off the tail or rebuild the chain. Only a head saved elsewhere catches that, and only up to that entry. Ship logs elsewhere for real assurance |

Also not logged: failed web authentication and rate-limited requests; web request bodies that are too large or not a JSON
object; and MCP calls the SDK rejects before they reach the gate (tools the role was never offered,
wrongly typed arguments). Over MCP, unknown argument names are dropped by the SDK rather than
rejected, so they never reach a query or the log. The demo ledger includes one hostile memo on
purpose.

## Limitations

- One currency, four anomaly types, CSV import only (no accounting system integration).
- A changed account is flagged for 30 days; a fraudster who waits longer is not flagged for it again.
- Amounts that stay within 3 times the vendor's usual and earliest amounts are never flagged as
  unusual. A vendor whose prices really grew past that stays flagged.
- The CLI takes `--role` as given: anyone with shell access to the files is already trusted.
- Roles are shared tokens, so the log records a role, not a person.
- Detection is a batch step; there is no live scoring of new payments.
- On a free host with an ephemeral disk the audit log is lost on restart.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`uv run python demo/build.py site` builds the demo site (serve it over HTTP to use the playground); GitHub Actions publishes it on each push
to `main`.

[`render.yaml`](render.yaml) and the [`Dockerfile`](Dockerfile) (non-root) are provided; the
server has not been deployed (the live demo is static). CI builds the image and smoke-tests the container.

MIT licensed.
