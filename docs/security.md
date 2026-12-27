# Security notes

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

## Checking the audit log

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
