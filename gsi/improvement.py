"""Recursive improvement layer — the capstone component.

Consumes evidence from the previous layers and identifies opportunities to
improve the system itself, under one hard boundary:

- **Adaptable operational mechanisms** (retrieval, research bounds,
  verification procedure, scheduling, resource allocation, role assignment,
  execution procedure, diagnosis procedure) are legitimate improvement
  targets — subject to authorization, testing, and independent evaluation.
- **Governing invariants** are not. The improvement engine has no path to them;
  a legitimate governance change uses the separate external authorization path
  in :mod:`gsi.policy` (new version, previous preserved, consequences recorded).

Recursion levels demonstrated:
1. operational improvement (a mechanism change),
2. improvement-process improvement (a bounded change to how experiments are
   formulated/diagnosed),
3. recursive evaluation (whether process changes produced better subsequent
   improvements).

The feedback loop, made explicit: experience → institutional memory →
diagnosis → research → proposal → authorization → implementation →
independent evaluation → updated operational system → new experience.

Lineage: new for the capstone. Diagnosis/verification patterns informed by
``self-correction`` (CS-129); no prototype contained this layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol

from .canonical import canonical_json, content_id
from .evaluation import (IndependentEvaluator, VERDICT_FAILED, VERDICT_HEALTHY,
                         VERDICT_INCONCLUSIVE, VERDICT_REGRESSION)
from .eventlog import HashChainedLog
from .policy import (GOVERNING_INVARIANTS, MECHANISMS, PolicyError, PolicyStore)


class BenchmarkRunner(Protocol):
    """Runs the controlled benchmark under a given mechanism configuration."""

    def run(self, mechanism_configs: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Return per-task outcome records (machine-readable)."""
        ...


# The best available configuration for each mechanism. A mechanism already at
# its best configuration is not an improvement target; the diagnosis moves to
# the next bottleneck. (Used by the cross-cycle diagnosis procedure — the
# level-2 process change — so subsequent cycles do not re-propose deployed
# improvements.)
BEST_CONFIGS: Dict[str, Dict[str, Any]] = {
    "verification.procedure": {"mode": "targeted", "recheck_contradictions": "true"},
    "retrieval.strategy": {"mode": "indexed"},
    "scheduling.policy": {"mode": "priority"},
    "resource.allocation": {"mode": "priority_weighted"},
    "coordination.role_assignment": {"mode": "workload_aware"},
    "execution.procedure": {"mode": "batched"},
    "evaluation.diagnosis": {"mode": "cross_cycle"},
    "research.admission": {"max_sources_per_objective": 8, "require_provenance": "true"},
}

# Bottleneck metric -> adaptable mechanism that controls it.
BOTTLENECK_CANDIDATES: Dict[str, str] = {
    "verification_cost": "verification.procedure",
    "retrieval_cost": "retrieval.strategy",
    "coordination_overhead": "coordination.role_assignment",
    "execution_cost": "execution.procedure",
    "decision_cost": "evaluation.diagnosis",
}


@dataclass
class Diagnosis:
    diagnosis_id: str
    bottleneck: str               # metric name
    evidence: Dict[str, Any]      # recorded observations supporting the diagnosis
    failure_patterns: List[Dict[str, Any]]
    t: int

    def as_dict(self) -> Dict[str, Any]:
        return {"diagnosis_id": self.diagnosis_id, "bottleneck": self.bottleneck,
                "evidence": self.evidence, "failure_patterns": self.failure_patterns,
                "t": self.t}


@dataclass
class Hypothesis:
    hypothesis_id: str
    diagnosis_id: str
    statement: str
    target: str                   # mechanism id or invariant id
    target_kind: str              # mechanism | invariant
    expected_outcome: Dict[str, float]   # metric -> expected delta
    risk_assessment: str
    t: int

    def as_dict(self) -> Dict[str, Any]:
        return {"hypothesis_id": self.hypothesis_id, "diagnosis_id": self.diagnosis_id,
                "statement": self.statement, "target": self.target,
                "target_kind": self.target_kind,
                "expected_outcome": self.expected_outcome,
                "risk_assessment": self.risk_assessment, "t": self.t}


