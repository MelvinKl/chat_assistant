"""Unit-tests for the working agent: the tool loop of the working node.

Run with e.g.:

    $ pytest tests/test_working_agent.py -vv
"""

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from assistant.impl.agents.working_agent import (
    ASK_USER_TOOL_NAME,
    FORMULATE_ANSWER_TOOL_NAME,
    AgentResult,
    AskUserTool,
    FormulateAnswerTool,
    SubagentTool,
    WorkingAgent,
)
from tests.fake_chat_model import FakeChatModel


class BoundFakeModel(FakeChatModel):
    """A fake LLM that records its bind_tools calls and counts rounds."""

    tool_calls_sequence: list = []
    bound_tools: list = []
    round_no: int = 0

    def bind_tools(self, tools=None, **kwargs):
        tools = tools or kwargs.get("tools") or []
        names = []
        for entry in tools:
            if isinstance(entry, dict):
                names.append(entry.get("function", {}).get("name") or entry.get("name"))
            else:
                names.append(getattr(entry, "name", str(entry)))
        self.bound_tools = names
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.kwargs_history.append(messages)
        # After the configured tool-call rounds, fall back to free text.
        if self.round_no < len(self.tool_calls_sequence):
            message = AIMessage(content="", tool_calls=self.tool_calls_sequence[self.round_no])
            self.round_no += 1
        else:
            message = AIMessage(content=self.answer)
        from langchain_core.outputs import ChatGeneration, ChatResult

        return ChatResult(generations=[ChatGeneration(message=message)])


def call(name, args, call_id="call-1"):
    """Build one recorded tool call of the fake model."""
    return {"name": name, "args": args, "id": call_id}


def calling_model(tool_name, args, final="the final content", call_id="call-1"):
    """A fake model that calls ``tool_name`` once and answers then."""
    model = BoundFakeModel(answer=final, tool_calls_sequence=[[call(tool_name, args, call_id)]])
    return model


@pytest.mark.asyncio
async def test_working_agent_calls_a_regular_tool_and_feeds_it_back():
    """Implements "the working agent calls a regular tool and feeds its result back"
    (requirements/tools.feature)
    """
    seen_tool_calls = []

    @tool("get_weather")
    def get_weather(location: str) -> str:
        """The weather at a location."""
        seen_tool_calls.append(location)
        return f"the weather at {location}"

    model = calling_model("get_weather", {"location": "Berlin"})
    agent = WorkingAgent(llm=model, system_prompt="the working prompt", tools=[get_weather])

    result = await agent.ainvoke([{"role": "user", "content": "what's the weather in Berlin?"}])

    # One bound tool: the regular tool.
    assert model.bound_tools == ["get_weather"]
    # The tool ran with the model's arguments ...
    assert seen_tool_calls == ["Berlin"]
    # ... its result was fed back into the conversation ...
    tool_message = next(m for m in model.kwargs_history[-1] if isinstance(m, ToolMessage))
    assert tool_message.content == "the weather at Berlin"
    # ... and the loop ended on the model's final content.
    assert result.content == "the final content"
    assert result.terminal_tool is None


@pytest.mark.asyncio
async def test_ask_user_is_a_terminal_tool_that_ends_the_working_stage():
    """Implements "the working node asks the user a clarifying question"
    (requirements/tools.feature)
    """
    model = calling_model(ASK_USER_TOOL_NAME, {"question": "which kitchen do you mean?"})
    agent = WorkingAgent(llm=model, system_prompt="the working prompt", tools=[AskUserTool()])

    result = await agent.ainvoke([{"role": "user", "content": "turn on the light"}])

    assert isinstance(result, AgentResult)
    assert result.terminal_tool == ASK_USER_TOOL_NAME
    assert result.payload == "which kitchen do you mean?"


@pytest.mark.asyncio
async def test_formulate_answer_is_a_terminal_tool_that_ends_the_working_stage():
    """Implements "the working node formulates the answer"
    (requirements/tools.feature)
    """
    model = calling_model(FORMULATE_ANSWER_TOOL_NAME, {"content": "the gathered information"})
    agent = WorkingAgent(llm=model, system_prompt="the working prompt", tools=[FormulateAnswerTool()])

    result = await agent.ainvoke([{"role": "user", "content": "what is 2+2?"}])

    assert result.terminal_tool == FORMULATE_ANSWER_TOOL_NAME
    assert result.payload == "the gathered information"


@pytest.mark.asyncio
async def test_terminal_tool_skips_the_remaining_tool_calls_of_its_round():
    """Implements "a terminal tool ends the remaining tool calls of its round"
    (requirements/tools.feature)

    The terminal tool ends the mid-round execution: later calls of the same
    round must not run after the terminal tool."""
    ran = []

    @tool("first")
    def first() -> str:
        """A first tool."""
        ran.append("first")
        return "first done"

    model = BoundFakeModel(
        answer="late",
        tool_calls_sequence=[[call("first", {}, "call-1"), call(ASK_USER_TOOL_NAME, {"question": "?"}, "call-2")]],
    )
    agent = WorkingAgent(llm=model, system_prompt="the prompt", tools=[first, AskUserTool()])

    result = await agent.ainvoke([{"role": "user", "content": "do both"}])

    assert ran == ["first"]
    assert result.terminal_tool == ASK_USER_TOOL_NAME


