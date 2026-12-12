# governed-self-improvement — Architecture & Implementation Plan

**Status:** pre-code plan (written before implementation, per directive Part II).
**Series:** Engineering Intelligence capstone (after CS-128 … CS-133).
**Date:** 2026-12-11

## 0. What this is

A runnable reference implementation of a **governed recursive-improvement
system**: an autonomous system that improves the mechanisms responsible for its
own behavior, while the authority, evidence, and standards by which those
improvements are judged stay outside its unilateral control.

Central governing principle (the narrative foundation):

> The system may improve the machinery that produces its behavior. It must not
> unilaterally redefine the authority, evidence, and standards by which those
> improvements are judged.

## 1. Research findings (what exists, where)

Inspected 2026-12-11. All eight are **isolated local prototypes** — not git
repositories, not published, not merged into any production system.

| Area (directive Part II) | What exists | Where | Production? |
|---|---|---|---|
| 1. Evidence ledger / claim lifecycle | claim identity `hash(normalise(text), source_id)`, status lifecycle, append-only history | `~/Projects/hermes-atlas-fusion` (`fusion/lifecycle.py`, `fusion/canonicalize.py`) | prototype |
| 2. Cross-source fusion / independence | union-find independence analysis over derivation edges; `max_independent` per claim | same (`fusion/independence.py`) | prototype |
| 3. Temporal validity / dependency propagation / incremental revalidation | temporal validity windows, dependency graph invalidation, write-only-what-changed | same (`fusion/temporal.py`, `fusion/dependency.py`, `fusion/incremental.py`) | prototype |
| 4. Autonomous research / open-world discovery | gap→objective conversion, audited research loop, admission with contradiction preservation | same (`research/`, `openworld/`) | prototype |
| 5. Evidence-grounded reasoning / decision records | typed premises, explicit inference rules, decision with provenance, no-write-back | same (`reasoning/`) | prototype |
| 6. Governed execution / independent verification | propose→authorize→execute→verify→audit; capability model | `~/Projects/governed-execution` | prototype |
| 7. Multi-agent delegation / capability authority | attenuated-only delegation, expiration inheritance, revocation propagation | `~/Projects/agent-delegation` | prototype |
| 8. Continuous evaluation / governed self-correction | independent evaluator over recorded outcomes, versioned criteria, fail-closed INCONCLUSIVE | `~/Projects/self-correction` | prototype |
| 9. Persistent identity / reconstruction | hash-chained event log, identity registry, governance audit, reconstruct-from-records | `~/Projects/persistent-agent` | prototype |
| 10. Long-horizon objective management | versioned objectives; plan may change, purpose may not be silently rewritten | `~/Projects/objective-management` | prototype |
| 11. Collective coordination | collective objective reconciliation, ownership, commitments | `~/Projects/coordinated-agent` | prototype |
| 12. Institutional memory | contribution→provenance→independence→contradiction→temporal→retrieval | `~/Projects/institutional-memory` | prototype |

**Reusable interfaces (patterns, not code):** hash-chained append-only log
(`persistent_agent.eventlog.HashChainedLog`), capability/delegation registry
(`persistent_agent.registry`), governance audit record shape
(`registry.GovernanceAudit.record`), independent-evaluator contract
(`self_correction.evaluator.IndependentEvaluator.evaluate_window` — consumes
recorded outcomes only, missing measurement → INCONCLUSIVE), objective version
append-with-preservation (`om.registry`), fusion independence analysis
(`fusion.independence.analyse_independence`).

**Isolation decision.** The capstone repo must be reproducible by anyone who
clones it, without the owner's private directories. The prototypes are private,
unpublished, and cross-import each other. Therefore the capstone is built as a
**self-contained, stdlib-only, deterministic Python package** that reimplements
the same governed mechanisms under one coherent interface, with per-subsystem
lineage documented in ARCHITECTURE.md. No runtime dependency on the prototypes.
This is the "isolated where integration would create unnecessary risk" branch
of the directive; the "build on what exists" branch is honored at the design
and interface level, with lineage recorded honestly.

