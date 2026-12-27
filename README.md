# LedgerGate

A gate between an AI assistant and company accounts: each role can read only what its tools allow,
and every call that reaches the gate is written to a tamper-evident audit log.

### [Try the live demo](https://ompatelz.github.io/ledgergate/)

[![The demo signed in as viewer: the gate refuses the suspicious_payments tool](docs/screenshot.png)](https://ompatelz.github.io/ledgergate/)

The demo replays answers recorded from the real server. The
[playground](https://ompatelz.github.io/ledgergate/playground.html) runs the Python files live in
your browser, where you can enter a payment and try to tamper with the log. There is also a
[short video](https://ompatelz.github.io/ledgergate/video.html) (no sound, captioned).

[![CI](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml/badge.svg)](https://github.com/ompatelz/ledgergate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

## The problem

Give an assistant a generic "run SQL" tool and it can read anything, nobody knows what it read, and
text stored in a record can try to steer it. LedgerGate offers a few fixed, read-only
[MCP](https://modelcontextprotocol.io) tools (plus a web page and CLI) behind default-deny roles:
`viewer`, `clerk` and `auditor`. Data is not returned if the call cannot be logged.

## Results

The app also flags payments with four simple rules, so there is something sensitive to guard.
Treat these as example flags, not a proven detector.

| On synthetic data | Precision | Recall | F1 |
|---|--:|--:|--:|
| Rules | 0.350 | 0.929 | 0.507 |

The same author wrote the data generator, the rules and the holdout cases, so this is circular
evidence. About two in three flags are not planted anomalies.
[Details and a model comparison experiment](docs/detector.md).

## Three limits

1. **Nothing here is proven on real accounts.** The data is synthetic: one currency, no accounting
   system integration, only CSV import.
2. **Roles are shared tokens**, so the log records a role, not a person. There is no token expiry,
   and it has not been deployed as a server.
3. **The log is tamper-evident, not tamper-proof.** Someone who can write the file can rebuild the
   chain; only a head hash saved elsewhere catches that. Labelling ledger text as untrusted also
   does not stop a model from obeying it.

## How to run

Needs [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/ompatelz/ledgergate && cd ledgergate
uv sync
uv run ledgergate setup
uv run ledgergate call who_owes_us --role viewer --args '{"limit": 5}'
uv run ledgergate call suspicious_payments --role viewer    # refused, and logged
uv run ledgergate verify-audit
```

- [Web app, your own CSV files, connecting an AI client](docs/usage.md)
- [Threat model and audit checks](docs/security.md), [architecture](docs/architecture.svg)
- [One real AI model run through the server](docs/ai-session.md)

## How this was built

Built with heavy AI assistance (Claude Code), as the commit trailers show.

## Data and licence

All data is synthetic, produced by a seeded generator; there are no real companies, people or bank
numbers in it. Code is [MIT licensed](LICENSE). The fonts, Archivo and IBM Plex Mono, are under the
[SIL Open Font License](src/ledgergate/static/fonts).
