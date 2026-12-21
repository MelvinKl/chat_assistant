@configuration
Feature: Application settings

  Scenario: the LLM is created from the openai settings
    Given the SETTINGS_OPENAI_MODEL, SETTINGS_OPENAI_BASE_URL and SETTINGS_OPENAI_API_KEY environment variables
    When the dependency container is configured
    Then an openai compatible chat model is created with the configured model, base url and api key

  Scenario: the prompt settings are read from the environment
    Given the SETTINGS_PROMPTS_ environment variables
    When the prompt settings are created
    Then the settings carry the answer rephrasing system and user prompts
    And the settings carry the preprocessing and postprocessing system prompts
    And the settings carry the working, answer and post-answer stage prompts

  Scenario: the additional information is read from the environment
    Given the SETTINGS_ADDITIONAL_INFORMATION environment variable
    When the information settings are created
    Then the settings carry the configured additional information

  Scenario: the api name and description are read from the environment
    Given the SETTINGS_API_NAME and SETTINGS_API_DESCRIPTION environment variables
    When the api settings are created
    Then the settings carry the configured name and description

  Scenario: the settings are loaded from a .env file
    Given a .env file with settings values
    When a settings object is created
    Then the values from the .env file are used

  Scenario: unrelated environment variables are ignored
    Given environment variables that match no settings field
    When a settings object is created
    Then no validation error is raised

  Scenario: the container binds the agent components
    Given configured LLM, tools, subagents, prompts and information settings
    When the dependency container is configured
    And the answer rephraser is bound with the answer rephrasing prompts
    And the tools, the mcp settings, the information settings and the chat graph are bound
    And the chat graph is created with the system one settings and the mcp settings
    And the mcp agent is bound as the deep agent of the LLM

  Scenario: the container binds the preprocessing and postprocessing stages
    Given configured LLM, tools, subagents, prompts and information settings
    When the dependency container is configured
    Then the preprocessing stage is bound with the preprocessing system prompt
    And the postprocessing stage is bound with the postprocessing system prompt
    And the preprocessing and postprocessing stages carry the tools of the mcp servers assigned to them
    And the preprocessing and postprocessing stages carry the optional system one settings
    And the answer stage is bound with the answer system prompt and no tools
    And the post-answer stage is bound with the post-answer system prompt and its system one settings

  Scenario: the container binds the working agent
    Given configured LLM, tools, subagents, prompts and information settings
    When the dependency container is configured
    Then the mcp agent is created with the tools of the main agent, the subagent tools and the working stage servers
    And the mcp agent is created with the working system prompt as its system instructions

  Scenario: a different llm can be configured for the working node
    Given the SETTINGS_WORKING_MODEL, SETTINGS_WORKING_BASE_URL and SETTINGS_WORKING_API_KEY environment variables
    When the dependency container is configured
    Then the working node and the post-answer stage run on their own llm
    And the answer node keeps the main llm

  Scenario: the working llm falls back to the answer llm when not configured
    Given no SETTINGS_WORKING environment variables
    When the dependency container is configured
    Then the working node and the post-answer stage run on the main llm

  Scenario: the answer stage keeps the main llm when a working llm is configured
    Given a configured working llm
    When the dependency container is configured
    Then the answer stage runs on the main llm

  Scenario: nested event loops are allowed for MCP tool loading
    When the assistant container module is imported
    Then the asyncio event loop policy is patched to allow nested event loops
