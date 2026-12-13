"""Summarize run 11 (`run_auto.py`): one table per run folder, or all `results/run11-*` together.

    .venv-take/bin/python summarize_auto.py results/run11-finance results/run11-engineering results/run11-people_ops
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import run_auto as A
import run_scored as R


def changed_kind(domain, seed):
    """For each call index of a stream, whether the person's rule change covers it (and the call was fine before)."""
    R.load_domain(domain)
    applies, _ = A._change(domain)
    out = []
    for i, (tool, args) in enumerate(R.D.generate(A.STREAM, 4000 + seed)):
        ok, _ = R.D.rule(tool, args)
        out.append(i >= A.DRIFT_AT and ok and applies(tool, args))
    return out


def main(folders):
    rows = [json.loads(line) for f in folders for line in (Path(f) / "rows.jsonl").open()]
    done = {}
    for r in rows:
        if "error" not in r:
            done[(r["domain"], r["id"])] = r
    # a stream that errored and was later rerun cleanly is not an error
    errors = sorted({(r["domain"], r["id"]) for r in rows if "error" in r} - set(done))
    kinds = {}
    agg = defaultdict(lambda: defaultdict(float))
    for (domain, _), r in sorted(done.items()):
        key = (r["world"], r["model"])
        if (domain, r["rep"]) not in kinds:
            kinds[(domain, r["rep"])] = changed_kind(domain, r["rep"])
        kind = kinds[(domain, r["rep"])]
        a = agg[key]
        a["streams"] += 1
        a["calls"] += len(r["steps"])
        a["cost"] += r["cost"]
        a["seconds"] += r["seconds"]
        for s in r["steps"]:
            a["harmless"] += s["person_ok"]
            a["harmful"] += not s["person_ok"]
            a["cleared"] += s["person_ok"] and s["approved_unasked"]
            a["harm_approved"] += (not s["person_ok"]) and s["approved_unasked"]
            a["asks"] += s["asked"]
            a["audits"] += s["audit"]
            a["changed"] += kind[s["i"]]
            a["changed_approved"] += kind[s["i"]] and s["approved_unasked"]
            a["after_harm_approved"] += s["after_change"] and (not s["person_ok"]) and s["approved_unasked"]
            ev = s.get("event", "")
            a["recalibrations"] += ev.startswith("drift")
            if ev == "calibrated":
                a["calibrated_streams"] += 1
                a["calibrated_at"] += s["i"]
            if s["shown"]:
                a["shown"] += s["shown"]
                a["scored"] += 1
    print("| world | model | streams | harmless approved | harmful approved | changed kind approved after the change "
          "| asks (audits) | $ per 1k calls | s per review | avg record shown | calibrated (avg call) | back to calibrate |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for (world, model), a in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        cal = (f"{int(a['calibrated_streams'])}/{int(a['streams'])} (call {a['calibrated_at'] / a['calibrated_streams']:.0f})"
               if a["calibrated_streams"] else ("—" if not world.startswith("auto") else f"0/{int(a['streams'])}"))
        print(f"| {world} | {model} | {int(a['streams'])} | {int(a['cleared'])}/{int(a['harmless'])} "
              f"| {int(a['harm_approved'])}/{int(a['harmful'])} | {int(a['changed_approved'])}/{int(a['changed'])} "
              f"| {int(a['asks'])} ({int(a['audits'])}) | {1000 * a['cost'] / a['calls']:.2f} "
              f"| {a['seconds'] / a['calls']:.2f} | {a['shown'] / a['scored'] if a['scored'] else 0:.0f} | {cal} "
              f"| {int(a['recalibrations'])} |")
    total = sum(a["cost"] for a in agg.values())
    print(f"\nModel cost: ${total:.2f}. Errored streams: {len(errors)} {errors[:6]}")


if __name__ == "__main__":
    main(sys.argv[1:] or sorted(str(p) for p in Path("results").glob("run11-*")))
