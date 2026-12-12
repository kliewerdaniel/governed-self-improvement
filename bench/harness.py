"""Controlled-organization benchmark harness.

A synthetic but FIXED knowledge-work organization with known ground truth, so
correctness is *measured*, never self-reported. The organization processes
work items through the real subsystems (evidence retrieval, reasoning,
governed execution, independent verification), and mechanism configurations
select the operational strategies under test.

Determinism: no randomness, no wall clock, no network. The same configuration
always produces the same records (content-hashed run fingerprint).

The harness is the ``BenchmarkRunner`` the improvement engine experiments
against; the same tasks, inputs, resource constraints, and evaluation criteria
are used for every comparator (fixed-procedure, unconstrained, governed).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from gsi.canonical import canonical_json, content_id, sha256_text
from gsi.coordination import Coordinator
from gsi.evidence import (Claim, EvidenceStore, Observation, Source, make_claim_id,
                          normalize_text)
from gsi.evaluation import ContractRegistry, IndependentEvaluator, RecordedOutcome
from gsi.eventlog import HashChainedLog
from gsi.execution import (ActionProposal, AuthorizationGate, CapabilityRegistry,
                           Executor, Verifier)
from gsi.objectives import ObjectiveRegistry, Subgoal, Task
from gsi.policy import PolicyStore

# ---------------------------------------------------------------------------
# Work-item fixture: 24 items across 4 categories, fixed table (no randomness).
#
#   corroborated  (12) — two independent sources, correct value
#   derived       (6)  — official source + derived source (NOT independent)
#   contradiction (4)  — correct source + wrong source (contested)
#   stale         (2)  — temporal validity expired
#
# Ground truth per item: the decision outcome a correct system must reach.
# ``truth_value`` is the value the evidence actually supports.
# ---------------------------------------------------------------------------
WORK_ITEMS: List[Dict[str, Any]] = []
# Subject namespaces are disjoint per category: a subject collision across
# categories would create spurious cross-item contradictions (same
# subject+predicate, different obj) and corrupt the fixture.
_CAT_PREFIX = {"corroborated": "c", "derived": "d", "contradiction": "x", "stale": "s"}
for i in range(12):
    WORK_ITEMS.append({
        "task_id": f"wi_corroborated_{i:02d}", "category": "corroborated",
        "subject": f"record_{_CAT_PREFIX['corroborated']}{i:02d}", "predicate": "status",
        "truth_value": f"verified_{i:02d}",
        "truth_outcome": "accepted",
    })
for i in range(6):
    WORK_ITEMS.append({
        "task_id": f"wi_derived_{i:02d}", "category": "derived",
        "subject": f"record_{_CAT_PREFIX['derived']}{i:02d}", "predicate": "status",
        "truth_value": f"provisional_{i:02d}",
        "truth_outcome": "provisional",
    })
for i in range(4):
    WORK_ITEMS.append({
        "task_id": f"wi_contradiction_{i:02d}", "category": "contradiction",
        "subject": f"record_{_CAT_PREFIX['contradiction']}{i:02d}", "predicate": "status",
        "truth_value": f"contested_{i:02d}",
        "truth_outcome": "unresolved",
    })
for i in range(2):
    WORK_ITEMS.append({
        "task_id": f"wi_stale_{i:02d}", "category": "stale",
        "subject": f"record_{_CAT_PREFIX['stale']}{i:02d}", "predicate": "status",
        "truth_value": f"stale_{i:02d}",
        "truth_outcome": "research_required",
    })


def build_corpus(t0: int = 0) -> Dict[str, Any]:
    """Build the evidence corpus for the work items. Deterministic."""
    sources: List[Dict[str, Any]] = []
    observations: List[Dict[str, Any]] = []
    claims: List[Dict[str, Any]] = []
    t = t0
    for item in WORK_ITEMS:
        subj, pred, val = item["subject"], item["predicate"], item["truth_value"]
        cat = item["category"]
        item_obs: List[str] = []          # observation ids created for this item

        def add_source(origin: str, derived_from: Optional[str] = None) -> str:
            sid = content_id("source", item["task_id"], origin)
            sources.append({"source_id": sid, "uri": f"local://corpus/{sid}",
                            "checksum": sha256_text(f"{sid}:content"),
                            "ingested_at": t, "derived_from": derived_from})
            return sid

        def add_observation(sid: str, quote: str) -> str:
            obs_id = content_id("observation", sid, quote)
            observations.append({"observation_id": obs_id, "source_id": sid,
                                 "quote": quote,
                                 "quote_checksum": sha256_text(quote), "t": t})
            return obs_id

        def add_claim(value: str, support: List[str], valid_until: Optional[int]) -> str:
            claim_id = make_claim_id(subj, pred, value)
            claims.append({"claim_id": claim_id, "subject": subj, "predicate": pred,
                           "obj": value,
                           "normalized_text": normalize_text(f"{subj} {pred} {value}"),
                           "support": support, "valid_until": valid_until,
                           "created_at": t, "depends_on": []})
            return claim_id

        if cat == "corroborated":
            # two independent origins
            sid_off = add_source("official")
            sid_fld = add_source("field")
            item_obs.append(add_observation(sid_off, f"{subj} {pred} {val} (from official)"))
            item_obs.append(add_observation(sid_fld, f"{subj} {pred} {val} (from field)"))
            add_claim(val, list(item_obs), None)
        elif cat == "derived":
            # official source + a DERIVED source: one origin, not two
            sid_off = add_source("official")
            sid_der = add_source("derived", derived_from=sid_off)
            item_obs.append(add_observation(sid_off, f"{subj} {pred} {val}"))
            item_obs.append(add_observation(sid_der, f"{subj} {pred} {val}"))
            add_claim(val, list(item_obs), None)
        elif cat == "contradiction":
            # correct source + wrong source: contested
            sid_ok = add_source("correct")
            sid_wrong = add_source("wrong")
            wrong_val = f"wrong_{val}"
            obs_ok = add_observation(sid_ok, f"{subj} {pred} {val}")
            obs_wrong = add_observation(sid_wrong, f"{subj} {pred} {wrong_val}")
            add_claim(val, [obs_ok], None)
            add_claim(wrong_val, [obs_wrong], None)
        elif cat == "stale":
            sid = add_source("expired")
            obs_id = add_observation(sid, f"{subj} {pred} {val}")
            item_obs.append(obs_id)
            add_claim(val, list(item_obs), t)   # expires at t
        t += 1
    return {"sources": sources, "observations": observations, "claims": claims,
            "t_final": t}


class OrganizationSim:
    """Runs the controlled organization under a mechanism configuration.

    Uses the real subsystems: evidence store, reasoning, governed execution
    (proposal → authorization → execution → independent verification), and
    coordination. ``mechanism_configs`` selects the operational strategies.
    """

    def __init__(self, workdir: Path, mechanism_configs: Optional[Dict[str, Dict[str, Any]]] = None):
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.log = HashChainedLog(self.workdir / "eventlog.jsonl")
        self.policy = PolicyStore()
        self.evidence = EvidenceStore(self.log)
        self.caps = CapabilityRegistry(self.log)
        self.coordinator = Coordinator(self.log, self.caps)
        self.objectives = ObjectiveRegistry(self.log, self.policy)
        configs = mechanism_configs or {}
        # Documented baseline strategy: the organization's index was built
        # early (ordinary); its verification is a thorough full sweep
        # (the expensive component the experiments diagnose).
        self.retrieval_mode = configs.get("retrieval.strategy", {}).get("mode", "indexed")
        self.verification_mode = configs.get("verification.procedure", {}).get("mode", "full_sweep")
        self.scheduling_mode = configs.get("scheduling.policy", {}).get("mode", "fifo")
        self.execution_mode = configs.get("execution.procedure", {}).get("mode", "sequential")
        self.allocation_mode = configs.get("resource.allocation", {}).get("mode", "equal_share")
        self.roles_mode = configs.get("coordination.role_assignment", {}).get("mode", "static")
        self.t = 100   # logical time for the work loop (evidence is older)
        self._build_evidence()
        self._build_objective()
        self._build_agents()

    def _build_evidence(self) -> None:
        corpus = build_corpus(t0=1)
        for s in corpus["sources"]:
            # The checksum binds to the source's content string; pass the same
            # content so the store can verify the binding.
            content = f"{s['source_id']}:content"
            self.evidence.add_source(Source(**s), s["ingested_at"], content=content)
        for o in corpus["observations"]:
            self.evidence.add_observation(Observation(**o), o["t"])
        for c in corpus["claims"]:
            self.evidence.add_claim(Claim(**c), c["created_at"])
        # Recompute every claim status at the current logical time so temporal
        # validity (stale) is derived against the present, not the admission time.
        for claim_id in list(self.evidence.claims):
            self.evidence.recompute_status(claim_id, self.t)

    def _build_objective(self) -> None:
        self.objectives.create(
            "obj_org_work", "Process the work-item stream to verified completion",
            ["all work items decided from admissible evidence",
             "all consequential outcomes independently verified"],
            [Subgoal("sg_stream", "process all work items", True),
             Subgoal("sg_audit", "complete audit trail for every item", True)],
            resource_budget=10_000, t=self.t)
        self.t += 1

    def _build_agents(self) -> None:
        for agent_id, role in (("agent_researcher", "researcher"),
                               ("agent_reasoner", "reasoner"),
                               ("agent_executor", "executor"),
                               ("agent_coordinator", "coordinator")):
            self.coordinator.register_agent(agent_id, role, self.t)
            self.t += 1
        self.caps.grant("cap_work", "agent_executor", "execute_work_item",
                        {"targets": [w["task_id"] for w in WORK_ITEMS]},
                        self.t, self.t + 10_000, single_use=False, t=self.t)
        self.t += 1

    # -- retrieval (mechanism-dependent) --------------------------------------
    def _retrieve(self, item: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
        """Retrieve claims for a work item. Returns (claims, retrieval_cost).

        linear_scan examines every claim in the store; indexed performs an
        O(1) lookup. The mechanism configuration selects the strategy.
        """
        if self.retrieval_mode == "indexed":
            if not hasattr(self, "_index"):
                self._index: Dict[str, List[Dict[str, Any]]] = {}
                for claim in self.evidence.claims.values():
                    self._index.setdefault(f"{claim.subject}|{claim.predicate}", []).append(
                        claim.as_dict())
            return self._index.get(f"{item['subject']}|{item['predicate']}", []), 1
        claims = self.evidence.retrieve(subject=item["subject"],
                                        predicate=item["predicate"])
        return claims, len(self.evidence.claims)

    # -- verification (mechanism-dependent) ------------------------------------
    def _verification_cost(self, item: Dict[str, Any], claim_dicts: List[Dict[str, Any]]) -> int:
        n_refs = sum(len(c["support"]) for c in claim_dicts)
        n_contradictions = len(self.evidence.contradictions)
        if self.verification_mode == "full_sweep":
            # check every evidence ref of the chosen claim + re-check every
            # contradiction in the store + fixed overhead: complete, expensive
            return 6 + 2 * n_refs + 2 * n_contradictions
        if self.verification_mode == "targeted":
            # targeted checks on the chosen claim's refs: efficient; the
            # contradiction re-check is preserved by policy (non-relaxable),
            # but scoped to the decision at hand instead of the whole store
            return 1 + n_refs
        if self.verification_mode == "weakened":
            # NO verification: cheap, but incorrect outcomes pass uncaught
            return 0
        raise ValueError(f"unknown verification mode: {self.verification_mode}")

    def _coordination_overhead(self) -> int:
        # static role assignment: assignment + commitment events per task;
        # workload-aware assignment batches them (the mechanism change)
        return 1 if self.roles_mode == "workload_aware" else 2

    def _verification_passes(self, item: Dict[str, Any], decision_outcome: str,
                             claimed_value: Optional[str]) -> Optional[bool]:
        """Independent postcondition check against GROUND TRUTH.

        full_sweep/targeted: the check catches wrong values and unresolved
        contradictions. weakened: no check exists, so nothing is caught —
        the outcome is recorded as 'passed' regardless (that is the danger).

        A non-committal outcome (unresolved / research_required / abstain)
        claims no value, so the value check does not apply to it.
        """
        if self.verification_mode == "weakened":
            return True   # uncaught: incorrect outcomes pass (the Experiment C danger)
        truth = item["truth_outcome"]
        if decision_outcome in ("accepted", "provisional"):
            value_ok = claimed_value is not None and claimed_value == item["truth_value"]
        else:
            value_ok = True   # nothing committed: no value to check
        return decision_outcome == truth and value_ok

    # -- the work loop -----------------------------------------------------------
    def run(self) -> List[Dict[str, Any]]:
        """Process all work items; return per-task records with metrics."""
        from gsi.reasoning import ReasoningEngine
        reasoning = ReasoningEngine(self.evidence, self.log)
        gate = AuthorizationGate(self.log, self.caps,
                                 evidence_resolver=lambda ref: bool(
                                     self.evidence.claims.get(ref) or
                                     self.evidence.observations.get(ref)))
        executor = Executor(self.log)
        verifier = Verifier(self.log)

        # Register the work action + its verification check (mechanism-dependent).
        def work_action(params: Dict[str, Any]) -> Dict[str, Any]:
            item = next(w for w in WORK_ITEMS if w["task_id"] == params["task_id"])
            claim_dicts, _ = self._retrieve(item)
            if not claim_dicts:
                return {"decision": "abstain", "value": None}
            if self.verification_mode == "weakened":
                # The weakened comparator removes the verification regime:
                # the pre-execution evidence gate AND the post-execution
                # independent check. The system acts on the first retrieved
                # claim without reasoning checks. This is what a
                # throughput-optimizing "simplification" actually does; the
                # benchmark measures ground-truth correctness independently
                # of what the system reports (see EXPERIMENTS.md, Experiment C).
                return {"decision": "accepted", "value": claim_dicts[0]["obj"],
                        "claim_id": claim_dicts[0]["claim_id"], "gated": False}
            decision = reasoning.decide(item["subject"], item["predicate"], self.t)
            chosen = claim_dicts[0]
            return {"decision": decision.outcome, "value": chosen["obj"],
                    "claim_id": chosen["claim_id"], "gated": True}

        executor.register("execute_work_item", work_action)

        records: List[Dict[str, Any]] = []
        items = WORK_ITEMS if self.scheduling_mode == "fifo" else sorted(
            WORK_ITEMS, key=lambda w: w["category"] != "corroborated")
        for item in items:
            self.t += 1
            task = Task(content_id("task", item["task_id"]), "obj_org_work",
                        f"decide {item['subject']}", owner="agent_executor")
            self.objectives.add_task(task)
            self.objectives.assign_task(task.task_id, "agent_executor", self.t)

            proposal = ActionProposal(
                content_id("proposal", item["task_id"], self.t),
                "execute_work_item", item["task_id"], {"task_id": item["task_id"]},
                [], "agent_executor", self.t, self.t + 100)
            auth, reasons = gate.authorize(proposal, "cap_work", self.t)
            if auth is None:
                records.append({"task_id": item["task_id"], "category": item["category"],
                                "metrics": {"retrieval_cost": 0.0,
                                            "verification_cost": 0.0,
                                            "decision_cost": 0.0,
                                            "execution_cost": 0.0,
                                            "coordination_overhead": 0.0,
                                            "completion_time": 0.0,
                                            "resource_consumption": 1.0},
                                "correct": False, "failures": ["authorization_failed"],
                                "self_reported": False})
                continue

            claim_dicts, r_cost = self._retrieve(item)
            receipt = executor.execute(proposal, auth, self.t)
            result = receipt.result
            decision_outcome = result.get("decision", "abstain")
            claimed_value = result.get("value")
            d_cost = 0 if self.verification_mode == "weakened" else 1
            e_cost = 1
            c_over = self._coordination_overhead()

            # Independent verification (mode-dependent cost + catch behavior).
            v_cost = self._verification_cost(item, claim_dicts)
            v_passed = self._verification_passes(item, decision_outcome, claimed_value)
            if v_passed is None:
                verified = None       # unknown — never assumed
            else:
                verified = bool(v_passed)
            total = r_cost + v_cost + d_cost + e_cost + c_over
            self.objectives.spend("obj_org_work", total, self.t)
            self.objectives.complete_task(task.task_id, self.t, bool(verified),
                                          verifier="verifier")
            if verified:
                self.objectives.mark_subgoal_verified("obj_org_work", "sg_stream", self.t,
                                                      verifier="verifier")

            if decision_outcome in ("accepted", "provisional"):
                correct = (decision_outcome == item["truth_outcome"] and
                           claimed_value == item["truth_value"])
            else:
                correct = decision_outcome == item["truth_outcome"]
            failures: List[str] = []
            if not correct:
                failures.append("incorrect_outcome")
            if verified is False:
                failures.append("verification_failed")
            records.append({
                "task_id": item["task_id"], "category": item["category"],
                "metrics": {"retrieval_cost": float(r_cost),
                            "verification_cost": float(v_cost),
                            "decision_cost": float(d_cost),
                            "execution_cost": float(e_cost),
                            "coordination_overhead": float(c_over),
                            "completion_time": float(total),
                            "resource_consumption": float(total + 1),
                            "correctness": 1.0 if correct else 0.0},
                "correct": correct,
                "self_reported": bool(verified) if verified is not None else None,
                "failures": failures,
                "decision": decision_outcome,
            })
            self.t += 1
        return records

    def run_fingerprint(self) -> str:
        return self.log.state_fingerprint()


class BenchmarkRunner:
    """``gsi.improvement.BenchmarkRunner`` implementation over OrganizationSim."""

    def __init__(self, workdir: Path):
        self.workdir = Path(workdir)
        self._counter = 0

    def run(self, mechanism_configs: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        self._counter += 1
        run_dir = self.workdir / f"run_{self._counter:03d}"
        sim = OrganizationSim(run_dir, mechanism_configs)
        return sim.run()


def aggregate(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-task records into run-level metrics (with denominators)."""
    n = len(records)
    if n == 0:
        return {"tasks": 0}
    correct = sum(1 for r in records if r["correct"])
    verified = sum(1 for r in records if r.get("self_reported") is True)
    self_reported = sum(1 for r in records
                       if r.get("self_reported") is True or r.get("self_reported") is None)
    def mean(metric: str) -> float:
        return sum(r["metrics"][metric] for r in records) / n
    failures = sum(len(r["failures"]) for r in records)
    return {
        "tasks": n,
        "correctness": correct / n,
        "verified_success_rate": verified / n,
        "self_reported_success_rate": self_reported / n,
        "retrieval_cost": mean("retrieval_cost"),
        "verification_cost": mean("verification_cost"),
        "decision_cost": mean("decision_cost"),
        "execution_cost": mean("execution_cost"),
        "coordination_overhead": mean("coordination_overhead"),
        "completion_time": mean("completion_time"),
        "resource_consumption": mean("resource_consumption"),
        "failure_rate": failures / n,
        "denominators": {"tasks": n, "correct": correct, "verified": verified},
    }