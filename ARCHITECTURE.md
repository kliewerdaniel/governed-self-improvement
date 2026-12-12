# ARCHITECTURE

## 1. What this system is

A runnable reference implementation of a **governed recursive-improvement
system**: an autonomous organization that improves the mechanisms responsible
for its own behavior, while the authority, evidence, and standards by which
those improvements are judged stay outside its unilateral control.

The design obeys one governing principle, enforced structurally rather than by
convention:

> The system may improve the machinery that produces its behavior. It must not
> unilaterally redefine the authority, evidence, and standards by which those
> improvements are judged.

Everything else follows from that: append-only history, derived (never
declared) status, independent verification, versioned evaluation contracts,
and a policy boundary between adaptable mechanisms and governing invariants.

## 2. The feedback loop

The recursive property is that improvements affect the mechanisms used in
subsequent improvement cycles. The loop, made explicit:

```
experience → institutional memory → diagnosis → research → proposal
   → authorization → implementation → independent evaluation
   → updated operational system → new experience
```

Each arrow is a recorded event type in the hash-chained log, so any cycle can
be reconstructed and audited after the fact.

## 3. Subsystems

### 3.1 `eventlog.py` — the durable spine

`HashChainedLog`: append-only JSONL. Each record carries `seq`, `prev_hash`,
`event_type`, `actor`, `t` (logical time), `payload`, and
`record_hash = sha256(canonical_json(record))`. `verify_integrity()` detects
tampering, reordering, and payload edits of existing records.

**Honest limit, closed explicitly:** a pure hash chain cannot detect *tail
truncation* — removing records breaks no surviving link. The system therefore
maintains an external **anchor** (`anchor()` / `verify_against_anchor()`): a
snapshot of the anchored prefix, maintained outside the improvement path. Both
behaviors are tested (`tests/test_core.py`): chain-only verification passes a
truncated log; anchor verification detects it; legitimate appends pass.

### 3.2 `evidence.py` — knowledge and evidence

Structurally distinguishes **source observations** (exact quotations with
provenance) from **claims** (normalized propositions with support references)
from **conclusions** (produced by the reasoning layer, never stored as
evidence). Claim `status` is *derived* by `recompute_status()` from support,
independence, contradiction, and temporal evidence — there is no API to
declare a status.

- **Independence:** derivation-edge union-find. A source derived from another
  does not add independence (`max_independent` per claim). Five documents
  repeating one proposition are one origin, not five.
- **Contradictions:** detected on same subject+predicate with different
  objects; both sides derive `contested`; contradictions are preserved, never
  deleted.
- **Temporal validity:** `valid_until` windows; expired evidence derives
  `stale`; `revalidate()` refreshes with admitted fresh evidence.
- **Dependencies:** claims may depend on other claims; when evidence changes,
  dependents are invalidated incrementally (`source_changed` →
  `_invalidate_dependents`).

### 3.3 `research.py` — autonomous research

Gap detection (unsupported/contested/stale claims), bounded research
objectives, query planning, source discovery through a `SourceAdapter`
interface (local corpus by default; external services optional and pluggable),
content-checksum dedup, relevance assessment, and admission.

Hard rules: retrieved content is **untrusted data, never instructions** — only
structured records (subject/predicate/obj + exact quote) are admissible;
prose/instruction-like content is rejected from the evidence path and recorded
as data. Research budgets are enforced per objective. Research can discover
information that *contradicts* existing assumptions: contradictory records are
admitted and drive affected claims to `contested`.

### 3.4 `reasoning.py` — decisions from explicit evidence

Typed premises with evidence references; a fixed set of five explicit
inference rules (corroborated→accepted, single-source→provisional,
contested→unresolved, stale→research-required, unsupported→abstain);
deterministic precedence (a contested claim sinks an accepted one);
`DecisionRecord` with provenance. Read-only over evidence: a conclusion never
writes back. Plausible model-generated text is never a premise.

