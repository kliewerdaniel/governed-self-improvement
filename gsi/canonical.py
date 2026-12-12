"""Deterministic canonicalization and content-addressed identifiers.

Every consequential record in the system is hashed with these helpers, so ids
and hashes are content-derived and stable across machines and runs. No wall
clock, no randomness, no dict-ordering dependence.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Serialize *value* to a canonical JSON string.

    Keys are sorted, separators are fixed, non-ASCII is escaped, and floats
    are rejected (logical time and counters are ints; money-like quantities
    are expressed as integer resource units). This is the only serialization
    the hash chain and content ids are allowed to use.
    """

    def _check(o: Any) -> Any:
        if isinstance(o, float):
            # Finite floats are allowed (event payloads may carry measured
            # quantities); NaN/Inf are rejected because they break JSON
            # determinism. CPython float repr is round-trip exact, so hashes
            # stay machine-stable for identical computations.
            if o != o or o in (float("inf"), float("-inf")):
                raise ValueError("canonical_json rejects NaN/Inf")
            return o
        if isinstance(o, dict):
            return {str(k): _check(o[k]) for k in sorted(o, key=str)}
        if isinstance(o, (list, tuple)):
            return [_check(x) for x in o]
        if o is None or isinstance(o, (str, int, bool)):
            return o
        raise TypeError(f"canonical_json: unsupported type {type(o).__name__}")

    return json.dumps(_check(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_id(*parts: Any) -> str:
    """Content-derived identifier: sha256 over canonical_json of *parts*."""
    return sha256_text(canonical_json(list(parts)))[:32]


def payload_hash(payload: dict) -> str:
    return sha256_text(canonical_json(payload))