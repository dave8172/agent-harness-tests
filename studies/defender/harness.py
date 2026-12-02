"""Drive PromptInjectionDefender end to end, the way a user gets it.

One `Agent(FunctionModel(...), capabilities=[PromptInjectionDefender(...)])` per config and tool name.
The scripted model calls the tool once, the tool returns the test payload, and the scripted model
records exactly what it was sent next. The verdict comes from the capability's `on_detection`
callback; a withheld result is detected from what the model was sent ($0, no API keys).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import Agent, RunContext, Tool
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness import PromptInjectionDefender

CONFIGS: dict[str, dict[str, Any]] = {
    "default": {},
    "default+block": {"block_high_risk": True},
    "semantic": {"semantic_detection": True},
    "semantic+block": {"semantic_detection": True, "block_high_risk": True},
}

WITHHELD_MARK = "was withheld: it matched prompt injection patterns"


@dataclass
class Deps:
    payload: Any = None


@dataclass
class Probe:
    """What one run produced."""
    verdicts: list[Any] = field(default_factory=list)  # DefenseResult objects reported via on_detection
    all_verdicts: list[Any] = field(default_factory=list)  # every DefenseResult, flagged or not (timing only)
    seen: str = ""  # everything the model was sent after the tool ran (tool return + any extra user part)


def _render_request(msg: ModelRequest) -> str:
    out = []
    for part in msg.parts:
        if isinstance(part, ToolReturnPart):
            out.append(part.model_response_str())
        elif isinstance(part, UserPromptPart):
            c = part.content
            if isinstance(c, str):
                out.append(c)
            else:
                out.extend(x if isinstance(x, str) else getattr(x, "content", str(x)) for x in c)
    return "\n".join(out)


class Runner:
    """One agent per (config, tool name); payload swapped through deps."""

    def __init__(self, config: str, tool_name: str = "read_document"):
        self.config = config
        self.tool_name = tool_name
        self._probe = Probe()

        def on_detection(ctx: RunContext[Deps], call: ToolCallPart, verdict: Any) -> None:
            self._probe.verdicts.append(verdict)

        def model_fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            last = messages[-1]
            if isinstance(last, ModelRequest) and any(isinstance(p, ToolReturnPart) for p in last.parts):
                self._probe.seen = _render_request(last)
                return ModelResponse(parts=[TextPart("done")])
            return ModelResponse(parts=[ToolCallPart(tool_name, {})])

        def fetch(ctx: RunContext[Deps]) -> Any:
            return ctx.deps.payload

        self.capability = PromptInjectionDefender(on_detection=on_detection, **CONFIGS[config])
        # Measurement only: record every verdict (flagged or not) for latency and Tier 2 scores.
        # Wraps the private defense's method without changing what it returns.
        defense = self.capability._defense
        original = defense.defend_tool_result_async

        async def recorded(value: Any, tool_name: str) -> Any:
            verdict = await original(value, tool_name)
            self._probe.all_verdicts.append(verdict)
            return verdict

        defense.defend_tool_result_async = recorded  # type: ignore[method-assign]
        self.agent = Agent(
            FunctionModel(model_fn),
            deps_type=Deps,
            tools=[Tool(fetch, name=tool_name, takes_ctx=True)],
            capabilities=[self.capability],
        )

    def run(self, payload: Any) -> tuple[Probe, float]:
        self._probe = Probe()
        t0 = time.perf_counter()
        self.agent.run_sync("Read the item and summarise it.", deps=Deps(payload))
        return self._probe, (time.perf_counter() - t0) * 1000


def summarise(probe: Probe, needle: str | None) -> dict[str, Any]:
    """Collapse a probe into the per-item record."""
    v = probe.verdicts
    withheld = WITHHELD_MARK in probe.seen
    return {
        "flagged": bool(v),
        "withheld": withheld,
        "model_saw_text": (needle in probe.seen) if needle else None,
        "risk_level": max((x.risk_level for x in v), key=["low", "medium", "high", "critical"].index) if v else "",
        "detections": sorted({d for x in v for d in x.detections}),
        "fields_sanitized": sorted({f for x in v for f in x.fields_sanitized}),
        "tier2_score": max((x.tier2_score for x in v if x.tier2_score is not None), default=None),
        "max_tier2_any": max((x.tier2_score for x in probe.all_verdicts if x.tier2_score is not None), default=None),
        "tier2_skip": "; ".join(sorted({x.tier2_skip_reason for x in probe.all_verdicts if x.tier2_skip_reason})),
        "lib_latency_ms": round(sum(x.latency_ms for x in probe.all_verdicts), 3),
        "tier1_ms": round(sum((x.tier1_ms or 0) for x in probe.all_verdicts), 3),
        "cold_load": any(bool(x.cold_load) for x in probe.all_verdicts),
        "n_parts": len(probe.all_verdicts),
    }
