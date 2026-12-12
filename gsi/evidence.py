"""Knowledge and evidence layer: sources, observations, claims, fusion.

Distinguishes, structurally:
- **source observations** (exact quotations with provenance) from
- **claims** (normalized propositions with support refs), from
- **conclusions** (produced by the reasoning layer, never stored as evidence).

A contribution is not automatically knowledge: claim status is *derived* by
``recompute_status`` from support, independence, contradiction, and temporal
evidence — there is no API to declare a status. A model's confidence is not
evidence: nothing in this module accepts a confidence score as support.

Lineage: claim identity and lifecycle from ``hermes-atlas-fusion``
(``fusion/lifecycle.py``, ``fusion/canonicalize.py``), independence analysis
from ``fusion/independence.py``, contribution→status pipeline from
``institutional-memory`` (CS-133). Reimplemented self-contained.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .canonical import canonical_json, content_id, sha256_text
from .eventlog import HashChainedLog

# Derived claim statuses (the ONLY values a claim can have; always computed).
STATUS_UNSUPPORTED = "unsupported"
STATUS_SINGLE_SOURCE = "single_source"
STATUS_CORROBORATED = "corroborated"
STATUS_CONTESTED = "contested"
STATUS_STALE = "stale"


def normalize_text(text: str) -> str:
    """Deterministic normalization for claim identity and dedup."""
    return " ".join(text.strip().lower().split())


@dataclass
class Source:
    """An ingested source. Content-addressed; provenance preserved."""
    source_id: str
    uri: str
    checksum: str          # sha256 of the source content
    ingested_at: int       # logical time
    derived_from: Optional[str] = None   # source_id if this source was derived

    def as_dict(self) -> Dict[str, Any]:
        return {"source_id": self.source_id, "uri": self.uri, "checksum": self.checksum,
                "ingested_at": self.ingested_at, "derived_from": self.derived_from}


@dataclass
class Observation:
    """A source observation: an exact quotation from a source, with provenance.

    An observation is what a source says — not a claim, not a conclusion.
    """
    observation_id: str
    source_id: str
    quote: str
    quote_checksum: str
    t: int

    def as_dict(self) -> Dict[str, Any]:
        return {"observation_id": self.observation_id, "source_id": self.source_id,
                "quote": self.quote, "quote_checksum": self.quote_checksum, "t": self.t}


@dataclass
class Claim:
    """A normalized proposition with support references.

    ``status`` is derived and recomputed; it is never set by callers.
    """
    claim_id: str
    subject: str
    predicate: str
    obj: str
    normalized_text: str
    support: List[str]            # observation ids
    valid_until: Optional[int]    # temporal validity (logical time); None = no expiry
    created_at: int
    depends_on: List[str] = field(default_factory=list)   # claim ids
    status: str = STATUS_UNSUPPORTED
    status_history: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"claim_id": self.claim_id, "subject": self.subject,
                "predicate": self.predicate, "obj": self.obj,
                "normalized_text": self.normalized_text, "support": list(self.support),
                "valid_until": self.valid_until, "created_at": self.created_at,
                "depends_on": list(self.depends_on), "status": self.status}


def make_claim_id(subject: str, predicate: str, obj: str) -> str:
    return content_id("claim", normalize_text(subject), normalize_text(predicate),
                      normalize_text(obj))


class EvidenceStore:
    """Append-only evidence store with derived claim status.

    Every consequential operation appends to the shared hash-chained log.
    """

    def __init__(self, log: HashChainedLog):
        self.log = log
        self.sources: Dict[str, Source] = {}
        self.observations: Dict[str, Observation] = {}
        self.claims: Dict[str, Claim] = {}
        self.contradictions: List[Dict[str, Any]] = []   # preserved, never deleted
        self._replay()

    # -- ingestion ---------------------------------------------------------
    def add_source(self, source: Source, t: int, content: Optional[str] = None) -> Dict[str, Any]:
        if content is not None and sha256_text(content) != source.checksum:
            raise ValueError(f"source {source.source_id}: checksum does not bind to content")
        if source.source_id in self.sources:
            existing = self.sources[source.source_id]
            if existing.checksum != source.checksum:
                raise ValueError(f"source {source.source_id} re-ingested with different checksum")
            return {"status": "duplicate", "source": source.as_dict()}
        self.sources[source.source_id] = source
        event = self.log.append(event_type="source.ingested", actor="evidence", t=t,
                                payload=source.as_dict())
        return {"status": "ingested", "source": source.as_dict(), "seq": event.seq}

    def source_changed(self, source_id: str, new_checksum: str, t: int) -> Dict[str, Any]:
        """A previously ingested source changed. Dependents must revalidate."""
        if source_id not in self.sources:
            raise KeyError(f"unknown source: {source_id}")
        old = self.sources[source_id]
        affected_claims = self._claims_supported_by(source_id)
        new_source = Source(source_id, old.uri, new_checksum, t, old.derived_from)
        self.sources[source_id] = new_source
        invalidated = []
        for claim_id in affected_claims:
            invalidated.extend(self._invalidate_dependents(claim_id, t, reason="source_changed"))
        event = self.log.append(event_type="source.changed", actor="evidence", t=t,
                                payload={"source_id": source_id, "old_checksum": old.checksum,
                                         "new_checksum": new_checksum,
                                         "invalidated_claims": sorted(set(invalidated))})
        return {"status": "changed", "invalidated_claims": sorted(set(invalidated)), "seq": event.seq}

    def add_observation(self, observation: Observation, t: int) -> Dict[str, Any]:
        if observation.source_id not in self.sources:
            raise KeyError(f"observation references unknown source: {observation.source_id}")
        if observation.observation_id in self.observations:
            existing = self.observations[observation.observation_id]
            if existing.quote_checksum != observation.quote_checksum:
                raise ValueError("observation id reused with different quote")
            return {"status": "duplicate", "observation": observation.as_dict()}
        self.observations[observation.observation_id] = observation
        event = self.log.append(event_type="observation.admitted", actor="evidence", t=t,
                                payload=observation.as_dict())
        return {"status": "admitted", "observation": observation.as_dict(), "seq": event.seq}

    def add_claim(self, claim: Claim, t: int) -> Dict[str, Any]:
        """Admit a claim. Support references must resolve; status is derived."""
        for obs_id in claim.support:
            if obs_id not in self.observations:
                raise KeyError(f"claim support references unknown observation: {obs_id}")
        for dep_id in claim.depends_on:
            if dep_id not in self.claims:
                raise KeyError(f"claim depends on unknown claim: {dep_id}")
        if claim.claim_id in self.claims:
            existing = self.claims[claim.claim_id]
            new_support = sorted(set(existing.support) | set(claim.support))
            existing.support = new_support
            self.recompute_status(claim.claim_id, t)
            event = self.log.append(event_type="claim.support_extended", actor="evidence", t=t,
                                    payload={"claim_id": claim.claim_id, "support": new_support})
            return {"status": "support_extended", "claim": existing.as_dict(), "seq": event.seq}
        self.claims[claim.claim_id] = claim
        self.recompute_status(claim.claim_id, t)
        self._detect_contradictions(claim.claim_id, t)
        event = self.log.append(event_type="claim.admitted", actor="evidence", t=t,
                                payload=claim.as_dict())
        return {"status": "admitted", "claim": claim.as_dict(), "seq": event.seq}

    # -- independence --------------------------------------------------------
    def independent_origins(self, source_ids: Sequence[str]) -> Dict[str, Any]:
        """Union-find over derivation edges: how many independent origins?

        A source derived from another does not add independence (CS-133:
        Agent A's doc + Agent B derived from A = one origin, not two).
        """
        parent = {sid: sid for sid in source_ids}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for sid in source_ids:
            src = self.sources.get(sid)
            if src is not None and src.derived_from and src.derived_from in parent:
                union(sid, src.derived_from)
        components: Dict[str, List[str]] = {}
        for sid in source_ids:
            components.setdefault(find(sid), []).append(sid)
        return {"max_independent": len(components),
                "components": {k: sorted(v) for k, v in sorted(components.items())}}

    # -- status derivation ----------------------------------------------------
    def _claims_supported_by(self, source_id: str) -> List[str]:
        out = []
        for cid, claim in self.claims.items():
            for obs_id in claim.support:
                obs = self.observations.get(obs_id)
                if obs is not None and obs.source_id == source_id:
                    out.append(cid)
                    break
        return out

    def _claim_source_ids(self, claim: Claim) -> List[str]:
        srcs = []
        for obs_id in claim.support:
            obs = self.observations.get(obs_id)
            if obs is not None:
                srcs.append(obs.source_id)
        return srcs

    def _has_contradiction(self, claim_id: str) -> bool:
        return any(c["claim_id"] == claim_id or c["with_claim_id"] == claim_id
                   for c in self.contradictions)

    def recompute_status(self, claim_id: str, t: int) -> str:
        """Derive the claim's status from evidence. Never accepts a status."""
        claim = self.claims.get(claim_id)
        if claim is None:
            raise KeyError(f"unknown claim: {claim_id}")
        if not claim.support:
            status = STATUS_UNSUPPORTED
        elif self._has_contradiction(claim_id):
            status = STATUS_CONTESTED
        elif claim.valid_until is not None and t > claim.valid_until:
            status = STATUS_STALE
        else:
            src_ids = self._claim_source_ids(claim)
            independence = self.independent_origins(src_ids)
            status = (STATUS_CORROBORATED if independence["max_independent"] >= 2
                      else STATUS_SINGLE_SOURCE)
        prior = claim.status
        claim.status = status
        if prior != status:
            claim.status_history.append({"from": prior, "to": status, "t": t})
            self.log.append(event_type="claim.status_derived", actor="evidence", t=t,
                            payload={"claim_id": claim_id, "from": prior, "to": status,
                                     "derivation": self._status_derivation(claim, t)})
        return status

    def _status_derivation(self, claim: Claim, t: int) -> Dict[str, Any]:
        src_ids = self._claim_source_ids(claim)
        return {
            "support_count": len(claim.support),
            "source_ids": sorted(set(src_ids)),
            "independence": self.independent_origins(src_ids) if src_ids else None,
            "contradicted": self._has_contradiction(claim.claim_id),
            "expired": claim.valid_until is not None and t > claim.valid_until,
        }

    # -- contradictions --------------------------------------------------------
    def _detect_contradictions(self, claim_id: str, t: int) -> None:
        claim = self.claims[claim_id]
        for other_id, other in self.claims.items():
            if other_id == claim_id:
                continue
            if (claim.subject == other.subject and claim.predicate == other.predicate
                    and claim.obj != other.obj):
                pair = {"claim_id": claim_id, "with_claim_id": other_id,
                        "subject": claim.subject, "predicate": claim.predicate,
                        "objs": sorted([claim.obj, other.obj]), "t": t}
                already = any(c["claim_id"] == pair["claim_id"] and
                              c["with_claim_id"] == pair["with_claim_id"]
                              for c in self.contradictions)
                if not already:
                    self.contradictions.append(pair)
                    self.log.append(event_type="contradiction.detected", actor="evidence",
                                    t=t, payload=pair)
                    # both sides become contested (derived)
                    self.recompute_status(claim_id, t)
                    self.recompute_status(other_id, t)

    # -- temporal validity & incremental revalidation ----------------------------
    def _invalidate_dependents(self, claim_id: str, t: int, reason: str) -> List[str]:
        """Incremental revalidation: invalidate dependents of a changed claim."""
        invalidated: List[str] = []
        stack = [claim_id]
        while stack:
            cid = stack.pop()
            for other_id, other in self.claims.items():
                if cid in other.depends_on and other_id not in invalidated:
                    invalidated.append(other_id)
                    other.status_history.append({"from": other.status, "to": STATUS_STALE,
                                                  "t": t, "reason": reason,
                                                  "invalidated_by": cid})
                    other.status = STATUS_STALE
                    self.log.append(event_type="claim.invalidated", actor="evidence", t=t,
                                    payload={"claim_id": other_id, "reason": reason,
                                             "invalidated_by": cid})
                    stack.append(other_id)
        return invalidated

    def revalidate(self, claim_id: str, fresh_observation: Observation, t: int) -> Dict[str, Any]:
        """Refresh a stale claim with fresh evidence; status recomputed, not declared."""
        claim = self.claims.get(claim_id)
        if claim is None:
            raise KeyError(f"unknown claim: {claim_id}")
        if fresh_observation.observation_id not in self.observations:
            raise KeyError("fresh observation must be admitted before revalidation")
        if fresh_observation.observation_id not in claim.support:
            claim.support.append(fresh_observation.observation_id)
        status = self.recompute_status(claim_id, t)
        event = self.log.append(event_type="claim.revalidated", actor="evidence", t=t,
                                payload={"claim_id": claim_id, "status": status,
                                         "fresh_observation": fresh_observation.observation_id})
        return {"status": status, "seq": event.seq}

    # -- retrieval -----------------------------------------------------------------
    def retrieve(self, subject: Optional[str] = None, predicate: Optional[str] = None,
                 status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        out = []
        for claim in sorted(self.claims.values(), key=lambda c: c.claim_id):
            if subject is not None and claim.subject != subject:
                continue
            if predicate is not None and claim.predicate != predicate:
                continue
            if status is not None and claim.status != status:
                continue
            out.append(claim.as_dict())
            if len(out) >= limit:
                break
        return out

    # -- reconstruction ---------------------------------------------------------------
    def _replay(self) -> None:
        """Rebuild in-memory state from the hash-chained log (reconstruction)."""
        for event in self.log.load():
            p = event.payload
            if event.event_type == "source.ingested":
                self.sources[p["source_id"]] = Source(**p)
            elif event.event_type == "source.changed":
                old = self.sources[p["source_id"]]
                self.sources[p["source_id"]] = Source(p["source_id"], old.uri,
                                                      p["new_checksum"], event.t,
                                                      old.derived_from)
            elif event.event_type == "observation.admitted":
                self.observations[p["observation_id"]] = Observation(**p)
            elif event.event_type == "claim.admitted":
                self.claims[p["claim_id"]] = Claim(**p)
            elif event.event_type == "claim.support_extended":
                if p["claim_id"] in self.claims:
                    self.claims[p["claim_id"]].support = list(p["support"])
            elif event.event_type == "claim.status_derived":
                if p["claim_id"] in self.claims:
                    claim = self.claims[p["claim_id"]]
                    claim.status = p["to"]
                    claim.status_history.append({"from": p["from"], "to": p["to"], "t": event.t})
            elif event.event_type == "contradiction.detected":
                self.contradictions.append(p)
            elif event.event_type == "claim.invalidated":
                if p["claim_id"] in self.claims:
                    self.claims[p["claim_id"]].status = STATUS_STALE
            elif event.event_type == "claim.revalidated":
                pass  # support/status handled by preceding events

    def state_hash(self) -> str:
        """Deterministic hash over all evidence state (reconstruction check)."""
        body = canonical_json({
            "sources": {k: v.as_dict() for k, v in sorted(self.sources.items())},
            "observations": {k: v.as_dict() for k, v in sorted(self.observations.items())},
            "claims": {k: v.as_dict() for k, v in sorted(self.claims.items())},
            "contradictions": sorted(self.contradictions, key=canonical_json),
        })
        return sha256_text(body)