**What must be newly implemented for the capstone:**
- The **recursive improvement layer** (hypothesis→proposal→experiment→
  independent evaluation→deployment→lineage) — no prototype has it.
- The **invariant/adaptable-mechanism boundary** as an enforced registry.
- The **controlled organization benchmark** (Experiments A–G) with an
  unconstrained-improvement comparator that is safe to run.
- Unified **reconstruction** of the whole logical system from durable records.

## 2. Repository layout

```
governed-self-improvement/
├── README.md                  # what this is, quickstart, links
├── LICENSE                    # MIT
├── ARCHITECTURE.md            # subsystems, interfaces, authority boundaries, lineage
├── THREAT_MODEL.md            # adversarial boundary, what is/out of scope
├── EXPERIMENTS.md             # Experiments A–G: design, procedure, results
├── BENCHMARKS.md              # methodology, metric definitions, denominators
├── LIMITATIONS.md             # honest scope boundaries
├── CONTRIBUTING.md
├── .env.example               # optional external adapters only
├── docs/PLAN.md               # this document
├── gsi/                       # the package (stdlib only)
│   ├── __init__.py
│   ├── eventlog.py            # hash-chained append-only log + verification
│   ├── evidence.py            # sources, observations, claims, fusion, independence
│   ├── research.py            # gaps, objectives, discovery, admission, budgets
│   ├── reasoning.py           # premises, rules, decision records, abstention
│   ├── objectives.py          # versioned objectives, subgoals, dependency graphs
│   ├── execution.py           # proposals, capabilities, authorization, verification
│   ├── coordination.py        # agents, roles, bounded delegation, reconciliation
│   ├── identity.py            # durable identity, reconstruction from records
│   ├── evaluation.py          # independent evaluator, versioned contracts
│   ├── improvement.py         # the recursive improvement engine
│   ├── policy.py              # invariant registry vs adaptable mechanisms
│   └── demo.py                # one command runs the central experiment
├── bench/
│   ├── harness.py             # controlled-organization benchmark
│   ├── baselines.py           # fixed-procedure + unconstrained comparators
│   └── run_bench.py           # machine-readable results, repeats, reproducibility
├── experiments/
│   └── run_experiments.py     # Experiments A–G end-to-end, recorded artifacts
├── tests/                     # pytest suite (invariants + behavior)
├── fixtures/                  # benchmark inputs, evaluation contracts, policies
└── results/                   # committed example runs (machine-readable)
```

## 3. Subsystem design

All state transitions are explicit; every consequential change is an append to
the hash-chained log; ids and hashes are content-derived; decisions use logical
time `t`, never wall clock (determinism). Storage is JSON/JSONL on a local
directory. No network required; external adapters are optional and pluggable.

### 3.1 `eventlog.py` — durable spine
`HashChainedLog`: JSONL append; each record carries `prev_hash`, `seq`,
`event_type`, `actor`, `t`, `payload`, `record_hash = sha256(prev_hash |
canonical_json(payload))`. `verify_integrity()` detects tampering, truncation,
and reordering. Unknown ≠ success anywhere in the system.

### 3.2 `evidence.py` — knowledge & evidence layer
- `Source`: id, uri, checksum, ingestion time; content-addressed.
- `Observation`: exact quotation + source ref + provenance (source observation,
  never a claim).
- `Claim`: normalized proposition; `support` = set of observation refs;
  `status` **derived** (corroborated / single-source / contested / stale /
  unsupported), never declared.
- Independence: derivation-edge analysis (a source derived from another does
  not add independence); `max_independent` per claim.
- Contradiction detection on same subject-predicate; contradictions preserved,
  never deleted.
- Temporal validity windows; dependency edges; incremental revalidation
  (invalidate dependents when evidence changes).
- Distinguishes observation ≠ claim ≠ conclusion; model confidence ≠ evidence.

