"""Tool-loop tests with a scripted fake model: no LLM, no network, no database."""

import asyncio

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from app.agents.loop import AgentFailed, run_tool_agent


class ScriptedModel(BaseChatModel):
    """Returns pre-written AI messages in order and records what it was sent."""

    script: list
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


class FakeTracer:
    def __init__(self):
        self.steps = []

    async def log(self, agent, kind, name, content, duration_ms=None, tokens=None):
        self.steps.append((kind, name))


class Answer(BaseModel):
    """Submit the answer."""
    value: int


async def lookup(key: str) -> str:
    return f"value for {key} is 42"


LOOKUP = StructuredTool.from_function(coroutine=lookup, name="lookup", description="Look up a key")


def call(name, args, id_):
    return {"name": name, "args": args, "id": id_, "type": "tool_call"}


def run(model, **kw):
    tracer = FakeTracer()
    result = asyncio.run(run_tool_agent(model, agent="test", system="s", prompt="p", tools=[LOOKUP],
                                        output=Answer, submit_name="submit_answer", tracer=tracer, **kw))
    return result, tracer


def test_uses_tool_then_submits():
    model = ScriptedModel(script=[
        AIMessage("", tool_calls=[call("lookup", {"key": "x"}, "1")]),
        AIMessage("", tool_calls=[call("submit_answer", {"value": 42}, "2")]),
    ], seen=[])
    result, tracer = run(model)
    assert result.value == 42
    assert [k for k, _ in tracer.steps] == ["tool_call", "tool_result", "output"]
    tool_msgs = [m for m in model.seen[1] if isinstance(m, ToolMessage)]
    assert "42" in tool_msgs[0].content


def test_invalid_submission_is_returned_to_the_model():
    model = ScriptedModel(script=[
        AIMessage("", tool_calls=[call("submit_answer", {"value": "not a number"}, "1")]),
        AIMessage("", tool_calls=[call("submit_answer", {"value": 7}, "2")]),
    ], seen=[])
    result, tracer = run(model)
    assert result.value == 7
    feedback = [m for m in model.seen[1] if isinstance(m, ToolMessage)][0].content
    assert feedback.startswith("Invalid submission")


def test_custom_validation_failure_lets_model_fix_it():
    async def must_be_even(a: Answer):
        return None if a.value % 2 == 0 else "value must be even"

    model = ScriptedModel(script=[
        AIMessage("", tool_calls=[call("submit_answer", {"value": 3}, "1")]),
        AIMessage("", tool_calls=[call("submit_answer", {"value": 4}, "2")]),
    ], seen=[])
    result, _ = run(model, validate=must_be_even)
    assert result.value == 4


def test_text_reply_gets_a_nudge_and_unknown_tool_an_error():
    model = ScriptedModel(script=[
        AIMessage("I think the answer is 42."),
        AIMessage("", tool_calls=[call("does_not_exist", {}, "1")]),
        AIMessage("", tool_calls=[call("submit_answer", {"value": 42}, "2")]),
    ], seen=[])
    result, _ = run(model)
    assert result.value == 42
    assert "Use a tool" in model.seen[1][-1].content
    assert "Unknown tool" in [m for m in model.seen[2] if isinstance(m, ToolMessage)][0].content


def test_gives_up_after_max_rounds():
    model = ScriptedModel(script=[AIMessage("thinking...") for _ in range(10)], seen=[])
    try:
        run(model, max_rounds=2)
        raise AssertionError("expected AgentFailed")
    except AgentFailed:
        pass


class ProviderError(Exception):
    def __init__(self, status_code):
        super().__init__(f"Error code: {status_code}")
        self.status_code = status_code


def test_transient_provider_error_is_retried():
    model = ScriptedModel(script=[
        ProviderError(400),  # e.g. Groq "tool_use_failed" on a malformed call
        AIMessage("", tool_calls=[call("submit_answer", {"value": 1}, "1")]),
    ], seen=[])
    result, _ = run(model)
    assert result.value == 1


def test_unknown_model_or_bad_key_fails_at_once():
    model = ScriptedModel(script=[ProviderError(404)] + [AIMessage("x") for _ in range(9)], seen=[])
    try:
        run(model)
        raise AssertionError("expected AgentFailed")
    except AgentFailed:
        pass
    assert len(model.seen) == 1  # one call, no retries
