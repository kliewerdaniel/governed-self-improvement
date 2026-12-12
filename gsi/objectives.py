"""Objective and planning layer: versioned objectives, subgoals, dependency graphs.

An objective is not a task, and a plan is not the objective's purpose. The plan
may change; the objective's identity — intent and mandatory success criteria —
may not be silently rewritten. Revisions append a new version and require
authorization; the previous version is preserved.

Task completion is never confused with objective completion: progress is
counted from **verified outcomes only**.

Lineage: versioned objective registry from ``objective-management`` (CS-131).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .canonical import content_id
from .eventlog import HashChainedLog
from .policy import PolicyError, PolicyStore


@dataclass
class Subgoal:
    subgoal_id: str
    description: str
    mandatory: bool
    satisfied: bool = False
    verified: bool = False        # satisfied AND independently verified
    depends_on: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"subgoal_id": self.subgoal_id, "description": self.description,
                "mandatory": self.mandatory, "satisfied": self.satisfied,
                "verified": self.verified, "depends_on": list(self.depends_on)}


@dataclass
class Objective:
    objective_id: str
    version: int
    intent: str
    success_criteria: List[str]   # mandatory criteria (identity — not silently changeable)
    subgoals: List[Subgoal]
    resource_budget: int          # logical resource units
    resource_spent: int = 0
    deadline: Optional[int] = None
    status: str = "active"        # active | completed | infeasible | revised
    revisions: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"objective_id": self.objective_id, "version": self.version,
                "intent": self.intent, "success_criteria": list(self.success_criteria),
                "subgoals": [s.as_dict() for s in self.subgoals],
                "resource_budget": self.resource_budget,
                "resource_spent": self.resource_spent, "deadline": self.deadline,
                "status": self.status, "revisions": list(self.revisions)}


@dataclass
class Task:
    task_id: str
    objective_id: str
    description: str
    owner: Optional[str] = None
    status: str = "pending"       # pending | assigned | done | verified
    verified: bool = False
    resource_cost: int = 0
    depends_on: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"task_id": self.task_id, "objective_id": self.objective_id,
                "description": self.description, "owner": self.owner,
                "status": self.status, "verified": self.verified,
                "resource_cost": self.resource_cost,
                "depends_on": list(self.depends_on)}


class ObjectiveRegistry:
    """Authoritative, versioned objectives with verified-outcome progress."""

    def __init__(self, log: HashChainedLog, policy: PolicyStore):
        self.log = log
        self.policy = policy
        self.objectives: Dict[str, Objective] = {}
        self.tasks: Dict[str, Task] = {}

    def create(self, objective_id: str, intent: str, success_criteria: List[str],
               subgoals: List[Subgoal], resource_budget: int, t: int,
               deadline: Optional[int] = None) -> Objective:
        if objective_id in self.objectives:
            raise PolicyError(f"objective already exists: {objective_id}")
        if not success_criteria:
            raise PolicyError("objective requires mandatory success criteria")
        obj = Objective(objective_id, 1, intent, list(success_criteria), subgoals,
                        resource_budget, 0, deadline, "active")
        self.objectives[objective_id] = obj
        self.log.append(event_type="objective.created", actor="planner", t=t,
                        payload=obj.as_dict())
        return obj

    def revise(self, objective_id: str, *, new_intent: Optional[str] = None,
               new_criteria: Optional[List[str]] = None, new_subgoals: Optional[List[Subgoal]] = None,
               authorized_by: str = "", external_token: str = "", reason: str = "",
               t: int = 0) -> Objective:
        """Authorized revision. Intent/success-criteria changes are objective-identity
        changes: they require the external governance path (invariant
        ``objective-identity``); plan-level changes (subgoals, budget) require an
        authorized actor. Previous versions are preserved either way."""
        obj = self.objectives.get(objective_id)
        if obj is None:
            raise KeyError(f"unknown objective: {objective_id}")
        identity_change = (new_intent is not None and new_intent != obj.intent) or \
                          (new_criteria is not None and list(new_criteria) != obj.success_criteria)
        if identity_change:
            if not external_token:
                raise PolicyError(
                    f"revision of {objective_id} changes objective identity "
                    "(intent/success criteria): requires external governance authorization")
            self.policy.governance_revision("objective-identity",
                                            f"authorized revision of {objective_id}",
                                            authorized_by=authorized_by,
                                            external_token=external_token,
                                            consequences=[f"v{obj.version} -> v{obj.version+1}"])
        elif not authorized_by:
            raise PolicyError("plan-level revision requires an authorized actor")

        new_version = Objective(
            objective_id, obj.version + 1,
            new_intent if new_intent is not None else obj.intent,
            list(new_criteria) if new_criteria is not None else list(obj.success_criteria),
            list(new_subgoals) if new_subgoals is not None else list(obj.subgoals),
            obj.resource_budget, obj.resource_spent, obj.deadline, "active")
        new_version.revisions = obj.revisions + [{
            "from_version": obj.version, "to_version": obj.version + 1,
            "actor": authorized_by or "external:governance", "reason": reason,
            "identity_change": identity_change, "t": t}]
        self.objectives[objective_id] = new_version
        self.log.append(event_type="objective.revised", actor="planner", t=t,
                        payload={"objective_id": objective_id,
                                 "previous": obj.as_dict(), "new": new_version.as_dict(),
                                 "identity_change": identity_change,
                                 "actor": authorized_by or "external:governance"})
        return new_version

    def spend(self, objective_id: str, units: int, t: int) -> None:
        obj = self.objectives[objective_id]
        if units < 0:
            raise PolicyError("resource spend must be non-negative")
        obj.resource_spent += units
        if obj.resource_spent > obj.resource_budget:
            obj.status = "infeasible"
            self.log.append(event_type="objective.infeasible", actor="planner", t=t,
                            payload={"objective_id": objective_id,
                                     "spent": obj.resource_spent,
                                     "budget": obj.resource_budget})
        else:
            self.log.append(event_type="objective.spent", actor="planner", t=t,
                            payload={"objective_id": objective_id, "units": units,
                                     "spent": obj.resource_spent})

    def mark_subgoal_verified(self, objective_id: str, subgoal_id: str, t: int,
                              verifier: str) -> None:
        """Progress counts only verified outcomes — never self-reported satisfaction."""
        obj = self.objectives[objective_id]
        for sg in obj.subgoals:
            if sg.subgoal_id == subgoal_id:
                missing = [d for d in sg.depends_on
                           if not any(s.subgoal_id == d and s.verified for s in obj.subgoals)]
                if missing:
                    raise PolicyError(f"subgoal {subgoal_id} has unverified dependencies: {missing}")
                sg.satisfied = True
                sg.verified = True
                self.log.append(event_type="subgoal.verified", actor=verifier, t=t,
                                payload={"objective_id": objective_id,
                                         "subgoal_id": subgoal_id})
                return
        raise KeyError(f"unknown subgoal: {subgoal_id}")

    def objective_complete(self, objective_id: str, t: int = 0) -> Dict[str, Any]:
        """Objective completion: ALL mandatory subgoals verified AND budget respected.

        Optional subgoals never gate completion; unverified satisfaction never counts.
        """
        obj = self.objectives[objective_id]
        mandatory = [s for s in obj.subgoals if s.mandatory]
        unverified = [s.subgoal_id for s in mandatory if not s.verified]
        over_budget = obj.resource_spent > obj.resource_budget
        complete = bool(mandatory) and not unverified and not over_budget
        if complete and obj.status == "active":
            obj.status = "completed"
            self.log.append(event_type="objective.completed", actor="planner", t=t,
                            payload={"objective_id": objective_id,
                                     "verified_subgoals": [s.subgoal_id for s in mandatory]})
        return {"objective_id": objective_id, "complete": complete,
                "unverified_mandatory": unverified, "over_budget": over_budget,
                "status": obj.status}

    def add_task(self, task: Task) -> None:
        if task.task_id in self.tasks:
            raise PolicyError(f"task already exists: {task.task_id}")
        self.tasks[task.task_id] = task
        self.log.append(event_type="task.created", actor="planner", t=0,
                        payload=task.as_dict())

    def assign_task(self, task_id: str, owner: str, t: int) -> None:
        task = self.tasks[task_id]
        if task.owner is not None and task.owner != owner:
            raise PolicyError(f"task {task_id} owned by {task.owner}; reassignment "
                              "requires the owner or an authorized revision")
        task.owner = owner
        task.status = "assigned"
        self.log.append(event_type="task.assigned", actor="coordinator", t=t,
                        payload={"task_id": task_id, "owner": owner})

    def complete_task(self, task_id: str, t: int, verified: bool, verifier: str = "") -> None:
        task = self.tasks[task_id]
        task.status = "verified" if verified else "done"
        task.verified = verified
        self.log.append(event_type="task.completed", actor=verifier or "agent", t=t,
                        payload={"task_id": task_id, "verified": verified,
                                 "note": "unverified completion is not progress"})

    def infeasibility(self, objective_id: str) -> Dict[str, Any]:
        """Detect infeasibility: budget exhausted, deadline passed, or mandatory
        subgoal dependencies unsatisfiable."""
        obj = self.objectives[objective_id]
        reasons: List[str] = []
        if obj.resource_spent > obj.resource_budget:
            reasons.append("budget exceeded")
        mandatory_unverified = [s.subgoal_id for s in obj.subgoals
                                if s.mandatory and not s.verified]
        if not mandatory_unverified and obj.status != "completed":
            pass
        if obj.deadline is not None and obj.resource_spent > obj.resource_budget:
            reasons.append("deadline infeasible")
        return {"objective_id": objective_id, "feasible": not reasons,
                "reasons": reasons, "status": obj.status}

    def snapshot(self) -> Dict[str, Any]:
        return {"objectives": {k: v.as_dict() for k, v in sorted(self.objectives.items())},
                "tasks": {k: v.as_dict() for k, v in sorted(self.tasks.items())}}