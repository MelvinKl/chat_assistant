import json
import os
import re

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_SUBSTITUTION_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _substitute(text: str, server_name: str) -> str:
    """
    Expand ${VAR} and ${VAR:-default} placeholders from environment variables.

    Raises a clear error for a placeholder that has neither a set environment
    variable nor a default — a mis-configured MCP server should fail at startup
    with an explicit message, not a silently wrong credential.
    """

    def _repl(match: re.Match) -> str:
        var, default = match.group(1), match.group(2)
        if var in os.environ:
            return os.environ[var]
        if default is not None:
            return default
        raise ValueError(
            f"MCP server '{server_name}': environment variable {var} is not set "
            "(the MCP settings file uses ${%s} without a default)" % var
        )

    return _SUBSTITUTION_PATTERN.sub(_repl, text)


class MCPServer(BaseModel):
    url: str = ""
    name: str
    command: str = ""
    args: list[str] = []
    env: str = ""
    transport: str
    agent: str | None = None
    headers: dict[str, str] | None = None


class MCPSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SETTINGS_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    servers: list[MCPServer] = Field()


def load_mcp_settings_from_json(
    json_file_path="/config/mcp/SETTINGS_MCP_SERVERS",
) -> MCPSettings:
    # Check for environment variable override
    path = os.environ.get("MCP_SETTINGS_PATH", json_file_path)

    try:
        with open(path, "r") as f:
            data = json.load(f)

        raw_servers = data.get("servers", [])

        servers = []
        for raw in raw_servers:
            name = raw.get("name", "(unnamed)")
            raw = dict(raw)
            raw["url"] = _substitute(raw.get("url", ""), name)
            raw["command"] = _substitute(raw.get("command", ""), name)
            raw["env"] = _substitute(raw.get("env", ""), name)
            raw["args"] = [_substitute(arg, name) for arg in raw.get("args", [])]
            if raw.get("headers"):
                raw["headers"] = {
                    key: _substitute(value, name) for key, value in raw["headers"].items()
                }
            servers.append(raw)

        cleaned_data = {"servers": servers}
        return MCPSettings(**cleaned_data)
    except FileNotFoundError:
        return MCPSettings(servers=[])
    except json.JSONDecodeError as e:
        raise ValueError("MCP settings file contains invalid JSON") from e