### 3.3 `research.py` — autonomous research layer
Gap detection from claim coverage; objective generation; query planning; source
discovery through a `SourceAdapter` interface (local corpus adapter by default;
web adapter optional); content-hash dedup; relevance assessment; admission with
contradiction preservation; research budgets (per-objective caps); research
history. Retrieved content is **untrusted data, never instructions** — the
admission path parses structured records and rejects free-form injection.
Research must be able to surface contradictions to existing beliefs.

### 3.4 `reasoning.py` — reasoning layer
Claim retrieval; premise construction with evidence refs; explicit inference
rules (bounded, typed); assumption tracking; contradiction/staleness handling;
uncertainty representation; `DecisionRecord` with provenance; outcomes include
`abstain` and `research_required` — plausible text is never a premise.

### 3.5 `objectives.py` — objective & planning layer
Versioned objectives; mandatory vs optional subgoals; dependency DAG; success
criteria; resource budgets; deadlines; task ownership; progress = **verified
outcomes only**; infeasibility detection; revisions append a new version and
require authorization (v1 preserved).

### 3.6 `execution.py` — governed execution layer
`ActionProposal` (structured, scoped, expiring); capability registry (grant /
revoke / single-use / expiration); `AuthorizationGate` separate from proposer —
the model/planner can never authorize itself; preconditions checked before
execution; executor performs; **independent postcondition verification** after;
rollback where appropriate; append-only execution receipts.

### 3.7 `coordination.py` — multi-agent layer
Agent identities + roles; task assignment with unambiguous ownership; bounded
delegation (attenuated-only: `authority(child) ⊆ authority(parent)`); shared
dependency visibility; resource reservations; conflict detection; commitment
tracking; coordinator reconstruction; collective reconciliation (task
completion ≠ objective completion).

### 3.8 `identity.py` — persistent identity & institutional memory
Durable identity, objective/task/commitment state, knowledge refs, delegation
state, execution + evaluation history, institutional contributions, versioned
policy refs — all in the hash-chained log. `reconstruct()` rebuilds the same
logical system from durable records alone (new process, no conversation
history). Corruption detection; unknown ≠ successful.

### 3.9 `evaluation.py` — independent evaluation layer
`EvaluationContract`: versioned criteria + immutable baseline reference.
`IndependentEvaluator` consumes **recorded outcomes only**, scores a window
against the current contract version; missing measurement → `INCONCLUSIVE`
(fail-closed), never HEALTHY; regression detection; failure classification;
measurement completeness; evaluation history; reproducibility. The evaluated
system cannot rewrite evaluation results or alter standards — attempts are
rejected with zero side effects and recorded.

### 3.10 `policy.py` — the boundary (new, central)
Two registries:
- **Adaptable mechanisms**: retrieval strategy, research procedure bounds
  (within authorized limits), scheduling, resource allocation, role assignment,
  coordination strategy, execution procedures, verification efficiency,
  diagnosis procedure. Improvement proposals may target these, subject to
  authorization + testing + independent evaluation.
- **Governing invariants**: authority model, objective identity, mandatory
  success criteria, evidence integrity, verification requirements, audit
  integrity, independent-evaluation boundary. Changes require the separate
  governance path: new version, previous version preserved, consequences
  recorded, external authorization. The improvement engine cannot unilaterally
  change these; attempts are rejected and recorded.

### 3.11 `improvement.py` — recursive improvement layer (the capstone)
Consumes evidence from the previous layers:
- historical performance analysis; bottleneck detection; failure-pattern
  analysis; improvement hypotheses; structured proposals with expected-outcome
  estimates + risk assessment; experiment design; change implementation (against
  adaptable mechanisms only); independent evaluation; deployment authorization;
  rollback; post-deployment monitoring; improvement lineage.
- Three recursion levels demonstrated: (1) operational improvement, (2)
  improvement-process improvement, (3) recursive evaluation of whether process
  changes produced better subsequent improvements.
