"""Module for the string enum class GraphNodeNames and the DefaultChatGraph class."""

import logging
from enum import StrEnum
from pathlib import Path
from typing import Any, Optional

import inject
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_core.runnables.base import RunnableSequence
from langchain_core.runnables.graph import MermaidDrawMethod
from langchain_openai import ChatOpenAI
from langdetect import detect
from langgraph.graph import END, START, StateGraph

from assistant.impl.graph.graph_state import GraphState
from assistant.impl.settings.information_settings import InformationSettings
from assistant.impl.settings.mcp_server_settings import MCPSettings
from assistant.impl.settings.system_one_settings import SystemOneSettings

logger = logging.getLogger(__name__)

# The answer an unreachable goal is answered with: the invocation skips the
# stages up to the answer generation and informs the user that no MCP servers
# are currently available to help.
NO_MCP_SERVERS_ANSWER = "No MCP servers are currently available to help."


class GraphNodeNames(StrEnum):
    """Enum for names of the nodes in the ChatGraph"""

    WORKING = "working"
    REPHRASE_QUESTION = "rephrase_question"
    DETERMINE_LANGUAGE = "determine_language"
    DECIDE = "decide"
    ANSWER = "answer"
    POST_ANSWER = "post_answer"


class ChatGraph:
    """Langchain graph for executing requests against the chat assistant."""

    @inject.params(
        llm=BaseChatModel,
        question_rephraser="question_rephraser",
        mcp_agent="mcp_agent",
        working="working",
        answer="answer",
        post_answer="post_answer",
        information_settings=InformationSettings,
    )
    def __init__(
        self,
        llm: BaseChatModel,
        question_rephraser: Runnable,
        mcp_agent: RunnableSequence,
        working: Runnable,
        answer: Runnable,
        post_answer: Runnable,
        information_settings: InformationSettings,
        system_one: Optional[SystemOneSettings] = None,
        mcp_settings: Optional[MCPSettings] = None,
    ):
        self._information_settings = information_settings
        self._question_rephraser = question_rephraser
        self._llm = llm
        self._mcp_agent = mcp_agent
        self._working = working
        self._answer = answer
        self._post_answer = post_answer
        self._system_one = system_one if system_one is not None and system_one.model else None
        self._mcp_settings = mcp_settings
        self._state_graph = StateGraph(GraphState)
        self._graph = self._setup_graph()

    async def ainvoke(
        self,
        graph_input: list[tuple[str, str]],
        config: Optional[RunnableConfig] = None,
        **kwargs: Any,
    ) -> str:
        """
        Processes a chat assistant request and handles mcp calls.

        A graph built with a configured SystemOne model runs the
        goal-reachability determination before any node executes: when the
        SystemOne model concludes that the user's goal cannot be reached at
        all with the available MCP servers, the invocation skips the stages
        up to the answer generation and returns `NO_MCP_SERVERS_ANSWER`
        without running the graph.

        Parameters
        ----------
        graph_input : list[tuple[str, str]]
            The initial state used to initialize the GraphState.
        config: RunnableConfig
            configuration for the llm. Defaults to None
        kwargs: Any
            Additional configuration parameters for the llm call.

        Returns
        -------
        str
            The generated answer.
        """
        if not graph_input:
            return "No question has been found."

        try:
            question = graph_input[-1][1]
        except Exception as e:
            logger.error(e)
            return "No question has been found."
        if self._system_one is not None and not await self._determine_goal_reachable(question, config):
            logger.info(
                'The goal of question "%s" is unreachable with the available MCP servers',
                question,
            )
            return NO_MCP_SERVERS_ANSWER
        history = [f"{message[0]}: {message[1]}" for message in graph_input[0:-1]]

        state = GraphState.create(
            history=history,
            question=question,
            additional_info=self._information_settings.information,
        )

        logger.info("RECEIVED question: %s", state["question"])

        response_state = await self._graph.ainvoke(input=state, config=config)

        logger.info("GENERATED answer: %s", response_state["processed_answer"])

        return response_state["processed_answer"]

    async def _determine_goal_reachable(
        self,
        question: str,
        config: Optional[RunnableConfig] = None,
    ) -> bool:
        """Determine if the user's goal can be reached at all with the available MCP servers.

        The SystemOne model is created from the configured SystemOne settings
        and consulted with the question and the names of the MCP servers the
        assistant has available. A determination the model's answer does not
        express as unreachable keeps the invocation running.

        Parameters
        ----------
        question : str
            The question of the user the determination runs for.
        config : RunnableConfig
            configuration for the llm. Defaults to None

        Returns
        -------
        bool
            True when the model's answer does not state that the goal is
            unreachable with the available MCP servers
        """
        llm = ChatOpenAI(
            model=self._system_one.model,
            base_url=self._system_one.base_url,
            api_key=self._system_one.api_key,
        )
        server_names = [server.name for server in self._mcp_settings.servers] if self._mcp_settings else []
        servers = "none" if not server_names else ", ".join(server_names)
        prompt = (
            "You are the SystemOne model of a chat assistant. You determine whether a user's goal can be "
            f"reached at all with the MCP servers the assistant has available.\n"
            f"The user's question: {question}\n"
            f"The available MCP servers: {servers}\n"
            'Answer with exactly "reachable" or "unreachable".'
        )
        response = await llm.ainvoke(prompt, config)
        return "unreachable" not in response.content.lower()

    def draw_graph(self, relative_dir_path: Optional[str] = None) -> None:
        """
        Draw the graph and save it as a PNG file.

        Parameters
        ----------
        relative_dir_path : Optional[str]
            The relative directory path where the PNG file will be saved.
            If not provided, the current working directory will be used.
            (default None)

        Returns
        -------
        None
        """
        if relative_dir_path:
            p = Path.cwd() / relative_dir_path
        else:
            p = Path.cwd()
        p.mkdir(parents=True, exist_ok=True)
        img_name = p / "chat_graph.png"
        self._graph.get_graph().draw_mermaid_png(
            draw_method=MermaidDrawMethod.API, output_file_path=str(img_name.absolute())
        )

    #########
    # nodes #
    #########
    async def _working_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:
        """The Working stage: take in the question and prepare it for the information-gathering nodes.

        The working stage runs on the question with its own system prompt and
        its own tools (filtered by the SystemOne model when configured) and
        returns the prepared question.
        """
        working_question = await self._working.ainvoke(state, config)
        logger.info(
            'Working question "%s" to "%s"',
            state["question"],
            working_question,
        )
        return {"question": working_question}

    async def _determine_language_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:
        question = state.get("question") or ""
        try:
            question_language = detect(question) if question.strip() else "en"
        except Exception:
            question_language = "en"
        logger.info(
            'Detected langauge for question "%s": %s',
            question,
            question_language,
        )
        return {"question_language": question_language}

    async def _rephrase_question_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:

        rephrased_question = await self._question_rephraser.ainvoke(state, config)
        logger.info(
            'Rephrased question "%s" with history "%s" to %s',
            state["question"],
            state["history"],
            rephrased_question,
        )
        return {"question": rephrased_question}

    async def _decide_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:
        """Gather the information required for an answer.

        The deep agent is asked the rephrased question; its answer becomes
        the prepared information handed to the Answer stage.
        """
        answer = await self._mcp_agent.ainvoke({"messages": state["question"]}, config)
        answer = answer["messages"][-1].content
        return {"raw_answer": answer, "prepared_information": answer}

    async def _answer_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:
        """The Answer stage: formulate the answer in the user-configured way.

        The answer stage carries no tools: it takes the prepared information
        and formulates the answer the user receives.
        """
        processed_answer = await self._answer.ainvoke(state, config)
        logger.info(
            'Answer stage formulated the answer for the prepared information "%s"',
            state.get("prepared_information"),
        )
        return {"processed_answer": processed_answer}

    async def _post_answer_node(self, state: dict, config: Optional[RunnableConfig] = None) -> dict:
        """The Post-answer stage: run after the answer has been returned to the user.

        Takes in the prepared information and the formulated answer and does
        post-processing (e.g. writing new knowledge into a database), with
        its own tools (filtered by the SystemOne model when configured).
        The formulated answer is returned to the user unchanged.
        """
        post_answer_output = await self._post_answer.ainvoke(state, config)
        logger.info("Post-answer stage did post-processing: %s", post_answer_output)
        return {}

    def _add_nodes(self):
        self._state_graph.add_node(GraphNodeNames.WORKING, self._working_node)
        self._state_graph.add_node(GraphNodeNames.REPHRASE_QUESTION, self._rephrase_question_node)
        self._state_graph.add_node(GraphNodeNames.DETERMINE_LANGUAGE, self._determine_language_node)
        self._state_graph.add_node(GraphNodeNames.DECIDE, self._decide_node)
        self._state_graph.add_node(GraphNodeNames.ANSWER, self._answer_node)
        self._state_graph.add_node(GraphNodeNames.POST_ANSWER, self._post_answer_node)

    def _wire_graph(self):
        self._state_graph.add_edge(START, GraphNodeNames.WORKING)
        self._state_graph.add_edge(GraphNodeNames.WORKING, GraphNodeNames.DETERMINE_LANGUAGE)
        self._state_graph.add_edge(GraphNodeNames.WORKING, GraphNodeNames.REPHRASE_QUESTION)
        self._state_graph.add_edge(GraphNodeNames.REPHRASE_QUESTION, GraphNodeNames.DECIDE)
        self._state_graph.add_edge(
            [GraphNodeNames.DETERMINE_LANGUAGE, GraphNodeNames.DECIDE],
            GraphNodeNames.ANSWER,
        )
        self._state_graph.add_edge(GraphNodeNames.ANSWER, GraphNodeNames.POST_ANSWER)
        self._state_graph.add_edge(GraphNodeNames.POST_ANSWER, END)

    def _setup_graph(self):
        self._add_nodes()
        self._wire_graph()
        return self._state_graph.compile()
