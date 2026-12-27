# Payment flags

The flags are examples that give the gate something sensitive to protect. They are not a validated
fraud detector.

Four rules run once, in `ledgergate setup` or `load`, using only a vendor's *earlier* payments:

- **duplicate:** same invoice reference, or same amount within 7 days (an amount already paid three
  or more times is treated as recurring unless the last one was under 24 hours ago)
- **bank_change:** first payment to an account, or a changed account first paid in the last 30 days
- **unusual_amount:** over 3 times the vendor's usual or first few amounts (needs 3 earlier payments)
- **unusual_time:** weekend, or outside 07:00 to 19:00

## The evidence is circular

The same author wrote the data generator, the rules and the holdout variations. The figures show
how the rules behave against that generator and nothing about real accounts. Two rules were also
tightened after the holdout results had been seen, so they are not an unbiased estimate even within
the synthetic world.

## Results

Mean over five holdout seeds (11,514 outgoing payments, 265 planted anomalies):

| Detector | Precision | Recall | F1 | F1 range | Validation F1 |
|---|--:|--:|--:|--:|--:|
| Rules (served) | 0.350 | 0.929 | 0.507 | 0.437-0.550 | 0.531 |
| Isolation forest (experiment) | 0.301 | 0.292 | 0.293 | 0.207-0.413 | 0.527 |
| Random forest (experiment) | 0.674 | 0.121 | 0.204 | 0.136-0.269 | 0.931 |

The two scikit-learn models are not part of the app. They scored differently on validation data
resembling their training data than on the shifted holdout data, which is why the comparison is
kept. Reproduce it (writes [metrics.json](metrics.json); small differences are possible across
platforms or library versions):

```bash
uv run python experiments/compare_models.py
```
