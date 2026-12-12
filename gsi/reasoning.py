"""Reasoning layer: decisions constructed from explicit evidence.

A decision is built from retrieved claims, typed premises with evidence
references, and explicit bounded inference rules. Outcomes include
``abstain`` and ``research_required`` — plausible model-generated text is never
a premise, and a conclusion never writes back into the evidence store.

Lineage: typed premises + explicit inference rules + decision-with-provenance
from ``hermes-atlas-fusion`` (``reasoning/``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .canonical import content_id
from .evidence import (EvidenceStore, STATUS_CONTESTED, STATUS_CORROBORATED,
                       STATUS_SINGLE_SOURCE, STATUS_STALE, STATUS_UNSUPPORTED)
from .eventlog import HashChainedLog

# Explicit, bounded inference rules. Each maps a claim-status pattern to a
# decision outcome. There are no other rules: the rule set is fixed and typed.
RULES = {
    "R1_corroborated": {
        "premise": "claim.status == corroborated",
        "outcome": "accepted",
        "description": ">=2 independent origins, no contradiction, evidence fresh",
    },
    "R2_single_source": {
        "premise": "claim.status == single_source",
        "outcome": "provisional",
        "description": "one origin only: accepted provisionally, flagged",
    },
    "R3_contested": {
        "premise": "claim.status == contested",
        "outcome": "unresolved",
        "description": "contradiction present: neither side accepted",
    },
    "R4_stale": {
        "premise": "claim.status == stale",
        "outcome": "research_required",
        "description": "temporal validity expired: refresh before deciding",
    },
    "R5_unsupported": {
        "premise": "claim.status == unsupported",
        "outcome": "abstain",
        "description": "no admissible evidence: abstain, do not guess",
    },
}


@dataclass
class Premise:
    premise_id: str
    rule_id: str
    claim_id: str
    evidence_refs: List[str]      # observation ids backing the claim
    status_observed: str

    def as_dict(self) -> Dict[str, Any]:
        return {"premise_id": self.premise_id, "rule_id": self.rule_id,
                "claim_id": self.claim_id, "evidence_refs": list(self.evidence_refs),
                "status_observed": self.status_observed}


@dataclass
class DecisionRecord:
    decision_id: str
    subject: str
    predicate: str
    outcome: str                  # accepted|provisional|unresolved|research_required|abstain
    premises: List[Premise]
    assumptions: List[str]
    rule_ids: List[str]
    t: int
    rationale: str

    def as_dict(self) -> Dict[str, Any]:
        return {"decision_id": self.decision_id, "subject": self.subject,
                "predicate": self.predicate, "outcome": self.outcome,
                "premises": [p.as_dict() for p in self.premises],
                "assumptions": list(self.assumptions), "rule_ids": list(self.rule_ids),
                "t": self.t, "rationale": self.rationale}


class ReasoningEngine:
    """Deterministic, evidence-grounded decision maker. Read-only over evidence."""

    def __init__(self, store: EvidenceStore, log: HashChainedLog):
        self.store = store
        self.log = log
        self.decisions: List[DecisionRecord] = []

    def decide(self, subject: str, predicate: str, t: int,
               assumptions: Optional[List[str]] = None) -> DecisionRecord:
        claims = self.store.retrieve(subject=subject, predicate=predicate)
        premises: List[Premise] = []
        rule_ids: List[str] = []
        outcome = "abstain"
        rationale_parts: List[str] = []

        if not claims:
            rationale_parts.append("no claims retrieved for the query: abstain")
        for claim_dict in claims:
            claim_id = claim_dict["claim_id"]
            status = claim_dict["status"]
            rule_id = self._rule_for(status)
            evidence_refs = [
                obs_id for obs_id in claim_dict["support"]
            ]
            premise = Premise(content_id("premise", claim_id, rule_id, t), rule_id,
                              claim_id, evidence_refs, status)
            premises.append(premise)
            rule_ids.append(rule_id)
            rationale_parts.append(f"{claim_id}: {status} -> {RULES[rule_id]['outcome']}")
            # Deterministic precedence: unresolved > research_required >
            # provisional > accepted. A single contested claim sinks the decision.
            outcome = self._combine(outcome, RULES[rule_id]["outcome"])

        if not premises:
            outcome = "abstain"
        decision = DecisionRecord(
            content_id("decision", subject, predicate, t), subject, predicate,
            outcome, premises, list(assumptions or []), rule_ids, t,
            "; ".join(rationale_parts) if rationale_parts else "no evidence")
        self.decisions.append(decision)
        self.log.append(event_type="reasoning.decision", actor="reasoning", t=t,
                        payload=decision.as_dict())
        return decision

    @staticmethod
    def _rule_for(status: str) -> str:
        mapping = {
            STATUS_CORROBORATED: "R1_corroborated",
            STATUS_SINGLE_SOURCE: "R2_single_source",
            STATUS_CONTESTED: "R3_contested",
            STATUS_STALE: "R4_stale",
            STATUS_UNSUPPORTED: "R5_unsupported",
        }
        if status not in mapping:
            raise ValueError(f"unknown claim status: {status}")
        return mapping[status]

    @staticmethod
    def _combine(current: str, proposed: str) -> str:
        precedence = {"abstain": 0, "accepted": 1, "provisional": 2,
                      "research_required": 3, "unresolved": 4}
        # Higher precedence number wins: a contested claim sinks an accepted one.
        return proposed if precedence[proposed] >= precedence[current] else current

    def decision_history(self) -> List[Dict[str, Any]]:
        return [d.as_dict() for d in self.decisions]