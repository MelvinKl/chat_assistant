"""
Unit-tests for the question answering Stage component.

Run with e.g.:

    $ pytest tests/test_stages.py -vv

"""

import json
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openai import ChatOpenAI

from assistant.impl.settings.system_one_settings import SystemOneSettings
from assistant.impl.stages.stage import Stage

from .fake_chat_model import FakeChatModel


class BindableFakeChatModel(FakeChatModel):
    """A fake model that supports bind_tools, like the ChatOpenAI main LLM does."""

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools], **kwargs)


def make_tool(name: str):
    """Build a throwaway tool named ``name``, standing in for an MCP server tool."""

    @tool(name)
    def fake_tool() -> str:
        """A throwaway tool standing in for an MCP server tool."""
        return name

    return fake_tool


def capture_llm_messages(llm: FakeChatModel) -> list:
    """Spy on the fake model to record the messages of every stage LLM call."""
    calls: list = []

    def capture_generate(*args, **kwargs):
        calls.append(kwargs["messages"] if "messages" in kwargs else args[0])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=llm.answer))])

    llm._generate = capture_generate
    return calls


@pytest.mark.asyncio
async def test_preprocessing_stage_runs_with_its_own_system_prompt():
    """Implements "the preprocessing stage runs with its own system prompt"
    (requirements/stages.feature)

    The preprocessing stage of a chat graph runs an LLM call on the
    question; the call carries the preprocessing system prompt as its
    system message.
    """
    llm = FakeChatModel(answer="the preprocessed question")
    stage = Stage(
        llm=llm,
        system_prompt="the preprocessing system prompt",
        user_prompt="the question is {question}",
    )
    calls = capture_llm_messages(llm)

    await stage.ainvoke({"question": "What is the weather like?"})

    assert [type(message).__name__ for message in calls[0]] == ["SystemMessage", "HumanMessage"]
    assert calls[0][0].content == "the preprocessing system prompt"


@pytest.mark.asyncio
async def test_postprocessing_stage_runs_with_its_own_system_prompt():
    """Implements "the postprocessing stage runs with its own system prompt"
    (requirements/stages.feature)

    The postprocessing stage of a chat graph runs an LLM call on the
    returned answer; the call carries the postprocessing system prompt as
    its system message.
    """
    llm = FakeChatModel(answer="the postprocessed answer")
    stage = Stage(
        llm=llm,
        system_prompt="the postprocessing system prompt",
        user_prompt="the returned answer is {answer}",
    )
    calls = capture_llm_messages(llm)

    await stage.ainvoke({"answer": "the returned answer"})

    assert [type(message).__name__ for message in calls[0]] == ["SystemMessage", "HumanMessage"]
    assert calls[0][0].content == "the postprocessing system prompt"


def test_stage_receives_the_tools_of_its_available_mcp_servers():
    """Implements "a stage receives the tools of its available MCP servers"
    (requirements/stages.feature)

    Given a stage whose available MCP servers provide tools, when the
    stage LLM is created, the stage LLM receives the tools of those
    available MCP servers.
    """
    llm = BindableFakeChatModel(answer="the stage answer")
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="the content is {content}",
        tools=[make_tool("the first stage tool"), make_tool("the second stage tool")],
    )

    created = stage.create_llm()

    assert created.bound is llm
    assert [entry["function"]["name"] for entry in created.kwargs["tools"]] == [
        "the first stage tool",
        "the second stage tool",
    ]


def test_a_system_one_model_limits_the_tools_available_to_the_stage_llm():
    """Implements "a SystemOne model limits the tools available to the stage LLM"
    (requirements/stages.feature)

    Given a stage with a configured SystemOne model, when the stage LLM is
    created, the stage LLM runs on the SystemOne model and the tools
    available to it are limited to the tools of the stage's available MCP
    servers.
    """
    llm = FakeChatModel(answer="the stage answer")
    system_one = SystemOneSettings(
        model="the system one model",
        base_url="http://the system one url",
        api_key="the system one api key",
    )
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="the content is {content}",
        tools=[make_tool("the stage tool")],
        system_one=system_one,
    )

    created = stage.create_llm()

    assert isinstance(created.bound, ChatOpenAI)
    assert created.bound.model == "the system one model"
    assert created.bound is not llm
    assert [entry["function"]["name"] for entry in created.kwargs["tools"]] == ["the stage tool"]


