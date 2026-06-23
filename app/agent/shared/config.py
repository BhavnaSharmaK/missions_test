from pathlib import Path

import pydantic
import pydantic_settings


class Config(pydantic_settings.BaseSettings):
    """Environment-driven configuration for the agent service."""

    app_path: Path = Path("app/agent")
    agent_url: pydantic.AnyHttpUrl = pydantic.Field(
        default=pydantic.AnyHttpUrl("http://localhost:8000"),
    )
    genai_api_key: str | None = pydantic.Field(default=None)
    genai_gateway_url: str | None = pydantic.Field(
        default=None,
        description="OpenAI-compatible gateway base URL passed to LiteLLM.",
    )

    model_config = pydantic_settings.SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


config = Config()
