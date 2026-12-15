@stages
Feature: Question answering stages

  Scenario: the preprocessing stage runs with its own system prompt
    Given a chat graph with a preprocessing stage
    When the preprocessing stage runs on the question
    Then the stage LLM call carries the preprocessing system prompt

  Scenario: the postprocessing stage runs with its own system prompt
    Given a chat graph with a postprocessing stage
    When the postprocessing stage runs on the returned answer
    Then the stage LLM call carries the postprocessing system prompt

  Scenario: a stage receives the tools of its available MCP servers
    Given a stage with available MCP servers
    When the stage LLM is created
    Then the stage LLM receives the tools of the available MCP servers

  Scenario: a SystemOne model limits the tools available to the stage LLM
    Given a stage with a configured SystemOne model
    When the stage LLM is created
    Then the tools available to the stage LLM are limited

  Scenario: the SystemOne model is optional
    Given a stage without a configured SystemOne model
    When the stage LLM is created
    Then the stage runs with the main LLM

  Scenario: the SystemOne model filters the MCP servers available to a stage
    Given a stage with a configured SystemOne model
    And available MCP servers
    When the stage LLM is created
    Then the MCP servers available to the stage are filtered by the SystemOne model

  Scenario: the working node gathers the information required for an answer
    Given a chat graph with a merged working node
    When the working node runs on the question with the entire chat history
    Then the working node's agent uses its tools to gather the information required for an answer
    And the prepared information is handed to the answer stage

  Scenario: the answer stage formulates the answer with no tools
    Given a chat graph with an explicit answer stage
    When the answer stage runs on the prepared information
    Then the answer stage has no tools
    And the answer is formulated in the user-configured way and returned to the user

  Scenario: the post-answer stage runs after the answer is returned to the user
    Given a chat graph with an explicit post-answer stage
    When the answer has been returned to the user
    Then the post-answer stage runs
    And the post-answer stage receives the prepared information and the formulated answer

  Scenario: the post-answer stage uses its own tools
    Given a post-answer stage with its own configured tools
    When the post-answer stage runs
    Then the post-answer stage uses its own tools
