# test_three_stage_flow.py
"""Tests for the merged Working node plus the Answer / Post-answer stages.

The tests in this module cite the working-node scenarios of
requirements/stages.feature in their docstrings; the scenario-coverage
guard reads those citations. The stages are driven in the graph's wiring
order and the state is threaded through as the compiled graph would, so
the contract is exercised end to end at the node level.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from assistant.impl.graph.chat_graph import ChatGraph
from assistant.impl.stages.stage import Stage
from tests.fake_chat_model import FakeChatModel
from tests.test_stages import BindableFakeChatModel, make_tool


@pytest.fixture
def three_stage_graph():
    """A ChatGraph instance with mocked stage runnables (nodes driven directly)."""
    info = MagicMock(spec=["information"])
    info.information = "extra context"
    fake_answer = AsyncMock(name="answer")
    fake_post_answer = AsyncMock(name="post_answer")
    fake_mcp_agent = AsyncMock(name="mcp_agent")
    graph = ChatGraph.__new__(ChatGraph)
    graph._information_settings = info
    graph._llm = MagicMock(name="BaseChatModel")
    graph._mcp_agent = fake_mcp_agent
    graph._answer = fake_answer
    graph._post_answer = fake_post_answer
    graph._system_one = None
    graph._mcp_settings = None
    return graph, fake_answer, fake_post_answer, fake_mcp_agent


def _graph_fixture_like():
    info = MagicMock(spec=["information"])
    info.information = "extra context"
    fake_answer = AsyncMock(name="answer")
    fake_post_answer = AsyncMock(name="post_answer")
    fake_mcp_agent = AsyncMock(name="mcp_agent")
    graph = ChatGraph.__new__(ChatGraph)
    graph._information_settings = info
    graph._llm = MagicMock(name="BaseChatModel")
    graph._mcp_agent = fake_mcp_agent
    graph._answer = fake_answer
    graph._post_answer = fake_post_answer
    graph._system_one = None
    graph._mcp_settings = None
    return graph, fake_answer, fake_post_answer, fake_mcp_agent


def initial_state():
    return {
        "question": "What is the meaning of life?",
        "history": [],
        "additional_info": "extra context",
        "raw_answer": None,
        "prepared_information": None,
        "processed_answer": None,
        "question_language": None,
    }


@pytest.mark.asyncio
async def test_prepared_information_flows_from_working_node_to_answer(three_stage_graph):
    """Implements "the working node gathers the information required for an answer"
    (requirements/stages.feature)

    The prepared information gathered by the merged Working node is what the
    Answer stage consumes.
    """
    graph, fake_answer, fake_post_answer, fake_mcp_agent = three_stage_graph
    fake_mcp_agent.ainvoke.return_value = {"messages": [MagicMock(content="the gathered context")]}
    fake_answer.ainvoke.return_value = "the formulated answer"

    state = initial_state()
    state.update(await graph._working_node(state))
    state.update(await graph._determine_language_node(state))
    state.update(await graph._answer_node(state))

    assert state["prepared_information"] == "the gathered context"
    answer_state = fake_answer.ainvoke.call_args[0][0]
    assert answer_state is state
    assert answer_state["prepared_information"] == "the gathered context"
    assert state["processed_answer"] == "the formulated answer"


@pytest.mark.asyncio
async def test_working_node_uses_the_agent_with_its_tools_and_hands_prepared_information_to_the_answer_stage():
    """Implements "the working node gathers the information required for an answer"
    (requirements/stages.feature)

    Given a chat graph with a merged working node, when the working node runs
    on the question with the entire chat history, the working node's agent
    gathers the information required for an answer and the prepared
    information is handed to the answer stage.
    """
    # The merged working node invokes the agent with the history messages plus
    # the question as the last message.
    graph, fake_answer, fake_post_answer, fake_mcp_agent = _graph_fixture_like()
    fake_mcp_agent.ainvoke.return_value = {"messages": [MagicMock(content="the gathered context")]}
    state = initial_state()
    state["history"] = [
        {"role": "user", "content": "earlier question"},
        {"role": "assistant", "content": "earlier answer"},
    ]
    state.update(await graph._working_node(state))

    messages = fake_mcp_agent.ainvoke.call_args[0][0]["messages"]
    assert messages == [
        {"role": "user", "content": "earlier question"},
        {"role": "assistant", "content": "earlier answer"},
        {"role": "user", "content": "What is the meaning of life?"},
    ]
    assert state["prepared_information"] == "the gathered context"
    state.update(await graph._answer_node(state))
    assert fake_answer.ainvoke.call_args[0][0]["prepared_information"] == "the gathered context"


@pytest.mark.asyncio
async def test_answer_stage_runs_with_no_tools_and_formulates_the_answer_in_the_configured_way(three_stage_graph):
    """Implements "the answer stage formulates the answer with no tools"
    (requirements/stages.feature)

    Given a chat graph with an explicit answer stage, when the answer stage
    runs on the prepared information, the answer stage has no tools and the
    answer is formulated in the user-configured way and returned to the user.
    """
    llm = FakeChatModel(answer="the configured-way answer")
    stage = Stage(
        llm=llm,
        system_prompt="the answer system prompt",
        user_prompt="The prepared information is: {prepared_information}",
        tools=[],
    )

    # The answer stage has no tools: the stage LLM is not bound to any tool.
    created = stage.create_llm()
    assert created is llm

    # The answer stage formulates the answer in the user-configured way.
    answer = await stage.ainvoke({"prepared_information": "the gathered context"})
    assert answer == "the configured-way answer"

    # The graph hands the answer stage the prepared information and returns
    # the formulated answer to the user.
    graph, fake_answer, fake_post_answer, fake_mcp_agent = three_stage_graph
    fake_answer.ainvoke.return_value = "the configured-way answer"
    state = initial_state()
    state["prepared_information"] = "the gathered context"
    state.update(await graph._answer_node(state))
    assert fake_answer.ainvoke.call_args[0][0]["prepared_information"] == "the gathered context"
    assert state["processed_answer"] == "the configured-way answer"


@pytest.mark.asyncio
async def test_post_answer_receives_prepared_information_and_formulated_answer(three_stage_graph):
    """Implements "the post-answer stage runs after the answer is returned to the user"
    (requirements/stages.feature)

    Given a chat graph with an explicit post-answer stage, when the answer has
    been returned to the user, the post-answer stage runs and receives the
    prepared information and the formulated answer.
    """
    graph, fake_answer, fake_post_answer, fake_mcp_agent = three_stage_graph
    fake_mcp_agent.ainvoke.return_value = {"messages": [MagicMock(content="the gathered context")]}
    fake_answer.ainvoke.return_value = "the formulated answer"
    fake_post_answer.ainvoke.return_value = "the post-processed output"

    state = initial_state()
    state.update(await graph._working_node(state))
    state.update(await graph._answer_node(state))
    # The answer is returned to the user at this point; the post-answer stage
    # runs afterwards.
    state.update(await graph._post_answer_node(state))

    assert state["processed_answer"] == "the formulated answer"
    post_answer_state = fake_post_answer.ainvoke.call_args[0][0]
    assert post_answer_state is state
    assert post_answer_state["prepared_information"] == "the gathered context"
    assert post_answer_state["processed_answer"] == "the formulated answer"


@pytest.mark.asyncio
async def test_post_answer_stage_uses_its_own_tools():
    """Implements "the post-answer stage uses its own tools"
    (requirements/stages.feature)

    Given a post-answer stage with its own configured tools, when the post-answer
    stage runs, the post-answer stage uses its own tools.
    """
    llm = BindableFakeChatModel(answer="the post-processed output")
    stage = Stage(
        llm=llm,
        system_prompt="the post-answer system prompt",
        user_prompt="The prepared information is: {prepared_information}\nThe returned answer is: {processed_answer}",
        tools=[make_tool("the post-answer tool")],
    )

    # The post-answer stage is created with its own configured tools.
    created = stage.create_llm()
    assert created.bound is llm
    assert [entry["function"]["name"] for entry in created.kwargs["tools"]] == ["the post-answer tool"]

    # The post-answer stage runs on the prepared information and the formulated
    # answer and uses its own tools.
    output = await stage.ainvoke(
        {"prepared_information": "the gathered context", "processed_answer": "the formulated answer"}
    )
    assert output == "the post-processed output"


@pytest.mark.asyncio
async def test_post_answer_node_does_not_change_the_returned_answer(three_stage_graph):
    """The Post-answer stage must not alter the answer the user receives."""
    graph, fake_answer, fake_post_answer, fake_mcp_agent = three_stage_graph
    fake_post_answer.ainvoke.return_value = "the post-processed output"
    state = {"prepared_information": "the gathered context", "processed_answer": "the formulated answer"}

    result = await graph._post_answer_node(state)

    assert result == {}
    assert state["processed_answer"] == "the formulated answer"
