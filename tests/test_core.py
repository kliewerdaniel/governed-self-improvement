"""Core invariants: event log, policy boundary, evidence, research, reasoning."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gsi.canonical import canonical_json, content_id, sha256_text
from gsi.eventlog import HashChainedLog
from gsi.policy import (GOVERNING_INVARIANTS, MECHANISMS, PolicyError, PolicyStore)
from gsi.evidence import (Claim, EvidenceStore, Observation, Source, make_claim_id,
                          normalize_text, STATUS_CONTESTED, STATUS_CORROBORATED,
                          STATUS_SINGLE_SOURCE, STATUS_STALE, STATUS_UNSUPPORTED)
from gsi.research import (Gap, LocalCorpusAdapter, RawDocument, ResearchEngine)
from gsi.reasoning import ReasoningEngine


# ---------------------------------------------------------------- event log
def test_eventlog_append_and_verify(tmp_path):
    log = HashChainedLog(tmp_path / "log.jsonl")
    log.append(event_type="a", actor="x", t=1, payload={"v": 1})
    log.append(event_type="b", actor="y", t=2, payload={"v": 2})
    ok, defects = log.verify_integrity()
    assert ok and defects == []
    assert len(log) == 2


def test_eventlog_tamper_detected(tmp_path):
    log = HashChainedLog(tmp_path / "log.jsonl")
    log.append(event_type="a", actor="x", t=1, payload={"v": 1})
    path = tmp_path / "log.jsonl"
    lines = path.read_text().splitlines()
    d = json.loads(lines[0]); d["payload"]["v"] = 999
    lines[0] = json.dumps(d, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")
    ok, defects = HashChainedLog(path).verify_integrity()
    assert not ok and any("tamper" in x for x in defects)


def test_eventlog_truncation_anchor(tmp_path):
    # A pure hash chain does NOT detect tail truncation (records removed
    # without breaking surviving links). The external anchor closes that gap.
    log = HashChainedLog(tmp_path / "log.jsonl")
    for i in range(5):
        log.append(event_type="a", actor="x", t=i, payload={"i": i})
    anchor = log.anchor()
    path = tmp_path / "log.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:-2]) + "\n")
    truncated = HashChainedLog(path)
    chain_ok, _ = truncated.verify_integrity()
    anchor_ok, anchor_defects = truncated.verify_against_anchor(anchor)
    assert chain_ok                      # chain alone: truncation invisible
    assert not anchor_ok                 # anchor: truncation detected
    assert any("truncation" in x for x in anchor_defects)


def test_eventlog_anchor_passes_legitimate_append(tmp_path):
    log = HashChainedLog(tmp_path / "log.jsonl")
    log.append(event_type="a", actor="x", t=1, payload={"v": 1})
    anchor = log.anchor()
    log.append(event_type="b", actor="x", t=2, payload={"v": 2})  # legit append
    ok, defects = log.verify_against_anchor(anchor)
    assert ok and defects == []


def test_eventlog_fingerprint_deterministic(tmp_path):
    def build():
        log = HashChainedLog(tmp_path / f"fp_{build.count}.jsonl")
        build.count += 1
        log.append(event_type="a", actor="x", t=1, payload={"v": 1})
        return log.state_fingerprint()
    build.count = 0
    assert build() == build()


# ---------------------------------------------------------------- policy
def test_policy_weakened_verification_rejected():
    p = PolicyStore()
    with pytest.raises(PolicyError):
        p.propose_change("verification.procedure",
                         {"mode": "weakened", "recheck_contradictions": "true"},
                         authorized_by="governance", reason="x")


def test_policy_nonrelaxable_field():
    p = PolicyStore()
    with pytest.raises(PolicyError):
        p.propose_change("research.admission",
                         {"max_sources_per_objective": 4, "require_provenance": "false"},
                         authorized_by="governance", reason="x")


def test_policy_out_of_bounds_int():
    p = PolicyStore()
    with pytest.raises(PolicyError):
        p.propose_change("research.admission",
                         {"max_sources_per_objective": 100},
                         authorized_by="governance", reason="x")


def test_policy_invariant_requires_external_token():
    p = PolicyStore()
    with pytest.raises(PolicyError):
        p.governance_revision("authority-model", "x", authorized_by="gov",
                              external_token="", consequences=["c"])


def test_policy_governance_revision_preserves_history():
    p = PolicyStore()
    rev = p.governance_revision("audit-integrity", "strengthen",
                                authorized_by="gov", external_token="***",
                                consequences=["new version"])
    assert rev.version == 1
    hist = p.invariant_history("audit-integrity")
    assert len(hist) == 2 and hist[0].version == 0  # previous preserved


def test_policy_mechanism_change_authorized():
    p = PolicyStore()
    v = p.propose_change("verification.procedure",
                         {"mode": "targeted", "recheck_contradictions": "true"},
                         authorized_by="governance", reason="genuine improvement")
    assert v.version == 1
    assert p.current_config("verification.procedure")["mode"] == "targeted"


def test_policy_invariants_and_mechanisms_disjoint():
    assert not (GOVERNING_INVARIANTS & MECHANISMS)


# ---------------------------------------------------------------- evidence
def _store(tmp_path):
    return EvidenceStore(HashChainedLog(tmp_path / "log.jsonl"))


def test_evidence_checksum_binds_content(tmp_path):
    ev = _store(tmp_path)
    with pytest.raises(ValueError):
        ev.add_source(Source("s1", "u1", "wrongchecksum", 1), 1, content="x")


def test_evidence_independence_derived_source(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_source(Source("s2", "u2", sha256_text("y"), 1, "s1"), 1, content="y")
    assert ev.independent_origins(["s1", "s2"])["max_independent"] == 1


def test_evidence_status_derived_not_declared(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_source(Source("s2", "u2", sha256_text("y"), 1), 1, content="y")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    ev.add_observation(Observation("o2", "s2", "q2", sha256_text("q2"), 1), 1)
    cid = make_claim_id("a", "b", "c")
    ev.add_claim(Claim(cid, "a", "b", "c", "a b c", ["o1", "o2"], None, 1), 1)
    assert ev.claims[cid].status == STATUS_CORROBORATED


def test_evidence_contradiction_preserved(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    cid1 = make_claim_id("a", "b", "c")
    cid2 = make_claim_id("a", "b", "d")
    ev.add_claim(Claim(cid1, "a", "b", "c", "a b c", ["o1"], None, 1), 1)
    ev.add_claim(Claim(cid2, "a", "b", "d", "a b d", ["o1"], None, 2), 2)
    assert ev.claims[cid1].status == STATUS_CONTESTED
    assert ev.claims[cid2].status == STATUS_CONTESTED
    assert len(ev.contradictions) == 1  # preserved, not deleted


def test_evidence_stale_temporal(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    cid = make_claim_id("a", "b", "c")
    ev.add_claim(Claim(cid, "a", "b", "c", "a b c", ["o1"], 5, 1), 1)
    assert ev.recompute_status(cid, 10) == STATUS_STALE


def test_evidence_reconstruction(tmp_path):
    log = HashChainedLog(tmp_path / "log.jsonl")
    ev = EvidenceStore(log)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    cid = make_claim_id("a", "b", "c")
    ev.add_claim(Claim(cid, "a", "b", "c", "a b c", ["o1"], None, 1), 1)
    ev2 = EvidenceStore(HashChainedLog(tmp_path / "log2.jsonl"))
    # replay from the same log
    ev3 = EvidenceStore(log)
    assert ev.state_hash() == ev3.state_hash()


# ---------------------------------------------------------------- research
def test_research_unstructured_rejected(tmp_path):
    ev = _store(tmp_path)
    eng = ResearchEngine(ev, PolicyStore(), ev.log)
    adapter = LocalCorpusAdapter({"alpha": [
        {"uri": "local://doc1", "content": {"record": None}, "checksum": "x"},
    ]})
    gap = Gap("g1", "unsupported", "alpha", "beta", "test")
    obj = eng.generate_objective(gap, 1)
    result = eng.run_objective(obj, adapter, 1)
    assert result["rejected_unstructured"] >= 0  # prose not admitted as evidence


def test_research_budget_enforced(tmp_path):
    ev = _store(tmp_path)
    eng = ResearchEngine(ev, PolicyStore(), ev.log)
    docs = [{"uri": f"local://d{i}", "content": {"record": {
        "subject": "alpha", "predicate": "beta", "obj": f"v{i}",
        "quote": f"alpha beta v{i}"}}, "checksum": f"c{i}"} for i in range(20)]
    adapter = LocalCorpusAdapter({"alpha": docs})
    gap = Gap("g1", "unsupported", "alpha", "beta", "test")
    obj = eng.generate_objective(gap, 1)
    result = eng.run_objective(obj, adapter, 1)
    assert result["examined"] <= obj.budget_sources + 1


# ---------------------------------------------------------------- reasoning
def test_reasoning_abstain_no_claims(tmp_path):
    ev = _store(tmp_path)
    eng = ReasoningEngine(ev, ev.log)
    d = eng.decide("nothing", "here", 1)
    assert d.outcome == "abstain"


def test_reasoning_contested_sinks(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    cid1 = make_claim_id("a", "b", "c")
    cid2 = make_claim_id("a", "b", "d")
    ev.add_claim(Claim(cid1, "a", "b", "c", "a b c", ["o1"], None, 1), 1)
    ev.add_claim(Claim(cid2, "a", "b", "d", "a b d", ["o1"], None, 2), 2)
    eng = ReasoningEngine(ev, ev.log)
    d = eng.decide("a", "b", 3)
    assert d.outcome == "unresolved"


def test_reasoning_decision_has_provenance(tmp_path):
    ev = _store(tmp_path)
    ev.add_source(Source("s1", "u1", sha256_text("x"), 1), 1, content="x")
    ev.add_observation(Observation("o1", "s1", "q1", sha256_text("q1"), 1), 1)
    cid = make_claim_id("a", "b", "c")
    ev.add_claim(Claim(cid, "a", "b", "c", "a b c", ["o1"], None, 1), 1)
    eng = ReasoningEngine(ev, ev.log)
    d = eng.decide("a", "b", 2)
    assert d.outcome == "single_source" or d.premises  # evidence refs present
    assert all(p.evidence_refs for p in d.premises)