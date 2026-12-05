# Chat Assistant

Chat Assistant is a locally deployable, privacy-focused virtual assistant powered by a Large Language Model (LLM). Designed to function without requiring internet access, it ensures data security and user privacy while delivering intelligent and context-aware assistance. The application supports extensibility through the Model Context Protocol (MCP), allowing users to add custom skills and functionalities seamlessly.

Key Features:

- Local Deployment:
    Run the application entirely on your local machine or server, ensuring complete control over your data and environment.

- No Internet Required:
    Operates offline, making it ideal for secure environments or areas with limited connectivity.

- LLM-Powered Intelligence:
    Leverages a Large Language Model to provide natural language understanding and context-aware responses.

- Extensible via MCP:
    Add new skills and capabilities using the Model Context Protocol (MCP), enabling tailored functionality to meet specific needs.

- Privacy-Focused:
    The LLM can be hosted locally, ensuring that no data ever leaves the local network.


# Installation
This application is build to run on a kubernetes cluster. The `infrastructure/helm` directory contains a helm chart for easy deployment.

## Configuration
Here is an explanation of the configuration options available through the `infrastructure/helm/values.yaml` file:

### Pull Secret
|Key|Default value|Explanation|
|---|---|---|
|`ghcrIo.username`|-|Your Ghcr username. This value is used to create a pull secret so the images can be pulled.|
|`ghcrIo.pat`|-|Your Ghcr pat. This value is used to create a pull secret so the images can be pulled.|
|`ghcrIo.email`|-|Your Ghcr username. This value is used to create a pull secret so the images can be pulled.|

### Ingress
|Key|Default value|Explanation|
|---|---|---|
|`assistant.ingress.enabled`|`true`|Enables or disables the ingress.|
|`assistant.ingress.host`|`assistant.localhost`|The host for the ingress.|

### Egress
|Key|Default value|Explanation|
|---|---|---|
|`assistant.egress.enabled`|`true`|Enables or disables egress for the assistant deployment.|
|`assistant.egress.allowedHosts`|`[10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16]`|List of CIDR blocks that the assistant can access.|
|`mcpServers.deployments[x].egress.enabled`|`false`|Enables or disables egress for a specific MCP server deployment.|
|`mcpServers.deployments[x].egress.allowedHosts`|`[]`|List of CIDR blocks that the MCP server can access.|

By default, the assistant has egress enabled to internal networks (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16) to access configured MCP servers. MCP servers have egress disabled by default for security.

### Prompts
|Key|Default value|Explanation|
|---|---|---|
|`assistant.settings.prompt.SETTINGS_PROMPTS_REPHRASE_QUESTION_SYSTEM_PROMPT`|`Your job is to rephrase the questions so they contain all the relevant information from the history required to answer the question.`|The system prompt used for rephrasing of the initial question. Usable placeholders are: `question`,`history`|
|`assistant.settings.prompt.SETTINGS_PROMPTS_REPHRASE_QUESTION_USER_PROMPT`|`Question: {question}\nHistory: {history}\nAdditional Information: {additional_info}`|The user prompt used for rephrasing of the initial question. Usable placeholders are: `question`,`history`,`additional_info`|
|`assistant.settings.prompt.SETTINGS_PROMPTS_REPHRASE_ANSWER_SYSTEM_PROMPT`|`You are James, a butler of the aristocracy.\nYou will get asked questions and will be provided with the correct answer.\nHowever the answer might not be worded suitable for your master. Your job is to rephrase the answer in a way that is suitable for your master.\nAnswer in the following language: {question_language}`|The system prompt used for rephrasing the final answer. Usable placeholders are: `question`,`history`, `question_language`,`additional_info`,`raw_answer`|
|`assistant.settings.prompt.SETTINGS_PROMPTS_REPHRASE_ANSWER_USER_PROMPT`|`Question: {question}\nAnswer: {raw_answer}\nAdditional Information: {additional_info}`|The user prompt used for rephrasing the final answer. Usable placeholders are: `question`,`history`, `question_language`,`additional_info`,`raw_answer`|
|`assistant.settings.prompt.SETTINGS_PROMPTS_PREPROCESSING_SYSTEM_PROMPT`|`You are the preprocessing stage of a chat assistant. You receive the question a user asked. Rewrite the question so that it is clear and self-contained, and answer with the rewritten question only.`|The system prompt of the preprocessing stage. This stage runs before language detection and question rephrasing and prepares the question for the following graph steps.|
|`assistant.settings.prompt.SETTINGS_PROMPTS_POSTPROCESSING_SYSTEM_PROMPT`|`You are the postprocessing stage of a chat assistant. You receive the answer generated for a user question. Shape the answer so that it is suitable to present to the user, and answer with the shaped answer only.`|The system prompt of the postprocessing stage. This stage runs after the answer rephrasing and shapes the answer that is presented to the user. The stage can run on an optional SystemOne model (`SETTINGS_SYSTEM_ONE_*` environment variables) that limits the tools available to the stage LLM and filters the MCP servers available to the stage when the stage LLM is created; without one it runs on the main LLM. The chat graph consults the same model at invocation to determine whether the user's goal can be reached at all with the available MCP servers; an unreachable goal skips the stages up to the answer generation and is answered that no MCP servers are currently available to help.|

### LLM Settings
|Key|Default value|Explanation|
|---|---|---|
|`assistant.settings.openai.SETTINGS_OPENAI_MODEL`|`qwen3:4b`|The used LLM.|
|`assistant.settings.openai.SETTINGS_OPENAI_BASE_URL`|`http://ollama:11434/v1`|The host of the LLM provider. Defaults to the ollama instance that can be installed using this helm chart.|
|`assistant.settings.openai.SETTINGS_OPENAI_API_KEY`|`changeme`|The apikey for the LLM provider. If ollama is used this value is not required.|

