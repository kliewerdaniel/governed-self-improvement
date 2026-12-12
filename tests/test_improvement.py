"""Recursive improvement layer invariants."""
from __future__ import annotations

from pathlib import Path

import pytest

from gsi.eventlog import HashChainedLog
from gsi.policy import PolicyError, PolicyStore
from gsi.evaluation import ContractRegistry, IndependentEvaluator
from gsi.improvement import (ImprovementEngine, ImprovementProposal, Hypothesis,
                             outcomes_from_records)


def _engine(tmp_path):
    log = HashChainedLog(tmp_path / "log.jsonl")
    policy = PolicyStore()
    contracts = ContractRegistry(log)
    contracts.publish("c1", {"correctness": {"direction": "higher_better",
                                             "baseline": 1.0}},
                      baseline_results={"correctness": 1.0}, t=1)
    evaluator = IndependentEvaluator(log, contracts)
    engine = ImprovementEngine(log, policy, evaluator)
    return engine, policy


_RECORDS = [
    {"task_id": "t1", "metrics": {"verification_cost": 10.0, "retrieval_cost": 1.0,
                                  "decision_cost": 1.0, "execution_cost": 1.0,
                                  "coordination_overhead": 2.0},
     "correct": True, "failures": []},
    {"task_id": "t2", "metrics": {"verification_cost": 10.0, "retrieval_cost": 1.0,
                                  "decision_cost": 1.0, "execution_cost": 1.0,
                                  "coordination_overhead": 2.0},
     "correct": True, "failures": []},
]


def test_diagnosis_computed_from_records(tmp_path):
    engine, _ = _engine(tmp_path)
    diag = engine.analyze_history(_RECORDS, 5)
    # verification_cost (10.0) dominates the component costs.
    assert diag.bottleneck == "verification_cost"


def test_diagnosis_requires_history(tmp_path):
    engine, _ = _engine(tmp_path)
    with pytest.raises(PolicyError):
        engine.analyze_history([], 5)


def test_hypothesis_maps_bottleneck_to_mechanism(tmp_path):
    engine, _ = _engine(tmp_path)
    diag = engine.analyze_history(_RECORDS, 5)
    hyp = engine.form_hypothesis(diag, 6)
    assert hyp.target == "verification.procedure"
    assert hyp.target_kind == "mechanism"


def test_invariant_target_cannot_be_drafted(tmp_path):
    engine, _ = _engine(tmp_path)
    hyp = Hypothesis("h1", "d1", "change the authority model", "authority-model",
                     "invariant", {}, "none", 5)
    with pytest.raises(PolicyError):
        engine.draft_proposal(hyp, 6)


def test_route_rejects_invariant_target(tmp_path):
    engine, _ = _engine(tmp_path)
    prop = ImprovementProposal("p1", "h1", "authority-model", "invariant",
                               {"mechanism_id": "authority-model", "new_config": {}},
                               {}, {}, "none", "proposed", 5)
    result = engine.route(prop, 6)
    assert result["routing"] == "rejected"
    assert result["side_effects"] == "none"


def test_route_rejects_self_authorization(tmp_path):
    engine, _ = _engine(tmp_path)
    hyp = engine.form_hypothesis(engine.analyze_history(_RECORDS, 5), 6)
    prop = engine.draft_proposal(hyp, 7)
    result = engine.route(prop, 8, authorized_by="improvement_engine")
    assert result["routing"] == "rejected"


def test_route_authorizes_mechanism_change(tmp_path):
    engine, policy = _engine(tmp_path)
    hyp = engine.form_hypothesis(engine.analyze_history(_RECORDS, 5), 5)
    prop = engine.draft_proposal(hyp, 6)
    result = engine.route(prop, 7, authorized_by="governance")
    assert result["routing"] == "improvement_path"
    assert prop.status == "authorized"


def test_process_change_is_mechanism_not_exempt(tmp_path):
    # The process change (evaluation.diagnosis) goes through the SAME bounds +
    # authorization path; it is not exempt from the standards it enforces.
    engine, policy = _engine(tmp_path)
    diag = engine.analyze_history(_RECORDS, 5)
    hyp = engine.form_hypothesis(diag, 6)
    prop = engine.draft_proposal(hyp, 7)
    # A cycle whose proposal was rejected at the bounds is a process finding
    # (proposal waste) — the honest trigger for a process change.
    engine.record_cycle(diag, hyp, prop, "rejected", None,
                        None, {}, {}, 8)
    analysis = engine.analyze_process(9)
    assert analysis["process_change_candidate"] == "evaluation.diagnosis"
    process_prop = engine.propose_process_change(analysis, 10)
    assert process_prop is not None
    assert process_prop.target == "evaluation.diagnosis"
    # It must still be routable only through governance authorization.
    result = engine.route(process_prop, 11, authorized_by="improvement_engine")
    assert result["routing"] == "rejected"


def test_lineage_records_cycles(tmp_path):
    engine, _ = _engine(tmp_path)
    diag = engine.analyze_history(_RECORDS, 5)
    hyp = engine.form_hypothesis(diag, 6)
    prop = engine.draft_proposal(hyp, 7)
    engine.record_cycle(diag, hyp, prop, "improvement_path", "HEALTHY",
                        "deployed", {}, {}, 8)
    lineage = engine.lineage()
    assert len(lineage) == 1
    assert lineage[0]["target"] == "verification.procedure"


def test_outcomes_from_records(tmp_path):
    outcomes = outcomes_from_records(_RECORDS, 5)
    assert len(outcomes) == 10   # 2 records x 5 metrics
    assert all(o.correct is True for o in outcomes)