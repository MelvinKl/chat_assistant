# test_chat_graph.py
"""Unittests for chat_graph.py"""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langgraph.graph import END, START

from assistant.impl.graph.chat_graph import ChatGraph, GraphNodeNames


########################################################################################
# Shared test fixtures and Mocks
########################################################################################
@pytest.fixture
def fake_llm():
    return MagicMock(name="BaseChatModel")


@pytest.fixture
def fake_mcp_agent() -> AsyncMock:
    """The merged working node awaits this."""
    return AsyncMock(name="mcp_agent")


@pytest.fixture
def fake_answer() -> AsyncMock:
    """Async version so `ainvoke` works in the answer node."""
    return AsyncMock(name="answer")


@pytest.fixture
def fake_post_answer() -> AsyncMock:
    """Async version so `ainvoke` works in the post-answer node."""
    return AsyncMock(name="post_answer")


@pytest.fixture
def fake_info_settings() -> MagicMock:
    """Mock `InformationSettings`."""
    ms = MagicMock(spec=["information"])
    ms.information = "extra context"
    return ms


@pytest.fixture
def fake_system_one_settings() -> MagicMock:
    """Mock `SystemOneSettings` with a configured model."""
    settings = MagicMock(spec=["model", "base_url", "api_key"])
    settings.model = "the system one model"
    settings.base_url = "http://the system one url"
    settings.api_key = "the system one api key"
    return settings


@pytest.fixture
def fake_mcp_settings() -> MagicMock:
    """Mock `MCPSettings` with the available MCP servers."""
    first_server = MagicMock(spec=["name"])
    first_server.name = "the first mcp server"
    second_server = MagicMock(spec=["name"])
    second_server.name = "the second mcp server"
    settings = MagicMock(spec=["servers"])
    settings.servers = [first_server, second_server]
    return settings


@pytest.fixture
def chat_graph(
    fake_llm,
    fake_mcp_agent,
    fake_answer,
    fake_post_answer,
    fake_info_settings,
) -> ChatGraph:
    """Instance assembled with mocked dependencies."""
    with patch("assistant.impl.graph.chat_graph.StateGraph", autospec=True):
        cg = ChatGraph(
            llm=fake_llm,
            mcp_agent=fake_mcp_agent,
            answer=fake_answer,
            post_answer=fake_post_answer,
            information_settings=fake_info_settings,
        )
        # Patch the compiled graph to async invoke safely.
        cg._graph = AsyncMock()
        return cg


@pytest.fixture
def chat_graph_with_system_one(
    fake_llm,
    fake_mcp_agent,
    fake_answer,
    fake_post_answer,
    fake_info_settings,
    fake_system_one_settings,
    fake_mcp_settings,
) -> ChatGraph:
    """The `chat_graph` fixture with a configured SystemOne model and the
    available MCP servers, so the invocation runs the reachability
    determination."""
    with patch("assistant.impl.graph.chat_graph.StateGraph", autospec=True):
        cg = ChatGraph(
            llm=fake_llm,
            mcp_agent=fake_mcp_agent,
            answer=fake_answer,
            post_answer=fake_post_answer,
            information_settings=fake_info_settings,
            system_one=fake_system_one_settings,
            mcp_settings=fake_mcp_settings,
        )
        # Patch the compiled graph to async invoke safely.
        cg._graph = AsyncMock()
        return cg


@pytest.fixture
def reachable_system_one() -> MagicMock:
    """The SystemOne model answering that the user's goal is reachable."""
    model = MagicMock(name="system_one_model")
    model.ainvoke = AsyncMock(return_value=MagicMock(content="reachable"))
    with patch("assistant.impl.graph.chat_graph.ChatOpenAI", return_value=model):
        yield model


@pytest.fixture
def unreachable_system_one() -> MagicMock:
    """The SystemOne model answering that the user's goal is unreachable."""
    model = MagicMock(name="system_one_model")
    model.ainvoke = AsyncMock(return_value=MagicMock(content="unreachable"))
    with patch("assistant.impl.graph.chat_graph.ChatOpenAI", return_value=model):
        yield model


@pytest.fixture
def wired_chat_graph(
    fake_llm,
    fake_mcp_agent,
    fake_answer,
    fake_post_answer,
    fake_info_settings,
) -> ChatGraph:
    """Instance with the real StateGraph, so the compiled graph's edges and
    image export are read without mocks in the way."""
    return ChatGraph(
        llm=fake_llm,
        mcp_agent=fake_mcp_agent,
        answer=fake_answer,
        post_answer=fake_post_answer,
        information_settings=fake_info_settings,
    )


########################################################################################
# Tests – top-level
########################################################################################
class TestGraphNodeNames:
    def test_enum_values(self):
        """Implements "the graph contains the four processing nodes"
        (requirements/chat-graph.feature)
        """
        assert GraphNodeNames.WORKING == "working"
        assert GraphNodeNames.DETERMINE_LANGUAGE == "determine_language"
        assert GraphNodeNames.ANSWER == "answer"
        assert GraphNodeNames.POST_ANSWER == "post_answer"


