"""
CodeGuardian AI - unified training CLI (Phase 7).

A single reproducible entrypoint for every language's model, with a fixed
seed and a fast --smoke mode that never touches the production model
artifacts (every trainer writes smoke output to its own `_smoke_test`
sibling directory - see each module for the exact path).

Usage:
  python -m app.ml.train --lang python                        # synthetic bug-injection data (current production model)
  python -m app.ml.train --lang python --dataset cvefixes      # real data (Phase 7b - raises until trained)
  python -m app.ml.train --lang javascript                     # real data (Phase 7b - raises until trained; JS has no synthetic fallback trainer)
  python -m app.ml.train --lang c                               # real data (DiverseVul, already trained - this re-runs it)
  python -m app.ml.train --lang <any> --smoke                   # <60s pipeline sanity check, writes to a separate dir
  python -m app.ml.train --lang <any> --seed 7                  # reproducible with a different seed

This module only parses arguments and delegates - the actual training
logic lives in train_python.py / train_cvefixes.py / train_c.py, each
independently runnable too (`python -m app.ml.train_c`, etc.) for anyone
following this repo's history before this dispatcher existed.
"""
from __future__ import annotations

import argparse


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", required=True, choices=["python", "javascript", "c"])
    ap.add_argument("--dataset", default=None, choices=[None, "synthetic", "cvefixes", "diversevul"],
                    help="python: 'synthetic' (default) or 'cvefixes'. javascript/c always use their "
                         "real dataset - this flag is accepted for them only as a no-op for symmetry.")
    ap.add_argument("--smoke", action="store_true", help="<60s pipeline sanity check; never overwrites the production model.")
    ap.add_argument("--cap", type=int, default=None, help="Cap rows used (c only, passed through to train_c.py).")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    if args.lang == "c":
        from . import train_c
        train_c.train(smoke=args.smoke, cap=args.cap, seed=args.seed)
    elif args.lang == "python" and args.dataset in (None, "synthetic"):
        from . import train_python
        train_python.train(smoke=args.smoke, seed=args.seed)
    else:
        from . import train_cvefixes
        train_cvefixes.train(args.lang, smoke=args.smoke, seed=args.seed)


if __name__ == "__main__":
    main()
