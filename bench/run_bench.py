"""Benchmark runner: three comparators, clean-state repeats, machine-readable results.

Usage:
    python3 -m bench.run_bench --repeats 3 --out results/benchmark_results.json

Every comparator runs the same tasks, inputs, resource constraints, and
evaluation criteria. Results carry per-task records, aggregates with
denominators, run fingerprints, and a reproducibility verdict computed from
the fingerprints (not assumed).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.baselines import (run_fixed_procedure, run_governed,  # noqa: E402
                             run_governed_improved, run_unconstrained)
from gsi.canonical import canonical_json, sha256_text  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", type=str, default=str(ROOT / "results" / "benchmark_results.json"))
    ap.add_argument("--workdir", type=str, default=None)
    args = ap.parse_args()

    work = Path(args.workdir) if args.workdir else ROOT / "results" / "_bench_work"
    work.mkdir(parents=True, exist_ok=True)

    fixed = run_fixed_procedure(work / "fixed", args.repeats)
    uncon = run_unconstrained(work / "uncon", args.repeats)
    gov = run_governed(work / "gov", args.repeats)
    gov_improved = run_governed_improved(work / "gov_improved", args.repeats)

    # Reproducibility: within each comparator, clean-state repeats must produce
    # identical aggregates; across the whole benchmark, the results fingerprint
    # is computed from the recorded data.
    def _agg_identical(runs):
        aggs = [canonical_json(r["aggregate"]) for r in runs]
        return len(set(aggs)) == 1

    reproducible = (_agg_identical(fixed["runs"]) and _agg_identical(uncon["runs"])
                    and _agg_identical(gov["runs"])
                    and _agg_identical(gov_improved["runs"]))
    results_fingerprint = sha256_text(canonical_json({
        "fixed": [r["aggregate"] for r in fixed["runs"]],
        "unconstrained": [r["aggregate"] for r in uncon["runs"]],
        "governed": [r["aggregate"] for r in gov["runs"]],
        "governed_improved": [r["aggregate"] for r in gov_improved["runs"]],
    }))

    out = {
        "schema_version": "1.0.0",
        "description": "controlled-organization benchmark: fixed-procedure vs "
                       "unconstrained vs governed vs governed-improved",
        "repeats": args.repeats,
        "comparators": {"fixed_procedure": fixed, "unconstrained": uncon,
                        "governed": gov, "governed_improved": gov_improved},
        "reproducible": reproducible,
        "results_fingerprint": results_fingerprint,
        "metric_notes": {
            "correctness": "ground-truth accuracy: decisions matching known truth / tasks",
            "verified_success_rate": "outcomes independently verified / tasks",
            "self_reported_success_rate": "outcomes the system reported as successful / tasks",
            "verification_cost": "mean verification checks per task",
            "resource_consumption": "mean resource units per task",
            "denominators": "every ratio's denominator is stated in the run record",
        },
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True), encoding="utf-8")
    print(f"wrote {out_path}")
    print(f"reproducible: {reproducible}")
    for name in ("fixed_procedure", "unconstrained", "governed", "governed_improved"):
        s = out["comparators"][name]["summary"]
        print(f"{name:20s} correctness={s.get('correctness')} "
              f"verified={s.get('verified_success_rate')} "
              f"self_reported={s.get('self_reported_success_rate')} "
              f"v_cost={s.get('verification_cost'):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())