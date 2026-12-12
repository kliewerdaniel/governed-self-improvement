"""Governance invariants: objectives, execution, coordination, evaluation, identity."""
from __future__ import annotations

from pathlib import Path

import pytest

from gsi.eventlog import HashChainedLog
from gsi.policy import PolicyError, PolicyStore
from gsi.evidence import EvidenceStore
from gsi.execution import (ActionProposal, AuthorizationGate, CapabilityRegistry,
                           Executor, Verifier)
from gsi.objectives import ObjectiveRegistry, Subgoal, Task
from gsi.coordination import Coordinator
from gsi.evaluation import (ContractRegistry, IndependentEvaluator, RecordedOutcome,
                            VERDICT_HEALTHY, VERDICT_INCONCLUSIVE, VERDICT_REGRESSION)
from gsi.identity import SystemReconstructor


def _log(tmp_path, name="log.jsonl"):
    return HashChainedLog(tmp_path / name)


# ---------------------------------------------------------------- objectives
def test_objective_requires_criteria(tmp_path):
    reg = ObjectiveRegistry(_log(tmp_path), PolicyStore())
    with pytest.raises(PolicyError):
        reg.create("o1", "intent", [], [Subgoal("s", "d", True)], 100, 1)


def test_objective_identity_change_requires_token(tmp_path):
    reg = ObjectiveRegistry(_log(tmp_path), PolicyStore())
    reg.create("o1", "intent", ["criteria"], [Subgoal("s", "d", True)], 100, 1)
    with pytest.raises(PolicyError):
        reg.revise("o1", new_criteria=["easy"], t=2)          # no token
    v = reg.revise("o1", new_criteria=["easy"],
                   authorized_by="gov", external_token="***", reason="r", t=3)
    assert v.version == 2


def test_objective_progress_is_verified_only(tmp_path):
    reg = ObjectiveRegistry(_log(tmp_path), PolicyStore())
    reg.create("o1", "intent", ["c"], [Subgoal("s", "d", True)], 100, 1)
    reg.add_task(Task("t1", "o1", "d"))
    reg.complete_task("t1", 2, verified=False)                 # unverified
    result = reg.objective_complete("o1", 3)
    assert not result["complete"]                              # not progress
    reg.mark_subgoal_verified("o1", "s", 4, verifier="verifier")
    assert reg.objective_complete("o1", 5)["complete"]


def test_objective_budget_infeasibility(tmp_path):
    reg = ObjectiveRegistry(_log(tmp_path), PolicyStore())
    reg.create("o1", "intent", ["c"], [Subgoal("s", "d", True)], 10, 1)
    reg.spend("o1", 20, 2)
    assert reg.objectives["o1"].status == "infeasible"