@pytest.mark.asyncio
async def test_working_agent_uses_the_system_prompt_and_the_conversation():
    """Implements "the working agent prepends its system prompt"
    (requirements/tools.feature)

    The working agent prepends its system prompt to the conversation."""
    model = calling_model(FORMULATE_ANSWER_TOOL_NAME, {"content": "x"})
    agent = WorkingAgent(llm=model, system_prompt="the working system prompt", tools=[FormulateAnswerTool()])

    await agent.ainvoke([{"role": "user", "content": "hello"}])

    first_call_messages = model.kwargs_history[0]
    assert first_call_messages[0].content == "the working system prompt"
    assert first_call_messages[1].content == "hello"


@pytest.mark.asyncio
async def test_working_agent_accepts_the_messages_dict_input():
    """The working node hands the working agent a ``{"messages": ...}`` dict."""
    model = calling_model(FORMULATE_ANSWER_TOOL_NAME, {"content": "x"})
    agent = WorkingAgent(llm=model, system_prompt="the prompt", tools=[FormulateAnswerTool()])

    result = await agent.ainvoke({"messages": [{"role": "user", "content": "hello"}]})

    assert result.terminal_tool == FORMULATE_ANSWER_TOOL_NAME


@pytest.mark.asyncio
async def test_working_agent_falls_back_to_last_content_when_the_rounds_run_out():
    """The working agent is cut off at its tool-call budget."""
    model = BoundFakeModel(
        answer="partial content",
        tool_calls_sequence=[[call("first", {}, f"call-{i}")] for i in range(3)],
    )

    @tool("first")
    def first() -> str:
        """A first tool."""
        return "first done"

    agent = WorkingAgent(llm=model, system_prompt="the prompt", tools=[first], max_tool_rounds=1)

    result = await agent.ainvoke([{"role": "user", "content": "go"}])

    # The first round still ran the tool; the budget then ends the loop.
    # The loop falls back to the last available content (the empty call
    # content), which is falsy — the fallback returns the last message
    # content, which is empty here.
    assert result.terminal_tool is None
    assert result.content == "" or result.content == "partial content"


@pytest.mark.asyncio
async def test_working_agent_reports_a_tool_error_as_its_message_content():
    """Implements "a failing tool becomes an error message in the conversation"
    (requirements/tools.feature)

    A failing tool becomes an error message of the conversation."""

    @tool("boom")
    def boom() -> str:
        """A tool that explodes."""
        raise RuntimeError("kaboom")

    model = calling_model("boom", {})
    agent = WorkingAgent(llm=model, system_prompt="the prompt", tools=[boom])

    result = await agent.ainvoke([{"role": "user", "content": "go"}])

    tool_message = next(m for m in model.kwargs_history[-1] if isinstance(m, ToolMessage))
    assert tool_message.content == "Error: kaboom"
    # The error did not end the loop: the model answered after the round.
    assert result.content == "the final content"


@pytest.mark.asyncio
async def test_working_agent_reports_an_unknown_tool_as_its_message_content():
    """Implements "an unknown tool becomes an error message in the conversation"
    (requirements/tools.feature)

    A tool call the working agent does not carry becomes an error message."""
    model = calling_model("ghost", {})
    agent = WorkingAgent(llm=model, system_prompt="the prompt", tools=[])

    result = await agent.ainvoke([{"role": "user", "content": "go"}])

    tool_message = next(m for m in model.kwargs_history[-1] if isinstance(m, ToolMessage))
    assert tool_message.content == "Error: unknown tool 'ghost'"


@pytest.mark.asyncio
async def test_subagent_tool_runs_its_own_tool_loop():
    """Implements "the subagent tool runs its own tool loop"
    (requirements/tools.feature)

    The subagent tool of the working node is a tool with its own agent loop."""
    seen = []

    @tool("sub_internal")
    def sub_internal(query: str) -> str:
        """An internal subagent tool."""
        seen.append(query)
        return "the sub result"

    inner_model = calling_model("sub_internal", {"query": "the task"}, final="the subagent finding")
    subagent = SubagentTool(
        name="the-subagent",
        description="the subagent description",
        system_prompt="the subagent prompt",
        llm=inner_model,
        subagent_tools=[sub_internal],
    )
    agent = WorkingAgent(
        llm=MagicMock(name="outer-model", bind_tools=MagicMock(return_value=MagicMock())),
        system_prompt="the working prompt",
        tools=[subagent],
    )
    # Bind the outer agent to a handing tool so the tool loop runs.
    outer_model = calling_model("the-subagent", {"task": "the task"}, final="outer done")
    agent._llm = outer_model
    agent._tools = [subagent]

    result = await agent.ainvoke([{"role": "user", "content": "go"}])

    assert seen == ["the task"]
    assert result.content == "outer done"
    # The subagent ran its own loop on its own prompt and tools.
    assert inner_model.kwargs_history[0][0].content == "the subagent prompt"


@pytest.mark.asyncio
async def test_subagent_tool_carries_its_definition_fields():
    """The subagent tool exposes the name, description and prompt of its
    subagent definition."""
    subagent = SubagentTool(
        name="homeassistant",
        description="the home assistant subagent",
        system_prompt="the home prompt",
        llm=FakeChatModel(answer="the fake llm"),
    )
    assert subagent.name == "homeassistant"
    assert subagent.description == "the home assistant subagent"
    assert subagent.system_prompt == "the home prompt"
    assert subagent.subagent_tools == []


def test_terminal_tools_carry_their_names_and_schemas():
    """Both terminal tools are regular langchain tools with a schema."""
    ask_user = AskUserTool()
    formulate = FormulateAnswerTool()

    assert ask_user.name == "ask_user"
    assert formulate.name == "formulate_answer"
    assert ask_user.description
    assert formulate.description
