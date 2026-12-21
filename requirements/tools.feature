@tools
Feature: Terminal and subagent tools of the working node

  Scenario: the working node asks the user a clarifying question
    Given a working node whose working agent calls the ask-user tool
    When the working agent runs on a question it cannot answer from what it knows
    Then the working agent ends on the ask-user tool
    And the clarifying question is handed to the answer stage

  Scenario: the working node formulates the answer
    Given a working node whose working agent calls the formulate-answer tool
    When the gathering of information is complete
    Then the working agent ends on the formulate-answer tool
    And the gathered information is handed to the answer stage

  Scenario: the working agent calls a regular tool and feeds its result back
    Given a working agent with a regular tool
    When the working agent runs on a question the tool can answer
    Then the working agent calls the tool
    And the tool result is fed back into the conversation
    And the loop ends on the final message of the working agent

  Scenario: a terminal tool ends the remaining tool calls of its round
    Given a working agent that calls a regular tool and the ask-user tool in one round
    When the tools run
    Then the ask-user tool ends the remaining tool calls of the round

  Scenario: the working agent prepends its system prompt
    Given a working agent with a system prompt
    When the working agent runs on a conversation
    Then the conversation carries the system prompt first

  Scenario: a failing tool becomes an error message in the conversation
    Given a working agent with a tool that raises an error
    When the tool runs
    Then the error message is added to the conversation
    And the conversation does not end

  Scenario: an unknown tool becomes an error message in the conversation
    Given a working agent without the called tool
    When the tool call runs
    Then an error message naming the unknown tool is added to the conversation

  Scenario: the subagent tool runs its own tool loop
    Given a subagent tool with its own tools
    When the working agent calls the subagent tool
    Then the subagent tool runs its own agent loop on the task
    And the finding of the subagent is returned to the working agent