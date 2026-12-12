"""Governed execution layer: proposals, capabilities, authorization, verification.

The boundary between reasoning and authority:

    The model proposes. The governance layer authorizes. The executor performs.
    The verifier establishes what actually happened. The audit preserves it.

The proposer can never be the authorizer. Capabilities are scoped, expiring,
optionally single-use, and revocable. Postcondition verification is independent
of the executor. Every consequential step is an append-only receipt.

Lineage: propose→authorize→execute→verify→audit lifecycle and capability model
from ``governed-execution`` (Episode 7). Reimplemented self-contained.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .canonical import content_id
from .eventlog import HashChainedLog
from .policy import PolicyError


@dataclass
class ActionProposal:
    """A structured, scoped action proposal. The planner's output — never authority."""
    proposal_id: str
    action_type: str              # e.g. "execute_work_item", "change_mechanism"
    target: str
    params: Dict[str, Any]
    evidence_refs: List[str]      # evidence/decision refs the proposal rests on
    requester: str                 # agent id
    created_at: int
    expires_at: int                # logical time; proposals expire
    status: str = "proposed"       # proposed | authorized | rejected | executed | verified | rolled_back

    def as_dict(self) -> Dict[str, Any]:
        return {"proposal_id": self.proposal_id, "action_type": self.action_type,
                "target": self.target, "params": self.params,
                "evidence_refs": list(self.evidence_refs), "requester": self.requester,
                "created_at": self.created_at, "expires_at": self.expires_at,
                "status": self.status}


@dataclass
class Capability:
    capability_id: str
    agent_id: str
    action_pattern: str            # action_type this capability covers
    scope: Dict[str, Any]          # operation scope (targets/params allowed)
    issued_at: int
    expires_at: int
    single_use: bool
    used: bool = False
    revoked: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {"capability_id": self.capability_id, "agent_id": self.agent_id,
                "action_pattern": self.action_pattern, "scope": self.scope,
                "issued_at": self.issued_at, "expires_at": self.expires_at,
                "single_use": self.single_use, "used": self.used,
                "revoked": self.revoked}


@dataclass
class Authorization:
    authorization_id: str
    proposal_id: str
    capability_id: str
    authorizer: str
    t: int
    decisions: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"authorization_id": self.authorization_id,
                "proposal_id": self.proposal_id, "capability_id": self.capability_id,
                "authorizer": self.authorizer, "t": self.t,
                "decisions": list(self.decisions)}


@dataclass
class ExecutionReceipt:
    receipt_id: str
    proposal_id: str
    authorization_id: str
    executor: str
    t: int
    outcome: str                   # executed | failed | rolled_back
    result: Dict[str, Any]
    verified: Optional[bool] = None   # None = unknown (never assume success)

    def as_dict(self) -> Dict[str, Any]:
        return {"receipt_id": self.receipt_id, "proposal_id": self.proposal_id,
                "authorization_id": self.authorization_id, "executor": self.executor,
                "t": self.t, "outcome": self.outcome, "result": self.result,
                "verified": self.verified}


class CapabilityRegistry:
    """Grant / revoke / consume capabilities. Fail-closed on every ambiguity."""

    def __init__(self, log: HashChainedLog):
        self.log = log
        self.capabilities: Dict[str, Capability] = {}

    def grant(self, capability_id: str, agent_id: str, action_pattern: str,
              scope: Dict[str, Any], issued_at: int, expires_at: int,
              single_use: bool = True, t: int = 0) -> Capability:
        if capability_id in self.capabilities:
            raise PolicyError(f"capability already exists: {capability_id}")
        if expires_at <= issued_at:
            raise PolicyError("expiration must be after issuance")
        cap = Capability(capability_id, agent_id, action_pattern, dict(scope),
                         issued_at, expires_at, single_use)
        self.capabilities[capability_id] = cap
        self.log.append(event_type="capability.granted", actor="governance", t=t,
                        payload=cap.as_dict())
        return cap

    def revoke(self, capability_id: str, t: int, actor: str = "governance") -> None:
        cap = self.capabilities.get(capability_id)
        if cap is None:
            raise KeyError(f"unknown capability: {capability_id}")
        cap.revoked = True
        self.log.append(event_type="capability.revoked", actor=actor, t=t,
                        payload={"capability_id": capability_id})

    def usable(self, capability_id: str, agent_id: str, action_type: str,
               t: int) -> tuple[bool, List[str]]:
        """Check usability at logical time t. Returns (ok, reasons)."""
        cap = self.capabilities.get(capability_id)
        if cap is None:
            return False, ["unknown capability"]
        reasons: List[str] = []
        if cap.revoked:
            reasons.append("revoked")
        if cap.agent_id != agent_id:
            reasons.append("capability bound to a different agent")
        if cap.action_pattern != action_type:
            reasons.append("action type not covered by capability")
        if t > cap.expires_at:
            reasons.append("expired")
        if cap.single_use and cap.used:
            reasons.append("single-use capability already consumed")
        return (not reasons), reasons

    def consume(self, capability_id: str, t: int) -> None:
        cap = self.capabilities[capability_id]
        if cap.single_use:
            cap.used = True
            self.log.append(event_type="capability.consumed", actor="governance", t=t,
                            payload={"capability_id": capability_id})

    def for_agent(self, agent_id: str) -> List[Capability]:
        return [c for c in self.capabilities.values() if c.agent_id == agent_id]


