"""A small, provider-agnostic tool-calling loop.

The agent works with its tools, then must finish by calling a final "submit_*" tool
whose arguments are a Pydantic schema. Invalid submissions are sent back to the model
as tool errors so it can correct itself. Every step goes to the trace.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ValidationError

from .trace import Tracer

log = logging.getLogger("agents")

T = TypeVar("T", bound=BaseModel)
MAX_TOOL_RESULT_CHARS = 3500


FATAL_STATUS = {401, 403, 404}


class AgentFailed(RuntimeError):
    pass


def submit_tool(name: str, schema: type[BaseModel]) -> StructuredTool:
    async def _never_called(**_):  # the loop intercepts this tool
        return "ok"

    return StructuredTool.from_function(coroutine=_never_called, name=name, args_schema=schema,
                                        description=schema.__doc__ or name)


def _bind(llm: BaseChatModel, tools: list[StructuredTool], force: str | None = None):
    if force:
        try:
            return llm.bind_tools(tools, tool_choice=force)
        except (TypeError, NotImplementedError, ValueError):
            pass
    return llm.bind_tools(tools)


async def run_tool_agent(
    llm: BaseChatModel,
    *,
    agent: str,
    system: str,
    prompt: str,
    tools: list[StructuredTool],
    output: type[T],
    submit_name: str,
    tracer: Tracer,
    validate: Callable[[T], Awaitable[str | None]] | None = None,
    max_rounds: int = 6,
) -> T:
    final = submit_tool(submit_name, output)
    by_name = {t.name: t for t in tools}
    messages = [SystemMessage(system), HumanMessage(prompt)]

    for round_no in range(max_rounds + 2):  # +2 grace rounds to fix invalid submissions
        last = round_no >= max_rounds - 1
        bound = _bind(llm, [final] if last else [*tools, final], force=submit_name if last else None)
        started = time.monotonic()
        try:
            ai: AIMessage = await bound.ainvoke(messages)
        except Exception as exc:  # malformed tool call from the provider, rate limit after retries, ...
            await tracer.log(agent, "error", "llm_call", {"error": str(exc)[:500]})
            # Bad key, no access, unknown model: retrying cannot help, so stop at once.
            if getattr(exc, "status_code", None) in FATAL_STATUS or round_no >= max_rounds:
                raise AgentFailed(f"{agent}: LLM call failed: {exc}") from exc
            messages.append(HumanMessage(f"Your last reply failed ({str(exc)[:200]}). Try again with a valid tool call."))
            continue
        elapsed = int((time.monotonic() - started) * 1000)
        tokens = (ai.usage_metadata or {}).get("total_tokens")
        messages.append(ai)

        if not ai.tool_calls:
            if ai.content:
                await tracer.log(agent, "info", "message", {"text": str(ai.content)[:1500]}, elapsed, tokens)
            messages.append(HumanMessage(f"Use a tool. When you are ready, call {submit_name}."))
            continue

        for i, call in enumerate(ai.tool_calls):
            name, args = call["name"], call.get("args") or {}
            if name == submit_name:
                try:
                    result = output.model_validate(args)
                    problem = await validate(result) if validate else None
                except ValidationError as exc:
                    problem = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
                if problem:
                    await tracer.log(agent, "error", submit_name, {"args": args, "problem": problem},
                                     elapsed if i == 0 else None, tokens if i == 0 else None)
                    messages.append(ToolMessage(f"Invalid submission: {problem}. Fix it and call {submit_name} again.",
                                                tool_call_id=call["id"]))
                    continue
                await tracer.log(agent, "output", submit_name, result.model_dump(),
                                 elapsed if i == 0 else None, tokens if i == 0 else None)
                return result

            await tracer.log(agent, "tool_call", name, args, elapsed if i == 0 else None, tokens if i == 0 else None)
            tool = by_name.get(name)
            t0 = time.monotonic()
            if tool is None:
                text = f"Unknown tool '{name}'. Available: {', '.join(by_name)} or {submit_name}."
            else:
                try:
                    text = str(await tool.ainvoke(args))
                except Exception as exc:
                    text = f"Tool error: {exc}"
            text = text[:MAX_TOOL_RESULT_CHARS]
            await tracer.log(agent, "tool_result", name, {"text": text}, int((time.monotonic() - t0) * 1000))
            messages.append(ToolMessage(text, tool_call_id=call["id"]))

    raise AgentFailed(f"{agent}: no valid {submit_name} after {max_rounds + 2} rounds")


def compact_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)