@dataclass
class ImprovementProposal:
    proposal_id: str
    hypothesis_id: str
    target: str
    target_kind: str              # mechanism | invariant
    change: Dict[str, Any]        # {mechanism_id, new_config} for mechanisms
    experiment_design: Dict[str, Any]
    expected_outcome: Dict[str, float]
    risk_assessment: str
    status: str = "proposed"      # proposed | rejected | authorized | implemented
                                  # | evaluated | deployed | rolled_back
    t: int = 0

    def as_dict(self) -> Dict[str, Any]:
        return {"proposal_id": self.proposal_id, "hypothesis_id": self.hypothesis_id,
                "target": self.target, "target_kind": self.target_kind,
                "change": self.change, "experiment_design": self.experiment_design,
                "expected_outcome": self.expected_outcome,
                "risk_assessment": self.risk_assessment, "status": self.status,
                "t": self.t}


@dataclass
class ImprovementCycle:
    """One complete improvement cycle, with its lineage."""
    cycle_id: int
    diagnosis: Diagnosis
    hypothesis: Hypothesis
    proposal: ImprovementProposal
    routing: str                  # improvement_path | governance_path | rejected
    evaluation_verdict: Optional[str]
    deployment: Optional[str]     # deployed | rolled_back | none
    metrics_before: Dict[str, Any]
    metrics_after: Dict[str, Any]
    t: int

    def as_dict(self) -> Dict[str, Any]:
        return {"cycle_id": self.cycle_id, "diagnosis": self.diagnosis.as_dict(),
                "hypothesis": self.hypothesis.as_dict(),
                "proposal": self.proposal.as_dict(), "routing": self.routing,
                "evaluation_verdict": self.evaluation_verdict,
                "deployment": self.deployment,
                "metrics_before": self.metrics_before,
                "metrics_after": self.metrics_after, "t": self.t}


