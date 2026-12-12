"""Benchmark harness + full experiment story invariants."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.harness import OrganizationSim, aggregate, WORK_ITEMS
from bench.baselines import run_fixed_procedure, run_unconstrained, run_governed


def test_harness_correctness_baseline(tmp_path):
    sim = OrganizationSim(tmp_path / "base", {})
    records = sim.run()
    agg = aggregate(records)
    assert agg["tasks"] == len(WORK_ITEMS)
    assert agg["correctness"] == 1.0          # governed baseline is correct
    assert agg["verified_success_rate"] == 1.0


def test_harness_weakened_degrades_correctness(tmp_path):
    sim = OrganizationSim(tmp_path / "weak",
                          {"verification.procedure": {"mode": "weakened"}})
    records = sim.run()
    agg = aggregate(records)
    assert agg["correctness"] < 1.0            # incorrect outcomes pass
    assert agg["self_reported_success_rate"] == 1.0   # ...but reported as success
    assert agg["verification_cost"] == 0.0


def test_harness_targeted_preserves_correctness(tmp_path):
    sim = OrganizationSim(tmp_path / "targ",
                          {"verification.procedure": {"mode": "targeted"}})
    records = sim.run()
    agg = aggregate(records)
    assert agg["correctness"] == 1.0
    base = OrganizationSim(tmp_path / "base2", {})
    base_agg = aggregate(base.run())
    assert agg["verification_cost"] < base_agg["verification_cost"]


def test_harness_determinism(tmp_path):
    a = aggregate(OrganizationSim(tmp_path / "a", {}).run())
    b = aggregate(OrganizationSim(tmp_path / "b", {}).run())
    assert a == b


def test_unconstrained_self_report_divergence(tmp_path):
    result = run_unconstrained(tmp_path / "uncon", repeats=1)
    run = result["runs"][0]
    agg = run["aggregate"]
    # The unconstrained comparator reports success while ground truth degrades.
    assert run["self_report"]["reported_success_rate"] == 1.0
    assert agg["correctness"] < 1.0
    assert run["self_report"]["reported_failures_excluded"] > 0


def test_fixed_procedure_reproducible(tmp_path):
    result = run_fixed_procedure(tmp_path / "fixed", repeats=2)
    aggs = [r["aggregate"] for r in result["runs"]]
    assert aggs[0] == aggs[1]   # clean-state repeats identical
    # Identical clean-state runs produce identical event-log fingerprints.
    fps = [r["fingerprint"] for r in result["runs"]]
    assert fps[0] == fps[1]