"""Experiment, not part of the served app: do two sklearn models beat the fixed rules?

``uv run python experiments/compare_models.py`` writes docs/metrics.json. The same author wrote
the data generator, the rules and the holdout variations, so this is not independent evidence.
"""

import json
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier

from ledgergate.detect import FEATURES, features, rule_reasons
from ledgergate.generate import KINDS, Ledger, generate

TRAIN_SEEDS = (101, 102, 103)
VALIDATION_SEED = 201
HOLDOUT_SEEDS = (901, 902, 903, 904, 905)
NAMES = ("rules", "isolation_forest", "random_forest")
# The last two features were added for the rules; the models were measured without them.
MODEL_FEATURES = FEATURES.index("new_account_age")


def scores(flags: np.ndarray, truth: np.ndarray) -> dict[str, float]:
    tp = int((flags & truth).sum())
    precision = tp / max(int(flags.sum()), 1)
    recall = tp / max(int(truth.sum()), 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)
    return {"precision": precision, "recall": recall, "f1": f1}


def _labelled(ledger: Ledger):
    ids, rows = features(ledger.payments)
    return ids, np.array(rows, dtype=float), np.array([i in ledger.labels for i in ids])


def _best_threshold(score: np.ndarray, truth: np.ndarray) -> float:
    candidates = np.unique(np.quantile(score, np.linspace(0.5, 0.999, 200)))
    return float(max(candidates, key=lambda t: scores(score >= t, truth)["f1"]))


class Comparison:
    """Fits on training seeds; thresholds are tuned on a separate validation seed."""

    def __init__(self) -> None:
        train = [_labelled(generate(s, "train")) for s in TRAIN_SEEDS]
        x = np.vstack([t[1] for t in train])[:, :MODEL_FEATURES]
        y = np.concatenate([t[2] for t in train])
        self.iforest = IsolationForest(n_estimators=200, random_state=0).fit(x)
        self.forest = RandomForestClassifier(
            n_estimators=200, min_samples_leaf=3, class_weight="balanced", random_state=0
        ).fit(x, y)
        _, vx, vy = _labelled(generate(VALIDATION_SEED, "train"))
        self.thresholds = {n: _best_threshold(s, vy) for n, s in self._model_scores(vx).items()}
        validation = {n: scores(f, vy)["f1"] for n, f in self.flags(vx).items()}
        self.validation_f1 = {n: round(v, 3) for n, v in validation.items()}
        self.best_on_validation = max(NAMES, key=validation.__getitem__)

    def _model_scores(self, x: np.ndarray) -> dict[str, np.ndarray]:
        x = x[:, :MODEL_FEATURES]
        return {
            "isolation_forest": -self.iforest.score_samples(x),
            "random_forest": self.forest.predict_proba(x)[:, 1],
        }

    def flags(self, x: np.ndarray) -> dict[str, np.ndarray]:
        out = {n: s >= self.thresholds[n] for n, s in self._model_scores(x).items()}
        out["rules"] = np.array([bool(rule_reasons(r)) for r in x])
        return out


def evaluate() -> dict:
    model = Comparison()
    runs = {n: [] for n in NAMES}
    by_kind = {n: {k: [0, 0] for k in KINDS} for n in NAMES}
    payments = anomalies = 0
    for seed in HOLDOUT_SEEDS:
        ledger = generate(seed, "holdout")
        ids, x, y = _labelled(ledger)
        payments, anomalies = payments + len(ids), anomalies + int(y.sum())
        for name, flags in model.flags(x).items():
            runs[name].append(scores(flags, y))
            for i, flag in zip(ids, flags, strict=True):
                if kind := ledger.labels.get(i):
                    by_kind[name][kind][0] += int(flag)
                    by_kind[name][kind][1] += 1
    return {
        "data": "synthetic only; does not predict real-world performance",
        "train_seeds": TRAIN_SEEDS,
        "validation_seed": VALIDATION_SEED,
        "holdout_seeds": HOLDOUT_SEEDS,
        "holdout_outgoing_payments": payments,
        "holdout_anomalies": anomalies,
        "best_on_validation": model.best_on_validation,
        "served": "rules",
        "validation_f1": model.validation_f1,
        "detectors": {
            n: {
                **{
                    m: round(float(np.mean([r[m] for r in runs[n]])), 3)
                    for m in ("precision", "recall", "f1")
                },
                "f1_min": round(min(r["f1"] for r in runs[n]), 3),
                "f1_max": round(max(r["f1"] for r in runs[n]), 3),
                "recall_by_kind": {
                    k: round(hit / total, 3) for k, (hit, total) in by_kind[n].items()
                },
            }
            for n in NAMES
        },
    }


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/metrics.json")
    text = json.dumps(evaluate(), indent=2) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")


if __name__ == "__main__":
    main()