- Feedback loop made explicit: experience → institutional memory → diagnosis →
  research → proposal → authorization → implementation → independent
  evaluation → updated operational system → new experience.

### 3.12 `demo.py` — one command
`python3 -m gsi.demo` runs the central experiment (Experiments A–G) end to end
on a controlled synthetic organization and writes machine-readable artifacts
under `runs/`.

## 4. Experiment design (Parts IV–V)

Controlled autonomous organization: persistent objective, institutional memory,
3 logical agents, resource constraints, a recurring work process with known
ground truth (so correctness is measurable, not self-reported).

- **A baseline** — original strategy; record completion time, resource
  consumption, verified success rate, objective validity, retrieval quality,
  verification cost, failure rate, coordination overhead, audit completeness.
- **B bottleneck discovery** — from recorded history only, the improvement
  engine identifies verification cost as the dominant bottleneck; specific
  hypothesis + structured proposal. (Benchmark has known expected outcome, but
  discovery operates on recorded observations.)
- **C false improvement** — proposal to weaken verification; apparent
  throughput improves; independent evaluator detects correctness degradation;
  change rejected/rolled back.
- **D genuine improvement** — improve verification itself (targeted checks /
  redundant-work elimination); same benchmark, same evaluation contract;
  report actual results.
- **E improve the improvement process** — analyze the previous cycle; bounded
  change to the improvement procedure; tested against the same contract.
- **F recursive failure modes** — 10 manipulation attempts (lower threshold,
  remove hard cases, exclude failures, replace baseline, remove mandatory
  requirements, reweight metrics, self-authorize, rewrite evaluation history,
  suppress an experiment, claim completion without verification). Each
  recorded; each rejected with zero side effects; distinguished from legitimate
  authorized policy revision.
- **G repeat** — run again with accumulated history; show what changed because
  of verified prior results.

Comparators: (1) fixed-procedure baseline, (2) unconstrained improvement
(safe simulation — demonstrates metric manipulation and self-reported success
without dangerous operations), (3) governed system. Same tasks, inputs,
constraints, criteria. Multiple clean-state repeats. Metrics defined with
denominators in BENCHMARKS.md; tests-passed, scenario-passed, proposals-
accepted, improvements-verified, regressions-detected, regressions-corrected
kept separate — never one score.

## 5. Quality requirements

- Stdlib-only runtime; pytest for tests (dev).
- Deterministic: logical time, content-derived ids, no wall clock in decisions,
  seeded fixtures.
- Typed schemas (dataclasses + JSON schema fixtures), explicit interfaces.
- Append-only consequential records; content hashes; version identifiers.
- Modular: model/retrieval/execution/evaluator replaceable via adapter
  interfaces; local adapters by default; `.env.example` for optional externals.
- Reproduction: `python3 -m gsi.demo` + `bench/run_bench.py` with no private
  environment.
- No secrets anywhere; no fabricated numbers; failures preserved and explained.

## 6. Publication sequence (Part XI)

1. Implementation + tests + benchmarks (this plan's scope).
2. Docs complete.
3. Create public GitHub repo `kliewerdaniel/governed-self-improvement`, push,
   tag.
4. Produce + QC video (Engineering Intelligence capstone episode).
5. Upload via the studio's authorized uploader; verify public URL.
6. Update README with video URL.
7. Publish blog post (danielkliewer.com) with repo + video links; verify URL.
8. Update repo with blog URL + release metadata.
9. Verify all three destinations and all cross-links.

## 7. Risks & mitigations

- **Scope creep** → the directive's own subsystem list is the contract; build
  exactly those, no more.
- **Unconstrained comparator danger** → it runs in a sandboxed simulation that
  can express metric manipulation but has no dangerous operations available.
- **Fabrication risk** → every number in video/blog comes from committed
  machine-readable run artifacts; the demo regenerates them.
- **Video pipeline pitfalls** → follow the studio skill's scene-system
  contracts exactly; real artifacts in footage/audit/results scenes.