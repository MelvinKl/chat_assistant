# 6. System Context

## 6.1 Technical System Context

```mermaid
flowchart LR
    subgraph outside["Outside the cluster"]
        GH[GitHub repository<br/>this tree]
        FACTORY["code-weaver factory<br/>(reusable workflow, pinned version tag)"]
        RUNNER["code-weaver runner<br/>(self-hosted; pi pre-installed & configured)"]
        GHCR[ghcr.io image registry]
    end

    subgraph cluster["Kubernetes cluster (k3d locally)"]
        INGRESS[nginx ingress]
        SVC["Service 'assistant' :8080"]
        ASST["assistant deployment<br/>(FastAPI app, uvicorn)"]
        LLM["external OpenAI-compatible LLM<br/>provider (qwen3:4b)"]
        MCPW["mcp server deployments<br/>(e.g. weather, homeassistant)<br/>egress policy off by default"]
        TLS[cert-manager Certificate<br/>for the ingress host]
    end

    USER[end user / OpenAI client] -->|HTTPS| INGRESS
    INGRESS --> SVC --> ASST
    ASST -->|OpenAI API :11434/v1| LLM
    ASST -->|MCP sse/stdio, tools| MCPW
    MCPW -->|MCP sampling| ASST
    ASST -.->|pull secret, egress: internal CIDRs only| GHCR
    FACTORY -->|clones runtime tree at main| RUNNER
    RUNNER -->|labelled issues -> PRs| GH
    FACTORY -.->|secrets: GH_TOKEN, PI_*, EXTENSION_ENV| RUNNER
    INGRESS --- TLS
```

The assistant deployment talks to exactly two kinds of neighbours: an **external
OpenAI-compatible LLM provider** (configured via `SETTINGS_OPENAI_BASE_URL` —
the chart no longer installs an ollama subchart) and the **configured MCP servers**
(over sse or stdio, for tool loading at startup, for the periodic health probe,
and — where a server requests it — for serving the LLM back through MCP sampling). Outbound traffic
is governed by the chart's egress network policies: the assistant pod is
allowed only the internal CIDR ranges by default, and MCP server pods have
egress disabled by default.

From outside the cluster, the system touches:

* **ghcr.io** — pulling the assistant and the MCP server images (pull secret
  rendered from the `ghcrIo` values);
* **GitHub** — the CI jobs (test & lint on pull requests to `main`, the
  image build & push on pushes to `main`) and the code-weaver factory;
* **the code-weaver factory** — a reusable workflow pinned to a version tag of
  `MelvinKl/code-weaver`; its job runs on the dedicated self-hosted
  `code-weaver` runner, which must have `pi` pre-installed and configured,
  clones the factory's runtime tree from
  `main`, and works issues labeled `code-weaver` within a 25-loop /
  2000-minute budget on the `Qwen3.8` model.

## 6.2 Actors

See chapter 2 for the actor list (end user, developer, operator, code-weaver
factory, MCP servers, subagents). From the system-context perspective the
relevant interaction points are:

| Actor | Touches the system at |
|---|---|
| End user | the ingress → service → assistant HTTP API |
| Developer | the Tilt live-reload loop, the devcontainer, the `make` targets |
| Operator | the Helm release values and the cluster itself |
| Code-weaver factory | the repository (issues, plans, pull requests) |
| MCP servers | the assistant's MCP client connections (tools in, sampling offered) |