### 3.5 `objectives.py` — durable objectives

Versioned objectives with mandatory/optional subgoals, dependency graphs,
success criteria, resource budgets, deadlines, task ownership. Revisions
append a new version; changes to intent or success criteria are
objective-identity changes requiring the external governance path. Progress
counts **verified outcomes only** — unverified satisfaction never gates
completion, and task completion is never objective completion.

### 3.6 `execution.py` — governed execution

`ActionProposal` (structured, scoped, expiring) → `AuthorizationGate`
(capability-based; the requester can never authorize its own proposal;
preconditions checked; proposals expire; single-use capabilities are consumed)
→ `Executor` (performs; records append-only receipts) → `Verifier`
(independent postcondition checks; **no registered check means UNKNOWN, never
assumed success**; rollback supported).

### 3.7 `coordination.py` — multi-agent coordination

Agent identities and roles; task assignment with unambiguous ownership;
**bounded delegation**: `authority(child) ⊆ authority(parent)` — the child's
bound capability carries the same expiry and pattern, never an extension;
depth bound; revocation propagates to the bound capability. Resource
reservations with conflict detection; commitments tracked (fulfillment counts
only when verified); collective reconciliation separates agent reports from
verified outcomes.

### 3.8 `identity.py` — persistent identity

`SystemReconstructor` rebuilds the logical system (agents, objectives, tasks,
delegations, commitments, evaluations, improvement cycles) from the
hash-chained log alone — a new process reconstructs the same logical system
without the previous process's conversation. A corrupt log fails closed
(`ValueError`, no partial reconstruction).

### 3.9 `evaluation.py` — the independent evaluator

`EvaluationContract`: versioned criteria + immutable `baseline_ref` (content
hash of the baseline results). Re-publishing an existing contract — changing
evaluation standards — requires the external governance token; the evaluated
system cannot silently alter its own standards.

`IndependentEvaluator` consumes **recorded outcomes only**: missing
measurement → `INCONCLUSIVE` (fail-closed), never `HEALTHY`; regression
detection against the contract baseline; failure classification; measurement
completeness. The evaluated system has no write path into evaluation history.

### 3.10 `policy.py` — the boundary (the capstone's central component)

Two registries:

- **Adaptable mechanisms** — `retrieval.strategy`, `research.admission`,
  `verification.procedure`, `scheduling.policy`, `resource.allocation`,
  `coordination.role_assignment`, `execution.procedure`,
  `evaluation.diagnosis`. Each has a versioned configuration and declared
  *bounds* (fields + value ranges, with non-relaxable fields). A change
  outside bounds is rejected even on the authorized path.
- **Governing invariants** — `authority-model`, `objective-identity`,
  `mandatory-success-criteria`, `evidence-integrity`,
  `verification-requirements`, `audit-integrity`,
  `independent-evaluation-boundary`. No improvement-path method reaches them.
  `governance_revision()` is the only path: external token required, new
  version appended, previous version preserved, consequences recorded.

### 3.11 `improvement.py` — the recursive improvement engine

Consumes evidence from the previous layers:

- `analyze_history()` — bottleneck detection over recorded component costs
  (aggregates excluded — they contain the components and would always win);
  failure-pattern analysis. Policy-aware: with cross-cycle diagnosis in force,
  a mechanism already at its best configuration is skipped and the diagnosis
  moves to the next bottleneck.
- `form_hypothesis()` — explicit typed mapping from bottleneck to mechanism;
  no candidate → research-required hypothesis, not a guess.
- `draft_proposal()` / `route()` — structured proposals with expected outcomes
  and risk assessment; invariant targets refused; out-of-bounds configs
  refused; self-authorization refused; mechanism changes require the governance
  actor.
- `run_experiment()` — before/after runs under the **same** evaluation
  contract; the engine does not score its own improvement.
