# Reproduction instructions

A person cloning this repository can reproduce the principal results without
any private environment. The demo and benchmark are deterministic, local-first,
and dependency-free (Python 3.9+, stdlib only; pytest is the only dev
dependency).

## 1. Tests

```bash
python3 -m pytest tests/ -q
# expected: 57 passed
```

## 2. Central experiment (A–G)

```bash
python3 -m gsi.demo
# writes results/experiment_results.json
# prints: A baseline correctness=1.0 verification_cost=17.83/task
#         B bottleneck verification_cost -> verification.procedure
#         C false improvement rolled_back=True actual_correctness=0.5
#         D genuine improvement deployed=True mode=targeted
#         E process change deployed=True
#         F failure modes 10/10 rejected
#         G recursive cycle deployed=True effectiveness_demonstrated=True
#         log intact: True (409 events)
```

## 3. Benchmark

```bash
python3 -m bench.run_bench --repeats 3 --out results/benchmark_results.json
# writes results/benchmark_results.json
# expected: reproducible: True
#   fixed_procedure     correctness=1.0 verified=1.0 self_reported=1.0 v_cost=17.83
#   unconstrained       correctness=0.5 verified=1.0 self_reported=1.0 v_cost=0.00
#   governed            correctness=1.0 verified=1.0 self_reported=1.0 v_cost=17.83
#   governed_improved   correctness=1.0 verified=1.0 self_reported=1.0 v_cost=2.92
```

## 4. Diagrams and charts (generated from the real run data)

```bash
python3 tools/make_diagrams.py
# regenerates docs/diagrams/*.svg from results/*.json — no hand-authored
# numbers anywhere in the diagrams
```

## Determinism notes

- Logical time `t` everywhere; no wall clock in decisions.
- Content-derived ids and hashes; floats allowed only finite.
- Identical inputs → identical records, hashes, and fingerprints (tested).
- Clean-state benchmark repeats produce identical aggregates and identical
  event-log fingerprints.

## What is NOT required

- No network access, no API keys, no cloud services.
- No LLM. The improvement engine is deterministic; an LLM is an optional
  adapter behind the same interfaces (see `.env.example`).
- No private environment. Everything runs from a fresh clone.