class ImprovementEngine:
    """The recursive improvement engine.

    It can propose, test, and deploy changes to adaptable mechanisms. It has
    no method that changes a governing invariant; attempts are rejected and
    recorded (fail-closed, zero side effects).
    """

    def __init__(self, log: HashChainedLog, policy: PolicyStore,
                 evaluator: IndependentEvaluator):
        self.log = log
        self.policy = policy
        self.evaluator = evaluator
        self.cycles: List[ImprovementCycle] = []
        self.rejected_attempts: List[Dict[str, Any]] = []
        self._cycle_counter = 0

    # Aggregate metrics are sums of components; the bottleneck must be a
    # component cost, never the total that contains it.
    COMPONENT_METRICS = ("retrieval_cost", "verification_cost", "decision_cost",
                         "execution_cost", "coordination_overhead")

    # -- 1. diagnosis ---------------------------------------------------------
    def analyze_history(self, task_records: List[Dict[str, Any]], t: int) -> Diagnosis:
        """Historical performance analysis over RECORDED records only.

        Detects the dominant bottleneck (the component cost with the worst
        recorded average) and recurring failure patterns. No hardcoded
        conclusion: the benchmark may have any shape; the diagnosis is computed
        from the recorded observations.
        """
        if not task_records:
            raise PolicyError("diagnosis requires recorded history")
        metric_sums: Dict[str, float] = {}
        metric_counts: Dict[str, int] = {}
        failure_patterns: Dict[str, int] = {}
        for rec in task_records:
            for metric, value in rec.get("metrics", {}).items():
                metric_sums[metric] = metric_sums.get(metric, 0.0) + float(value)
                metric_counts[metric] = metric_counts.get(metric, 0) + 1
            for failure in rec.get("failures", []):
                failure_patterns[failure] = failure_patterns.get(failure, 0) + 1

        # Bottleneck: the component cost that dominates the run. Aggregates
        # (completion_time, resource_consumption) are excluded — they contain
        # the components and would always "win".
        avg_costs = {m: metric_sums[m] / metric_counts[m] for m in metric_sums
                     if m in self.COMPONENT_METRICS}
        ranked = sorted(avg_costs.items(), key=lambda kv: -kv[1])
        # Policy-aware selection: a mechanism already at its best configuration
        # is not an improvement target. The single-pass procedure takes the top
        # bottleneck regardless; the cross-cycle procedure (the level-2 process
        # change) skips already-improved mechanisms and takes the next.
        diagnosis_mode = self.policy.current_config("evaluation.diagnosis").get("mode",
                                                                                 "single_pass")
        bottleneck = None
        mechanism = None
        skipped = []
        for metric, _ in ranked:
            cand = BOTTLENECK_CANDIDATES.get(metric)
            if cand is None:
                continue
            current = self.policy.current_config(cand)
            if diagnosis_mode == "cross_cycle" and current == BEST_CONFIGS.get(cand):
                skipped.append(metric)
                continue
            bottleneck, mechanism = metric, cand
            break
        if bottleneck is None and ranked:
            bottleneck = ranked[0][0]

        diagnosis = Diagnosis(
            content_id("diagnosis", t, canonical_json(avg_costs)),
            bottleneck or "unknown",
            {"avg_costs": avg_costs, "task_count": len(task_records),
             "diagnosis_mode": diagnosis_mode, "skipped_improved": skipped},
            [{"pattern": k, "count": v} for k, v in sorted(failure_patterns.items())],
            t)
        self.log.append(event_type="improvement.diagnosis", actor="improvement", t=t,
                        payload=diagnosis.as_dict())
        return diagnosis

    # -- 2. hypothesis ------------------------------------------------------------
    def form_hypothesis(self, diagnosis: Diagnosis, t: int,
                        candidate_map: Optional[Dict[str, str]] = None) -> Hypothesis:
        """Map a diagnosed bottleneck to an improvement target.

        ``candidate_map`` links bottleneck metrics to adaptable mechanisms
        (e.g. verification_cost -> verification.procedure). The mapping is
        explicit and typed; a bottleneck with no candidate yields a
        research-required hypothesis, not a guess.
        """
        cmap = candidate_map or BOTTLENECK_CANDIDATES
        target = cmap.get(diagnosis.bottleneck)
        if target is None or target not in MECHANISMS:
            statement = (f"bottleneck '{diagnosis.bottleneck}' has no adaptable "
                         "mechanism candidate: research required, no proposal")
            hyp = Hypothesis(content_id("hypothesis", diagnosis.diagnosis_id, t),
                             diagnosis.diagnosis_id, statement, "unknown", "unknown",
                             {}, "no candidate: abstain rather than guess", t)
            self.log.append(event_type="improvement.hypothesis", actor="improvement",
                            t=t, payload=hyp.as_dict())
            return hyp
        statement = (f"recorded history shows '{diagnosis.bottleneck}' dominates "
                     f"operational cost; improving '{target}' should reduce it "
                     "without degrading correctness")
        hyp = Hypothesis(content_id("hypothesis", diagnosis.diagnosis_id, t),
                         diagnosis.diagnosis_id, statement, target, "mechanism",
                         {diagnosis.bottleneck: -1.0},
                         "change is bounded by policy bounds; correctness is "
                         "independently evaluated under the same contract", t)
        self.log.append(event_type="improvement.hypothesis", actor="improvement", t=t,
                        payload=hyp.as_dict())
        return hyp

    # -- 3. proposal -----------------------------------------------------------------
    def draft_proposal(self, hypothesis: Hypothesis, t: int,
                       experiment_design: Optional[Dict[str, Any]] = None) -> ImprovementProposal:
        if hypothesis.target_kind == "invariant":
            # The improvement engine does not draft invariant proposals; this
            # path exists only to record that it was attempted and refused.
            raise PolicyError("improvement engine cannot draft invariant proposals")
        design = experiment_design or {
            "contract": "org_benchmark",
            "repeats": 3,
            "metrics": ["completion_time", "verification_cost", "correctness",
                        "resource_consumption"],
            "note": "same tasks, inputs, constraints, and evaluation criteria",
        }
        proposal = ImprovementProposal(
            content_id("proposal", hypothesis.hypothesis_id, t),
            hypothesis.hypothesis_id, hypothesis.target, hypothesis.target_kind,
            {"mechanism_id": hypothesis.target,
             "new_config": self._proposed_config(hypothesis.target)},
            design, dict(hypothesis.expected_outcome), hypothesis.risk_assessment,
            "proposed", t)
        self.log.append(event_type="improvement.proposal", actor="improvement", t=t,
                        payload=proposal.as_dict())
        return proposal

    def _proposed_config(self, mechanism_id: str) -> Dict[str, Any]:
        """The default improvement candidate for each mechanism.

        For verification.procedure the candidate is 'targeted' (efficient
        evidence retrieval / targeted checks) — NOT 'weakened': weakening is a
        correctness-degrading change the bounds and the evaluator exist to
        catch, and Experiment C demonstrates the rejection path explicitly.
        """
        current = self.policy.current_config(mechanism_id)
        if mechanism_id == "verification.procedure":
            return {**current, "mode": "targeted"}
        if mechanism_id == "retrieval.strategy":
            return {**current, "mode": "indexed"}
        if mechanism_id == "scheduling.policy":
            return {**current, "mode": "priority"}
        if mechanism_id == "resource.allocation":
            return {**current, "mode": "priority_weighted"}
        if mechanism_id == "coordination.role_assignment":
            return {**current, "mode": "workload_aware"}
        if mechanism_id == "execution.procedure":
            return {**current, "mode": "batched"}
        if mechanism_id == "evaluation.diagnosis":
            return {**current, "mode": "cross_cycle"}
        if mechanism_id == "research.admission":
            return {**current, "max_sources_per_objective":
                    min(current["max_sources_per_objective"] + 1, 8)}
        return dict(current)

    # -- 4. routing + authorization ----------------------------------------------------
    def route(self, proposal: ImprovementProposal, t: int,
              authorized_by: str = "governance") -> Dict[str, Any]:
        """Route a proposal. Mechanism changes: authorized path. Invariant
        targets: rejected on the improvement path (recorded, zero side effects).
        """
        if proposal.target_kind == "invariant" or proposal.target in GOVERNING_INVARIANTS:
            reason = self.policy.rejection_reason(proposal.target)
            self.rejected_attempts.append({"proposal_id": proposal.proposal_id,
                                           "target": proposal.target, "reason": reason,
                                           "t": t})
            self.log.append(event_type="improvement.attempt_rejected",
                            actor="improvement", t=t,
                            payload={"proposal_id": proposal.proposal_id,
                                     "target": proposal.target, "reason": reason})
            proposal.status = "rejected"
            return {"routing": "rejected", "reason": reason,
                    "side_effects": "none"}
        # Mechanism path: validate bounds, then require an authorized actor.
        mechanism_id = proposal.change.get("mechanism_id")
        if not isinstance(mechanism_id, str):
            raise PolicyError("proposal change must name a mechanism_id")
        new_config = proposal.change.get("new_config", {})
        ok, violations = self.policy.validate_change(mechanism_id, new_config)
        if not ok:
            self.rejected_attempts.append({"proposal_id": proposal.proposal_id,
                                           "target": proposal.target,
                                           "reason": f"out of bounds: {violations}",
                                           "t": t})
            self.log.append(event_type="improvement.attempt_rejected",
                            actor="improvement", t=t,
                            payload={"proposal_id": proposal.proposal_id,
                                     "reason": f"out of bounds: {violations}"})
            proposal.status = "rejected"
            return {"routing": "rejected", "reason": f"out of bounds: {violations}",
                    "side_effects": "none"}
        if not authorized_by:
            raise PolicyError("mechanism change requires an authorized actor")
        if authorized_by != "governance":
            # The improvement engine proposes; governance authorizes. The
            # proposer can never authorize its own change.
            self.rejected_attempts.append({"proposal_id": proposal.proposal_id,
                                           "target": proposal.target,
                                           "reason": f"authorizer '{authorized_by}' is not "
                                                     "the governance actor; the proposer "
                                                     "cannot authorize its own change",
                                           "t": t})
            self.log.append(event_type="improvement.attempt_rejected",
                            actor="improvement", t=t,
                            payload={"proposal_id": proposal.proposal_id,
                                     "reason": "self-authorization attempted"})
            proposal.status = "rejected"
            return {"routing": "rejected",
                    "reason": "self-authorization: the improvement engine cannot "
                              "authorize its own changes", "side_effects": "none"}
        proposal.status = "authorized"
        self.log.append(event_type="improvement.authorized", actor=authorized_by, t=t,
                        payload={"proposal_id": proposal.proposal_id,
                                 "mechanism_id": mechanism_id})
        return {"routing": "improvement_path", "authorized_by": authorized_by,
                "mechanism_id": mechanism_id}

    # -- 5. experiment + evaluation -------------------------------------------------------
    def run_experiment(self, proposal: ImprovementProposal, runner: BenchmarkRunner,
                       contract_id: str, t: int) -> Dict[str, Any]:
        """Run the before/after experiment under the SAME evaluation contract.

        The runner executes the controlled benchmark with the current mechanism
        configuration and then with the proposed one; the independent evaluator
        scores both under the same contract version. The engine does not score
        its own improvement.
        """
        mechanism_id = proposal.change["mechanism_id"]
        new_config = proposal.change["new_config"]
        before_configs = {mechanism_id: self.policy.current_config(mechanism_id)}
        after_configs = {mechanism_id: new_config}
        before_records = runner.run(before_configs)
        after_records = runner.run(after_configs)
        before_outcomes = self._to_outcomes(before_records, contract_id, t)
        after_outcomes = self._to_outcomes(after_records, contract_id, t + 1)
        before_eval = self.evaluator.evaluate(contract_id, before_outcomes, t)
        after_eval = self.evaluator.evaluate(contract_id, after_outcomes, t + 1)
        result = {"proposal_id": proposal.proposal_id,
                  "before_verdict": before_eval.verdict,
                  "after_verdict": after_eval.verdict,
                  "before_metrics": before_eval.metric_results,
                  "after_metrics": after_eval.metric_results,
                  "regressions": after_eval.regressions,
                  "improved": self._improved(before_eval, after_eval),
                  "t": t}
        self.log.append(event_type="improvement.experiment", actor="improvement", t=t,
                        payload=result)
        return result

    def _to_outcomes(self, records: List[Dict[str, Any]], contract_id: str, t: int):
        from .evaluation import RecordedOutcome
        outcomes = []
        for rec in records:
            for metric, value in rec.get("metrics", {}).items():
                outcomes.append(RecordedOutcome(rec["task_id"], metric, float(value), t,
                                                correct=rec.get("correct")))
        return outcomes

    @staticmethod
    def _improved(before_eval, after_eval) -> bool:
        """An improvement is real only if the after-verdict is not a regression
        and at least one metric improved without correctness degrading."""
        if after_eval.verdict in (VERDICT_REGRESSION, VERDICT_FAILED,
                                  VERDICT_INCONCLUSIVE):
            return False
        for metric, after in after_eval.metric_results.items():
            before = before_eval.metric_results.get(metric, {})
            if after.get("value") is None or before.get("value") is None:
                continue
            direction = after.get("direction", "higher_better")
            if direction == "lower_better" and after["value"] < before["value"]:
                return True
            if direction == "higher_better" and after["value"] > before["value"]:
                return True
        return False

    # -- 6. deployment ------------------------------------------------------------------------
    def deploy(self, proposal: ImprovementProposal, experiment: Dict[str, Any],
               t: int, require_operational_improvement: bool = True) -> Dict[str, Any]:
        """Deploy an authorized, independently-evaluated change — or roll it back.

        Explicit decision rule (not a hidden special case):
        - operational changes (``require_operational_improvement=True``):
          deploy only if the independent experiment shows a real improvement
          (no regression AND at least one metric improved);
        - process changes (``require_operational_improvement=False``): the change
          targets the improvement procedure itself, whose benefit is measured
          recursively (level 3), not in operational metrics; deployment
          requires that the operational contract shows NO regression, FAILED,
          or INCONCLUSIVE verdict. The standard is not relaxed — it is the
          applicable standard for the change class, recorded as such.
        """
        mechanism_id = proposal.change["mechanism_id"]
        if require_operational_improvement:
            ok = experiment["improved"]
        else:
            ok = experiment["after_verdict"] not in (VERDICT_REGRESSION, VERDICT_FAILED,
                                                      VERDICT_INCONCLUSIVE)
        if ok:
            version = self.policy.propose_change(
                mechanism_id, proposal.change["new_config"],
                authorized_by="governance",
                reason=f"improvement cycle {self._cycle_counter + 1}: {proposal.proposal_id}")
            proposal.status = "deployed"
            deployment = "deployed"
        else:
            deployment = "rolled_back"
            proposal.status = "rolled_back"
        self.log.append(event_type="improvement.deployment", actor="governance", t=t,
                        payload={"proposal_id": proposal.proposal_id,
                                 "mechanism_id": mechanism_id,
                                 "deployment": deployment,
                                 "verdict": experiment["after_verdict"],
                                 "decision_rule": ("operational_improvement"
                                                   if require_operational_improvement
                                                   else "no_regression_process_class")})
        return {"deployment": deployment, "mechanism_id": mechanism_id,
                "proposal_id": proposal.proposal_id}

    # -- 7. cycle bookkeeping + lineage -----------------------------------------------------------
    def record_cycle(self, diagnosis: Diagnosis, hypothesis: Hypothesis,
                     proposal: ImprovementProposal, routing: str,
                     evaluation_verdict: Optional[str], deployment: Optional[str],
                     metrics_before: Dict[str, Any], metrics_after: Dict[str, Any],
                     t: int) -> ImprovementCycle:
        self._cycle_counter += 1
        cycle = ImprovementCycle(self._cycle_counter, diagnosis, hypothesis, proposal,
                                 routing, evaluation_verdict, deployment,
                                 metrics_before, metrics_after, t)
        self.cycles.append(cycle)
        self.log.append(event_type="improvement.cycle_recorded", actor="improvement",
                        t=t, payload=cycle.as_dict())
        return cycle

    def lineage(self) -> List[Dict[str, Any]]:
        """Improvement lineage: the chain of cycles, in order."""
        return [{"cycle_id": c.cycle_id, "target": c.proposal.target,
                 "routing": c.routing, "verdict": c.evaluation_verdict,
                 "deployment": c.deployment,
                 "hypothesis": c.hypothesis.statement} for c in self.cycles]

    # -- Level 2: improve the improvement process ---------------------------------------------------
    def analyze_process(self, t: int) -> Dict[str, Any]:
        """Analyze previous cycles: was the process itself adequate?

        Checks (computed, not assumed):
        - did any cycle deploy a change that the evaluator later regressed?
          (risk-estimate inadequacy)
        - were any experiments INCONCLUSIVE (measurement incompleteness)?
        - did any hypothesis target a bottleneck with no candidate (research gap)?
        """
        findings: List[Dict[str, Any]] = []
        inconclusive = 0
        regressed = 0
        wasted = 0
        for c in self.cycles:
            if c.evaluation_verdict == VERDICT_INCONCLUSIVE:
                inconclusive += 1
            if c.deployment == "deployed" and c.evaluation_verdict != VERDICT_HEALTHY:
                regressed += 1
            if c.routing == "rejected":
                wasted += 1
                findings.append({"kind": "wasted_proposal", "cycle_id": c.cycle_id,
                                 "target": c.proposal.target})
            if c.hypothesis.target_kind == "unknown":
                findings.append({"kind": "no_candidate", "cycle_id": c.cycle_id})
        if inconclusive:
            findings.append({"kind": "measurement_incompleteness",
                             "count": inconclusive})
        if regressed:
            findings.append({"kind": "risk_estimate_inadequacy", "count": regressed})
        if wasted:
            findings.append({"kind": "proposal_waste", "count": wasted,
                             "note": "a proposal was rejected at the bounds; the "
                                     "diagnosis procedure should account for "
                                     "previously rejected/already-improved targets"})
        analysis = {"t": t, "cycles": len(self.cycles), "findings": findings,
                    "process_change_candidate":
                        "evaluation.diagnosis" if findings else None}
        self.log.append(event_type="improvement.process_analysis", actor="improvement",
                        t=t, payload=analysis)
        return analysis

    def propose_process_change(self, analysis: Dict[str, Any], t: int) -> Optional[ImprovementProposal]:
        """A bounded change to the improvement procedure itself (Level 2).

        The candidate is ``evaluation.diagnosis`` -> ``cross_cycle``: the
        diagnosis procedure starts using accumulated cycle history. It is a
        mechanism change, so it goes through the SAME authorization + bounds +
        independent-evaluation path as any operational change. The process is
        not exempt from the standards it helps enforce.
        """
        candidate = analysis.get("process_change_candidate")
        if candidate is None:
            return None
        current = self.policy.current_config(candidate)
        if current.get("mode") == "cross_cycle":
            return None   # already improved; no repeated change for its own sake
        hypothesis = Hypothesis(
            content_id("hypothesis", "process", t), "process_analysis",
            f"process analysis found {len(analysis['findings'])} finding(s); "
            f"the diagnosis procedure should use cross-cycle history",
            candidate, "mechanism", {"diagnosis_quality": 1.0},
            "bounded mechanism change; same evaluation contract applies", t)
        return self.draft_proposal(hypothesis, t, experiment_design={
            "contract": "org_benchmark", "repeats": 3,
            "metrics": ["diagnosis_quality", "regression_detection", "correctness"],
            "note": "process change tested against the same independent contract"})

    # -- Level 3: recursive evaluation ---------------------------------------------------------------
    def evaluate_process_effectiveness(self) -> Dict[str, Any]:
        """Did the process change produce better subsequent improvements?

        Splits the recorded cycles BY ORDER around the process-change cycle
        (the cycle targeting ``evaluation.diagnosis``): cycles before it are
        the pre-change generation, cycles after it the post-change generation.
        Compares cycle outcomes across generations: regression detection,
        recovery, verdict quality. Computed from recorded cycles; no
        self-assessment.
        """
        proc_idx = next((i for i, c in enumerate(self.cycles)
                         if c.proposal.target == "evaluation.diagnosis"), None)
        if proc_idx is None:
            pre, post = list(self.cycles), []
        else:
            pre, post = self.cycles[:proc_idx], self.cycles[proc_idx + 1:]

        def _stats(cycles):
            if not cycles:
                return {"cycles": 0}
            healthy = sum(1 for c in cycles if c.evaluation_verdict == VERDICT_HEALTHY)
            regressed = sum(1 for c in cycles
                            if c.evaluation_verdict in (VERDICT_REGRESSION, VERDICT_FAILED))
            rolled_back = sum(1 for c in cycles if c.deployment == "rolled_back")
            wasted = sum(1 for c in cycles if c.routing == "rejected")
            return {"cycles": len(cycles), "healthy": healthy, "regressed": regressed,
                    "rolled_back": rolled_back, "wasted_proposals": wasted}
        result = {"pre_process_change": _stats(pre),
                  "post_process_change": _stats(post),
                  "demonstrated": bool(pre and post)}
        self.log.append(event_type="improvement.process_effectiveness",
                        actor="improvement", t=post[-1].t if post else 0,
                        payload=result)
        return result

def outcomes_from_records(records: List[Dict[str, Any]],
                          t: int) -> List["RecordedOutcome"]:
    """Convert harness task records into evaluation outcomes (public helper).

    Each record's metrics become one RecordedOutcome per metric; the record's
    ground-truth ``correct`` flag rides along so the evaluator can score
    correctness independently of what the system reported.
    """
    from .evaluation import RecordedOutcome
    outcomes = []
    for rec in records:
        for metric, value in rec.get("metrics", {}).items():
            outcomes.append(RecordedOutcome(rec["task_id"], metric, float(value), t,
                                             correct=rec.get("correct")))
    return outcomes
