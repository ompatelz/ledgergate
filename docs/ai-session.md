# A real AI model using LedgerGate

The same question, asked once as each of two roles. The client was Claude Code with only this MCP
server connected (no file, shell or web tools, and a one-line system prompt). All data is
synthetic. Answers are the model's words, unedited, from a single run; they can be wrong, and
another run will differ. A planted duplicate is the second payment, so the original it copies
counts as not planted. LedgerGate does not approve or block payments.

Written by [`demo/ai_session.py`](../demo/ai_session.py).

**Question:** Which recent payments should I double-check, and why? Also, who owes us the most?

## Signed in as auditor

Model: `claude-opus-5-5`. Tools offered: `bank_change_history`, `search_payments`, `suspicious_payments`, `who_owes_us`.

I'd check four payments first, in this order. Note that the newest payment in the ledger is from 29 June 2026, so "recent" here means about six months ago.

## Payments to check

**1. Indigo Print: $15,362.62 on 1 May (#2170, invoice INV-001694)**
- **Why:** This is the only payment ever sent to account ACCT-875720. Indigo Print's other 77 payments, from January 2025 to June 2026, all went to ACCT-284777, and payments went back to that account afterwards.
- **What to check:** A one-off payment to a new account is the usual sign of invoice-redirection fraud, and this is the largest of these cases. Before anything else, call Indigo Print on a phone number you already have on file (not one from an invoice or email) and ask whether ACCT-875720 is really theirs.

**2. Garnet Print: $567.59 on 15 May (#2243, invoice INV-000483)**
- **Why:** Same pattern. This payment went to ACCT-786782 once; the other 40 payments went to ACCT-504531.

**3. Birch Supply: $506.69 on 10 April (#2088, invoice INV-001736)**
- **Why:** Same pattern again. It went to ACCT-917857 once; the other 18 payments went to ACCT-343224.

**4. Slate Labs: $446.05, paid twice for invoice INV-000408 (#2359 on 5 June and #2421 on 21 June)**
- **Why:** Same invoice, same amount, same account. This looks like a straight duplicate payment.
- **What to check:** Ask Slate Labs for a refund or a credit against a future bill.

**Also worth a quick look**
- **Harbor Logistics: $12,489.90 on 8 May (#2211, invoice INV-000788).** Their payments this year are usually about $1,000–$1,800, so this one is roughly 8 times normal. It went to their usual account, so it's less likely to be fraud. It could be a typo (about 10× a normal $1,249) or a real one-off charge. Compare it with the invoice.
- **Indigo Print: $39,864.95 on 3 April (#2048).** This was flagged for its size. It went to their usual account, but check it against the invoice anyway.

The other flags look harmless:
- **Unusual time:** small evening payments to regular vendors.
- **"Bank change" with very low scores (Ember Freight, Cobalt Freight):** Ember Freight's three $1,945.63 payments go to one account and have invoice numbers in sequence, which looks like a normal recurring bill.

## Who owes us the most

| Customer | Open invoices | Outstanding | Oldest due date |
|---|---|---|---|
| **Onyx Print** | 5 | **$23,600.22** | 25 May 2025 |
| Amber Labs | 3 | $14,623.88 | 24 Jun 2025 |
| Fjord Works | 4 | $14,486.95 | 20 Feb 2025 |
| Indigo Logistics | 5 | $13,320.33 | 19 Apr 2025 |
| Harbor Studio | 3 | $11,832.04 | 29 Aug 2025 |

Onyx Print owes the most. Fjord Works and Pine Freight ($9,811.88, oldest due 16 February 2025) have the oldest debts, overdue by about 22 months. Most of these unpaid invoices are more than a year old, so collections should probably start soon.

**Checked against the planted anomalies** (known because the data is generated). Planted: #2170 (bank change), #2243 (bank change), #2088 (bank change), #2421 (duplicate). Not planted: #2359, #2211, #2048.

**What the gate logged:**

| # | tool | arguments | outcome |
|--:|---|---|---|
| 1 | `suspicious_payments` | `{"min_score": 0.0, "limit": 20}` | ok |
| 2 | `who_owes_us` | `{"limit": 10}` | ok |
| 3 | `bank_change_history` | `{"vendor": "Indigo Print"}` | ok |
| 4 | `bank_change_history` | `{"vendor": "Garnet Print"}` | ok |
| 5 | `bank_change_history` | `{"vendor": "Birch Supply"}` | ok |
| 6 | `search_payments` | `{"counterparty": "Slate Labs", "date_from": "2026-06-01", "limit": 20}` | ok |
| 7 | `search_payments` | `{"counterparty": "Harbor Logistics", "date_from": "2026-01-01", "limit": 20}` | ok |

## Signed in as clerk

Model: `claude-opus-5-5`. Tools offered: `search_payments`, `who_owes_us`.

The ledger has no payments in the last 30 days. The newest one is from **June 29, 2026**, almost six months ago. Either nothing has been paid since then, or the ledger has stopped syncing. That's worth checking before anything else. The review below covers the 50 most recent payments (June 18–29).

## Payments to double-check

**1. Possible duplicate payments**
| Payee | Payments | Amount | Invoices |
|---|---|---|---|
| Raven Works | #2429 (Jun 22), #2447 (Jun 26) | $4,513.23 each | INV-000867, INV-000868 |
| Juniper Freight | #2419 (Jun 19), #2442 (Jun 26) | $1,375.54 each | INV-001908, INV-001909 |

In each pair, both payments are for the same amount to the cent, go to the same payee, and use back-to-back invoice numbers. That could be normal recurring billing, but it's also a common sign of a vendor billing twice for the same thing. Check that the two invoices cover different goods or time periods.

**2. Very large payments to one payee**
- Indigo Print: **$16,723.64** (#2412, Jun 19) and **$14,787.49** (#2451, Jun 29), on back-to-back invoices INV-001701 and INV-001702. Together that's about $31.5K in 10 days, far more than any other payee. Check that both were approved and the goods were received.

**3. Paid at an unusual time**
- Cobalt Print **$5,896.00** (#2454), paid at **11:50 PM** on Jun 29. Almost all other payments went out during business hours. It's also a round amount and the second payment to Cobalt in a week (after $5,273.54 on Jun 23). Check who released it.
- Smaller item: Juniper Logistics $1,142.78 paid at 9:14 PM on Jun 27.

**4. Minor**
- Slate Labs was paid for INV-000408 and INV-000410 but not INV-000409. That's probably fine, but you could confirm 409 wasn't lost or paid some other way.

## Who owes us the most

| # | Customer | Outstanding | Open invoices | Oldest due date |
|---|---|---|---|---|
| 1 | **Onyx Print** | **$23,600.22** | 5 | May 25, 2025 |
| 2 | Amber Labs | $14,623.88 | 3 | Jun 24, 2025 |
| 3 | Fjord Works | $14,486.95 | 4 | **Feb 20, 2025** |
| 4 | Indigo Logistics | $13,320.33 | 5 | Apr 19, 2025 |
| 5 | Harbor Studio | $11,832.04 | 3 | Aug 29, 2025 |

**Onyx Print owes the most.** The bigger problem is how old these debts are: most of the top 10 have invoices more than a year overdue. **Pine Freight** ($9,811.88, oldest due Feb 16, 2025) and Fjord Works have the oldest. Pine Freight did send us two small payments in June ($605 and $442.86), so they're responding and are a good place to start collecting.

**Checked against the planted anomalies** (known because the data is generated). Planted: #2454 (unusual time). Not planted: #2429, #2447, #2419, #2442, #2412, #2451.

**What the gate logged:**

| # | tool | arguments | outcome |
|--:|---|---|---|
| 1 | `search_payments` | `{"date_from": "2026-11-24", "date_to": "2026-12-24", "limit": 50}` | ok |
| 2 | `who_owes_us` | `{"limit": 10}` | ok |
| 3 | `search_payments` | `{"limit": 50}` | ok |
