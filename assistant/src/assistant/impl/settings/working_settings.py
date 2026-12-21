from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkingSettings(BaseSettings):
    """The optional LLM the working node and the post-answer stage run on.

    A configured (non-empty) model gives the working node and the post-answer
    stage their own LLM — the fast tool-calling model — while the answer
    stage keeps the main LLM; an unconfigured working LLM falls back to the
    main LLM everywhere.
    """

    model_config = SettingsConfigDict(
        env_prefix="SETTINGS_WORKING_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    model: str = Field(default="")
    base_url: str = Field(default="")
    api_key: str = Field(default="")
