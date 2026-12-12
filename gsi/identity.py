"""Persistent identity and institutional memory: reconstruction from records.

A new process reconstructs the same logical system from durable records alone —
no conversation history, no in-memory state. Corruption is detected; unknown
outcomes are distinguished from successful ones.

The reconstruction target is the whole system: identity registry, evidence
state, objectives/tasks, coordination state, policy versions, and evaluation
history, all derived from the hash-chained log and the versioned registries.

Lineage: reconstruct-from-records from ``persistent-agent`` (CS-130) and
``institutional-memory`` (CS-133), extended to the full capstone system.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .canonical import canonical_json, sha256_text
from .eventlog import HashChainedLog
from .policy import GOVERNING_INVARIANTS, MECHANISM_SPECS, PolicyStore


@dataclass
class SystemSnapshot:
    """The reconstructed logical system."""
    agents: Dict[str, Any]
    evidence_state_hash: str
    objectives: Dict[str, Any]
    tasks: Dict[str, Any]
    delegations: Dict[str, Any]
    commitments: Dict[str, Any]
    policy: Dict[str, Any]
    evaluations: List[Dict[str, Any]]
    improvements: List[Dict[str, Any]]
    event_count: int
    log_fingerprint: str
    reconstruction_id: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "agents": self.agents,
            "evidence_state_hash": self.evidence_state_hash,
            "objectives": self.objectives,
            "tasks": self.tasks,
            "delegations": self.delegations,
            "commitments": self.commitments,
            "policy": self.policy,
            "evaluations": self.evaluations,
            "improvements": self.improvements,
            "event_count": self.event_count,
            "log_fingerprint": self.log_fingerprint,
            "reconstruction_id": self.reconstruction_id,
        }


class SystemReconstructor:
    """Rebuild the logical system from durable records.

    Consumes the hash-chained log plus the serialization of each subsystem's
    state. Detects log corruption (fail-closed) and reports unknown outcomes
    as unknown — never as success.
    """

    def __init__(self, log: HashChainedLog):
        self.log = log

    def reconstruct(self, subsystem_states: Dict[str, Any]) -> SystemSnapshot:
        ok, defects = self.log.verify_integrity()
        if not ok:
            raise ValueError(f"cannot reconstruct from a corrupt log: {defects[:3]}")

        agents = {a["agent_id"]: a for a in
                  (e.payload for e in self.log.by_type("agent.registered"))}
        objectives = {}
        tasks = {}
        for e in self.log.load():
            if e.event_type == "objective.created":
                objectives[e.payload["objective_id"]] = e.payload
            elif e.event_type == "objective.revised":
                objectives[e.payload["new"]["objective_id"]] = e.payload["new"]
            elif e.event_type == "task.created":
                tasks[e.payload["task_id"]] = e.payload
        delegations = {d["delegation_id"]: d for d in
                       (e.payload for e in self.log.by_type("delegation.granted"))}
        commitments = {c["commitment_id"]: c for c in
                       (e.payload for e in self.log.by_type("commitment.made"))}
        evaluations = [e.payload for e in self.log.by_type("evaluation.recorded")]
        improvements = [e.payload for e in self.log.by_type("improvement.cycle_recorded")]

        evidence_hash = subsystem_states.get("evidence_state_hash", "unknown")
        snapshot = SystemSnapshot(
            agents=agents,
            evidence_state_hash=evidence_hash,
            objectives=objectives,
            tasks=tasks,
            delegations=delegations,
            commitments=commitments,
            policy=subsystem_states.get("policy", {}),
            evaluations=evaluations,
            improvements=improvements,
            event_count=len(self.log),
            log_fingerprint=self.log.state_fingerprint(),
            reconstruction_id=sha256_text(canonical_json({
                "fingerprint": self.log.state_fingerprint(),
                "evidence": evidence_hash}))[:32],
        )
        self.log.append(event_type="system.reconstructed", actor="identity",
                        t=max((e.t for e in self.log.load()), default=0) + 1,
                        payload={"reconstruction_id": snapshot.reconstruction_id,
                                 "event_count": snapshot.event_count,
                                 "log_fingerprint": snapshot.log_fingerprint})
        return snapshot

    def corruption_report(self) -> Dict[str, Any]:
        ok, defects = self.log.verify_integrity()
        return {"intact": ok, "defects": defects, "event_count": len(self.log)}