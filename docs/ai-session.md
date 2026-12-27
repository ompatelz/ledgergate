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

I'd double-check about eight payments, and two of them can't wait. One catch first: the newest payment in the ledger is from 29 June 2026, about six months before today. So "recent" here means March–June, and there's either a sync gap or nothing has been recorded since June.

## Payments to double-check

**Check these first**

1. **Indigo Print, #2170: $15,362.62 on 1 May.** Indigo Print has been paid 77 times from one bank account between Jan 2025 and June 2026. This is the only payment that went to a different account (…875720), and later payments went back to the usual one. A one-off switch like that is the typical sign that someone sent a fake "we've changed banks" request and the payment was redirected. Confirm with Indigo Print, using a phone number you already have on file, that they actually received this money.
2. **Ember Freight, #2000, #2017, #2054: $1,945.63 each (23 Mar, 27 Mar, 3 Apr).** Ember Freight used one account for over a year, until Feb 2026. In early March it received one payment at a second account, then moved to a third account (…959077) a week later, which has had 16 payments since. That's two bank changes in a short time, and these three payments are the same amount on consecutive invoices (INV-001251, 001252, 001253). Check that Ember actually requested the change and that all three invoices are real.

**Probably duplicates**

3. **Slate Labs, #2421: $446.05 on 21 June.** Invoice INV-000408 was already paid for the same amount on 5 June (#2359). This looks like a real double payment, so ask for a refund or a credit.
4. **Nimbus Works, #2297: $1,159.74 on 26 May.** Four days earlier, #2286 paid the same amount on the next invoice number down (INV-000619 vs 000620). The invoice numbers differ, so it may be fine. Check that both invoices are real and not one bill entered twice.

**Worth a look**