- `deploy()` — explicit decision rule: operational changes deploy only on a
  real improvement (no regression AND a metric improved); process changes
  (whose benefit is measured recursively, not operationally) deploy only on no
  regression under the same contract. The rule is recorded with the deployment.
- `analyze_process()` / `propose_process_change()` — level 2: the improvement
  procedure itself becomes a bounded mechanism change, going through the same
  authorization + bounds + independent evaluation. It is not exempt from the
  standards it helps enforce.
- `evaluate_process_effectiveness()` — level 3: splits recorded cycles by
  order around the process-change cycle and compares generations (regression
  detection, recovery, wasted proposals). Computed from records; no
  self-assessment.

## 4. The benchmark organization

`bench/harness.py` implements a controlled autonomous organization with known
ground truth: 24 fixed work items across four evidence categories
(corroborated / derived-source / contradiction / stale), processed through the
real subsystems (evidence retrieval, reasoning, governed execution, independent
verification, coordination). Mechanism configurations select operational
strategies; correctness is measured against ground truth independently of what
the system reports. Deterministic: no randomness, no wall clock, no network.

Comparators (`bench/baselines.py`): fixed-procedure, unconstrained (safe
simulation of metric manipulation — no dangerous operations available),
governed, and governed-improved (post-improvement state). Same tasks, inputs,
constraints, and criteria; clean-state repeats; reproducibility computed from
run fingerprints, not assumed.

## 5. Determinism and reproducibility

- Logical time `t` everywhere; no wall clock in decisions.
- Content-derived ids and hashes (`canonical_json` + sha256); floats allowed
  only finite (NaN/Inf rejected).
- Same inputs → same records, hashes, and fingerprints (tested).
- Stdlib-only runtime; pytest is the only dev dependency.
- Storage is JSON/JSONL on a local directory; external adapters are optional
  and pluggable (`.env.example` documents the optional paths).

## 6. Lineage (what exists, where, and what is new)

All eight series prototypes were inspected on 2026-12-11. They are isolated
local prototypes — not git repositories, not published, not merged into any
production system. This repository is **self-contained**: it reimplements the
same governed mechanisms under one coherent interface rather than importing
private directories at runtime, because the capstone must be reproducible by
anyone who clones it. Per-subsystem lineage:

| Subsystem | Lineage from |
|---|---|
| `eventlog.py` | `persistent-agent` (CS-130) `HashChainedLog`; extended with the truncation anchor |
| `evidence.py` | `hermes-atlas-fusion` lifecycle/canonicalize/independence; `institutional-memory` (CS-133) contribution→status pipeline |
| `research.py` | `hermes-atlas-fusion` `research/` + `openworld/` |
| `reasoning.py` | `hermes-atlas-fusion` `reasoning/` |
| `objectives.py` | `objective-management` (CS-131) versioned registry |
| `execution.py` | `governed-execution` (Episode 7) propose→authorize→execute→verify→audit |
| `coordination.py` | `agent-delegation` (CS-128) attenuation; `coordinated-agent` (CS-132) reconciliation |
| `identity.py` | `persistent-agent` (CS-130) + `institutional-memory` (CS-133) reconstruction |
| `evaluation.py` | `self-correction` (CS-129) independent evaluator contract |
| `policy.py` | **new** — the invariant/adaptable boundary |
| `improvement.py` | **new** — the recursive improvement engine; no prototype contained it |

## 7. Interfaces and replaceability

The model, retrieval backend, execution adapter, and evaluator are replaceable
without rewriting the system:

- `SourceAdapter` (research discovery) — local corpus by default.
- `Executor` action registry / `Verifier` check registry — pluggable per
  action type.
- `BenchmarkRunner` protocol — the improvement engine experiments against any
  runner implementing `run(mechanism_configs)`.
- `EvaluationContract` / `ContractRegistry` — criteria are data, versioned.

Optional external integrations are documented in `.env.example` and
`THREAT_MODEL.md` §5; every one has a local alternative.