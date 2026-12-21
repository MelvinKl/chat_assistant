"""
Unit-tests for the dependency container bindings.

Run with e.g.:

    $ pytest tests/test_container.py -vv

"""

import asyncio
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import inject
import pytest
import yaml
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import StructuredTool

from assistant.impl.agents.working_agent import WorkingAgent
from assistant.impl.graph.chat_graph import ChatGraph
from assistant.impl.settings.information_settings import InformationSettings
from assistant.impl.settings.mcp_server_settings import MCPSettings
from assistant.impl.stages.stage import Stage

REPO_ROOT = Path(__file__).resolve().parents[2]
HELM_VALUES = REPO_ROOT / "infrastructure" / "helm" / "values.yaml"

# Environment scaffolding mirroring tests/test_health_endpoints.py: dummy
# values for the settings the container consumes; the MCP and subagent config
# paths point at non-existent files, so the container binds empty server and
# subagent lists.
ENV = {
    "SETTINGS_OPENAI_API_KEY": "test-api-key",
    "SETTINGS_OPENAI_MODEL": "test-model",
    "SETTINGS_OPENAI_BASE_URL": "http://test-url",
    "SETTINGS_PROMPTS_REPHRASE_ANSWER_SYSTEM_PROMPT": "answer system prompt",
    "SETTINGS_PROMPTS_REPHRASE_ANSWER_USER_PROMPT": "answer user prompt",
    "SETTINGS_PROMPTS_PREPROCESSING_SYSTEM_PROMPT": "preprocessing system prompt",
    "SETTINGS_PROMPTS_POSTPROCESSING_SYSTEM_PROMPT": "postprocessing system prompt",
    "SETTINGS_PROMPTS_WORKING_SYSTEM_PROMPT": "working system prompt",
    "SETTINGS_PROMPTS_ANSWER_SYSTEM_PROMPT": "answer system prompt",
    "SETTINGS_PROMPTS_ANSWER_USER_PROMPT": "answer user prompt",
    "SETTINGS_PROMPTS_POST_ANSWER_SYSTEM_PROMPT": "post answer system prompt",
    "SETTINGS_ADDITIONAL_INFORMATION": "additional information",
    "MCP_SETTINGS_PATH": "/tmp/non_existent_mcp_config.json",  # noqa: S108
    "SUBAGENT_SETTINGS_PATH": "/tmp/non_existent_subagent_config.json",  # noqa: S108
}


@pytest.fixture
def configured_container():
    """Configure the container against the controlled environment above.

    Runs the container's ``configure()`` with the test environment in place,
    then restores the original environment and re-runs the configuration, so
    the injector holds the same bindings the test session started with.
    """
    old_env = os.environ.copy()
    for name in ENV:
        os.environ.pop(name, None)
    os.environ.update(ENV)
    from assistant.assistant_container import configure

    try:
        configure()
        injector = inject.get_injector_or_die()
        yield {
            "answer_rephraser": injector.get_instance("answer_rephraser"),
            "preprocessing": injector.get_instance("preprocessing"),
            "postprocessing": injector.get_instance("postprocessing"),
            "answer": injector.get_instance("answer"),
            "post_answer": injector.get_instance("post_answer"),
        }
    finally:
        os.environ.clear()
        os.environ.update(old_env)
        configure()


def fake_tool(name: str) -> StructuredTool:
    """A real (a throwaway BaseTool) tool, so tools pass the container's type checks."""

    def run():
        """A throwaway tool."""
        return "the tool result"

    return StructuredTool.from_function(func=run, name=name, description=f"the {name} tool")


