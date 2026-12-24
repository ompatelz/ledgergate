"""Command line: build the demo data, evaluate the detector, serve, or call a tool."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import service, store


def setup() -> None:
    from .detect import DEMO_SEED, DEPLOYED, Detector  # sklearn is only needed here and in evaluate
    from .generate import generate

    detector = Detector()
    ledger = generate(DEMO_SEED, "holdout")
    flags = detector.flag_payments(ledger.payments)
    store.write_ledger(store.data_dir() / "ledger.db", ledger, flags)
    print(
        f"{len(ledger.payments)} synthetic payments, {len(flags)} flagged "
        f"by '{DEPLOYED}' -> {store.data_dir() / 'ledger.db'}"
    )


def evaluate(out: Path) -> None:
    from .detect import evaluate as run

    text = json.dumps(run(), indent=2) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text, end="")


def main() -> None:
    parser = argparse.ArgumentParser(prog="ledgergate")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="generate synthetic data, train, score")
    sub.add_parser("evaluate", help="measure detectors on the holdout seeds").add_argument(
        "--out", type=Path, default=Path("docs/metrics.json")
    )
    serve = sub.add_parser("serve", help="run the web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    call = sub.add_parser("call", help="call a tool without an AI client")
    call.add_argument("tool")
    call.add_argument("--role", required=True, choices=service.ROLE_TOOLS)
    call.add_argument("--args", default="{}", help='JSON object, e.g. {"limit": 5}')
    sub.add_parser("verify-audit", help="check the audit log hash chain")
    args = parser.parse_args()

    if args.command == "setup":
        setup()
    elif args.command == "evaluate":
        evaluate(args.out)
    elif args.command == "serve":
        import uvicorn

        store.open_ledger().close()
        uvicorn.run("ledgergate.web:app", host=args.host, port=args.port)
    elif args.command == "call":
        try:
            params = json.loads(args.args)
            if not isinstance(params, dict):
                raise ValueError("--args must be a JSON object")
            print(json.dumps(service.call(args.role, args.tool, params, "cli"), indent=2))
        except (service.Denied, ValueError, RuntimeError) as error:
            sys.exit(str(error))
    elif args.command == "verify-audit":
        ok = store.verify_audit()
        print("audit chain intact" if ok else "AUDIT CHAIN BROKEN")
        sys.exit(0 if ok else 1)
