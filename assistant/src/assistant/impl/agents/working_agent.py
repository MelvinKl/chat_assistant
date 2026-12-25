"""The working agent: the tool-call agent of the working node.

The working node collects the information required for the answer. It runs a
tool-call loop around an LLM: the LLM sees the question, the chat history and
the tools, calls tools until it has what it needs, and the loop ends on a
final message or on one of the terminal tools. The agents no longer use the
subagent mechanism of the deep-agent framework: every configured subagent is
a tool the working agent calls like any other tool, and the subagent runs its
own tool-call loop with its own system prompt and tools.
"""

import logging
from typing import Any, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# The maximum number of tool-call rounds the working agent runs before it is
# cut off and its last content is returned.
MAX_TOOL_ROUNDS = 8

# The names of the terminal tools the working agent carries.
ASK_USER_TOOL_NAME = "ask_user"
FORMULATE_ANSWER_TOOL_NAME = "formulate_answer"


class TerminalToolCallError(Exception):
    """Raised by a terminal tool to end the working-agent loop.

    The working agent catches this signal inside its loop, stops the loop and
    hands the tool's payload to the graph, which routes the run to the answer
    node.
    """

    def __init__(self, tool_name: str, payload: str):
        super().__init__(tool_name, payload)
        self.tool_name = tool_name
        self.payload = payload


class AgentResult:
    """The outcome of a working-agent run."""

    def __init__(
        self,
        content: Optional[str] = None,
        terminal_tool: Optional[str] = None,
        payload: Optional[str] = None,
    ):
        self.content = content
        self.terminal_tool = terminal_tool
        self.payload = payload

    def __repr__(self) -> str:
        return (
            f"AgentResult(content={self.content!r}, terminal_tool={self.terminal_tool!r}, " f"payload={self.payload!r})"
        )


class AskUserInput(BaseModel):
    """The arguments of the ask-user terminal tool."""

    question: str = Field(description="The clarifying question to ask the user.")


class FormulateAnswerInput(BaseModel):
    """The arguments of the formulate-answer terminal tool."""

    content: str = Field(description="The information the answer should be formulated from.")


class AskUserTool(BaseTool):
    """The ask-user terminal tool of the working agent.

    The tool asks the user a clarifying question: calling it ends the working
    loop, and the question is handed to the answer node, which formulates it
    for the user.
    """

    name: str = ASK_USER_TOOL_NAME
    description: str = (
        "Ask the user a clarifying question and end the working stage. Call this when "
        "information required for the answer is missing or the request is ambiguous. "
        "The working stage ends immediately and the question is returned to the user."
    )
    args_schema: type[BaseModel] = AskUserInput

    def _run(self, question: str) -> str:
        raise TerminalToolCallError(ASK_USER_TOOL_NAME, question)

    async def _arun(self, question: str) -> str:
        raise TerminalToolCallError(ASK_USER_TOOL_NAME, question)


class FormulateAnswerTool(BaseTool):
    """The formulate-answer terminal tool of the working agent.

    The tool ends the working stage: calling it stops the tool loop and hands
    the gathered content to the answer node, which formulates the answer the
    user receives.
    """

    name: str = FORMULATE_ANSWER_TOOL_NAME
    description: str = (
        "Finish the working stage and formulate the answer. Call this once the "
        "information required for the answer is complete: pass the gathered "
        "information, the working stage ends immediately and the answer node "
        "formulates the answer from it."
    )
    args_schema: type[BaseModel] = FormulateAnswerInput

    def _run(self, content: str) -> str:
        raise TerminalToolCallError(FORMULATE_ANSWER_TOOL_NAME, content)

    async def _arun(self, content: str) -> str:
        raise TerminalToolCallError(FORMULATE_ANSWER_TOOL_NAME, content)


class SubagentInput(BaseModel):
    """The arguments of a subagent tool."""

    task: str = Field(description="The task to carry out with the subagent.")


class SubagentTool(BaseTool):
    """A configured subagent as a tool of the working agent.

    The tool runs its own tool-call loop: an inner working agent with the
    subagent's system prompt and the tools of the MCP servers assigned to the
    subagent. The inner loop has no terminal tools: the subagent executes its
    task and reports its finding as its final message.
    """

    name: str
    description: str
    system_prompt: str
    llm: BaseChatModel
    subagent_tools: list[BaseTool] = Field(default_factory=list)
    args_schema: type[BaseModel] = SubagentInput
    max_tool_rounds: int = MAX_TOOL_ROUNDS

    def _build_agent(self) -> "WorkingAgent":
        return WorkingAgent(
            llm=self.llm,
            system_prompt=self.system_prompt,
            tools=self.subagent_tools,
            max_tool_rounds=self.max_tool_rounds,
        )

    def _run(self, task: str) -> str:
        # The sync entry serves the base-class contract; the working node runs
        # the tools asynchronously.
        import asyncio

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._build_agent().ainvoke(task))
        return loop.run_until_complete(self._build_agent().ainvoke(task))

    async def _arun(self, task: str) -> str:
        result = await self._build_agent().ainvoke(task)
        if not result.content:
            return "The subagent produced no result."
        return result.content