class TestChatGraph:
    # ------------------------------------------------------------------ #
    # async ainvoke() workflow                                             #
    # ------------------------------------------------------------------ #
    @pytest.mark.asyncio
    async def test_ainvoke_returns_empty_string_for_empty_input(self, chat_graph):
        """Implements "an empty request yields the no question answer"
        (requirements/chat-graph.feature)
        """
        result = await chat_graph.ainvoke([])
        assert result == "No question has been found."

    @pytest.mark.asyncio
    async def test_ainvoke_happy_path(self, chat_graph):
        """Implements "the invocation result is the processed answer"
        (requirements/chat-graph.feature)
        Implements "earlier messages become history entries"
        (requirements/chat-graph.feature)
        """
        chat_graph._graph.ainvoke.return_value = {"processed_answer": "42"}
        messages = [("user", "hello"), ("bot", "hi"), ("user", "meaning of life?")]
        with patch("assistant.impl.graph.chat_graph.GraphState", create=True) as fake_gs:
            fake_gs.create = MagicMock()
            result = await chat_graph.ainvoke(messages)
        fake_gs.create.assert_called_once_with(
            history=[
                {"role": "user", "content": "hello"},
                {"role": "bot", "content": "hi"},
            ],
            question="meaning of life?",
            additional_info="extra context",
        )

        assert result == "42"
        chat_graph._graph.ainvoke.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_ainvoke_produces_correct_state(
        self,
        chat_graph,
    ):
        """Verify GraphState.create is called with the expected parts.

        Implements "the last message is used as the question"
        (requirements/chat-graph.feature)
        Implements "the initial state carries the additional information"
        (requirements/chat-graph.feature)
        """
        with patch("assistant.impl.graph.chat_graph.GraphState", create=True) as fake_gs:
            fake_gs.create = MagicMock()
            chat_graph._graph.ainvoke.return_value = {"processed_answer": "ok"}
            await chat_graph.ainvoke([("user", "q")])
            fake_gs.create.assert_called_once_with(history=[], question="q", additional_info="extra context")

    @pytest.mark.asyncio
    async def test_the_system_one_model_determines_if_the_users_goal_can_be_reached(
        self,
        chat_graph_with_system_one,
        reachable_system_one,
    ):
        """Implements "the SystemOne model determines if the users goal can be reached"
        (requirements/chat-graph.feature)

        Given a chat graph with a configured SystemOne model, when the graph
        is invoked with a user question, the SystemOne model determines if
        the user's goal can be reached at all with the available MCP
        servers: the model is consulted with the question and the names of
        the available MCP servers before any node of the compiled graph
        runs, and a reachable determination lets the invocation run the
        graph.
        """
        chat_graph_with_system_one._graph.ainvoke.return_value = {"processed_answer": "the processed answer"}

        result = await chat_graph_with_system_one.ainvoke([("user", "how do I deploy the assistant?")])

        # The SystemOne model is consulted for the reachability determination.
        reachable_system_one.ainvoke.assert_awaited_once()
        prompt = reachable_system_one.ainvoke.await_args.args[0]
        assert "how do I deploy the assistant?" in prompt
        assert "the first mcp server" in prompt
        assert "the second mcp server" in prompt
        # The goal is reachable, so the invocation runs the compiled graph.
        chat_graph_with_system_one._graph.ainvoke.assert_awaited_once()
        assert result == "the processed answer"

    @pytest.mark.asyncio
    async def test_an_unreachable_goal_skips_the_stages_up_to_the_answer_generation(
        self,
        chat_graph_with_system_one,
        unreachable_system_one,
    ):
        """Implements "an unreachable goal skips the stages up to the answer generation"
        (requirements/chat-graph.feature)

        Given a chat graph with a configured SystemOne model and a user
        question whose goal cannot be reached with the available MCP
        servers, when the graph is invoked with the question, the stages up
        to the answer generation do not run (no stage LLM call on the
        question, the compiled graph is not run) and the returned answer
        informs the user that no MCP servers are currently available to
        help.
        """
        result = await chat_graph_with_system_one.ainvoke([("user", "how do I deploy the assistant?")])

        # The determination runs ...
        unreachable_system_one.ainvoke.assert_awaited_once()
        # ... and concludes the goal is unreachable: the stages up to the
        # answer generation do not run and neither does the compiled graph.
        chat_graph_with_system_one._mcp_agent.ainvoke.assert_not_awaited()
        chat_graph_with_system_one._post_answer.ainvoke.assert_not_awaited()
        chat_graph_with_system_one._graph.ainvoke.assert_not_awaited()
        # The returned answer informs the user that no MCP servers are
        # currently available to help.
        assert result == "No MCP servers are currently available to help."

    # ------------------------------------------------------------------ #
    # Node level unit tests                                              #
    # ------------------------------------------------------------------ #
    @pytest.mark.asyncio
    async def test_working_node(self, chat_graph, fake_mcp_agent):
        """The merged working node asks the agent the question with the full chat history."""
        fake_mcp_agent.ainvoke.return_value = {"messages": [MagicMock(content="the gathered information")]}
        state_dict = {
            "question": "the question",
            "history": [
                {"role": "user", "content": "earlier question"},
                {"role": "assistant", "content": "earlier answer"},
            ],
        }
        result = await chat_graph._working_node(state_dict)
        assert result == {"raw_answer": "the gathered information", "prepared_information": "the gathered information"}
        fake_mcp_agent.ainvoke.assert_awaited_once_with(
            {
                "messages": [
                    {"role": "user", "content": "earlier question"},
                    {"role": "assistant", "content": "earlier answer"},
                    {"role": "user", "content": "the question"},
                ]
            },
            None,
        )

    @pytest.mark.asyncio
    async def test_determine_language_node(self, chat_graph):
        """Implements "the language node detects the language of the question"
        (requirements/chat-graph.feature)
        """
        with patch("assistant.impl.graph.chat_graph.detect", return_value="de"):
            result = await chat_graph._determine_language_node({"question": "Wie geht's?"})
            assert result == {"question_language": "de"}

    @pytest.mark.asyncio
    async def test_working_node_returns_gathered_information_for_empty_history(self, chat_graph, fake_mcp_agent):
        """Implements "the working node asks the MCP agent the question with the entire chat history"
        (requirements/chat-graph.feature)
        """
        fake_mcp_agent.ainvoke.return_value = {"messages": [MagicMock(content="42")]}
        result = await chat_graph._working_node({"question": "meaning of life", "history": []})
        assert result == {"raw_answer": "42", "prepared_information": "42"}
        fake_mcp_agent.ainvoke.assert_awaited_once_with(
            {"messages": [{"role": "user", "content": "meaning of life"}]},
            None,
        )

    @pytest.mark.asyncio
    async def test_answer_node(self, chat_graph, fake_answer):
        """The Answer node runs the answer stage and formulates the returned answer."""
        fake_answer.ainvoke.return_value = "the formulated answer"
        state_dict = {
            "question": "q",
            "prepared_information": "the gathered context",
            "question_language": "en",
        }
        result = await chat_graph._answer_node(state_dict)
        assert result == {"processed_answer": "the formulated answer"}
        fake_answer.ainvoke.assert_awaited_once_with(state_dict, None)

    @pytest.mark.asyncio
    async def test_post_answer_node(self, chat_graph, fake_post_answer):
        """The Post-answer node runs after the answer is formulated and returns the state unchanged."""
        fake_post_answer.ainvoke.return_value = "the post-processed output"
        state_dict = {
            "question": "q",
            "prepared_information": "the gathered context",
            "processed_answer": "the formulated answer",
        }
        result = await chat_graph._post_answer_node(state_dict)
        assert result == {}
        fake_post_answer.ainvoke.assert_awaited_once_with(state_dict, None)

    # ------------------------------------------------------------------ #
    # Graph wiring                                                       #
    # ------------------------------------------------------------------ #
    def test_add_nodes_calls_state_graph_correctly(self, chat_graph):
        with (
            patch("assistant.impl.graph.chat_graph.StateGraph", autospec=True) as sg_mock,
            patch.object(chat_graph, "_wire_graph"),
        ):
            chat_graph._state_graph = sg_mock
            chat_graph._add_nodes()

            sg_mock.add_node.assert_any_call(GraphNodeNames.WORKING, chat_graph._working_node)
            sg_mock.add_node.assert_any_call(GraphNodeNames.DETERMINE_LANGUAGE, chat_graph._determine_language_node)
            sg_mock.add_node.assert_any_call(GraphNodeNames.ANSWER, chat_graph._answer_node)
            sg_mock.add_node.assert_any_call(GraphNodeNames.POST_ANSWER, chat_graph._post_answer_node)
            assert sg_mock.add_node.call_count == 4


