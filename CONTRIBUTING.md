# CONTRIBUTING

Thanks for your interest in improving this project.

## Ground rules

1. **The governance boundary is not a feature request.** Changes that would let
   the improvement path reach a governing invariant, alter an evaluation
   contract without the external token, or declare a claim status are out of
   scope by design. If you believe a boundary is wrong, open an issue with the
   reasoning — do not patch around it.
2. **Every consequential change is an append.** Do not add code that mutates or
   deletes audit records. Corrections are new timestamped entries.
3. **Fail closed.** New ambiguous paths must resolve to UNKNOWN /
   INCONCLUSIVE / rejected, never to success.
4. **No fabricated numbers.** Tests, benchmarks, and docs must reflect real
   execution. If a result changes, regenerate every derived artifact.

## Development setup

```bash
git clone <this repo> && cd governed-self-improvement
python3 -m pytest tests/ -q        # 57 tests, stdlib + pytest only
python3 -m gsi.demo                # central experiment A–G
python3 -m bench.run_bench --repeats 3 --out results/benchmark_results.json
```

Requires Python 3.9+. The runtime has no dependencies; pytest is the only dev
dependency.

## Before opening a PR

- `python3 -m pytest tests/ -q` passes.
- `python3 -m gsi.demo` runs and the log reports `intact: True`.
- Any new invariant has a test that fails closed.
- Any new benchmark metric has a definition with a denominator in
  BENCHMARKS.md.
- Docs match actual behavior (no capability claimed that is not implemented).

## Commit style

Small, logical commits. Reference the experiment or test that exercises the
change. Do not commit credentials, API keys, or private information.