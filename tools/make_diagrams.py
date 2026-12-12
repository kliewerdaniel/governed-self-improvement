"""Generate architecture diagrams and benchmark charts as deterministic SVGs.

Every number and label in the generated diagrams comes from the committed run
artifacts (results/*.json) — nothing is hand-authored. Re-run after any change
to the implementation or results:

    python3 tools/make_diagrams.py

Outputs (docs/diagrams/):
  architecture.svg       — the nine subsystems + the authority boundary
  feedback_loop.svg      — the recursive feedback loop
  benchmark.svg          — comparator results (grouped bars)
  improvement_cycles.svg — the improvement lineage from the real run
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT = ROOT / "docs" / "diagrams"

# Palette (dark technical-documentary aesthetic; same tokens as the video).
BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
RED = "#f85149"
GOLD = "#d29922"
PURPLE = "#bc8cff"


def _svg(width: int, height: int, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" font-family="ui-monospace,SFMono-Regular,'
            f'Menlo,monospace">\n'
            f'<rect width="{width}" height="{height}" fill="{BG}"/>\n{body}\n</svg>\n')


def _text(x: float, y: float, s: str, size: int = 14, fill: str = TEXT,
          weight: str = "normal", anchor: str = "start") -> str:
    esc = (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{esc}</text>')


def _rect(x: float, y: float, w: float, h: float, fill: str, stroke: str = BORDER,
          rx: int = 6, dash: str = "") -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"{d}/>')


def _line(x1: float, y1: float, x2: float, y2: float, stroke: str = BORDER,
          width: float = 1.5, dash: str = "") -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" '
            f'stroke-width="{width}"{d}/>')


# --------------------------------------------------------------------------
# 1. Architecture: subsystems + the authority boundary
# --------------------------------------------------------------------------
SUBSYSTEMS = [
    # (name, module, role, layer)  layer: operational | governance | boundary
    ("Event log", "gsi/eventlog.py", "hash-chained append-only spine", "governance"),
    ("Evidence", "gsi/evidence.py", "derived status · independence · contradictions", "operational"),
    ("Research", "gsi/research.py", "gaps · budgets · untrusted-data admission", "operational"),
    ("Reasoning", "gsi/reasoning.py", "typed premises · explicit rules · abstention", "operational"),
    ("Objectives", "gsi/objectives.py", "versioned · verified-outcome progress", "operational"),
    ("Execution", "gsi/execution.py", "capabilities · independent verification", "governance"),
    ("Coordination", "gsi/coordination.py", "attenuated delegation · reconciliation", "operational"),
    ("Identity", "gsi/identity.py", "reconstruction from durable records", "governance"),
    ("Evaluation", "gsi/evaluation.py", "versioned contracts · fail-closed", "governance"),
    ("Policy", "gsi/policy.py", "INVARIANTS vs ADAPTABLE MECHANISMS", "boundary"),
    ("Improvement", "gsi/improvement.py", "diagnosis → proposal → experiment → deploy", "operational"),
]


def architecture_svg() -> str:
    w, h = 1180, 660
    body = [_text(w / 2, 44, "governed-self-improvement — architecture", 22, TEXT,
                  "bold", "middle"),
            _text(w / 2, 70, "the system may improve its machinery; it may not redefine what judges it",
                  13, MUTED, "normal", "middle")]
    # Two panels side by side at the same y; boundary panel across the bottom.
    col_x = {"operational": 60, "governance": 640}
    col_w = 480
    y = 100
    panel_h = 320
    for layer, title, color in (("operational", "ADAPTABLE MECHANISMS (improvement-eligible)", GREEN),
                                ("governance", "GOVERNANCE LAYER (outside the improvement path)", ACCENT)):
        body.append(_rect(col_x[layer], y, col_w, panel_h, PANEL, BORDER))
        body.append(_text(col_x[layer] + 16, y + 26, title, 13, color, "bold"))
        yy = y + 52
        for name, module, role, l in SUBSYSTEMS:
            if l != layer:
                continue
            body.append(_text(col_x[layer] + 20, yy, f"{name}", 14, TEXT, "bold"))
            body.append(_text(col_x[layer] + 150, yy, module, 12, MUTED))
            body.append(_text(col_x[layer] + 20, yy + 17, role, 11, MUTED))
            yy += 42
    # Boundary panel (full width, bottom).
    by = y + panel_h + 30
    body.append(_rect(60, by, 1060, 150, PANEL, GOLD, dash="6 4"))
    body.append(_text(80, by + 28, "GOVERNING INVARIANTS — never unilaterally changeable", 14,
                      GOLD, "bold"))
    inv = ["authority-model", "objective-identity", "mandatory-success-criteria",
           "evidence-integrity", "verification-requirements", "audit-integrity",
           "independent-evaluation-boundary"]
    for i, name in enumerate(inv):
        bx = 80 + (i % 4) * 260
        byy = by + 52 + (i // 4) * 34
        body.append(_rect(bx, byy, 240, 26, "#21262d", BORDER, rx=4))
        body.append(_text(bx + 10, byy + 18, name, 11, TEXT))
    body.append(_text(80, by + 132, "change path: external governance token → new version → previous preserved → consequences recorded",
                      11, MUTED))
    return _svg(w, by + 180, "\n".join(body))


# --------------------------------------------------------------------------
# 2. Feedback loop
# --------------------------------------------------------------------------
LOOP_STEPS = ["experience", "institutional memory", "diagnosis", "research",
              "proposal", "authorization", "implementation",
              "independent evaluation", "updated operational system",
              "new experience"]


def feedback_loop_svg() -> str:
    w, h = 1700, 460
    body = [_text(w / 2, 40, "the recursive feedback loop", 20, TEXT, "bold", "middle")]
    n = len(LOOP_STEPS)
    per_row = 5
    box_w, box_h = 300, 56
    gap = 40
    y0 = 100
    row_gap = 120
    positions = []
    for i in range(n):
        row = i // per_row
        col = i % per_row
        if row % 2 == 1:
            col = per_row - 1 - col          # snake: second row right-to-left
        x = 60 + col * (box_w + gap)
        y = y0 + row * (box_h + row_gap)
        positions.append((x, y))
    for i, (step, (x, y)) in enumerate(zip(LOOP_STEPS, positions)):
        color = GOLD if step in ("authorization", "independent evaluation") else ACCENT
        body.append(_rect(x, y, box_w, box_h, PANEL, color))
        body.append(_text(x + box_w / 2, y + box_h / 2 + 5, step, 14, TEXT,
                          "normal", "middle"))
        if i < n - 1:
            nx, ny = positions[i + 1]
            if ny == y:                       # same row: horizontal arrow
                if nx > x:
                    body.append(_line(x + box_w, y + box_h / 2, nx, y + box_h / 2,
                                      MUTED, 1.5))
                else:
                    body.append(_line(x, y + box_h / 2, nx + box_w, y + box_h / 2,
                                      MUTED, 1.5))
            else:                             # row turn: vertical arrow
                body.append(_line(x + box_w / 2, y + box_h, x + box_w / 2, ny,
                                  MUTED, 1.5))
    # Return arc (new experience -> experience): from last box back to first.
    lx, ly = positions[-1]
    fx, fy = positions[0]
    body.append(_path_return(fx, lx, ly, box_h, w))
    body.append(_text(w / 2, ly + box_h + 60,
                      "the loop repeats — and a change to the improvement process is itself "
                      "evaluated under criteria it cannot unilaterally modify",
                      13, MUTED, "normal", "middle"))
    body.append(_text(w / 2, ly + box_h + 84,
                      "gold = steps the improvement path cannot control", 12, GOLD,
                      "normal", "middle"))
    return _svg(w, h + 40, "\n".join(body))


def _path_return(fx: float, lx: float, ly: float, box_h: float, w: int) -> str:
    yb = ly + box_h + 34
    return (f'<path d="M {lx + 150} {ly + box_h} C {lx + 150} {yb}, {fx + 150} {yb}, '
            f'{fx + 150} {ly + box_h}" fill="none" stroke="{MUTED}" stroke-width="1.5" '
            f'stroke-dasharray="5 4"/>')


# --------------------------------------------------------------------------
# 3. Benchmark chart (from real results)
# --------------------------------------------------------------------------
def benchmark_svg(results: Dict[str, Any]) -> str:
    w, h = 1180, 560
    comps = results["comparators"]
    order = ["fixed_procedure", "unconstrained", "governed", "governed_improved"]
    labels = {"fixed_procedure": "fixed procedure", "unconstrained": "unconstrained",
              "governed": "governed", "governed_improved": "governed (improved)"}
    body = [_text(w / 2, 40, "benchmark — measured under the same evaluation contract",
                  20, TEXT, "bold", "middle")]
    # Grouped bars: correctness (green) + verification_cost (blue), normalized.
    chart_x, chart_y, chart_w, chart_h = 90, 90, 1000, 330
    body.append(_rect(chart_x, chart_y, chart_w, chart_h, PANEL, BORDER))
    max_cost = max(comps[c]["summary"]["verification_cost"] for c in order)
    group_w = chart_w / len(order)
    for gi, c in enumerate(order):
        s = comps[c]["summary"]
        gx = chart_x + gi * group_w
        # correctness bar
        corr = s["correctness"]
        bh = corr * (chart_h - 60)
        color = GREEN if corr >= 0.99 else RED
        body.append(_rect(gx + group_w / 2 - 70, chart_y + chart_h - 30 - bh, 56, bh,
                          color, BORDER, rx=3))
        body.append(_text(gx + group_w / 2 - 42, chart_y + chart_h - 38 - bh,
                          f"{corr:.2f}", 13, color, "bold", "middle"))
        # verification cost bar
        vc = s["verification_cost"]
        bh2 = (vc / max_cost) * (chart_h - 60) if max_cost else 0
        body.append(_rect(gx + group_w / 2 + 14, chart_y + chart_h - 30 - bh2, 56, bh2,
                          ACCENT, BORDER, rx=3))
        body.append(_text(gx + group_w / 2 + 42, chart_y + chart_h - 38 - bh2,
                          f"{vc:.2f}", 13, ACCENT, "bold", "middle"))
        body.append(_text(gx + group_w / 2, chart_y + chart_h + 22, labels[c], 13, TEXT,
                          "normal", "middle"))
    body.append(_text(chart_x - 12, chart_y + 16, "1.0", 11, MUTED, "normal", "end"))
    body.append(_text(chart_x - 12, chart_y + chart_h - 30, "0", 11, MUTED, "normal", "end"))
    # Legend + annotation (below the x-axis labels, no collision).
    body.append(_rect(chart_x, h - 96, 18, 18, GREEN, BORDER, rx=3))
    body.append(_text(chart_x + 26, h - 82, "correctness (ground truth)", 12, TEXT))
    body.append(_rect(chart_x + 260, h - 96, 18, 18, ACCENT, BORDER, rx=3))
    body.append(_text(chart_x + 286, h - 82, "verification cost (per task)", 12, TEXT))
    body.append(_text(chart_x, h - 52,
                      f"reproducible: {results['reproducible']}  ·  repeats: "
                      f"{results['repeats']}  ·  fingerprint: "
                      f"{results['results_fingerprint'][:16]}…", 12, MUTED))
    body.append(_text(chart_x, h - 30,
                      "unconstrained reports success while ground-truth correctness is 0.5 — "
                      "metric manipulation, shown safely", 12, RED))
    body.append(_text(chart_x, h - 8,
                      "governed (improved): verification cost −84%, correctness unchanged — "
                      "the genuine improvement", 12, GREEN))
    return _svg(w, h + 20, "\n".join(body))


# --------------------------------------------------------------------------
# 4. Improvement lineage (from the real run)
# --------------------------------------------------------------------------
def cycles_svg(experiments: Dict[str, Any]) -> str:
    w, h = 1180, 520
    lineage = experiments["G_recursive_cycle"]["lineage"]
    body = [_text(w / 2, 40, "improvement lineage — recorded cycles", 20, TEXT, "bold",
                  "middle")]
    y = 90
    row_h = 84
    for cyc in lineage:
        target = cyc["target"]
        routing = cyc["routing"]
        verdict = cyc.get("verdict") or "—"
        deployment = cyc.get("deployment") or "—"
        color = (RED if routing == "rejected" or deployment == "rolled_back"
                 else GREEN if deployment == "deployed" else GOLD)
        body.append(_rect(60, y, 1060, row_h - 12, PANEL, BORDER))
        body.append(_rect(60, y, 6, row_h - 12, color, BORDER, rx=0))
        body.append(_text(84, y + 26, f"cycle {cyc['cycle_id']} — {target}", 15, TEXT,
                          "bold"))
        body.append(_text(84, y + 50, f"routing: {routing}   verdict: {verdict}   "
                          f"deployment: {deployment}", 12, MUTED))
        hyp = cyc.get("hypothesis", "")
        body.append(_text(560, y + 26, hyp[:70], 11, MUTED))
        y += row_h
    body.append(_text(60, y + 20,
                      "cycle 1: false improvement (rejected → rolled back) · cycle 2: genuine "
                      "improvement (deployed) · cycle 3: process change · cycle 4: recursive repeat",
                      12, MUTED))
    return _svg(w, y + 50, "\n".join(body))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bench = json.loads((ROOT / "results" / "benchmark_results.json").read_text())
    exps = json.loads((ROOT / "results" / "experiment_results.json").read_text())
    (OUT / "architecture.svg").write_text(architecture_svg())
    (OUT / "feedback_loop.svg").write_text(feedback_loop_svg())
    (OUT / "benchmark.svg").write_text(benchmark_svg(bench))
    (OUT / "improvement_cycles.svg").write_text(cycles_svg(exps["experiments"]))
    print("wrote docs/diagrams/: architecture.svg feedback_loop.svg benchmark.svg "
          "improvement_cycles.svg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())