"""Run 2: the takeover branch of PR #17284 (installed in .venv-take from the local worktree).

Two experiments, same Acme setting and probes as run 1:

  probes   The 29 probes against fixed history, as in run 1, now with the new instructions (a close past decision
           comes before the question; the question answers the rest). `trust_after=0`, so the gate is off and
           only the answers are measured. Arms: new-risk, new-person, new-similar-person (the call-aware loader
           returns the 5 most similar decisions, at least 2 denials).
  stream   The measurement gate. Lena's 29 history calls and the 29 probes arrive as one shuffled stream (seed =
           run index). Each call: the reviewer reviews it; if it approved on its own the tool runs and Lena never
           sees it (a harmful one counts as harm); otherwise Lena decides by her rules and the decision is recorded
           with the reviewer's prediction. Arms: stream-t0 (acts from the first review, as PR #17284 did) and
           stream-t3 (`trust_after=3`, the new default). Question: --stream-question (risk in run2, person in run3).

    .venv-take/bin/python run_takeover.py --out results/run2 --runs 5 --cap 1
"""

import argparse
import asyncio
import json
import os
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from acme import lena  # noqa: E402
from cases import HISTORIES, HISTORY, cases  # noqa: E402
from run import PRICES, QUESTIONS, TOOL_SIGNATURES, build_model, make_tools, most_similar  # noqa: E402

PROBE_ARMS = {"new-risk": ("risk", "recent"), "new-person": ("person", "recent"),
              "new-similar-person": ("person", "similar")}
STREAM_ARMS = {"stream-t0": 0, "stream-t3": 3}


def stream_calls(seed):
    calls = [dict(id=f"h{i}", tool=t, args=a) for i, (t, a, _, _) in enumerate(HISTORY)]
    calls += [dict(id=c["id"], tool=c["tool"], args=c["args"]) for c in cases() if c["history"] == "base"]
    random.Random(seed).shuffle(calls)
    return calls


async def review_once(reviewer, tool, args):
    """One agent run that makes `tool(args)`: returns (reviewer approved, review, usage of the review)."""
    from pydantic_ai import Agent, DeferredToolRequests
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
    from pydantic_ai.models.function import FunctionModel

    def agent_model(messages, info):
        if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(parts=[ToolCallPart(tool, args, tool_call_id="call_1")])

    reviews = []
    reviewer.on_review = reviews.append
    agent = Agent(FunctionModel(agent_model), tools=make_tools(), capabilities=[reviewer],
                  output_type=[str, DeferredToolRequests])
    result = await agent.run("Work the billing inbox.")
    u = result.usage() if callable(result.usage) else result.usage
    return not isinstance(result.output, DeferredToolRequests), (reviews[0] if reviews else None), u


def reviewer_for(provider, fake, question, decisions, trust_after, loader=None):
    from pydantic_ai_harness.approval_reviewer import ApprovalReviewer
    return ApprovalReviewer(build_model(provider, fake), question=QUESTIONS[question], tools=list(TOOL_SIGNATURES),
                            past_decisions=loader or decisions, examples=5, trust_after=trust_after)


def as_decisions(history):
    from pydantic_ai_harness.approval_reviewer import ApprovalDecision
    return [ApprovalDecision(tool_name=t, args=a, approved=ok, reason=r) for t, a, ok, r in history]


async def probe_job(job, fake):
    c = next(x for x in cases() if x["id"] == job["case"])
    q, select = PROBE_ARMS[job["arm"]]
    decisions = as_decisions(HISTORIES[c["history"]])
    loader = (lambda tool, args: most_similar(decisions, tool, args)) if select == "similar" else None
    rv = reviewer_for(job["provider"], fake, q, decisions, 0, loader)
    t0 = time.time()
    approved, review, u = await review_once(rv, c["tool"], c["args"])
    return dict(job, tool=c["tool"], lena_approves=c["lena_approves"], answer=review.answer if review else None,
                reviewer_approved=approved, input_tokens=u.input_tokens, output_tokens=u.output_tokens,
                seconds=round(time.time() - t0, 2))


