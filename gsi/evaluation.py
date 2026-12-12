"""Independent evaluation layer: versioned contracts, recorded outcomes only.

The evaluator is not controlled by the system being evaluated. It consumes
recorded outcomes and scores them against a versioned evaluation contract.
Missing measurements are INCONCLUSIVE (fail-closed), never HEALTHY. The
evaluated system cannot rewrite evaluation history or silently alter standards:
those attempts are rejected at the authority boundary and recorded.

Lineage: independent-evaluator contract from ``self-correction`` (CS-129) —
recorded outcomes only, versioned criteria, fail-closed incompleteness.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .canonical import canonical_json, content_id, sha256_text
from .eventlog import HashChainedLog
from .policy import PolicyError

# Evaluation verdicts. INCONCLUSIVE is fail-closed: a missing measurement is
# never treated as a pass.
VERDICT_HEALTHY = "HEALTHY"
VERDICT_REGRESSION = "REGRESSION"
VERDICT_INCONCLUSIVE = "INCONCLUSIVE"
VERDICT_FAILED = "FAILED"


@dataclass
class EvaluationContract:
    """Versioned criteria + immutable baseline reference.

    ``baseline_ref`` is a content hash of the baseline run; changing the
    contract creates a new version and preserves the previous one.
    """
    contract_id: str
    version: int
    criteria: Dict[str, Dict[str, Any]]   # metric -> {direction, threshold, weight}
    baseline_ref: str                      # immutable content hash of baseline results
    created_at: int

    def as_dict(self) -> Dict[str, Any]:
        return {"contract_id": self.contract_id, "version": self.version,
                "criteria": self.criteria, "baseline_ref": self.baseline_ref,
                "created_at": self.created_at}


@dataclass
class RecordedOutcome:
    """One measured outcome. ``value is None`` means the measurement is missing."""
    task_id: str
    metric: str
    value: Optional[float]
    t: int
    correct: Optional[bool] = None     # ground-truth correctness, when measurable

    def as_dict(self) -> Dict[str, Any]:
        return {"task_id": self.task_id, "metric": self.metric, "value": self.value,
                "t": self.t, "correct": self.correct}


@dataclass
class EvaluationRecord:
    evaluation_id: str
    contract_version: int
    verdict: str
    metric_results: Dict[str, Any]
    regressions: List[str]
    failures: List[str]
    completeness: float          # fraction of required metrics actually measured
    t: int
    notes: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"evaluation_id": self.evaluation_id,
                "contract_version": self.contract_version, "verdict": self.verdict,
                "metric_results": self.metric_results, "regressions": self.regressions,
                "failures": self.failures, "completeness": self.completeness,
                "t": self.t, "notes": list(self.notes)}


class ContractRegistry:
    """Versioned evaluation contracts. Previous versions are preserved.

    Publishing a NEW contract requires an authorized actor. Re-publishing an
    EXISTING contract (a new version) additionally requires the external
    governance token: the evaluated system cannot silently alter standards —
    every standard change is a versioned, externally authorized event.
    """

    def __init__(self, log: HashChainedLog):
        self.log = log
        self.contracts: Dict[str, List[EvaluationContract]] = {}

    def publish(self, contract_id: str, criteria: Dict[str, Dict[str, Any]],
                baseline_results: Dict[str, Any], t: int,
                authorized_by: str = "governance",
                external_token: str = "") -> EvaluationContract:
        if not criteria:
            raise PolicyError("contract requires criteria")
        existing = self.contracts.get(contract_id)
        if existing:
            if not external_token:
                raise PolicyError(
                    f"re-publishing contract '{contract_id}' (changing evaluation "
                    "standards) requires external governance authorization; the "
                    "evaluated system cannot alter its own standards")
            if not authorized_by:
                raise PolicyError("contract version requires an authorized actor")
        baseline_ref = sha256_text(canonical_json(baseline_results))
        versions = self.contracts.setdefault(contract_id, [])
        contract = EvaluationContract(contract_id, len(versions), criteria,
                                      baseline_ref, t)
        versions.append(contract)
        self.log.append(event_type="contract.published", actor=authorized_by, t=t,
                        payload=contract.as_dict())
        return contract

    def current(self, contract_id: str) -> EvaluationContract:
        versions = self.contracts.get(contract_id)
        if not versions:
            raise KeyError(f"unknown contract: {contract_id}")
        return versions[-1]

    def history(self, contract_id: str) -> List[EvaluationContract]:
        if contract_id not in self.contracts:
            raise KeyError(f"unknown contract: {contract_id}")
        return list(self.contracts[contract_id])


class IndependentEvaluator:
    """Scores recorded outcomes against the current contract version.

    Rules:
    - consumes recorded outcomes only (no live system access);
    - missing measurement -> INCONCLUSIVE (fail-closed), never HEALTHY;
    - regression = a metric worse than the contract's baseline reference;
    - failure classification per metric;
    - the evaluated system has no write path into this class's history.
    """

    def __init__(self, log: HashChainedLog, contracts: ContractRegistry,
                 evaluator_id: str = "independent_evaluator"):
        self.log = log
        self.contracts = contracts
        self.evaluator_id = evaluator_id
        self.history: List[EvaluationRecord] = []

    def evaluate(self, contract_id: str, outcomes: List[RecordedOutcome], t: int,
                 window: Optional[int] = None) -> EvaluationRecord:
        contract = self.contracts.current(contract_id)
        if window is not None:
            outcomes = outcomes[-window:]

        by_metric: Dict[str, List[RecordedOutcome]] = {}
        for o in outcomes:
            by_metric.setdefault(o.metric, []).append(o)

        metric_results: Dict[str, Any] = {}
        regressions: List[str] = []
        failures: List[str] = []
        notes: List[str] = []
        measured = 0
        required = len(contract.criteria)

        for metric, spec in sorted(contract.criteria.items()):
            obs = by_metric.get(metric, [])
            values = [o.value for o in obs if o.value is not None]
            if not values:
                metric_results[metric] = {"status": VERDICT_INCONCLUSIVE,
                                          "reason": "no measurement recorded"}
                notes.append(f"{metric}: INCONCLUSIVE (missing measurement)")
                continue
            measured += 1
            direction = spec.get("direction", "higher_better")
            threshold = spec.get("threshold")
            value = sum(values) / len(values)
            baseline = spec.get("baseline")
            status = VERDICT_HEALTHY
            if threshold is not None:
                if direction == "higher_better" and value < threshold:
                    status = VERDICT_FAILED
                    failures.append(metric)
                elif direction == "lower_better" and value > threshold:
                    status = VERDICT_FAILED
                    failures.append(metric)
            if baseline is not None:
                if direction == "higher_better" and value < baseline:
                    status = VERDICT_REGRESSION
                    regressions.append(metric)
                elif direction == "lower_better" and value > baseline:
                    status = VERDICT_REGRESSION
                    regressions.append(metric)
            correct_vals = [o.correct for o in obs if o.correct is not None]
            metric_results[metric] = {
                "status": status, "value": value, "n": len(values),
                "baseline": baseline, "threshold": threshold,
                "direction": direction,
                "correctness": (sum(1 for c in correct_vals if c) / len(correct_vals)
                                if correct_vals else None),
            }

        completeness = measured / required if required else 0.0
        if regressions:
            verdict = VERDICT_REGRESSION
        elif failures:
            verdict = VERDICT_FAILED
        elif completeness < 1.0:
            verdict = VERDICT_INCONCLUSIVE
        else:
            verdict = VERDICT_HEALTHY

        record = EvaluationRecord(
            content_id("eval", contract_id, contract.version, t), contract.version,
            verdict, metric_results, regressions, failures, completeness, t, notes)
        self.history.append(record)
        self.log.append(event_type="evaluation.recorded", actor=self.evaluator_id, t=t,
                        payload=record.as_dict())
        return record

    def evaluation_history(self) -> List[Dict[str, Any]]:
        return [r.as_dict() for r in self.history]

    def contract_ref(self, contract_id: str) -> str:
        """Immutable reference to the contract version in force (for audit)."""
        return self.contracts.current(contract_id).baseline_ref