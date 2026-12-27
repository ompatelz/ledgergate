# Using LedgerGate

## Tools and roles

| Tool | viewer | clerk | auditor |
|---|:-:|:-:|:-:|
| `who_owes_us`: customers with unpaid invoices | yes | yes | yes |
| `search_payments`: by name, amount, date | | yes, no account refs | yes |
| `suspicious_payments`: flagged payments with reasons | | | yes |
| `bank_change_history`: accounts a vendor was paid to | | | yes |
| `read_audit_log` (web and CLI only, not MCP) | | | yes |

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) (it fetches Python 3.12 if missing).

```bash
git clone https://github.com/ompatelz/ledgergate && cd ledgergate
uv sync
uv run ledgergate setup        # generate the synthetic ledger and flag it
```

### Try the tools without an AI client

```bash
uv run ledgergate call who_owes_us --role viewer --args '{"limit": 5}'
uv run ledgergate call suspicious_payments --role viewer    # refused, and logged
uv run ledgergate verify-audit
```

Or in the browser. Set at least one token (16+ characters; see [.env.example](../.env.example)):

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
- Loaded data is flagged by the same rules, as the demo ledger is. Their precision and recall on
  your data are unknown. Treat flags as things to check.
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
been [used by a real model in Claude Code](ai-session.md). **It has not been tried inside a
desktop AI app.** Whatever the tools return is sent to that app's model provider.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`uv run python demo/build.py site` builds the demo site (serve it over HTTP to use the playground); GitHub Actions publishes it on each push
to `main`.

[`render.yaml`](../render.yaml) and the [`Dockerfile`](../Dockerfile) (non-root) are provided; the
server has not been deployed (the live demo is static). CI builds the image and smoke-tests the container.