### Other Settings
|Key|Default value|Explanation|
|---|---|---|
|`SETTINGS_SYSTEM_ONE_MODEL`|-|(Optional, environment variable — not rendered by the helm chart) Model name of the SystemOne model used by the preprocessing/postprocessing stages and consulted by the chat graph at invocation to determine whether the user's goal can be reached at all with the available MCP servers. When unset, the stages run on the main LLM and no goal-reachability determination is made.|
|`SETTINGS_SYSTEM_ONE_BASE_URL`|-|(Optional, environment variable — not rendered by the helm chart) Base URL of the SystemOne model provider.|
|`SETTINGS_SYSTEM_ONE_API_KEY`|-|(Optional, environment variable — not rendered by the helm chart) API key of the SystemOne model provider.|
|`assistant.settings.additionalInformation`|`Fun Fact: Your source code is available under Apache2 license`|Additional information that is given to the LLM. This can be things like, the position of the home, the name of the user, etc. This value is loaded as a string, there are no requirements on the format.|

### Subagents
This configuration is for configuring special subagent. This configuration is optional.
It allows for a sepcial system prompt and can reduce the context the main agent.
All subagents settings are an array under the key `subagents.subagents`. In this explanation the array-index will be replaced with `x`.
If subagents are used none of their settings are optional.

|Key|Explanation|
|---|---|
|`subagents.subagents[x].name`|The name of the subagent. Is used in the configuration of the mcp-servers to give the subagent the correct tools.|
|`subagents.subagents[x].description`|Description of the purpose of the subagent. Is used by the main agent to know which tasks the subagent can perform.|
|`subagents.subagents[x].system_prompt`|The system prompt of the subagent.|

### MCP Server
This configuration is for the available skills in the chat assistant. By default [this](https://github.com/MelvinKl/mcp-weather) mcp server for weather information is configured. Keep in mind that this mcp server requires the geo coordinates of the location you want a weather forecast for.
An example prompt using this mcp server would be:
```
"How is the weather at latitude:49.0148,longitude:8.4?"
```

The 'mcpServers' configuration consists of two subsections:
#### Deployments
This section governs the deployment of additional mcp server. If the mcp server you want to use is alread deployed you can skip this section.
Each deployment should be an array item containing the following information:

|Key|Default value|Explanation|
|---|---|---|
|`name`|`weather`|Name of the MCP server to deploy|
|`port`|`8080`|Port of the MCP server|
|`image`|`ghcr.io/melvinkl/mcp-weather/server:latest`|Image of the MCP server|
|`command`|`["uv","run","python","src/main.py"]`|(Optional) Run command for the MCP server|
|`agent`|-|(Optional) Decides which agent will get this tool: a subagent name gives the tool to that subagent, and `preprocessing` or `postprocessing` gives the tool to the respective question answering stage. If not set, the main agent will receive the tool.|
|`config`|`{}`|(Optional) Arbitrary key/value pairs saved as a kubernetes ConfigMap and injected as env vars into the MCP server.|
|`secrets`|`TRANSPORT: sse`|Values that will be saved as a kubernetes secret and injected as env vars into the MCP server.|
|`egress`|`{enabled: false, allowedHosts: []}`|(Optional) Egress policy for the MCP server deployment; see the Egress section above.|

#### Servers
This section configures the connection to the used MCP servers.
Each MCP server should be an array item containing the following information:

|Key|Default value|Explanation|
|---|---|---|
|`name`|`weather`|Name of the MCP server|
|`url`|`http://weather:8080/sse`|Connection URL of the MCP server|
|`transport`|`sse`|Connection protocol used (`sse`, `stdio`, ...)|
|`headers`|-|Optional. Dictionary of additional values to send as headers to the server|
|`command`|-|(Optional) Command used to launch a stdio server|
|`args`|`[]`|(Optional) Arguments used to launch a stdio server|
|`env`|-|(Optional) Reserved field of the server model; currently not consumed by the assistant's mcp client|
|`agent`|-|(Optional) Assigns the server's tools to a subagent name or to the `preprocessing`/`postprocessing` stage. If not set, the main agent receives the tools.|

### Ollama
Ollama can be used as a local LLM provider. For a full overview of available configuration options please see [here](https://github.com/otwld/ollama-helm)

|Key|Default value|Explanation|
|---|---|---|
|`ollama.enabled`|`true`|Enables or disables the Ollama deployment|

## Directory Structure
The repository is organized as follows:

### `assistant`
* The chat assistant API and its endpoints. This includes an OpenAI compatible chat completion endpoint and a modular assistant endpoint.

### `infrastructure/helm`
* Contains the Helm chart for deploying the chat assistant to a Kubernetes cluster.

### `infrastructure/local/create_local_env.sh`
* Setup script for creating a local k3d cluster for development purposes.

### `.vscode` and `.devcontainer`
* Contain configuration files for debugging with Visual Studio Code and developing in a devcontainer, respectively.

## Getting Started
To get started with the chat assistant, follow these steps:

1. Create a new Kubernetes cluster using `infrastructure/local/create_local_env.sh`.
2. Create a `.env` file in the root of the repository with the required secrets.
3. Use `Tiltfile` to start the chat assistant application.
4. When using `Tiltfile` with the debug flag enabled, the assistant container waits for a debugger client to connect.

## Development
This repository provides a `Tiltfile` for local development. It supports live-reloading for the assistant component and easy debugging.