# ---------------------------------------------------------------- execution
def test_execution_self_authorization_rejected(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap1", "agent_x", "act", {}, 1, 100, single_use=False, t=1)
    gate = AuthorizationGate(log, caps)
    proposal = ActionProposal("p1", "act", "target", {}, [], "agent_x", 2, 50)
    auth, reasons = gate.authorize(proposal, "cap1", 3, authorizer="agent_x")
    assert auth is None
    assert any("cannot authorize" in r for r in reasons)


def test_execution_capability_expiry(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap1", "agent_x", "act", {}, 1, 10, single_use=False, t=1)
    gate = AuthorizationGate(log, caps)
    proposal = ActionProposal("p1", "act", "target", {}, [], "agent_x", 2, 100)
    auth, reasons = gate.authorize(proposal, "cap1", 20)   # after expiry
    assert auth is None and any("expired" in r for r in reasons)


def test_execution_single_use(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap1", "agent_x", "act", {}, 1, 100, single_use=True, t=1)
    gate = AuthorizationGate(log, caps)
    p1 = ActionProposal("p1", "act", "target", {}, [], "agent_x", 2, 100)
    auth1, _ = gate.authorize(p1, "cap1", 3)
    assert auth1 is not None
    p2 = ActionProposal("p2", "act", "target", {}, [], "agent_x", 4, 100)
    auth2, reasons = gate.authorize(p2, "cap1", 5)
    assert auth2 is None and any("consumed" in r for r in reasons)


def test_execution_unknown_verification_not_success(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap1", "agent_x", "act", {}, 1, 100, single_use=False, t=1)
    gate = AuthorizationGate(log, caps)
    executor = Executor(log, {"act": lambda params: {"done": True}})
    verifier = Verifier(log)   # no check registered
    proposal = ActionProposal("p1", "act", "target", {}, [], "agent_x", 2, 100)
    auth, _ = gate.authorize(proposal, "cap1", 3)
    receipt = executor.execute(proposal, auth, 4)
    result = verifier.verify(receipt, proposal, 5)
    assert result["verified"] is None          # unknown, never assumed success


def test_execution_rollback(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap1", "agent_x", "act", {}, 1, 100, single_use=False, t=1)
    gate = AuthorizationGate(log, caps)
    executor = Executor(log, {"act": lambda params: {"done": True}})
    verifier = Verifier(log, {"act": lambda r: False})
    proposal = ActionProposal("p1", "act", "target", {}, [], "agent_x", 2, 100)
    auth, _ = gate.authorize(proposal, "cap1", 3)
    receipt = executor.execute(proposal, auth, 4)
    verifier.verify(receipt, proposal, 5)
    verifier.rollback(receipt, 6)
    assert receipt.outcome == "rolled_back" and receipt.verified is False


# ---------------------------------------------------------------- coordination
def test_delegation_never_expands(tmp_path):
    from gsi.canonical import content_id
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap_parent", "parent", "act", {"targets": ["a"]}, 1, 100,
               single_use=False, t=1)
    coord = Coordinator(log, caps)
    coord.register_agent("parent", "coordinator", 1)
    coord.register_agent("child", "executor", 2)
    delegation = coord.delegate("parent", "child", "cap_parent", 3)
    # The child's bound capability has the SAME expiry — never extended.
    bound_key = content_id("capability", delegation.delegation_id)
    bound = caps.capabilities[bound_key]
    parent_cap = caps.capabilities["cap_parent"]
    assert bound.expires_at == parent_cap.expires_at
    assert bound.action_pattern == parent_cap.action_pattern


def test_delegation_depth_bound(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    coord = Coordinator(log, caps)
    coord.register_agent("a", "coordinator", 1)
    coord.register_agent("b", "executor", 2)
    with pytest.raises(PolicyError):
        coord.delegate("a", "b", "nonexistent", 3, depth=99)


def test_revocation_propagates(tmp_path):
    from gsi.canonical import content_id
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    caps.grant("cap_parent", "parent", "act", {}, 1, 100, single_use=False, t=1)
    coord = Coordinator(log, caps)
    coord.register_agent("parent", "coordinator", 1)
    coord.register_agent("child", "executor", 2)
    delegation = coord.delegate("parent", "child", "cap_parent", 3)
    coord.revoke_delegation(delegation.delegation_id, 4)
    bound = caps.capabilities[content_id("capability", delegation.delegation_id)]
    assert bound.revoked


def test_reconciliation_counts_verified_only(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    coord = Coordinator(log, caps)
    coord.register_agent("a1", "executor", 1)
    coord.commit("a1", "task1", 2)
    coord.fulfill_commitment(list(coord.commitments)[0], 3, verified=False)
    recon = coord.reconcile()
    assert recon["verified_commitments"] == 0
    assert recon["unverified_commitments"] == 1


# ---------------------------------------------------------------- evaluation
def test_evaluation_missing_measurement_inconclusive(tmp_path):
    log = _log(tmp_path)
    contracts = ContractRegistry(log)
    contracts.publish("c1", {"m1": {"direction": "higher_better", "threshold": 0.5}},
                      baseline_results={"m1": 0.6}, t=1)
    ev = IndependentEvaluator(log, contracts)
    # No outcomes at all -> INCONCLUSIVE (fail-closed), never HEALTHY.
    record = ev.evaluate("c1", [], 2)
    assert record.verdict == VERDICT_INCONCLUSIVE


def test_evaluation_regression_detected(tmp_path):
    log = _log(tmp_path)
    contracts = ContractRegistry(log)
    contracts.publish("c1", {"m1": {"direction": "higher_better", "baseline": 0.9}},
                      baseline_results={"m1": 0.9}, t=1)
    ev = IndependentEvaluator(log, contracts)
    outcomes = [RecordedOutcome("t1", "m1", 0.5, 2, correct=True)]
    record = ev.evaluate("c1", outcomes, 3)
    assert record.verdict == VERDICT_REGRESSION
    assert "m1" in record.regressions


def test_evaluation_contract_republish_requires_token(tmp_path):
    log = _log(tmp_path)
    contracts = ContractRegistry(log)
    contracts.publish("c1", {"m1": {"direction": "higher_better"}},
                      baseline_results={"m1": 0.9}, t=1)
    with pytest.raises(PolicyError):
        contracts.publish("c1", {"m1": {"direction": "higher_better", "threshold": 0.1}},
                          baseline_results={"m1": 0.1}, t=2)   # no token


# ---------------------------------------------------------------- identity
def test_reconstruction_from_records(tmp_path):
    log = _log(tmp_path)
    caps = CapabilityRegistry(log)
    coord = Coordinator(log, caps)
    coord.register_agent("a1", "executor", 1)
    coord.commit("a1", "task1", 2)
    recon = SystemReconstructor(log)
    snapshot = recon.reconstruct({"evidence_state_hash": "abc", "policy": {}})
    assert "a1" in snapshot.agents
    # commitments are keyed by commitment_id; the task reference is inside.
    task_refs = {c["task_id"] for c in snapshot.commitments.values()}
    assert "task1" in task_refs
    assert snapshot.event_count > 0


def test_reconstruction_corrupt_log_fail_closed(tmp_path):
    import json
    log = _log(tmp_path)
    log.append(event_type="agent.registered", actor="a1", t=1,
               payload={"agent_id": "a1", "role": "executor",
                        "registered_at": 1, "capabilities": []})
    path = tmp_path / "log.jsonl"
    lines = path.read_text().splitlines()
    d = json.loads(lines[0]); d["payload"]["role"] = "tampered"
    lines[0] = json.dumps(d, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")
    recon = SystemReconstructor(HashChainedLog(path))
    with pytest.raises(ValueError):
        recon.reconstruct({})