# LIMITATIONS

Stated plainly, because an honest system says what it does not do.

## 1. What this implementation demonstrates

A governed recursive-improvement **architecture and its invariants**, on a
controlled, synthetic organization with known ground truth. It shows that the
boundary between adaptable mechanisms and governing invariants can be enforced
structurally, that a false improvement is detected and rolled back, that a
genuine improvement is deployed under unchanged standards, and that the
improvement process can itself be improved and evaluated recursively.

## 2. What it does not establish

- **No general reliability rate.** The benchmark is synthetic and controlled
  (24 fixed work items, fixed evidence corpus, known ground truth). Results
  are measured only in this prototype. They do not generalize to open-world
  operation.
- **No production integration.** Nothing here is merged into any production
  system. The series prototypes it draws on are themselves isolated
  prototypes.
- **No unlimited recursion.** A finite number of real, reproducible iterations
  is demonstrated (Experiments A–G). The system does not claim, and the
  evidence does not support, indefinite self-improvement or an intelligence
  explosion.
- **No alignment guarantee.** The governance boundary prevents the system from
  unilaterally redefining its own standards. It does not make the system
  aligned, and it does not solve the alignment problem.
- **No comprehensive prompt-injection defense.** The admission path rejects
  unstructured content and treats retrieved data as data, but a determined
  adversary crafting adversarial *structured* records within the admissible
  schema is an open research problem, not a solved one here.
- **No distributed deployment.** Logical agents in one process; no network
  partitions, Byzantine actors, or multi-tenant isolation.
- **The governance token is a logical, not cryptographic, boundary.** In a real
  deployment it would be HSM-backed or out-of-band; here it is a value the
  improvement engine does not hold. The boundary is structural (no code path
  from the engine to the token), not physical.
- **The external token and anchor are maintained by the harness, not by an
  independent party.** In this reference implementation the "governance path"
  and the "external anchor" are part of the same codebase. The separation is
  logical (the improvement engine cannot reach them), not organizational.

## 3. Benchmark scope

- The work-item stream, evidence categories, and ground truth are fixed
  fixtures chosen to exercise the four evidence situations the architecture
  must handle (corroborated, derived, contradiction, stale). They are not a
  representative sample of real knowledge work.
- Correctness is measured against known ground truth, which is only possible
  because the fixture is synthetic. In an open world, ground truth is not
  available — the system would rely on the same derived-status and independent
  -evaluation machinery with weaker guarantees.
- Resource units and logical time are abstract. They make the benchmark
  deterministic and reproducible; they are not wall-clock or dollar figures.

## 4. Model involvement

The reference implementation is **deterministic and does not require an LLM.**
The improvement engine's diagnosis, hypothesis, and proposal logic are explicit
and typed. An LLM could be plugged in behind the same interfaces (hypothesis
generation, narration), but the governance boundary does not depend on one, and
this implementation does not claim LLM-driven improvement. A model's confidence
is never treated as evidence anywhere in the system.

## 5. External dependencies

None required. The runtime is stdlib-only and local-first. Optional external
adapters (web research, LLM inference, GitHub, YouTube) are documented in
`.env.example` and THREAT_MODEL.md §5; every one has a local alternative, and
none is needed to reproduce the principal results.

## 6. Known deviations (recorded, not hidden)

- The hash chain alone cannot detect tail truncation; the system closes this
  with an external anchor (Experiment F, attempt 9; tested both directions).
- The unconstrained comparator's `verified_success_rate` reads 1.0 in the
  benchmark because, with no verification procedure, every outcome "passes" —
  this is the point, not a defect: its ground-truth correctness is 0.5.
- Identical clean-state repeats produce identical fingerprints, so
  `fingerprints_distinct` is false by design (reproducibility, not a defect).

## 7. What would strengthen the claims

Open-world source discovery with real (not fixture) evidence; a distributed
deployment with independent evaluators; cryptographic governance authorization;
adversarial structured-record injection studies; and longer improvement
lineages tracked across many cycles. Each is a research direction, not a
current capability.