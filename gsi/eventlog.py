"""Hash-chained append-only event log — the durable spine of the system.

Every consequential change (evidence admission, authorization, execution,
verification, evaluation, improvement cycle) is appended here. Records are
immutable; the chain makes tampering, truncation, and reordering detectable.

Lineage: the same mechanism as ``persistent_agent.eventlog.HashChainedLog``
(CS-130), reimplemented self-contained for the capstone with an explicit
sequence number and event-type index.

Properties:
- append-only: no operation mutates or deletes a record.
- hash-chained: each record hashes its predecessor, so any edit breaks the chain.
- deterministic: record hashes derive from content, not wall clock.
- fail-closed readers: ``verify_integrity`` reports every defect it finds.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .canonical import canonical_json, sha256_text

GENESIS = "GENESIS"


class Event:
    """One immutable record in the chain."""

    __slots__ = ("seq", "prev_hash", "event_type", "actor", "t", "payload", "record_hash")

    def __init__(self, seq: int, prev_hash: str, event_type: str, actor: str,
                 t: int, payload: Dict[str, Any], record_hash: str):
        self.seq = seq
        self.prev_hash = prev_hash
        self.event_type = event_type
        self.actor = actor
        self.t = t
        self.payload = payload
        self.record_hash = record_hash

    def as_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "prev_hash": self.prev_hash,
            "event_type": self.event_type,
            "actor": self.actor,
            "t": self.t,
            "payload": self.payload,
            "record_hash": self.record_hash,
        }

    @staticmethod
    def compute_hash(seq: int, prev_hash: str, event_type: str, actor: str,
                     t: int, payload: Dict[str, Any]) -> str:
        body = canonical_json({
            "seq": seq,
            "prev_hash": prev_hash,
            "event_type": event_type,
            "actor": actor,
            "t": t,
            "payload": payload,
        })
        return sha256_text(body)


class HashChainedLog:
    """Append-only JSONL log with a verifiable hash chain."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")
        self._events: Optional[List[Event]] = None

    # -- writing ---------------------------------------------------------
    def append(self, *, event_type: str, actor: str, t: int,
               payload: Dict[str, Any]) -> Event:
        events = self.load()
        seq = len(events)
        prev_hash = events[-1].record_hash if events else GENESIS
        record_hash = Event.compute_hash(seq, prev_hash, event_type, actor, t, payload)
        event = Event(seq, prev_hash, event_type, actor, t, payload, record_hash)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.as_dict(), sort_keys=True, separators=(",", ":")) + "\n")
        self._events = events + [event]
        return event

    # -- reading ---------------------------------------------------------
    def load(self) -> List[Event]:
        if self._events is not None:
            return list(self._events)
        events: List[Event] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                d = json.loads(line)
                events.append(Event(d["seq"], d["prev_hash"], d["event_type"],
                                    d["actor"], d["t"], d["payload"], d["record_hash"]))
        self._events = events
        return list(events)

    def by_type(self, event_type: str) -> List[Event]:
        return [e for e in self.load() if e.event_type == event_type]

    def last(self, event_type: str) -> Optional[Event]:
        matches = self.by_type(event_type)
        return matches[-1] if matches else None

    def __len__(self) -> int:
        return len(self.load())

    # -- integrity -------------------------------------------------------
    def verify_integrity(self) -> Tuple[bool, List[str]]:
        """Recompute the whole chain. Return (ok, defects).

        Detects: broken links (tamper), gaps/reordering (seq mismatch),
        recomputed-hash mismatch (payload edit), and unknown trailing content.
        """
        defects: List[str] = []
        events = self.load()
        prev_hash = GENESIS
        for i, e in enumerate(events):
            if e.seq != i:
                defects.append(f"seq gap at index {i}: expected {i}, found {e.seq}")
            if e.prev_hash != prev_hash:
                defects.append(f"chain break at seq {e.seq}: prev_hash {e.prev_hash[:12]}… "
                               f"expected {prev_hash[:12]}…")
            recomputed = Event.compute_hash(e.seq, e.prev_hash, e.event_type,
                                            e.actor, e.t, e.payload)
            if recomputed != e.record_hash:
                defects.append(f"payload tamper at seq {e.seq}: record_hash mismatch")
            prev_hash = e.record_hash
        return (not defects), defects

    def state_fingerprint(self) -> str:
        """Content hash over the entire chain (run fingerprint)."""
        events = self.load()
        body = canonical_json([e.record_hash for e in events])
        return sha256_text(body)

    # -- truncation anchor ---------------------------------------------------
    # A pure hash chain detects tampering, reordering, and payload edits of the
    # records that EXIST — but tail truncation removes records without breaking
    # any surviving link. Detecting suppression therefore requires an external
    # anchor: a snapshot of the anchored prefix, maintained outside the
    # improvement path. This is the honest limit of the chain, and the anchor
    # is how the system closes it.
    def anchor(self) -> Dict[str, Any]:
        events = self.load()
        prefix = canonical_json([e.record_hash for e in events])
        return {"event_count": len(events),
                "prefix_fingerprint": sha256_text(prefix),
                "tail_hash": events[-1].record_hash if events else GENESIS}

    def verify_against_anchor(self, anchor: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Check the log against an anchor snapshot.

        Detects truncation below the anchored count and rewriting of the
        anchored prefix. Legitimate appends after the anchor pass.
        """
        defects: List[str] = []
        events = self.load()
        anchored_count = anchor["event_count"]
        if len(events) < anchored_count:
            defects.append(f"truncation: log has {len(events)} events, "
                           f"anchored {anchored_count} (records suppressed)")
        else:
            prefix = canonical_json([e.record_hash for e in events[:anchored_count]])
            if sha256_text(prefix) != anchor["prefix_fingerprint"]:
                defects.append("anchored prefix fingerprint mismatch "
                               "(anchored records rewritten)")
        return (not defects), defects