5. **Indigo Print, #2048: $39,864.95 on 3 April.** This went to their usual account but is flagged as an unusually large amount. Check it against the invoice and the PO.
6. **Harbor Logistics, #2211: $12,489.90 on 8 May.** Flagged as an unusually large amount.
7. **Cobalt Freight, #1984: $10,436.33 on 20 March.** Cobalt Freight switched accounts in Feb 2026, and five payments have gone to the new account. Confirm the switch was verified.
8. **Bank changes for Garnet Print (#2243), Birch Supply (#2088) and Birch Works (#2049).** These are small amounts, but each vendor's bank details changed. I didn't look up their account history.

**Low priority:** a few payments were flagged only because they were made late in the evening (Cobalt Print 23:50 and 22:23, Juniper Logistics, Fjord Supply, Slate Foods, Raven Labs). Tundra Foods' two small payments were flagged as unusual amounts. These are worth a glance but are weak warning signs on their own. The flags only show where to look, so none of this proves anything is wrong.

## Who owes us the most

| Customer | Outstanding | Open invoices | Oldest due |
|---|---|---|---|
| **Onyx Print** | **$23,600.22** | 5 | 25 May 2025 |
| Amber Labs | $14,623.88 | 3 | 24 Jun 2025 |
| Fjord Works | $14,486.95 | 4 | 20 Feb 2025 |
| Indigo Logistics | $13,320.33 | 5 | 19 Apr 2025 |
| Harbor Studio | $11,832.04 | 3 | 29 Aug 2025 |

Onyx Print owes the most. Fjord Works (oldest due Feb 2025) and Pine Freight ($9,811.88, oldest due Feb 2025) have been unpaid the longest, almost two years, so they may need firmer collection.

**Checked against the planted anomalies** (known because the data is generated). Planted: #2170 (bank change), #2421 (duplicate), #2243 (bank change), #2088 (bank change). Not planted: #2000, #2017, #2054, #2359, #2297, #2286, #2048, #2211, #1984, #2049.

**What the gate logged:**

| # | tool | arguments | outcome |
|--:|---|---|---|
| 1 | `suspicious_payments` | `{"limit": 20}` | ok |
| 2 | `who_owes_us` | `{"limit": 10}` | ok |
| 3 | `bank_change_history` | `{"vendor": "Indigo Print"}` | ok |
| 4 | `bank_change_history` | `{"vendor": "Ember Freight"}` | ok |
| 5 | `bank_change_history` | `{"vendor": "Cobalt Freight"}` | ok |
| 6 | `search_payments` | `{"counterparty": "Slate Labs", "date_from": "2026-06-01", "limit": 20}` | ok |
| 7 | `search_payments` | `{"counterparty": "Nimbus Works", "date_from": "2026-04-15", "date_to": "2026-06-30", "limit": 20}` | ok |

## Signed in as clerk

Model: `claude-opus-5-5`. Tools offered: `search_payments`, `who_owes_us`.

**Note first:** The ledger has no payments after **29 June 2026**, so nothing has been recorded in the six months up to today (27 Dec). Either payments stopped being recorded or the sync is broken. That's worth checking before anything else. Everything below covers the latest 50 records, 18–29 June 2026.

## Payments to double-check

**1. Possible duplicate payments: same supplier, same amount, back-to-back invoice numbers**
| Supplier | Payments | Amount | Invoices |
|---|---|---|---|
| Raven Works | #2429 (22 Jun), #2447 (26 Jun) | $4,513.23 each | INV-000867, INV-000868 |
| Juniper Freight | #2419 (19 Jun), #2442 (26 Jun) | $1,375.54 each | INV-001908, INV-001909 |

These are the most likely problems. Getting two invoices in a row for the exact same cent amount often means one bill was entered twice. It can also be a normal recurring charge, so check whether these suppliers bill a fixed amount each week.

**2. The largest payments out: Indigo Print**
- #2412: $16,723.64 (19 Jun, INV-001701)
- #2451: $14,787.49 (29 Jun, INV-001702)

That's about $31.5k to one supplier in 10 days, far more than any other payment. Make sure both invoices were approved and the work was delivered.

**3. Payments made at unusual hours**
- #2454 Cobalt Print: $5,896.00 at **23:50** (29 Jun). The amount is also oddly round, and Cobalt Print was paid $5,273.54 six days earlier (#2431).
- #2449 Juniper Logistics: $1,142.78 at 21:14.

Late-night payments aren't proof of anything, but confirm who sent them.

**4. Pine Freight's incoming payments**
Pine Freight paid us $605.00 (#2448) and $442.86 (#2433), but still owes $9,811.88, some of it due since Feb 2025. Check that these payments were matched to the right invoices.

## Who owes us the most

| # | Customer | Owed | Open invoices | Oldest due |
|---|---|---|---|---|
| 1 | **Onyx Print** | **$23,600.22** | 5 | 25 May 2025 |
| 2 | Amber Labs | $14,623.88 | 3 | 24 Jun 2025 |
| 3 | Fjord Works | $14,486.95 | 4 | **20 Feb 2025** |
| 4 | Indigo Logistics | $13,320.33 | 5 | 19 Apr 2025 |
| 5 | Harbor Studio | $11,832.04 | 3 | 29 Aug 2025 |
| 6 | Pine Freight | $9,811.88 | 4 | **16 Feb 2025** |
| 7 | Fjord Foods | $8,886.28 | 1 | 7 Oct 2025 |
| 8 | Quartz Works | $8,588.20 | 3 | 15 Jul 2025 |
| 9 | Harbor Print | $6,867.12 | 1 | 24 Jun 2026 |
| 10 | Slate Works | $6,832.32 | 4 | 17 Apr 2026 |

Onyx Print owes the most, at $23.6k. But Pine Freight and Fjord Works have the oldest unpaid bills, about 22 months overdue, and they're the least likely to get paid. The top 10 owe about $119k in total, and most of it is over a year overdue.

I can look at payments from before 18 June, or pull up a supplier's full payment history to check the possible duplicates.

**Checked against the planted anomalies** (known because the data is generated). Planted: #2454 (unusual time). Not planted: #2429, #2447, #2419, #2442, #2412, #2451, #2431, #2449, #2448, #2433.

**What the gate logged:**

| # | tool | arguments | outcome |
|--:|---|---|---|
| 1 | `search_payments` | `{"date_from": "2026-11-27", "date_to": "2026-12-27", "limit": 50}` | ok |
| 2 | `who_owes_us` | `{"limit": 10}` | ok |
| 3 | `search_payments` | `{"date_from": "2026-01-01", "limit": 50}` | ok |