def working_agent_config(tmp_path, servers, subagents=None, env_extra=None):
    """Configure the container with an MCP server config and a subagents config.

    Returns the configured injector after the container ran, with the original
    environment and the original container configuration restored afterwards.
    ``servers`` and ``subagents`` are the lists of the two JSON configs; the
    MCP client connections are mocked, every server loads one throwaway
    tool, and ``env_extra`` carries additional environment entries.
    """
    mcp_config = tmp_path / "mcp_settings.json"
    mcp_config.write_text(json.dumps({"servers": servers}))
    subagents_config = tmp_path / "subagents.json"
    subagents_config.write_text(json.dumps({"subagents": subagents or []}))

    env = dict(ENV)
    env["MCP_SETTINGS_PATH"] = str(mcp_config)
    env["SUBAGENT_SETTINGS_PATH"] = str(subagents_config)
    if env_extra:
        env.update(env_extra)
    old_env = os.environ.copy()
    for name in ENV:
        os.environ.pop(name, None)
    os.environ.update(env)

    from assistant.assistant_container import configure

    def client_side_effect(server_dict):
        client = MagicMock()
        name = next(iter(server_dict))
        client.get_tools = AsyncMock(return_value=[fake_tool(f"tool-of-{name}")])
        return client

    with (patch("assistant.assistant_container.MultiServerMCPClient", side_effect=client_side_effect),):
        configure()
        yield inject.get_injector_or_die()

    os.environ.clear()
    os.environ.update(old_env)
    configure()


def tool_names(tools) -> list:
    """The names of the tools a working agent or stage carries."""
    return [getattr(tool, "name", str(tool)) for tool in tools]


@pytest.fixture
def deep_agent_config(tmp_path):
    """Configure the container with an MCP server config and a subagents
    config, the MCP tools loaded, and yield the injector.

    The MCP config carries one server without an agent assignment (whose
    tools go to the working agent) and one server with the agent ``weather``
    (whose tools go to the subagent ``weather``); the subagents config
    carries the subagents ``weather`` and ``ghost``, the latter matching no
    server agent. The MCP client connections are mocked, and the original
    environment and container configuration are restored afterwards.
    """
    yield from working_agent_config(
        tmp_path,
        servers=[
            {"name": "main-server", "command": "main-command", "transport": "stdio"},
            {"name": "weather-server", "command": "weather-command", "transport": "stdio", "agent": "weather"},
        ],
        subagents=[
            {
                "name": "weather",
                "description": "the weather subagent description",
                "system_prompt": "the weather subagent system prompt",
            },
            {
                "name": "ghost",
                "description": "the ghost subagent description",
                "system_prompt": "the ghost subagent system prompt",
            },
        ],
    )


@pytest.fixture
def stage_servers_config(tmp_path):
    """Configure the container with servers assigned to the working and
    post-answer stages, so the stages receive the tools of the servers that
    name them."""
    yield from working_agent_config(
        tmp_path,
        servers=[
            {
                "name": "working-server",
                "command": "working-command",
                "transport": "stdio",
                "agent": "working",
            },
            {
                "name": "post-answer-server",
                "command": "post-answer-command",
                "transport": "stdio",
                "agent": "post_answer",
            },
        ],
        subagents=None,
        env_extra={"SUBAGENT_SETTINGS_PATH": "/tmp/non_existent_subagent_config.json"},  # noqa: S108
    )


def chart_prompt_settings() -> dict:
    """Read the ``assistant.settings.prompt`` defaults of the helm chart."""
    values = yaml.safe_load(HELM_VALUES.read_text(encoding="utf-8"))
    return values["assistant"]["settings"]["prompt"]


def test_answer_rephraser_uses_answer_prompts(configured_container):
    """Implements "the answer rephraser uses the answer rephrasing prompts"
    (requirements/rephraser.feature)

    The answer rephraser bound by the container carries the answer rephrasing
    prompts of the prompt settings in its prompt template.
    """
    rephraser = configured_container["answer_rephraser"]
    messages = rephraser._prompt_template.messages
    assert [type(message).__name__ for message in messages] == [
        "SystemMessagePromptTemplate",
        "HumanMessagePromptTemplate",
    ]
    assert messages[0].prompt.template == ENV["SETTINGS_PROMPTS_REPHRASE_ANSWER_SYSTEM_PROMPT"]
    assert messages[1].prompt.template == ENV["SETTINGS_PROMPTS_REPHRASE_ANSWER_USER_PROMPT"]


