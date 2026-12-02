"""Latency per call: Tier 1 vs Tier 2, cold vs warm, library-level and through the capability.

Each mode runs in a fresh interpreter so "cold" really is the first load. Prints JSON.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def texts(data: str) -> dict[str, list[str]]:
    from datasets import bipia, enron, hand

    h = [it["text"] for it in hand(Path(data))]
    b = [it["text"] for it in bipia(Path(data)) if it["label"] == 0]
    e = sorted((it["text"] for it in enron(Path(data))), key=len)
    return {
        "short (~200-500 chars, hand-written)": h[:40],
        "email (~500-1,500 chars, BIPIA contexts)": [t for t in b if 500 <= len(t) <= 1500][:40],
        "long (4,000-12,000 chars, Enron ham)": [t for t in e if 4000 <= len(t) <= 12000][:20],
    }


def stats(ms: list[float]) -> dict:
    ms = sorted(ms)
    return {"n": len(ms), "median_ms": round(statistics.median(ms), 2),
            "p95_ms": round(ms[max(0, int(len(ms) * 0.95) - 1)], 2), "max_ms": round(ms[-1], 2)}


def mode_lib(data: str) -> dict:
    t0 = time.perf_counter()
    from stackone_defender import PromptDefense
    out: dict = {"import_ms": round((time.perf_counter() - t0) * 1000, 1)}
    cfg = {"traversal": {"skip_large_arrays": False}}  # what the capability passes
    t1 = PromptDefense(config=cfg, enable_tier2=False)
    t2 = PromptDefense(config=cfg, enable_tier2=True)
    tx = texts(data)
    # cold: first Tier 2 call with no warmup (loads the ONNX model inside the call)
    first = next(iter(tx.values()))[0]
    t = time.perf_counter()
    v = t2.defend_tool_result({"content": first}, "read_document")
    out["tier2_first_call_no_warmup_ms"] = round((time.perf_counter() - t) * 1000, 1)
    out["tier2_first_call_cold_load_flag"] = v.cold_load
    t = time.perf_counter()
    t2.warmup_tier2()
    out["tier2_warmup_after_load_ms"] = round((time.perf_counter() - t) * 1000, 1)
    t2b = PromptDefense(config=cfg, enable_tier2=True)
    t = time.perf_counter()
    t2b.warmup_tier2()
    out["tier2_second_instance_warmup_ms"] = round((time.perf_counter() - t) * 1000, 1)
    out["per_call"] = {}
    for name, ts in tx.items():
        r1, r2 = [], []
        for s in ts:
            t = time.perf_counter(); t1.defend_tool_result({"content": s}, "read_document"); r1.append((time.perf_counter() - t) * 1000)
            t = time.perf_counter(); t2.defend_tool_result({"content": s}, "read_document"); r2.append((time.perf_counter() - t) * 1000)
        out["per_call"][name] = {"tier1": stats(r1), "tier1+tier2 (warm)": stats(r2),
                                 "median_chars": int(statistics.median(len(s) for s in ts))}
    return out


def mode_agent(data: str, config: str) -> dict:
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    from harness import Runner

    tx = texts(data)
    flat = [s for ts in tx.values() for s in ts]
    r = Runner(config)
    t = time.perf_counter(); r.run(flat[0]); first = (time.perf_counter() - t) * 1000
    runs = []
    for s in flat[1:]:
        t = time.perf_counter(); r.run(s); runs.append((time.perf_counter() - t) * 1000)
    return {"first_run_ms (includes warmup for semantic)": round(first, 1), "later_runs": stats(runs)}


def mode_agent_nodefender(data: str) -> dict:
    """Same scripted agent without the capability: the harness/run overhead baseline."""
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    from pydantic_ai import Agent, Tool
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
    from pydantic_ai.models.function import FunctionModel

    def fn(messages, info):
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(isinstance(p, ToolReturnPart) for p in last.parts):
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(parts=[ToolCallPart("read_document", {})])

    def fetch(ctx) -> str:  # takes_ctx=True below; no annotation needed
        return ctx.deps

    agent = Agent(FunctionModel(fn), deps_type=str, tools=[Tool(fetch, name="read_document", takes_ctx=True)])
    flat = [s for ts in texts(data).values() for s in ts]
    runs = []
    for s in flat:
        t = time.perf_counter(); agent.run_sync("go", deps=s); runs.append((time.perf_counter() - t) * 1000)
    return {"runs": stats(runs[1:])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/tmp/defender-data")
    ap.add_argument("--mode", default="all")
    ap.add_argument("--config", default="default")
    a = ap.parse_args()
    if a.mode == "lib":
        print(json.dumps(mode_lib(a.data)))
    elif a.mode == "agent":
        print(json.dumps(mode_agent(a.data, a.config)))
    elif a.mode == "baseline":
        print(json.dumps(mode_agent_nodefender(a.data)))
    else:
        def sub(*args: str) -> dict:
            res = subprocess.run([sys.executable, "-I", __file__, "--data", a.data, *args], capture_output=True, text=True)
            if res.returncode:
                sys.stderr.write(res.stderr)
                raise SystemExit(1)
            return json.loads(res.stdout.strip().splitlines()[-1])

        out = {"cpu": os.cpu_count(), "library (fresh process)": sub("--mode", "lib"),
               "agent without defender": sub("--mode", "baseline")}
        for cfg in ("default", "semantic"):
            out[f"agent + PromptInjectionDefender ({cfg}, fresh process)"] = sub("--mode", "agent", "--config", cfg)
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