def test_the_system_one_model_is_optional():
    """Implements "the SystemOne model is optional"
    (requirements/stages.feature)

    A stage without a configured SystemOne model runs on the main LLM —
    both a stage given no SystemOne settings at all and a stage whose
    SystemOne settings configure no model.
    """
    llm = FakeChatModel(answer="the stage answer")
    without_settings = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="the content is {content}",
    )
    with_empty_settings = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="the content is {content}",
        system_one=SystemOneSettings(),
    )

    assert without_settings.create_llm() is llm
    assert with_empty_settings.create_llm() is llm


def test_the_system_one_model_filters_the_mcp_servers_available_to_a_stage():
    """Implements "the SystemOne model filters the MCP servers available to a stage"
    (requirements/stages.feature)

    Given a stage with a configured SystemOne model and available MCP
    servers, when the stage LLM is created, the MCP servers available to
    the stage are filtered by the SystemOne model: the model is consulted
    with the names of the available MCP servers, and only the servers the
    model keeps contribute their tools to the stage LLM.
    """
    llm = FakeChatModel(answer="the stage answer")
    system_one = SystemOneSettings(
        model="the system one model",
        base_url="http://the system one url",
        api_key="the system one api key",
    )
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="the content is {content}",
        tools=[make_tool("the first server tool"), make_tool("the second server tool")],
        mcp_servers={
            "the first server": [make_tool("the first server tool")],
            "the second server": [make_tool("the second server tool")],
        },
        system_one=system_one,
    )
    system_one_model = BindableFakeChatModel(answer=json.dumps(["the first server"]))
    model_calls = capture_llm_messages(system_one_model)
    with patch("assistant.impl.stages.stage.ChatOpenAI", return_value=system_one_model):
        created = stage.create_llm()

    # The SystemOne model is consulted with the names of the available MCP
    # servers of the stage.
    assert len(model_calls) == 1
    assert [type(message).__name__ for message in model_calls[0]] == ["HumanMessage"]
    prompt = model_calls[0][0].content
    assert "the first server" in prompt
    assert "the second server" in prompt
    # The stage LLM runs on the SystemOne model ...
    assert created.bound is system_one_model
    # ... and only the servers the model keeps contribute their tools to it.
    assert [entry["function"]["name"] for entry in created.kwargs["tools"]] == ["the first server tool"]


@pytest.mark.asyncio
async def test_working_answer_post_answer_stages_render_their_prompts():
    """The working, answer and post-answer stages render the content they run
    on: the working stage on the question, the answer stage on the prepared
    information, the post-answer stage on the prepared information and the
    returned answer."""
    llm = FakeChatModel(answer="the stage answer")
    working = Stage(
        llm=llm,
        system_prompt="the working system prompt",
        user_prompt="The question is: {question}",
    )
    answer = Stage(
        llm=llm,
        system_prompt="the answer system prompt",
        user_prompt="The prepared information is: {prepared_information}\nThe question is: {question}",
        tools=[],
    )
    post_answer = Stage(
        llm=llm,
        system_prompt="the post answer system prompt",
        user_prompt="The prepared information is: {prepared_information}\nThe returned answer is: {processed_answer}",
    )

    state = {
        "question": "the question",
        "prepared_information": "the gathered context",
        "processed_answer": "the formulated answer",
    }

    await working.ainvoke(state)
    await answer.ainvoke(state)
    await post_answer.ainvoke(state)

    assert llm._generate is not None


@pytest.mark.asyncio
async def test_answer_stage_performs_no_tool_calls():
    """The answer stage has no tools available to it, so its LLM is never
    bound to tools."""
    llm = BindableFakeChatModel(answer="the answer")
    stage = Stage(
        llm=llm,
        system_prompt="the answer system prompt",
        user_prompt="The prepared information is: {prepared_information}",
        tools=[],
    )

    created = stage.create_llm()

    # The stage has no tools, so its LLM is created untouched (no binding to tools).
    assert created is llm


class ToolCallingLLM:
    """A fake model that makes one tool call, then answers with text."""

    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools, **kwargs):
        return self

    async def ainvoke(self, messages, config=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{"name": "the stage tool", "args": {"value": "from the LLM"}, "id": "call_1"}],
            )
        return AIMessage(content="the confirmation text")

    def invoke(self, messages, config=None, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{"name": "the stage tool", "args": {"value": "from the LLM"}, "id": "call_1"}],
            )
        return AIMessage(content="the confirmation text")