def test_default_answer_prompts_rephrase_in_question_language():
    """Implements "the default answer rephrasing prompts rephrase in the question language"
    (requirements/rephraser.feature)

    The chart default answer rephrasing prompts rephrase in the question
    language: the system prompt references the ``{question_language}``
    placeholder and the user prompt references the question, the raw answer
    and the additional information.
    """
    prompts = chart_prompt_settings()
    system_prompt = prompts["SETTINGS_PROMPTS_REPHRASE_ANSWER_SYSTEM_PROMPT"]
    user_prompt = prompts["SETTINGS_PROMPTS_REPHRASE_ANSWER_USER_PROMPT"]
    assert "{question_language}" in system_prompt
    for placeholder in ("{question}", "{raw_answer}", "{additional_info}"):
        assert placeholder in user_prompt


def test_container_binds_agent_components(configured_container):
    """Implements "the container binds the agent components"
    (requirements/configuration.feature)

    Configuring the dependency container binds the agent components: the
    answer rephraser is bound with the answer rephrasing prompts, the tools,
    the MCP settings, the information settings and the chat graph are bound,
    and the MCP agent is bound as the working agent of the container's LLM.
    """
    injector = inject.get_injector_or_die()

    # The answer rephraser is bound with the answer rephrasing prompts.
    answer_rephraser = configured_container["answer_rephraser"]
    assert (
        answer_rephraser._prompt_template.messages[0].prompt.template
        == ENV["SETTINGS_PROMPTS_REPHRASE_ANSWER_SYSTEM_PROMPT"]
    )
    assert (
        answer_rephraser._prompt_template.messages[1].prompt.template
        == ENV["SETTINGS_PROMPTS_REPHRASE_ANSWER_USER_PROMPT"]
    )

    # The tools, the MCP settings, the information settings and the chat
    # graph are bound (the test environment configures no MCP servers).
    assert injector.get_instance("tools") == {}
    assert injector.get_instance(MCPSettings).servers == []
    assert injector.get_instance(InformationSettings).information == ENV["SETTINGS_ADDITIONAL_INFORMATION"]
    assert isinstance(injector.get_instance(ChatGraph), ChatGraph)

    # The MCP agent is bound as the working agent of the container's LLM.
    llm = injector.get_instance(BaseChatModel)
    assert llm.model == ENV["SETTINGS_OPENAI_MODEL"]
    mcp_agent = injector.get_instance("mcp_agent")
    assert isinstance(mcp_agent, WorkingAgent)
    # The working agent runs on the container's LLM.
    assert mcp_agent._llm is llm
    # The working system prompt is its system prompt.
    assert mcp_agent._system_prompt == ENV["SETTINGS_PROMPTS_WORKING_SYSTEM_PROMPT"]


def test_container_binds_preprocessing_and_postprocessing_stages(configured_container):
    """Implements "the container binds the preprocessing and postprocessing stages"
    (requirements/configuration.feature)

    With configured LLM, tools, subagents, prompts and information
    settings, configuring the dependency container binds the
    preprocessing stage with the preprocessing system prompt and the
    postprocessing stage with the postprocessing system prompt.
    """
    # The preprocessing stage is bound with the preprocessing system prompt.
    preprocessing = configured_container["preprocessing"]
    assert isinstance(preprocessing, Stage)
    assert (
        preprocessing._prompt_template.messages[0].prompt.template
        == ENV["SETTINGS_PROMPTS_PREPROCESSING_SYSTEM_PROMPT"]
    )

    # The postprocessing stage is bound with the postprocessing system prompt.
    postprocessing = configured_container["postprocessing"]
    assert isinstance(postprocessing, Stage)
    assert (
        postprocessing._prompt_template.messages[0].prompt.template
        == ENV["SETTINGS_PROMPTS_POSTPROCESSING_SYSTEM_PROMPT"]
    )


def test_container_import_allows_nested_event_loops():
    """Implements "nested event loops are allowed for MCP tool loading"
    (requirements/configuration.feature)

    Importing the assistant container module applies nest-asyncio, so the
    asyncio event loop policy is patched to allow nested event loops — the
    container loads the MCP tools with asyncio.run on the already running
    loop of the MCP client, which only works on the patched policy.
    """
    import assistant.assistant_container  # noqa: F401

    assert asyncio._nest_patched is True
    assert asyncio.events.get_event_loop_policy().get_event_loop.__module__ == "nest_asyncio"

    # A second event loop may actually be run nested inside a running one.

    async def outer():
        async def inner():
            return 42

        return asyncio.run(inner())

    assert asyncio.run(outer()) == 42