class WorkingAgent:
    """The tool-call agent of the working node.

    The agent runs a tool-call loop around the LLM: it is invoked with the
    messages of the conversation (the system prompt is added by the agent),
    calls the tools the LLM requests and feeds their results back, until the
    LLM returns a final message or calls a terminal tool. Calling a terminal
    tool ends the loop and marks the result: the working node then hands the
    payload to the answer node.
    """

    def __init__(
        self,
        llm: BaseChatModel,
        system_prompt: str,
        tools: Optional[list[BaseTool]] = None,
        max_tool_rounds: int = MAX_TOOL_ROUNDS,
    ):
        self._llm = llm
        self._system_prompt = system_prompt
        self._tools = list(tools) if tools else []
        self._max_tool_rounds = max_tool_rounds

    def create_llm(self):
        """The LLM the agent runs on, bound to its tools."""
        if self._tools:
            return self._llm.bind_tools(self._tools)
        return self._llm

    def _tool_by_name(self, name: str) -> Optional[BaseTool]:
        for tool in self._tools:
            if tool.name == name:
                return tool
        return None

    @staticmethod
    def _last_content(messages: list) -> str:
        """The last non-empty assistant content of the messages."""
        for message in reversed(messages):
            if not isinstance(message, AIMessage):
                continue
            content = message.content
            if isinstance(content, str) and content.strip():
                return content
        return ""

    async def ainvoke(self, messages, config: Optional[RunnableConfig] = None, **kwargs: Any) -> AgentResult:
        """Run the tool-call loop on the messages.

        Parameters
        ----------
        messages : list
            The conversation messages (the agent prepends its system prompt);
            also accepts the dict form ``{"messages": [...]}``.
        config : RunnableConfig
            configuration for the llm. Defaults to None
        kwargs : Any
            Additional configuration parameters for the llm call.

        Returns
        -------
        AgentResult
            The outcome of the run: the content, and the terminal tool with
            its payload when a terminal tool was called.
        """
        conversation = self._to_messages(messages)
        system = SystemMessage(content=self._system_prompt)
        if not (conversation and isinstance(conversation[0], SystemMessage)):
            conversation = [system, *conversation]
        llm = self.create_llm()
        response = None
        last_content = ""
        for _ in range(self._max_tool_rounds):
            response = await llm.ainvoke(conversation, config, **kwargs)
            last_content = str(getattr(response, "content", "") or last_content)
            tool_calls = getattr(response, "tool_calls", None) or []
            if not tool_calls:
                return AgentResult(content=last_content)
            conversation.append(response)
            terminal: Optional[TerminalToolCallError] = None
            for tool_call in tool_calls:
                content = await self._run_tool(tool_call, config, **kwargs)
                if isinstance(content, TerminalToolCallError):
                    terminal = content
                    break
                if not isinstance(content, str):
                    content = str(content)
                conversation.append(
                    ToolMessage(
                        content=content,
                        tool_call_id=tool_call.get("id", ""),
                        name=tool_call.get("name"),
                    )
                )
            if terminal is not None:
                logger.info("Working agent ended on terminal tool %s", terminal.tool_name)
                payload = terminal.payload or last_content
                return AgentResult(content=payload, terminal_tool=terminal.tool_name, payload=payload)
        logger.warning("Working agent hit the %d-round tool-call limit", self._max_tool_rounds)
        return AgentResult(content=self._last_content(conversation) or last_content)

    async def _run_tool(self, tool_call: dict, config: Optional[RunnableConfig], **kwargs) -> Any:
        """Execute one tool call; tool errors become their message content.

        A terminal tool raises its signal: the signal reaches the caller as
        its return value, ending the tool-call round.
        """
        name = tool_call.get("name")
        args = tool_call.get("args") or {}
        tool = self._tool_by_name(name) if name else None
        if tool is None:
            return f"Error: unknown tool {name!r}"
        try:
            return await tool.ainvoke(args, config, **kwargs)
        except Exception as e:  # noqa: BLE001 - the LLM should see the failure
            if isinstance(e, TerminalToolCallError):
                return e
            logger.error("Working agent tool %s failed: %s", name, e)
            return f"Error: {e}"

    @staticmethod
    def _to_messages(messages) -> list[BaseMessage]:
        if isinstance(messages, dict):
            messages = messages.get("messages", [])
        return list(messages)