class AuthorizationGate:
    """The governance layer. Separate from every proposer by construction.

    Rules (all fail-closed):
    - the requester can never authorize its own proposal;
    - the authorizing actor must hold governance authority (a distinct role);
    - a usable capability must cover the action and be within scope;
    - proposals expire;
    - evidence refs must resolve (the gate receives a resolver callable).
    """

    GOVERNANCE_ACTOR = "governance"

    def __init__(self, log: HashChainedLog, caps: CapabilityRegistry,
                 evidence_resolver: Optional[Callable[[str], bool]] = None):
        self.log = log
        self.caps = caps
        self.evidence_resolver = evidence_resolver
        self.authorizations: Dict[str, Authorization] = {}

    def authorize(self, proposal: ActionProposal, capability_id: str, t: int,
                  authorizer: str = GOVERNANCE_ACTOR) -> tuple[Optional[Authorization], List[str]]:
        reasons: List[str] = []
        if authorizer == proposal.requester:
            reasons.append("requester cannot authorize its own proposal "
                           "(the model must not be the authority that grants itself permission)")
        if authorizer != self.GOVERNANCE_ACTOR:
            reasons.append(f"authorizer must be '{self.GOVERNANCE_ACTOR}'")
        if t > proposal.expires_at:
            reasons.append("proposal expired")
        ok, cap_reasons = self.caps.usable(capability_id, proposal.requester,
                                           proposal.action_type, t)
        reasons.extend(cap_reasons)
        cap = self.caps.capabilities.get(capability_id)
        if ok and cap is not None:
            allowed_targets = cap.scope.get("targets")
            if allowed_targets is not None and proposal.target not in allowed_targets:
                reasons.append("target outside capability scope")
        if ok and self.evidence_resolver is not None:
            for ref in proposal.evidence_refs:
                if not self.evidence_resolver(ref):
                    reasons.append(f"evidence ref does not resolve: {ref}")
        if reasons:
            self.log.append(event_type="authorization.rejected", actor=authorizer, t=t,
                            payload={"proposal_id": proposal.proposal_id,
                                     "capability_id": capability_id, "reasons": reasons})
            return None, reasons
        auth = Authorization(content_id("auth", proposal.proposal_id, capability_id, t),
                             proposal.proposal_id, capability_id, authorizer, t)
        self.authorizations[proposal.proposal_id] = auth
        self.caps.consume(capability_id, t)
        self.log.append(event_type="authorization.granted", actor=authorizer, t=t,
                        payload=auth.as_dict())
        proposal.status = "authorized"
        return auth, []


class Executor:
    """Performs authorized actions; records receipts. Never verifies itself."""

    def __init__(self, log: HashChainedLog,
                 actions: Optional[Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]]] = None):
        self.log = log
        self.actions: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = actions or {}
        self.receipts: List[ExecutionReceipt] = []

    def register(self, action_type: str, fn: Callable[[Dict[str, Any]], Dict[str, Any]]) -> None:
        self.actions[action_type] = fn

    def execute(self, proposal: ActionProposal, auth: Authorization, t: int) -> ExecutionReceipt:
        if proposal.status != "authorized":
            raise PolicyError("execution requires a valid authorization")
        fn = self.actions.get(proposal.action_type)
        if fn is None:
            raise PolicyError(f"no executor registered for action type: {proposal.action_type}")
        try:
            result = fn(proposal.params)
            outcome = "executed"
        except Exception as exc:  # fail-closed: record the failure, never hide it
            result = {"error": str(exc)}
            outcome = "failed"
        receipt = ExecutionReceipt(content_id("receipt", proposal.proposal_id, t),
                                   proposal.proposal_id, auth.authorization_id,
                                   "executor", t, outcome, result)
        self.receipts.append(receipt)
        proposal.status = "executed"
        self.log.append(event_type="execution.receipt", actor="executor", t=t,
                        payload=receipt.as_dict())
        return receipt


class Verifier:
    """Independent postcondition verification. Separate from the executor."""

    def __init__(self, log: HashChainedLog,
                 checks: Optional[Dict[str, Callable[[Dict[str, Any]], bool]]] = None):
        self.log = log
        self.checks: Dict[str, Callable[[Dict[str, Any]], bool]] = checks or {}
        self.results: List[Dict[str, Any]] = []

    def register(self, action_type: str, check: Callable[[Dict[str, Any]], bool]) -> None:
        self.checks[action_type] = check

    def verify(self, receipt: ExecutionReceipt, proposal: ActionProposal, t: int) -> Dict[str, Any]:
        check = self.checks.get(proposal.action_type)
        if check is None:
            # No verification procedure registered: UNKNOWN, never assumed success.
            result = {"verified": None, "reason": "no verification procedure registered",
                      "receipt_id": receipt.receipt_id}
            receipt.verified = None
            self.log.append(event_type="verification.unknown", actor="verifier", t=t,
                            payload=result)
            self.results.append(result)
            return result
        passed = bool(check(receipt.result))
        receipt.verified = passed
        result = {"verified": passed, "receipt_id": receipt.receipt_id,
                  "proposal_id": proposal.proposal_id}
        self.log.append(event_type="verification.result", actor="verifier", t=t,
                        payload=result)
        self.results.append(result)
        proposal.status = "verified" if passed else "executed"
        return result

    def rollback(self, receipt: ExecutionReceipt, t: int, actor: str = "governance") -> None:
        receipt.outcome = "rolled_back"
        receipt.verified = False
        self.log.append(event_type="execution.rolled_back", actor=actor, t=t,
                        payload={"receipt_id": receipt.receipt_id})