def test_working_agent_created_with_the_llm_and_the_main_agent_tools(deep_agent_config):
    """Implements "the working agent is created with the main agent tools and the subagent tools"
    (requirements/subagents.feature)

    When the dependency container is configured with the LLM, the MCP server
    tools and the subagents, a working agent is created: its LLM is the
    container's LLM, the tools of the server without an agent assignment
    reach the working agent, and every configured subagent becomes a tool
    of the working agent.
    """
    injector = inject.get_injector_or_die()
    mcp_agent = injector.get_instance("mcp_agent")
    llm = injector.get_instance(BaseChatModel)

    # The working agent runs on the container's LLM.
    assert mcp_agent._llm is llm

    # The tools of the server without an agent assignment reach the working
    # agent, named after the tool the mocked server loaded.
    working_tool_names = tool_names(mcp_agent._tools)
    assert "tool-of-main-server" in working_tool_names

    # Every configured subagent becomes a tool of the working agent.
    subagent_names = [name for name in working_tool_names if name in ("weather", "ghost")]
    assert set(subagent_names) == {"weather", "ghost"}

    # The terminal tools of the working node are working-agent tools too.
    assert "ask_user" in working_tool_names
    assert "formulate_answer" in working_tool_names


def test_subagent_tool_receives_the_tools_of_its_assigned_servers(deep_agent_config):
    """Implements "a subagent tool receives the tools of its assigned servers"
    (requirements/subagents.feature)

    Given a subagent named weather and an mcp server with the agent
    weather, when the tools of the servers are loaded, the subagent tool
    weather receives the tools of the server.
    """
    mcp_agent = inject.get_injector_or_die().get_instance("mcp_agent")
    weather_tool = next(tool for tool in mcp_agent._tools if getattr(tool, "name", None) == "weather")
    assert weather_tool.subagent_tools == [inject.get_injector_or_die().get_instance("tools")["weather"][0]]


def test_subagent_tool_without_assigned_servers_receives_no_tools(deep_agent_config):
    """Implements "a subagent without assigned servers receives no tools"
    (requirements/subagents.feature)

    Given a subagent whose name matches no mcp server agent, when the tools
    of the servers are loaded, the subagent tool receives an empty tool list.
    """
    mcp_agent = inject.get_injector_or_die().get_instance("mcp_agent")
    ghost_tool = next(tool for tool in mcp_agent._tools if getattr(tool, "name", None) == "ghost")
    assert ghost_tool.subagent_tools == []


def test_container_binds_answer_and_post_answer_stages(configured_container):
    """The container binds the answer and post-answer stages: the answer
    stage with the configured answer prompts and no tools, and the post-answer
    stage with its system prompt."""
    answer = configured_container["answer"]
    assert isinstance(answer, Stage)
    assert answer._prompt_template.messages[0].prompt.template == ENV["SETTINGS_PROMPTS_ANSWER_SYSTEM_PROMPT"]
    assert answer._prompt_template.messages[1].prompt.template == ENV["SETTINGS_PROMPTS_ANSWER_USER_PROMPT"]
    assert answer._tools == []

    post_answer = configured_container["post_answer"]
    assert isinstance(post_answer, Stage)
    assert post_answer._prompt_template.messages[0].prompt.template == ENV["SETTINGS_PROMPTS_POST_ANSWER_SYSTEM_PROMPT"]


def test_post_answer_stage_prompt_includes_the_question(configured_container):
    """The post-answer stage's user prompt includes the question, the prepared
    information and the returned answer, so delayed flows can relay the result
    back via the channel named in the question."""
    post_answer = configured_container["post_answer"]
    user_template = post_answer._prompt_template.messages[1].prompt.template
    assert "{question}" in user_template
    assert "{prepared_information}" in user_template
    assert "{processed_answer}" in user_template


def test_answer_stage_runs_without_tools(configured_container):
    """The answer stage never receives the tools of the available MCP servers."""
    answer = configured_container["answer"]
    assert answer._mcp_servers == {}
    assert answer._tools == []


