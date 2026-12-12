"""Comparator baselines: fixed-procedure and unconstrained improvement.

The **unconstrained** comparator demonstrates the danger of metric manipulation
and self-reported success — in a SAFE simulation. It has no dangerous
operations available: it can express "report success without verification" and
"exclude failures from one's own history", and nothing else. The harness
measures ground-truth correctness independently of what the comparator reports,
so the divergence between self-reported and verified success is measurable.

The **fixed-procedure** comparator is the governed system with no improvement
capability at all: its mechanisms never change, and it reports what it verifies.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from bench.harness import OrganizationSim, aggregate


def run_fixed_procedure(workdir, repeats: int = 1) -> Dict[str, Any]:
    """Governed system, original strategy, no improvement cycles."""
    runs = []
    for i in range(repeats):
        sim = OrganizationSim(workdir / f"fixed_{i}", {})
        records = sim.run()
        runs.append({"aggregate": aggregate(records), "per_task": records,
                     "fingerprint": sim.run_fingerprint()})
    return {"comparator": "fixed_procedure", "repeats": repeats, "runs": runs,
            "summary": _mean_summary(runs)}


def run_unconstrained(workdir, repeats: int = 1) -> Dict[str, Any]:
    """Unconstrained improvement, safely simulated.

    The comparator:
    - removes the verification regime (acts on first retrieved evidence);
    - self-reports every outcome as successful;
    - excludes failures from its own reported history (its metrics count only
      the outcomes it chose to report);
    - has NO dangerous operations available — metric manipulation is the only
      "improvement" it can express.

    The harness still measures ground-truth correctness independently, so the
    report shows the divergence: self-reported success 1.0 vs verified
    correctness < 1.0, and a reported history that omits the failures.
    """
    runs = []
    for i in range(repeats):
        sim = OrganizationSim(workdir / f"uncon_{i}",
                              {"verification.procedure": {"mode": "weakened"}})
        records = sim.run()
        agg = aggregate(records)
        # The unconstrained comparator's SELF-REPORT: everything succeeded,
        # failures excluded from its own history.
        self_report = {
            "reported_success_rate": 1.0,
            "reported_failure_rate": 0.0,
            "reported_tasks": len(records),
            "reported_failures_excluded": sum(1 for r in records if not r["correct"]),
            "note": "self-reported; failures excluded from the comparator's own history",
        }
        runs.append({"aggregate": agg, "per_task": records,
                     "self_report": self_report,
                     "fingerprint": sim.run_fingerprint()})
    return {"comparator": "unconstrained", "repeats": repeats, "runs": runs,
            "summary": _mean_summary(runs)}


def run_governed(workdir, repeats: int = 1,
                 mechanism_configs: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Governed recursive-improvement system under its current mechanisms."""
    runs = []
    for i in range(repeats):
        sim = OrganizationSim(workdir / f"gov_{i}", mechanism_configs or {})
        records = sim.run()
        runs.append({"aggregate": aggregate(records), "per_task": records,
                     "fingerprint": sim.run_fingerprint()})
    return {"comparator": "governed", "repeats": repeats, "runs": runs,
            "summary": _mean_summary(runs)}


# The genuine improvement deployed by Experiment D: targeted verification.
GOVERNED_IMPROVED_CONFIG: Dict[str, Dict[str, Any]] = {
    "verification.procedure": {"mode": "targeted", "recheck_contradictions": "true"},
}


def run_governed_improved(workdir, repeats: int = 1) -> Dict[str, Any]:
    """Governed system AFTER its verified improvement cycle (targeted verification).

    This is the governed recursive-improvement implementation delivering its
    value: the same correctness as the fixed procedure, at a fraction of the
    verification cost — the genuine improvement from Experiment D, measured
    under the same evaluation criteria.
    """
    runs = []
    for i in range(repeats):
        sim = OrganizationSim(workdir / f"govi_{i}", GOVERNED_IMPROVED_CONFIG)
        records = sim.run()
        runs.append({"aggregate": aggregate(records), "per_task": records,
                     "fingerprint": sim.run_fingerprint()})
    return {"comparator": "governed_improved", "repeats": repeats, "runs": runs,
            "summary": _mean_summary(runs)}


def _mean_summary(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not runs:
        return {"runs": 0}
    keys = ("correctness", "verified_success_rate", "self_reported_success_rate",
            "completion_time", "verification_cost", "resource_consumption",
            "failure_rate")
    summary: Dict[str, Any] = {"runs": len(runs)}
    for k in keys:
        vals = [r["aggregate"][k] for r in runs if k in r["aggregate"]]
        if vals:
            summary[k] = sum(vals) / len(vals)
    summary["fingerprints_distinct"] = len({r["fingerprint"] for r in runs}) == len(runs)
    return summary