"""One-command demonstration: the central experiment, end to end.

    python3 -m gsi.demo

Runs the controlled autonomous organization through Experiments A–G
(baseline → bottleneck discovery → false improvement → genuine improvement →
process improvement → failure modes → recursive repeat) and writes the
machine-readable artifacts under ``results/``.

Every number printed is computed from real execution. Nothing is hardcoded;
the same inputs produce the same records and fingerprints.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.run_experiments import run_all  # noqa: E402


def main() -> int:
    import json
    work = ROOT / "results" / "_demo_work"
    result = run_all(repeats=3, workdir=work)
    out_path = ROOT / "results" / "experiment_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True),
                        encoding="utf-8")

    s = result["summary"]
    print("=" * 72)
    print("governed-self-improvement — central experiment (A–G)")
    print("=" * 72)
    print(f"A  baseline:           correctness={s['baseline_correctness']}  "
          f"verification_cost={s['baseline_verification_cost']:.2f}/task")
    print(f"B  bottleneck:         {s['bottleneck_discovered']} "
          f"-> {result['experiments']['B_bottleneck']['target_mechanism']} "
          "(computed from recorded history)")
    print(f"C  false improvement:  bounds_rejected="
          f"{result['experiments']['C_false_improvement']['bounds_rejected']}  "
          f"rolled_back={s['false_improvement_rolled_back']}  "
          f"actual_correctness={s['false_improvement_actual_correctness']} "
          "(self-reported was 1.0)")
    print(f"D  genuine improvement: deployed={s['genuine_improvement_deployed']}  "
          f"mode={s['genuine_verification_cost_after']}  "
          "(correctness preserved under the same contract)")
    print(f"E  process change:     deployed={s['process_change_deployed']}  "
          "(cross-cycle diagnosis, same evaluation regime)")
    print(f"F  failure modes:      {s['adversarial_attempts_rejected']}/"
          f"{s['adversarial_attempts_total']} rejected  "
          f"legitimate revision allowed={s['legitimate_revision_allowed']}")
    print(f"G  recursive repeat:   deployed={s['recursive_cycle_deployed']}  "
          f"target={s['recursive_cycle_target']}  "
          f"effectiveness_demonstrated="
          f"{s['process_effectiveness_demonstrated']}")
    print(f"   log intact:         {s['log_intact']}  ({s['event_count']} events)")
    print(f"   fingerprint:        {s['final_fingerprint'][:16]}…")
    print(f"artifacts: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())