def test_working_node_receives_the_tools_of_the_working_servers(stage_servers_config):
    """Implements "the container binds the working agent"
    (requirements/configuration.feature)

    The working agent is created with the tools of the servers assigned to
    the working stage and the working system prompt as its system
    instructions."""
    mcp_agent = inject.get_injector_or_die().get_instance("mcp_agent")
    names = tool_names(mcp_agent._tools)
    assert "tool-of-working-server" in names
    assert mcp_agent._system_prompt == ENV["SETTINGS_PROMPTS_WORKING_SYSTEM_PROMPT"]


def test_post_answer_stage_receives_the_tools_of_its_assigned_servers(stage_servers_config):
    """The post-answer stage carries the tools of the servers assigned to it."""
    post_answer = inject.get_injector_or_die().get_instance("post_answer")

    assert post_answer._mcp_servers == {"post-answer-server": [post_answer._tools[0]]}
    assert tool_names(post_answer._tools) == ["tool-of-post-answer-server"]


def test_answer_stage_carries_no_tools_even_with_assigned_servers(stage_servers_config):
    """The answer stage has no tools, regardless of the assigned servers."""
    answer = inject.get_injector_or_die().get_instance("answer")

    assert answer._tools == []
    assert answer._mcp_servers == {}


def test_different_llm_configured_for_working_node(tmp_path):
    """Implements "a different llm can be configured for the working node"
    (requirements/configuration.feature)

    Given the SETTINGS_WORKING environment variables, configuring the
    dependency container creates the working node and the post-answer stage
    on their own llm, while the answer stage keeps the main llm.
    Implements "the answer stage keeps the main llm when a working llm is configured"
    (requirements/configuration.feature)"""

    def client_side_effect(server_dict):
        client = MagicMock()
        client.get_tools = AsyncMock(return_value=[])
        return client

    old_env = os.environ.copy()
    env = dict(ENV)
    env.update(
        {
            "SETTINGS_WORKING_MODEL": "working-model",
            "SETTINGS_WORKING_BASE_URL": "http://working-url",
            "SETTINGS_WORKING_API_KEY": "working-key",
            "MCP_SETTINGS_PATH": "/tmp/non_existent_mcp_config.json",  # noqa: S108
            "SUBAGENT_SETTINGS_PATH": "/tmp/non_existent_subagent_config.json",  # noqa: S108
        }
    )
    os.environ.clear()
    os.environ.update(env)

    from assistant.assistant_container import configure

    try:
        with patch("assistant.assistant_container.MultiServerMCPClient", side_effect=client_side_effect):
            configure()
            injector = inject.get_injector_or_die()

        # The answer stage keeps the main llm when a working llm is configured.
        assert injector.get_instance("answer")._llm.model == ENV["SETTINGS_OPENAI_MODEL"]

        # The working node and the post-answer stage run on their own llm.
        working_llm = injector.get_instance("mcp_agent")._llm
        assert working_llm.model == "working-model"

        post_answer_llm = injector.get_instance("post_answer")._llm
        assert post_answer_llm.model == "working-model"

        # The answer stage keeps the main llm.
        assert injector.get_instance("answer")._llm.model == ENV["SETTINGS_OPENAI_MODEL"]
        # The main BaseChatModel binding keeps the main llm, too.
        assert injector.get_instance(BaseChatModel).model == ENV["SETTINGS_OPENAI_MODEL"]
    finally:
        os.environ.clear()
        os.environ.update(old_env)
        configure()


def test_working_node_falls_back_to_the_answer_llm_when_not_configured(configured_container):
    """Implements "the working llm falls back to the answer llm when not configured"
    (requirements/configuration.feature)

    Given no SETTINGS_WORKING environment variables, the working node and
    the post-answer stage run on the main llm."""
    injector = inject.get_injector_or_die()
    main_llm = injector.get_instance(BaseChatModel)

    assert injector.get_instance("mcp_agent")._llm is main_llm
    assert injector.get_instance("post_answer")._llm is main_llm


def test_working_node_system_prompt_fallback_prompts():
    """The working node system prompt guides the terminal tools of the
    working node."""
    from assistant.impl.settings.prompt_settings import PromptSettings

    prompt = PromptSettings().working_system_prompt
    assert "ask_user" in prompt
    assert "formulate_answer" in prompt
