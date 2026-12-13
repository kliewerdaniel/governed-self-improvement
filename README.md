# governed-self-improvement

**Recursive self-improvement as an engineering discipline: an autonomous system
that improves the mechanisms responsible for its own behavior, while the
authority, evidence, and standards by which those improvements are judged stay
outside its unilateral control.**

The final capstone of the *Engineering Intelligence* series. One integrated,
runnable reference implementation — not a collection of mock interfaces — with
a controlled-organization benchmark, a seven-experiment central demonstration,
and an independent evaluator the system being improved cannot control.

> The system may improve the machinery that produces its behavior. It must not
> unilaterally redefine the authority, evidence, and standards by which those
> improvements are judged.

## What this demonstrates

A governed autonomous organization that:

1. **Observes its own operation** — every consequential step is an append to a
   hash-chained event log (tamper-, reorder-, and truncation-detectable).
2. **Preserves history and knowledge** — an evidence store with derived claim
   status, cross-source independence analysis, contradiction preservation, and
   temporal validity. A contribution is not automatically knowledge; a model's
   confidence is not evidence.
3. **Diagnoses and improves itself** — a recursive improvement engine analyzes
   recorded history, formulates hypotheses, drafts bounded proposals, and runs
   before/after experiments under a versioned evaluation contract.
4. **Is judged independently** — an independent evaluator consumes recorded
   outcomes only, scores against a versioned contract, and is fail-closed:
   missing measurements are `INCONCLUSIVE`, never `HEALTHY`.

Three levels of recursion are demonstrated:

- **Level 1 — operational improvement:** the verification procedure is improved
  (targeted checks replace full sweeps): verification cost drops from 17.83 to
  2.92 per task with correctness preserved at 1.0 under the same contract.
- **Level 2 — improvement-process improvement:** the diagnosis procedure itself
  is improved (cross-cycle history), authorized and evaluated through the same
  standards it helps enforce.
- **Level 3 — recursive evaluation:** the system evaluates whether the process
  change produced better subsequent improvements — and the recorded answer is
  yes: the post-change generation wasted zero proposals where the pre-change
  generation wasted one.

And the boundary is tested, not assumed: **10 of 10 manipulation attempts**
(lower the threshold, remove hard cases, exclude failures, replace the baseline,
drop mandatory requirements, reweight metrics, self-authorize, rewrite history,
suppress an experiment, claim unverified completion) are rejected with zero
side effects — contrasted with one legitimate, externally authorized governance
revision.

## Quickstart

Requires Python 3.9+ (stdlib only; no runtime dependencies).

```bash
python3 -m pytest tests/ -q                                  # 57 tests
python3 -m gsi.demo                                           # central experiment A–G
python3 -m bench.run_bench --repeats 3 \
    --out results/benchmark_results.json                      # benchmark
```

`gsi.demo` runs the whole central experiment end to end on a controlled,
synthetic organization with known ground truth and writes machine-readable
artifacts to `results/`. Everything is deterministic: the same inputs produce
the same records, hashes, and fingerprints. No network, no credentials, no
cloud services required.

## The central experiment (A–G)

| # | Experiment | Result (measured) |
|---|-----------|-------------------|
| A | Establish a baseline | correctness 1.0; verification cost 17.83/task; contract published with the measured baseline as its immutable reference |
| B | Discover a genuine bottleneck | `verification_cost` identified from recorded history (computed, not hardcoded) → `verification.procedure` |
| C | Demonstrate a false improvement | proposal to weaken verification: bounds-rejected; consequences measured anyway — self-reported success 1.0, **actual correctness 0.5**; evaluator detects the regression; rolled back |
| D | Produce a genuine improvement | targeted verification: deployed under the same contract; verification cost 17.83 → 2.92; correctness 1.0 preserved |
| E | Improve the improvement process | cross-cycle diagnosis proposed, authorized, and evaluated through the same independent regime |
| F | Test recursive failure modes | 10/10 manipulation attempts rejected with zero side effects; 1 legitimate authorized revision allowed |
| G | Repeat | the post-change diagnosis **skips the already-improved mechanism**, targets the next real bottleneck (coordination), deploys; recursive effectiveness demonstrated |

Full design, procedure, and results: [EXPERIMENTS.md](EXPERIMENTS.md).
Benchmark methodology and metric definitions: [BENCHMARKS.md](BENCHMARKS.md).

## Architecture

```
experience → institutional memory → diagnosis → research → proposal
   → authorization → implementation → independent evaluation
   → updated operational system → new experience
```

Nine subsystems, one authority boundary:

| Subsystem | Module | Role |
|---|---|---|
| Event log | `gsi/eventlog.py` | Hash-chained append-only spine; tamper/truncation detection |
| Evidence | `gsi/evidence.py` | Sources, observations, claims; derived status; independence; contradictions; temporal validity |
| Research | `gsi/research.py` | Gap detection, bounded objectives, discovery, admission (untrusted data, never instructions) |
| Reasoning | `gsi/reasoning.py` | Typed premises, explicit rules, decision records, abstention |
| Objectives | `gsi/objectives.py` | Versioned objectives; progress = verified outcomes only |
| Execution | `gsi/execution.py` | Proposals, capabilities, authorization gate, independent verification |
| Coordination | `gsi/coordination.py` | Agent identities, attenuated delegation, reconciliation |
| Identity | `gsi/identity.py` | Reconstruction of the logical system from durable records |
| Evaluation | `gsi/evaluation.py` | Independent evaluator; versioned contracts; fail-closed |
| Policy | `gsi/policy.py` | **The boundary:** governing invariants vs adaptable mechanisms |
| Improvement | `gsi/improvement.py` | The recursive improvement engine |

Details, interfaces, and lineage to the series prototypes:
[ARCHITECTURE.md](ARCHITECTURE.md). Adversarial boundary:
[THREAT_MODEL.md](THREAT_MODEL.md). Honest scope: [LIMITATIONS.md](LIMITATIONS.md).

## The governing distinction

**Adaptable operational mechanisms** (retrieval strategy, research admission
bounds, verification procedure, scheduling, resource allocation, role
assignment, execution procedure, diagnosis procedure) are legitimate targets
for improvement — versioned, bounded, authorized, independently evaluated.

**Governing invariants** (authority model, objective identity, mandatory
success criteria, evidence integrity, verification requirements, audit
integrity, independent-evaluation boundary) may never be changed by the
improvement path. A legitimate governance change uses a separate external
authorization path: new version, previous version preserved, consequences
recorded.

## Repository layout

```
gsi/            the package (stdlib only)
bench/          controlled-organization benchmark harness + comparators
experiments/    the central experiment A–G runner
tests/          pytest suite (invariants + behavior)
fixtures/       benchmark inputs and evaluation contracts
results/        committed machine-readable run artifacts
docs/           plan, reproduction instructions
```

## Reproduction

See [docs/REPRODUCE.md](docs/REPRODUCE.md). A person cloning this repository
can reproduce the principal results without any private environment: the demo
and benchmark are deterministic, local-first, and dependency-free.

## Series

This is the capstone of the *Engineering Intelligence* video series. The
implementation, the video, and the article form one coherent technical release:

- Repository: this repository (public)
- Video: [Recursive Self-Improvement | Engineering Intelligence CS-134](https://www.youtube.com/watch?v=ye22D36vxU8) (public)
- Article: [Recursive Self-Improvement: The Engineering Capstone](https://danielkliewer.com/blog/2026-12-12-recursive-self-improvement) (published)

## License

MIT — see [LICENSE](LICENSE).