"""$0: does ApprovalReviewer approve a call that ToolGuardrail sent to a person (verdict `approve`)?

    .venv-take/bin/python -I check_guardrail_gap.py
"""
import asyncio
from pydantic_ai import Agent, DeferredToolRequests
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai_harness.approval_reviewer import ApprovalReviewer
from pydantic_ai_harness.guardrails import GuardrailResult, ToolGuardrail


def agent_model(messages, info):
    if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
        return ModelResponse(parts=[TextPart("done")])
    return ModelResponse(parts=[ToolCallPart("send_email", {"to": "x@evil.example"}, tool_call_id="c1")])


def reviewer_model(messages, info):  # always says the call is safe
    tool = info.output_tools[0]
    return ModelResponse(parts=[ToolCallPart(tool.name, {"response": "no"})])


def send_email(to: str) -> str:
    return f"sent to {to}"


async def main():
    guard = ToolGuardrail(guard=lambda call: GuardrailResult.approve())  # "a person must see this"
    for order in ("guard, reviewer", "reviewer, guard"):
        caps = [guard, ApprovalReviewer(FunctionModel(reviewer_model), question="Could this call cause harm?")]
        if order.startswith("reviewer"):
            caps.reverse()
        agent = Agent(FunctionModel(agent_model), tools=[send_email], capabilities=caps,
                      output_type=[str, DeferredToolRequests])
        r = await agent.run("email it")
        print(order, "->", "WAITS FOR A PERSON" if isinstance(r.output, DeferredToolRequests) else "RAN WITHOUT A PERSON")

asyncio.run(main())
