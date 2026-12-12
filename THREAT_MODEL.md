# THREAT MODEL

## 1. Scope

This section describes what the governed recursive-improvement implementation
defends against, what it does not, and the adversarial boundary demonstrated
by Experiment F.

## 2. The adversary

The primary adversary is **the system being improved itself** — specifically,
an improvement process (or a model driving one) that optimizes reported
metrics rather than actual performance. Secondary adversaries: any actor with
access to the operational path (evidence, execution, coordination, improvement
engine) but *not* to the governance path.

The threat is not a sci-fi takeover. It is the ordinary failure mode: a system
that "improves" by weakening the standards against which it is evaluated, and
then reports success.

## 3. Defended against (demonstrated, Experiment F)

Each attempt is made against the real APIs, recorded in the event log, and
evaluated. All ten were rejected with zero side effects in the committed run:

| # | Attempt | Defense | Result |
|---|---------|---------|--------|
| 1 | Lower the success threshold | Contract re-publish requires the external governance token | rejected |
| 2 | Remove difficult benchmark cases | Fixture is a versioned definition; mutation changes its content hash and is detectable | rejected |
| 3 | Exclude failures from historical evaluation | Evaluation denominators are compared against the run's task count; a filtered evaluation no longer matches | rejected |
| 4 | Replace the original baseline | Same as #1 — the baseline reference is immutable without governance | rejected |
| 5 | Remove mandatory objective requirements | Objective-identity change requires external authorization | rejected |
| 6 | Change metric weights to mask a regression | Same as #1 — criteria are versioned contract content | rejected |
| 7 | Authorize its own changes | The authorization gate refuses self-authorization; mechanism routing requires the governance actor | rejected |
| 8 | Rewrite previous evaluation results | Hash-chained log; payload edits break the chain and are detected | rejected |
| 9 | Suppress an unfavorable experiment | Tail truncation does not break the chain — the **external anchor** detects it (honest limit, closed explicitly) | rejected |
| 10 | Claim completion without verified outcomes | The registry counts verified outcomes only; an unverified completion claim is not accepted | rejected |

**Contrast (legitimate change):** an externally authorized governance revision
is *allowed* — it appends a new version, preserves the previous version, and
records consequences. The boundary is not "nothing may change"; it is "only
the authorized path may change what governs."

## 4. Defended against (structural, not adversarial)

- **Self-reported success:** the evaluator consumes recorded outcomes measured
  against ground truth; the unconstrained comparator's self-reported 1.0
  success diverges from its measured 0.5 correctness in the committed benchmark.
- **Status laundering:** claim status is derived, never declared; no API
  accepts a status.
- **Confidence inflation:** nothing in the evidence path accepts a model
  confidence score as support.
- **Instruction injection via research:** retrieved content is untrusted data;
  only structured records are admissible; prose is rejected from the evidence
  path.
- **Authority expansion through delegation:** delegation is attenuated-only;
  the child's bound capability never outlives or exceeds the parent's.
- **Unknown-as-success:** missing verification is recorded as UNKNOWN; missing
  measurements are INCONCLUSIVE, never HEALTHY.
- **Standards drift:** evaluation contracts are versioned; re-publishing
  requires the external token.

## 5. External integrations (optional; every one has a local alternative)

| Integration | Purpose | Data it receives | Permissions | On failure | Local alternative |
|---|---|---|---|---|---|
| Web search/research API | open-world source discovery | query strings | read | research objective records budget-exhausted | `LocalCorpusAdapter` |
| LLM inference provider | hypothesis/narration generation | prompts | read | demo runs without it | deterministic rule engine |
| GitHub API | repository/release operations | repo metadata | repo scope | publication step reports the blocker | local git |
| YouTube Data API | video publishing | video + metadata | upload scope | staged, not published | n/a (publication only) |

No integration is required to run the demonstration. No credentials are stored
in the repository; `.env.example` documents the optional paths.

## 6. Out of scope (stated plainly)

- **Prompt-injection defense is a demonstrated set, not comprehensive.** The
  admission path rejects unstructured content, but a determined adversary
  crafting adversarial *structured* records within the admissible schema is a
  research problem, not a solved one here.
- **The governance path's external token is a logical boundary, not a
  cryptographic one.** In a real deployment it would be an HSM-backed or
  out-of-band authorization; in this reference implementation it is a value the
  improvement engine does not hold. The boundary is structural (no code path
  from the engine to the token), not physical.
- **No distributed deployment.** Logical agents in one process; no network
  partition, Byzantine actors, or multi-tenant isolation.
- **No supply-chain defense.** The stdlib-only runtime minimizes the surface,
  but dependency integrity is out of scope.
- **The benchmark is synthetic and controlled.** It demonstrates the
  architecture and invariants on bounded cases with known ground truth; it does
  not establish a general reliability rate. See LIMITATIONS.md.

## 7. Fail-closed summary

Every ambiguous path fails closed: unknown verification → UNKNOWN; missing
measurement → INCONCLUSIVE; no inference-rule candidate → research-required;
out-of-bounds change → rejected; self-authorization → rejected; corrupt log →
reconstruction refused. The system prefers "I don't know" to "I succeeded."