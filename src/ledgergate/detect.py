"""Example payment flags: a few fixed rules over each vendor's earlier payments."""

import math
import re
from datetime import datetime
from statistics import median

from .generate import KINDS

DEMO_SEED = 7

FEATURES = (
    "log_ratio",
    "robust_z",
    "n_prior",
    "new_account",
    "account_uses",
    "days_same_amount",
    "same_amount_count",
    "ref_seen",
    "weekend",
    "hour",
    "hour_deviation",
    "new_account_age",
    "log_first_ratio",
)


def _norm_ref(ref: str) -> str:
    # A reference with no A-Z or digits is compared as written, not as an empty string.
    return re.sub(r"[^A-Z0-9]", "", ref.upper()) or ref


def features(payments: list[dict]) -> tuple[list[int], list[tuple]]:
    """One row per outgoing payment, computed only from that vendor's earlier payments."""
    history: dict[int, list[tuple[datetime, int, str, str]]] = {}
    ids, rows = [], []
    for p in sorted(payments, key=lambda p: p["paid_at"]):
        if p["direction"] != "out":
            continue
        when, cents = datetime.fromisoformat(p["paid_at"]), p["amount_cents"]
        if len(p["paid_at"]) == 10:  # date only: no time of day to judge, so assume office hours
            when = when.replace(hour=12)
        account, ref = p["account_ref"], _norm_ref(p["invoice_ref"])
        prior = history.setdefault(p["counterparty_id"], [])
        logs = [math.log(max(c, 1)) for _, c, _, _ in prior] or [math.log(max(cents, 1))]
        centre = median(logs)
        spread = median(abs(x - centre) for x in logs)
        same = [(when - t).days for t, c, _, _ in prior if abs(c - cents) <= 0.005 * cents]
        uses = sum(a == account for _, _, a, _ in prior)
        usual_hour = median(t.hour for t, _, _, _ in prior) if prior else when.hour
        diff = math.log(max(cents, 1)) - centre
        # Days since a later account (not the vendor's first) was first paid; 365 if neither.
        age = 365
        if prior and account != prior[0][2]:
            age = max(((when - t).days for t, _, a, _ in prior if a == account), default=0)
        # Small raises drag the all-time median up with them; the first payments stay put.
        first = median(logs[:5])
        ids.append(p["id"])
        rows.append(
            (
                diff,
                diff / (spread + 0.1),
                len(prior),
                float(bool(prior) and uses == 0),
                uses,
                min(same, default=365),
                len(same),
                float(any(r == ref for *_, r in prior)),
                float(when.weekday() >= 5),
                when.hour,
                abs(when.hour - usual_hour),
                age,
                math.log(max(cents, 1)) - first,
            )
        )
        prior.append((when, cents, account, ref))
    return ids, rows


def rule_reasons(row: tuple) -> list[str]:
    f = dict(zip(FEATURES, row, strict=True))
    hits = (
        # An amount paid 3+ times before is treated as a subscription, unless the last one was
        # under 24 hours ago.
        bool(f["ref_seen"])
        or f["days_same_amount"] <= 0
        or (f["days_same_amount"] <= 7 and f["same_amount_count"] < 3),
        # A second payment to a new account is as suspect as the first.
        bool(f["new_account"]) or f["new_account_age"] < 30,
        # shortcut: a vendor that really grew 3x stays flagged; use a moving baseline if that bites.
        f["n_prior"] >= 3 and max(f["log_ratio"], f["log_first_ratio"]) > math.log(3),
        bool(f["weekend"]) or f["hour"] < 7 or f["hour"] >= 19,
    )
    return [kind for kind, hit in zip(KINDS, hits, strict=True) if hit]


def flag_payments(payments: list[dict]) -> list[tuple[int, str]]:
    """(payment id, comma-separated reasons) for each payment a rule matches."""
    ids, rows = features(payments)
    return [
        (i, ",".join(hit)) for i, row in zip(ids, rows, strict=True) if (hit := rule_reasons(row))
    ]