########################################################################################
# Tests – real graph wiring and image export
########################################################################################
class TestGraphWiring:
    def test_wired_graph_edges(self, wired_chat_graph):
        """Implements "the graph starts with the working node"
        (requirements/chat-graph.feature)
        Implements "language detection and the working node converge into the answer node"
        (requirements/chat-graph.feature)
        """
        edges = {(str(edge.source), str(edge.target)) for edge in wired_chat_graph._graph.get_graph().edges}
        assert (START, "working") in edges
        assert ("working", "determine_language") in edges
        assert ("working", "answer") in edges
        assert ("determine_language", "answer") in edges
        assert ("answer", "post_answer") in edges
        assert ("post_answer", END) in edges
        assert not any(source == "rephrase_question" or source == "decide" for source, _ in edges)


class TestDrawGraph:
    def test_draw_graph_exports_png(self, wired_chat_graph, tmp_path):
        """Implements "the graph can be exported as an image"
        (requirements/chat-graph.feature)
        """

        def fake_draw(**kwargs):
            """Replace the mermaid render boundary so no network call is made."""
            Path(kwargs["output_file_path"]).write_bytes(b"\x89PNG")

        with patch("langchain_core.runnables.graph_mermaid.draw_mermaid_png", side_effect=fake_draw):
            wired_chat_graph.draw_graph(str(tmp_path))
        assert (tmp_path / "chat_graph.png").exists()
