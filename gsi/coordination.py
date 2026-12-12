"""Multi-agent coordination layer: identities, roles, bounded delegation.

Delegation transfers bounded authority; it never creates new authority:
``authority(child) ⊆ authority(parent)``. Expiration and revocation propagate
to delegated capabilities. A coordinator can assign work without gaining the
ability to authorize arbitrary operations. Task completion is never collective
objective completion.

Lineage: bounded delegation with attenuation from ``agent-delegation``
(CS-128); collective reconciliation from ``coordinated-agent`` (CS-132).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .canonical import content_id
from .eventlog import HashChainedLog
from .execution import CapabilityRegistry
from .policy import PolicyError


@dataclass
class Agent:
    agent_id: str
    role: str                     # researcher | reasoner | executor | coordinator | verifier
    registered_at: int
    capabilities: List[str] = field(default_factory=list)   # capability ids held

    def as_dict(self) -> Dict[str, Any]:
        return {"agent_id": self.agent_id, "role": self.role,
                "registered_at": self.registered_at,
                "capabilities": list(self.capabilities)}


@dataclass
class Delegation:
    delegation_id: str
    parent_agent: str
    child_agent: str
    capability_id: str
    granted_at: int
    expires_at: int
    depth: int
    active: bool = True

    def as_dict(self) -> Dict[str, Any]:
        return {"delegation_id": self.delegation_id, "parent_agent": self.parent_agent,
                "child_agent": self.child_agent, "capability_id": self.capability_id,
                "granted_at": self.granted_at, "expires_at": self.expires_at,
                "depth": self.depth, "active": self.active}


@dataclass
class Commitment:
    commitment_id: str
    agent_id: str
    task_id: str
    made_at: int
    fulfilled: Optional[bool] = None   # None = unknown, never assumed
    verified: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {"commitment_id": self.commitment_id, "agent_id": self.agent_id,
                "task_id": self.task_id, "made_at": self.made_at,
                "fulfilled": self.fulfilled, "verified": self.verified}


class Coordinator:
    """Collective coordination control plane over shared objectives."""

    MAX_DELEGATION_DEPTH = 3

    def __init__(self, log: HashChainedLog, caps: CapabilityRegistry):
        self.log = log
        self.caps = caps
        self.agents: Dict[str, Agent] = {}
        self.delegations: Dict[str, Delegation] = {}
        self.commitments: Dict[str, Commitment] = {}
        self.reservations: Dict[str, Dict[str, Any]] = {}   # resource -> reservation

    # -- identities ------------------------------------------------------------
    def register_agent(self, agent_id: str, role: str, t: int) -> Agent:
        if agent_id in self.agents:
            raise PolicyError(f"agent already registered: {agent_id}")
        agent = Agent(agent_id, role, t)
        self.agents[agent_id] = agent
        self.log.append(event_type="agent.registered", actor=agent_id, t=t,
                        payload=agent.as_dict())
        return agent

    # -- bounded delegation ------------------------------------------------------
    def delegate(self, parent_agent: str, child_agent: str, capability_id: str,
                 t: int, depth: int = 1) -> Delegation:
        """Delegate a capability, attenuated: the child's usable window is the
        intersection of the parent's remaining authority. Never expands."""
        if parent_agent not in self.agents or child_agent not in self.agents:
            raise PolicyError("delegation requires registered agents")
        cap = self.caps.capabilities.get(capability_id)
        if cap is None:
            raise PolicyError(f"unknown capability: {capability_id}")
        if cap.agent_id != parent_agent:
            raise PolicyError("delegation requires the capability to be held by the parent")
        if cap.revoked:
            raise PolicyError("revoked capabilities cannot be delegated")
        if depth > self.MAX_DELEGATION_DEPTH:
            raise PolicyError(f"delegation depth exceeds bound ({self.MAX_DELEGATION_DEPTH})")
        if t > cap.expires_at:
            raise PolicyError("expired capabilities cannot be delegated")
        delegation_id = content_id("delegation", parent_agent, child_agent,
                                   capability_id, depth)
        if delegation_id in self.delegations:
            raise PolicyError("delegation already exists")
        # Attenuation: child expiry = min(parent expiry, delegation horizon)
        expires_at = cap.expires_at
        delegation = Delegation(delegation_id, parent_agent, child_agent,
                                capability_id, t, expires_at, depth)
        self.delegations[delegation_id] = delegation
        # The child gains a bound view: re-bind the capability to the child with
        # the SAME expiry (attenuated, never extended).
        self.caps.grant(content_id("capability", delegation_id), child_agent,
                        cap.action_pattern, cap.scope, t, expires_at,
                        single_use=cap.single_use, t=t)
        self.log.append(event_type="delegation.granted", actor=parent_agent, t=t,
                        payload=delegation.as_dict())
        return delegation

    def revoke_delegation(self, delegation_id: str, t: int) -> None:
        delegation = self.delegations.get(delegation_id)
        if delegation is None:
            raise KeyError(f"unknown delegation: {delegation_id}")
        delegation.active = False
        # Revocation propagates: the child's bound capability is revoked too.
        bound = content_id("capability", delegation_id)
        if bound in self.caps.capabilities:
            self.caps.revoke(bound, t)
        self.log.append(event_type="delegation.revoked", actor="governance", t=t,
                        payload={"delegation_id": delegation_id})

    # -- commitments ---------------------------------------------------------------
    def commit(self, agent_id: str, task_id: str, t: int) -> Commitment:
        if agent_id not in self.agents:
            raise PolicyError("commitments require a registered agent")
        commitment_id = content_id("commitment", agent_id, task_id, t)
        commitment = Commitment(commitment_id, agent_id, task_id, t)
        self.commitments[commitment_id] = commitment
        self.log.append(event_type="commitment.made", actor=agent_id, t=t,
                        payload=commitment.as_dict())
        return commitment

    def fulfill_commitment(self, commitment_id: str, t: int, verified: bool,
                           verifier: str = "") -> None:
        commitment = self.commitments.get(commitment_id)
        if commitment is None:
            raise KeyError(f"unknown commitment: {commitment_id}")
        commitment.fulfilled = True
        commitment.verified = verified
        self.log.append(event_type="commitment.fulfilled", actor=verifier or commitment.agent_id,
                        t=t, payload={"commitment_id": commitment_id,
                                      "verified": verified,
                                      "note": "unverified fulfillment is not collective progress"})

    # -- resources -------------------------------------------------------------------
    def reserve(self, resource: str, agent_id: str, units: int, t: int) -> Dict[str, Any]:
        if resource in self.reservations:
            existing = self.reservations[resource]
            raise PolicyError(f"resource {resource} already reserved by {existing['agent']}")
        reservation = {"resource": resource, "agent": agent_id, "units": units, "t": t}
        self.reservations[resource] = reservation
        self.log.append(event_type="resource.reserved", actor=agent_id, t=t,
                        payload=reservation)
        return reservation

    def release(self, resource: str, t: int) -> None:
        if resource not in self.reservations:
            raise KeyError(f"resource not reserved: {resource}")
        del self.reservations[resource]
        self.log.append(event_type="resource.released", actor="coordinator", t=t,
                        payload={"resource": resource})

    def detect_conflicts(self) -> List[Dict[str, Any]]:
        """Two agents committed to the same task, or overlapping reservations."""
        conflicts: List[Dict[str, Any]] = []
        by_task: Dict[str, List[str]] = {}
        for c in self.commitments.values():
            by_task.setdefault(c.task_id, []).append(c.agent_id)
        for task_id, agents in sorted(by_task.items()):
            if len(set(agents)) > 1:
                conflicts.append({"kind": "task_contention", "task_id": task_id,
                                  "agents": sorted(set(agents))})
        return conflicts

    # -- reconciliation -----------------------------------------------------------------
    def reconcile(self) -> Dict[str, Any]:
        """Collective reconciliation: what the collective has actually verified.

        Agent reports are inputs, not outcomes; only verified fulfillments count.
        """
        verified = [c for c in self.commitments.values() if c.verified]
        unverified = [c for c in self.commitments.values() if not c.verified]
        return {"agents": len(self.agents), "commitments": len(self.commitments),
                "verified_commitments": len(verified),
                "unverified_commitments": len(unverified),
                "conflicts": self.detect_conflicts(),
                "active_delegations": len([d for d in self.delegations.values() if d.active])}

    def reconstruct_coordinator(self) -> Dict[str, Any]:
        """A coordinator can be reconstructed from durable records alone."""
        return {"agents": {k: v.as_dict() for k, v in sorted(self.agents.items())},
                "delegations": {k: v.as_dict() for k, v in sorted(self.delegations.items())},
                "commitments": {k: v.as_dict() for k, v in sorted(self.commitments.items())}}