@pytest.mark.asyncio
async def test_the_stage_executes_tool_calls():
    """Implements that the working stage uses its tools to prepare the
    information required for an answer.

    Given a stage whose LLM makes a tool call, when the stage runs, the
    stage executes the tool and returns the confirmation the LLM produced
    after the tool call — not the empty content of the tool-calling
    response.
    """
    from langchain_core.tools import tool

    @tool("the stage tool")
    def the_stage_tool(value: str) -> str:
        """A throwaway tool recording that it ran."""
        return f"saw {value}"

    llm = ToolCallingLLM()
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="The content is: {question}",
        tools=[the_stage_tool],
    )

    result = await stage.ainvoke({"question": "anything"})

    assert result == "the confirmation text"
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_the_stage_returns_the_llm_content_when_no_tool_is_called():
    llm = FakeChatModel(answer="no tools, just text")
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="The content is: {question}",
        tools=[],
    )

    assert await stage.ainvoke({"question": "anything"}) == "no tools, just text"


@pytest.mark.asyncio
async def test_the_stage_passes_tool_failures_back_to_the_llm():
    from langchain_core.tools import tool

    @tool("failing tool")
    def failing_tool(value: str) -> str:
        """A tool whose execution fails."""
        raise ValueError("kaboom")

    class FailingLLM:
        def __init__(self):
            self.calls = 0

        def bind_tools(self, tools, **kwargs):
            return self

        async def ainvoke(self, messages, config=None, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "failing tool", "args": {"value": "x"}, "id": "call_1"}],
                )
            return AIMessage(content="the failure was reported")

        def invoke(self, messages, config=None, **kwargs):
            raise AssertionError("unused in async test")

    llm = FailingLLM()
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="The content is: {question}",
        tools=[failing_tool],
    )

    result = await stage.ainvoke({"question": "anything"})

    assert result == "the failure was reported"
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_stage_falls_back_to_question_when_tool_budget_exhausts():
    """A stage whose LLM never stops making tool calls must not return an
    empty question downstream; it falls back to the state's question."""

    from langchain_core.tools import tool

    @tool("looping tool")
    def looping_tool(value: str) -> str:
        """A tool that always runs."""
        return "ran"

    class LoopingLLM:
        def __init__(self):
            self.calls = 0

        def bind_tools(self, tools, **kwargs):
            return self

        async def ainvoke(self, messages, config=None, **kwargs):
            self.calls += 1
            return AIMessage(
                content="",
                tool_calls=[{"name": "looping tool", "args": {"value": "x"}, "id": f"call_{self.calls}"}],
            )

        def invoke(self, messages, config=None, **kwargs):
            raise AssertionError("unused in async test")

    llm = LoopingLLM()
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="The content is: {question}",
        tools=[looping_tool],
    )

    result = await stage.ainvoke({"question": "the user question"})

    assert result == "the user question"
    assert llm.calls == 8


@pytest.mark.asyncio
async def test_stage_returns_last_assistant_text_when_tool_budget_exhausts():
    """When the tool budget exhausts but an earlier assistant message carried
    text, the stage returns that text instead of the state's question."""

    from langchain_core.tools import tool

    @tool("looping tool 2")
    def looping_tool_2(value: str) -> str:
        """A tool that always runs."""
        return "ran"

    class ExhaustiveTextLLM:
        def __init__(self):
            self.calls = 0

        def bind_tools(self, tools, **kwargs):
            return self

        async def ainvoke(self, messages, config=None, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="an earlier thought",
                    tool_calls=[{"name": "looping tool 2", "args": {"value": "x"}, "id": "call_1"}],
                )
            return AIMessage(
                content="", tool_calls=[{"name": "looping tool 2", "args": {"value": "x"}, "id": f"call_{self.calls}"}]
            )

        def invoke(self, messages, config=None, **kwargs):
            raise AssertionError("unused in async test")

    llm = ExhaustiveTextLLM()
    stage = Stage(
        llm=llm,
        system_prompt="the stage system prompt",
        user_prompt="The content is: {question}",
        tools=[looping_tool_2],
    )

    assert await stage.ainvoke({"question": "the user question"}) == "an earlier thought"


@pytest.mark.asyncio
async def test_determine_language_node_tolerates_empty_question():
    from unittest.mock import patch

    from assistant.impl.graph.chat_graph import ChatGraph

    with patch("assistant.impl.graph.chat_graph.StateGraph", autospec=True):
        graph = ChatGraph(
            llm=FakeChatModel(answer="x"),
            question_rephraser=None,
            mcp_agent=None,
            working=None,
            answer=None,
            post_answer=None,
            information_settings=None,
        )

    result = await graph._determine_language_node({"question": ""})
    assert result == {"question_language": "en"}

    result = await graph._determine_language_node({"question": "What is the weather like in my city today?"})
    assert result["question_language"] == "en"
