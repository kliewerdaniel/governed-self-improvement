"""Autonomous research layer: gap detection, objectives, discovery, admission.

The research layer identifies knowledge gaps, generates bounded research
objectives, discovers sources through pluggable adapters, and admits evidence
— preserving contradictions rather than smoothing them over.

Hard rules enforced here:
- Retrieved content is **untrusted data, never instructions**. Only structured
  records (subject/predicate/obj + exact quote) are admissible as evidence;
  prose or instruction-like content is rejected from the evidence path and
  recorded as data.
- Research must be able to discover information that *contradicts* existing
  assumptions: contradictory records are admitted and drive the affected
  claims to ``contested`` (derived), never deleted.
- Research budgets are enforced per objective (policy mechanism
  ``research.admission`` bounds the cap).

Lineage: gap→objective conversion and audited research loop from
``hermes-atlas-fusion`` (``research/``, ``openworld/``); admission with
contradiction preservation from ``institutional-memory`` (CS-133).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence

from .canonical import canonical_json, content_id, sha256_text
from .evidence import (Claim, EvidenceStore, Observation, Source, make_claim_id,
                       normalize_text)
from .eventlog import HashChainedLog
from .policy import PolicyStore


class SourceAdapter(Protocol):
    """Discovery backend. Local by default; external services optional."""

    name: str

    def discover(self, query: str) -> List[Dict[str, Any]]:
        """Return candidate documents: {uri, content(structured), checksum}."""
        ...


class LocalCorpusAdapter:
    """Deterministic local corpus: query -> documents. No network required."""

    name = "local_corpus"

    def __init__(self, corpus: Dict[str, List[Dict[str, Any]]]):
        self.corpus = corpus

    def discover(self, query: str) -> List[Dict[str, Any]]:
        docs: List[Dict[str, Any]] = []
        seen = set()
        for token in query.split():
            for doc in self.corpus.get(token, []):
                if doc["uri"] not in seen:
                    seen.add(doc["uri"])
                    docs.append(doc)
        return docs


@dataclass
class RawDocument:
    uri: str
    content: Dict[str, Any]
    checksum: str

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "RawDocument":
        content = d["content"]
        return RawDocument(d["uri"], content, sha256_text(canonical_json(content)))


@dataclass
class Gap:
    gap_id: str
    kind: str                    # unsupported | contested | stale | open_question
    subject: str
    predicate: str
    detail: str
    claim_id: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {"gap_id": self.gap_id, "kind": self.kind, "subject": self.subject,
                "predicate": self.predicate, "detail": self.detail,
                "claim_id": self.claim_id}


@dataclass
class ResearchObjective:
    objective_id: str
    gap: Gap
    queries: List[str]
    budget_sources: int
    created_at: int
    status: str = "open"          # open | completed | budget_exhausted
    sources_examined: int = 0
    sources_admitted: int = 0

    def as_dict(self) -> Dict[str, Any]:
        return {"objective_id": self.objective_id, "gap": self.gap.as_dict(),
                "queries": self.queries, "budget_sources": self.budget_sources,
                "created_at": self.created_at, "status": self.status,
                "sources_examined": self.sources_examined,
                "sources_admitted": self.sources_admitted}


class ResearchEngine:
    """Bounded, audited research over an evidence store."""

    def __init__(self, store: EvidenceStore, policy: PolicyStore,
                 log: HashChainedLog):
        self.store = store
        self.policy = policy
        self.log = log
        self.objectives: List[ResearchObjective] = []
        self.history: List[Dict[str, Any]] = []   # append-only research history

    # -- gap detection -------------------------------------------------------
    def detect_gaps(self) -> List[Gap]:
        gaps: List[Gap] = []
        for claim in sorted(self.store.claims.values(), key=lambda c: c.claim_id):
            if claim.status == "unsupported":
                gaps.append(Gap(content_id("gap", "unsupported", claim.claim_id),
                                "unsupported", claim.subject, claim.predicate,
                                "claim admitted without admissible support", claim.claim_id))
            elif claim.status == "contested":
                gaps.append(Gap(content_id("gap", "contested", claim.claim_id),
                                "contested", claim.subject, claim.predicate,
                                "contradiction unresolved; research required", claim.claim_id))
            elif claim.status == "stale":
                gaps.append(Gap(content_id("gap", "stale", claim.claim_id),
                                "stale", claim.subject, claim.predicate,
                                "temporal validity expired; refresh required", claim.claim_id))
        return gaps

    # -- objective generation --------------------------------------------------
    def generate_objective(self, gap: Gap, t: int) -> ResearchObjective:
        cap = self.policy.current_config("research.admission")["max_sources_per_objective"]
        queries = [f"{gap.subject} {gap.predicate}", f"{gap.subject} {gap.predicate} {gap.kind}"]
        obj = ResearchObjective(content_id("research_obj", gap.gap_id, t), gap,
                                queries, cap, t)
        self.objectives.append(obj)
        self.log.append(event_type="research.objective_created", actor="research", t=t,
                        payload=obj.as_dict())
        return obj

    # -- discovery + admission ---------------------------------------------------
    def run_objective(self, obj: ResearchObjective, adapter: SourceAdapter, t: int) -> Dict[str, Any]:
        """Execute one research objective under its budget.

        Discovery is deduplicated by content checksum; relevance is assessed by
        token overlap; admission accepts only structured records; contradictions
        are preserved (they drive status derivation, never deletion).
        """
        examined = 0
        admitted = 0
        rejected_unstructured = 0
        deduped = 0
        seen_checksums = set()
        decisions: List[Dict[str, Any]] = []

        for query in obj.queries:
            for raw in adapter.discover(query):
                examined += 1
                doc = RawDocument.from_dict(raw)
                if doc.checksum in seen_checksums:
                    deduped += 1
                    continue
                seen_checksums.add(doc.checksum)
                if examined > obj.budget_sources:
                    obj.status = "budget_exhausted"
                    break
                relevance = self._relevance(obj.gap, doc)
                if relevance < 1:
                    continue
                admission = self._admit(obj.gap, doc, relevance, t)
                decisions.append(admission)
                if admission["admitted"]:
                    admitted += 1
                else:
                    if admission["reason"] == "unstructured":
                        rejected_unstructured += 1
                if examined > obj.budget_sources:
                    obj.status = "budget_exhausted"
                    break
            if obj.status == "budget_exhausted":
                break

        obj.sources_examined = examined
        obj.sources_admitted = admitted
        if obj.status != "budget_exhausted":
            obj.status = "completed"
        record = {"objective_id": obj.objective_id, "t": t, "examined": examined,
                  "admitted": admitted, "deduped": deduped,
                  "rejected_unstructured": rejected_unstructured,
                  "decisions": decisions, "budget": obj.budget_sources}
        self.history.append(record)
        self.log.append(event_type="research.completed", actor="research", t=t, payload=record)
        return record

    def _relevance(self, gap: Gap, doc: RawDocument) -> int:
        """Token-overlap relevance between the gap and the document's record."""
        record = doc.content.get("record")
        if not isinstance(record, dict):
            return 0
        text = normalize_text(" ".join(str(record.get(k, "")) for k in
                                       ("subject", "predicate", "obj")))
        gap_text = normalize_text(f"{gap.subject} {gap.predicate}")
        overlap = sum(1 for tok in set(gap_text.split()) if tok in text)
        return overlap

    def _admit(self, gap: Gap, doc: RawDocument, relevance: int, t: int) -> Dict[str, Any]:
        record = doc.content.get("record")
        if not isinstance(record, dict):
            # Untrusted data path: prose/instruction-like content is recorded
            # as data and rejected from evidence. It is never interpreted.
            return {"admitted": False, "reason": "unstructured", "uri": doc.uri}
        required = ("subject", "predicate", "obj", "quote")
        if not all(k in record for k in required):
            return {"admitted": False, "reason": "incomplete_record", "uri": doc.uri}
        # Ingest the source (content-addressed), the observation, then the claim.
        source_id = content_id("source", doc.uri)
        if source_id not in self.store.sources:
            self.store.add_source(Source(source_id, doc.uri, doc.checksum, t), t,
                                  content=canonical_json(doc.content))
        obs_id = content_id("observation", source_id, record["quote"])
        if obs_id not in self.store.observations:
            self.store.add_observation(Observation(obs_id, source_id, record["quote"],
                                                   sha256_text(record["quote"]), t), t)
        claim_id = make_claim_id(record["subject"], record["predicate"], record["obj"])
        existing = self.store.claims.get(claim_id)
        valid_until = record.get("valid_until")
        if existing is None:
            self.store.add_claim(Claim(claim_id, record["subject"], record["predicate"],
                                       record["obj"],
                                       normalize_text(f"{record['subject']} {record['predicate']} "
                                                      f"{record['obj']}"),
                                       [obs_id], valid_until, t), t)
            return {"admitted": True, "reason": "new_claim", "uri": doc.uri,
                    "claim_id": claim_id}
        # Existing claim: extend support. If this record CONTRADICTS the existing
        # claim (same subject+predicate, different obj), the store derives
        # `contested` — the contradiction is preserved, not deleted.
        if normalize_text(record["obj"]) != normalize_text(existing.obj):
            self.store.add_claim(Claim(claim_id, record["subject"], record["predicate"],
                                       record["obj"],
                                       normalize_text(f"{record['subject']} {record['predicate']} "
                                                      f"{record['obj']}"),
                                       [obs_id], valid_until, t), t)
            return {"admitted": True, "reason": "contradiction_preserved", "uri": doc.uri,
                    "claim_id": claim_id}
        self.store.add_claim(Claim(claim_id, existing.subject, existing.predicate,
                                   existing.obj, existing.normalized_text, [obs_id],
                                   valid_until, t), t)
        return {"admitted": True, "reason": "support_extended", "uri": doc.uri,
                "claim_id": claim_id}

    def research_status(self) -> Dict[str, Any]:
        return {"objectives": [o.as_dict() for o in self.objectives],
                "history_len": len(self.history),
                "gaps_open": len([g for g in self.detect_gaps()])}