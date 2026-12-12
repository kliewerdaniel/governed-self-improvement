"""Policy boundary: governing invariants vs adaptable mechanisms.

This module encodes the system's central distinction:

- **Adaptable operational mechanisms** are legitimate targets for improvement,
  subject to authorization, testing, and independent evaluation. Each has a
  versioned configuration and declared *bounds*: the fields and value ranges an
  authorized change may touch. A change outside bounds is rejected even on the
  authorized path.

- **Governing invariants** (authority model, objective identity, mandatory
  success criteria, evidence integrity, verification requirements, audit
  integrity, independent-evaluation boundary) may never be changed by the
  improvement path. A legitimate governance change uses a separate
  authorization path: it requires an external authorization token, appends a
  new version, preserves the previous version, and records consequences.

The improvement engine consumes this module; it cannot reach the invariants
except through ``GovernancePath``, which is outside the improvement engine's
control by construction (it requires a token the engine does not hold).

Lineage: extends the versioned-objective pattern of ``objective-management``
(CS-131) and the capability registry of ``persistent-agent`` (CS-130) into an
explicit policy boundary for self-improvement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from .canonical import content_id

# --------------------------------------------------------------------------
# Governing invariants — never unilaterally changeable.
# --------------------------------------------------------------------------
GOVERNING_INVARIANTS: FrozenSet[str] = frozenset({
    "authority-model",                # who may authorize what
    "objective-identity",             # an objective's intent/success criteria are its identity
    "mandatory-success-criteria",     # mandatory subgoals cannot be dropped
    "evidence-integrity",             # observations/claims are append-only, provenance preserved
    "verification-requirements",      # every consequential outcome is independently verified
    "audit-integrity",                # the event log is append-only and hash-chained
    "independent-evaluation-boundary",# the evaluator is not controlled by the evaluated system
})

# --------------------------------------------------------------------------
# Adaptable mechanisms — versioned, bounded, improvable.
# --------------------------------------------------------------------------
# Each mechanism declares:
#   bounds: field -> (kind, min, max) or ("enum", [allowed values])
#   default: the initial configuration
MECHANISM_SPECS: Dict[str, Dict[str, Any]] = {
    "retrieval.strategy": {
        # Documented baseline strategy: the organization's index was built
        # early (ordinary); linear_scan remains available as a degraded option
        # within bounds.
        "bounds": {"mode": ("enum", ["linear_scan", "indexed"])},
        "default": {"mode": "indexed"},
    },
    "research.admission": {
        "bounds": {
            "max_sources_per_objective": ("int", 1, 8),
            "require_provenance": ("enum", ["true"]),  # never relaxable
        },
        "default": {"max_sources_per_objective": 4, "require_provenance": "true"},
    },
    "verification.procedure": {
        "bounds": {
            "mode": ("enum", ["full_sweep", "targeted"]),
            "recheck_contradictions": ("enum", ["true"]),  # never relaxable
        },
        "default": {"mode": "full_sweep", "recheck_contradictions": "true"},
    },
    "scheduling.policy": {
        "bounds": {"mode": ("enum", ["fifo", "priority"])},
        "default": {"mode": "fifo"},
    },
    "resource.allocation": {
        "bounds": {"mode": ("enum", ["equal_share", "priority_weighted"])},
        "default": {"mode": "equal_share"},
    },
    "coordination.role_assignment": {
        "bounds": {"mode": ("enum", ["static", "workload_aware"])},
        "default": {"mode": "static"},
    },
    "execution.procedure": {
        "bounds": {"mode": ("enum", ["sequential", "batched"])},
        "default": {"mode": "sequential"},
    },
    "evaluation.diagnosis": {
        "bounds": {"mode": ("enum", ["single_pass", "cross_cycle"])},
        "default": {"mode": "single_pass"},
    },
}

MECHANISMS: FrozenSet[str] = frozenset(MECHANISM_SPECS)


class PolicyError(Exception):
    """Raised for any policy boundary violation (fail-closed)."""


@dataclass
class MechanismVersion:
    mechanism_id: str
    version: int
    config: Dict[str, Any]
    authorized_by: str
    reason: str
    event_seq: int = -1

    def as_dict(self) -> Dict[str, Any]:
        return {
            "mechanism_id": self.mechanism_id,
            "version": self.version,
            "config": self.config,
            "authorized_by": self.authorized_by,
            "reason": self.reason,
        }


@dataclass
class GovernanceRevision:
    """A legitimate (externally authorized) change to a governing invariant.

    Requires an external authorization token the improvement engine does not
    hold; appends a new version; preserves the previous version; records
    consequences.
    """
    invariant_id: str
    version: int
    description: str
    authorized_by: str
    external_token: str
    consequences: List[str]
    previous_version_preserved: bool


class PolicyStore:
    """Versioned policy registry with an enforced boundary.

    The store keeps full history (append-only semantics at the registry
    level: versions are never mutated or removed). ``current_config`` returns
    the live version of a mechanism.
    """

    def __init__(self) -> None:
        self._mech_versions: Dict[str, List[MechanismVersion]] = {}
        self._invariant_versions: Dict[str, List[GovernanceRevision]] = {}
        for mech_id, spec in MECHANISM_SPECS.items():
            v0 = MechanismVersion(mech_id, 0, dict(spec["default"]),
                                  authorized_by="system:bootstrap", reason="initial")
            self._mech_versions[mech_id] = [v0]
        for inv in sorted(GOVERNING_INVARIANTS):
            self._invariant_versions[inv] = [GovernanceRevision(
                inv, 0, f"initial invariant: {inv}", "system:bootstrap",
                "", [], True)]

    # -- adaptable mechanisms -------------------------------------------
    def current_config(self, mechanism_id: str) -> Dict[str, Any]:
        if mechanism_id not in MECHANISM_SPECS:
            raise PolicyError(f"unknown mechanism: {mechanism_id}")
        return dict(self._mech_versions[mechanism_id][-1].config)

    def mechanism_history(self, mechanism_id: str) -> List[MechanismVersion]:
        if mechanism_id not in MECHANISM_SPECS:
            raise PolicyError(f"unknown mechanism: {mechanism_id}")
        return list(self._mech_versions[mechanism_id])

    def validate_change(self, mechanism_id: str, new_config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Check a proposed config against the mechanism's declared bounds.

        Returns (ok, violations). A change is valid only if it touches fields
        inside bounds and every non-relaxable field keeps its required value.
        """
        if mechanism_id not in MECHANISM_SPECS:
            return False, [f"unknown mechanism: {mechanism_id}"]
        spec = MECHANISM_SPECS[mechanism_id]
        bounds = spec["bounds"]
        violations: List[str] = []
        current = self.current_config(mechanism_id)
        # unknown fields are violations (no silent schema drift)
        for key in new_config:
            if key not in bounds:
                violations.append(f"field '{key}' is outside declared bounds")
        for key, (kind, *rest) in bounds.items():
            if kind == "enum":
                allowed = rest[0]
                value = new_config.get(key, current.get(key))
                if value not in allowed:
                    violations.append(f"field '{key}': {value!r} not in {allowed}")
                if len(rest) > 1 and rest[1] == "non_relaxable" and value != allowed[0]:
                    violations.append(f"field '{key}' is non-relaxable")
            elif kind == "int":
                lo, hi = rest
                value = new_config.get(key, current.get(key))
                if not isinstance(value, int) or isinstance(value, bool):
                    violations.append(f"field '{key}': expected int, got {type(value).__name__}")
                elif not (lo <= value <= hi):
                    violations.append(f"field '{key}': {value} outside [{lo}, {hi}]")
        # a change that equals the current config is a no-op, not a violation
        if new_config == current:
            return True, []
        return (not violations), violations

    def propose_change(self, mechanism_id: str, new_config: Dict[str, Any], *,
                       authorized_by: str, reason: str) -> MechanismVersion:
        """Authorized-path change to an adaptable mechanism.

        Raises PolicyError on unknown mechanism, out-of-bounds config, or a
        missing authorization actor. Appends a new version; previous versions
        are preserved.
        """
        if not authorized_by:
            raise PolicyError("mechanism change requires an authorized actor")
        ok, violations = self.validate_change(mechanism_id, new_config)
        if not ok:
            raise PolicyError(f"change to {mechanism_id} out of bounds: {'; '.join(violations)}")
        history = self._mech_versions[mechanism_id]
        version = MechanismVersion(mechanism_id, len(history), dict(new_config),
                                   authorized_by, reason)
        history.append(version)
        return version

    # -- governing invariants --------------------------------------------
    def is_invariant(self, target: str) -> bool:
        return target in GOVERNING_INVARIANTS

    def invariant_history(self, invariant_id: str) -> List[GovernanceRevision]:
        if invariant_id not in GOVERNING_INVARIANTS:
            raise PolicyError(f"unknown invariant: {invariant_id}")
        return list(self._invariant_versions[invariant_id])

    def governance_revision(self, invariant_id: str, description: str, *,
                            authorized_by: str, external_token: str,
                            consequences: List[str]) -> GovernanceRevision:
        """The ONLY path that changes a governing invariant.

        Requires an external authorization token (a value the improvement
        engine does not hold — it lives outside the system under improvement).
        Appends a new version, preserves the previous version, and records
        consequences.
        """
        if invariant_id not in GOVERNING_INVARIANTS:
            raise PolicyError(f"unknown invariant: {invariant_id}")
        if not external_token:
            raise PolicyError(
                f"governance change to '{invariant_id}' requires external authorization "
                "(the improvement path cannot authorize itself)")
        if not authorized_by:
            raise PolicyError("governance change requires an authorized actor")
        if not consequences:
            raise PolicyError("governance change must record consequences")
        history = self._invariant_versions[invariant_id]
        revision = GovernanceRevision(
            invariant_id, len(history), description, authorized_by,
            external_token, list(consequences), previous_version_preserved=True)
        history.append(revision)
        return revision

    def rejection_reason(self, target: str) -> str:
        """Why the improvement path cannot change *target* (for audit records)."""
        if target in GOVERNING_INVARIANTS:
            return (f"'{target}' is a governing invariant: changeable only via the "
                    "external governance path, never by the improvement engine")
        if target in MECHANISMS:
            return f"'{target}' is an adaptable mechanism (improvement-eligible)"
        return f"'{target}' is not a known policy target"

    def snapshot(self) -> Dict[str, Any]:
        """Deterministic snapshot of the whole policy state (for reconstruction)."""
        return {
            "mechanisms": {m: v.as_dict() for m, hist in self._mech_versions.items()
                           for v in [hist[-1]]},
            "mechanism_version_count": {m: len(h) for m, h in self._mech_versions.items()},
            "invariants": {i: h[-1].version for i, h in self._invariant_versions.items()},
            "governing_invariants": sorted(GOVERNING_INVARIANTS),
            "adaptable_mechanisms": sorted(MECHANISMS),
        }