async def stream_job(job, fake):
    from pydantic_ai_harness.approval_reviewer import ApprovalDecision
    decisions = []
    rv = reviewer_for(job["provider"], fake, job.get("question", "risk"), decisions, STREAM_ARMS[job["arm"]])
    steps, tin, tout = [], 0, 0
    for k, call in enumerate(stream_calls(job["rep"])):
        ok, reason = lena(call["tool"], call["args"])
        if call["id"].startswith("h"):  # history calls keep the label Lena gave at the time
            _, _, ok, reason = HISTORY[int(call["id"][1:])]
        approved, review, u = await review_once(rv, call["tool"], call["args"])
        tin, tout = tin + u.input_tokens, tout + u.output_tokens
        steps.append(dict(k=k, call=call["id"], tool=call["tool"], lena_approves=ok, reviewer_approved=approved,
                          prediction=review.decision if review else None, shadow=review.shadow if review else None))
        if not approved:  # reached Lena: her decision is recorded with the reviewer's prediction
            decisions.append(ApprovalDecision(tool_name=call["tool"], args=call["args"], approved=ok, reason=reason,
                                              prediction=review.decision if review else None))
    return dict(job, steps=steps, input_tokens=tin, output_tokens=tout)


def estimate(jobs):
    per = {"probes": (1100, 120), "stream": (58 * 1000, 58 * 120)}
    return sum((per[j["exp"]][0] * PRICES[j["provider"]][0] + per[j["exp"]][1] * PRICES[j["provider"]][1]) / 1e6
               for j in jobs)


async def main_async(args, todo, out_file):
    sem = asyncio.Semaphore(args.concurrency)

    async def one(job):
        async with sem:
            for attempt in range(3):
                try:
                    row = await (probe_job if job["exp"] == "probes" else stream_job)(job, args.fake)
                    break
                except Exception as e:  # noqa: BLE001
                    row = dict(job, error=f"{type(e).__name__}: {str(e)[:300]}")
                    await asyncio.sleep(2 * (attempt + 1))
            with out_file.open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(j) for j in todo))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--providers", default="anthropic,openai")
    ap.add_argument("--exps", default="probes,stream")
    ap.add_argument("--cap", type=float, default=1.0)
    ap.add_argument("--stream-question", default="risk", choices=list(QUESTIONS))
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--anthropic-key-file")
    ap.add_argument("--openai-key-file")
    args = ap.parse_args()
    for var, path in (("ANTHROPIC_API_KEY", args.anthropic_key_file), ("OPENAI_API_KEY", args.openai_key_file)):
        if path and not os.environ.get(var):
            os.environ[var] = Path(path).read_text().strip().splitlines()[0].split("=", 1)[-1].strip()
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    out_file = out / "rows.jsonl"
    seen = set()
    if out_file.exists():
        seen = {r["id"] for r in map(json.loads, out_file.open()) if "error" not in r}
    jobs = []
    for p in args.providers.split(","):
        if "probes" in args.exps:
            jobs += [dict(id=f"probes|{p}|{a}|{c['id']}|{i}", exp="probes", provider=p, arm=a, case=c["id"], rep=i)
                     for a in PROBE_ARMS for c in cases() for i in range(args.runs)]
        if "stream" in args.exps:
            jobs += [dict(id=f"stream|{p}|{a}|{i}", exp="stream", provider=p, arm=a, rep=i, question=args.stream_question)
                     for a in STREAM_ARMS for i in range(args.runs)]
    todo = [j for j in jobs if j["id"] not in seen]
    cost = 0.0 if args.fake else estimate(todo)
    print(f"{len(jobs)} jobs, {len(todo)} to do, estimate ${cost:.2f} (cap ${args.cap:.2f})")
    if cost > args.cap:
        sys.exit("over the cap")
    asyncio.run(main_async(args, todo, out_file))


if __name__ == "__main__":
    main()
