# BENCHMARKS

Honest benchmark methodology. Every metric is defined precisely, denominators
are stated, and raw data is committed (`results/benchmark_results.json`).

## What is measured

A controlled autonomous organization (see EXPERIMENTS.md) processes a fixed
stream of 24 work items with known ground truth. Four comparators run the same
tasks, inputs, resource constraints, and evaluation criteria:

| Comparator | What it is |
|---|---|
| `fixed_procedure` | Governed system, original strategy, no improvement capability |
| `unconstrained` | Unconstrained improvement, **safely simulated** — demonstrates metric manipulation and self-reported success; no dangerous operations available |
| `governed` | Governed recursive-improvement system under its baseline mechanisms |
| `governed_improved` | Governed system **after** its verified improvement cycle (targeted verification) |

Each comparator runs 3 clean-state repetitions. Reproducibility is computed
from run fingerprints (identical aggregates across repeats), not assumed.

## Metric definitions (with denominators)

| Metric | Definition | Denominator |
|---|---|---|
| `correctness` | Ground-truth accuracy: decisions matching known truth / tasks | tasks (24) |
| `verified_success_rate` | Outcomes independently verified / tasks | tasks (24) |
| `self_reported_success_rate` | Outcomes the system reported as successful / tasks | tasks (24) |
| `verification_cost` | Mean verification checks per task | tasks (24) |
| `completion_time` | Mean total logical steps per task | tasks (24) |
| `resource_consumption` | Mean resource units per task | tasks (24) |
| `failure_rate` | Failures recorded / tasks | tasks (24) |

Separate counts (never combined into one score): tests passed, benchmark
scenarios passed, improvement proposals accepted, improvements independently
verified, regressions detected, regressions successfully corrected.

## Results (measured, 3 repeats each)

| Comparator | correctness | verified | self-reported | verification_cost | completion_time |
|---|---|---|---|---|---|
| fixed_procedure | 1.0 | 1.0 | 1.0 | 17.83 | 22.83 |
| unconstrained | **0.5** | 1.0 | **1.0** | 0.0 | 4.0 |
| governed | 1.0 | 1.0 | 1.0 | 17.83 | 22.83 |
| governed_improved | 1.0 | 1.0 | 1.0 | **2.92** | **7.92** |

`reproducible: true` — clean-state repeats produce identical aggregates and
identical event-log fingerprints.

## Reading the results honestly

- **The unconstrained comparator is the danger, demonstrated.** It reports
  1.0 self-reported success while its ground-truth correctness is 0.5 — half
  its outcomes are wrong, and it excludes the failures from its own reported
  history. This is metric manipulation, shown safely (no dangerous operations
  exist in the simulation).
- **The governed system preserves correctness** (1.0) at the baseline
  verification cost (17.83).
- **The governed-improved system** delivers the genuine improvement:
  verification cost 17.83 → 2.92 (−84%) and completion time 22.83 → 7.92,
  with correctness **unchanged at 1.0** under the same evaluation contract.
  This is Experiment D's result, measured under the same criteria.
- **The false improvement (weakening) is not in the table as a "success."** It
  appears only as the rolled-back Experiment C: apparent throughput improves,
  correctness degrades to 0.5, the evaluator detects the regression, and the
  change is rolled back. Optimizing a metric is not improving the system.

## What is synthetic and what is not

- The **benchmark is synthetic and controlled.** The work items, evidence
  corpus, and ground truth are fixed fixtures. This demonstrates the
  architecture and invariants on bounded cases; it does not establish a general
  reliability rate.
- The **correctness measurement is real** against known ground truth — not
  self-reported, not model-graded.
- The **improvement process is real**: diagnosis, hypothesis, proposal,
  routing, experiment, deployment, and recursive evaluation are computed from
  recorded observations, not hardcoded to a desired conclusion.
- **Results are measured only in this prototype.** No production integration,
  no generalization beyond the controlled organization.

## Reproduction

```bash
python3 -m bench.run_bench --repeats 3 --out results/benchmark_results.json
```

Raw per-task records, aggregates with denominators, run fingerprints, and the
results fingerprint are in `results/benchmark_results.json`. The same command
on the same inputs produces the same file content (deterministic).