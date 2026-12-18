"""Application configuration.

Values come from environment variables or a local, git-ignored `.env` file. Nothing here
requires credentials: offline tests construct `Settings(_env_file=None)` and run without any
cloud configuration. Secret values are held as `SecretStr` so they never appear in reprs,
logs or serialized output.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Keys required for live (paid) connectivity. Mirrors .env.example.
LIVE_REQUIRED_KEYS: tuple[str, ...] = (
    "AZURE_AI_PROJECT_ENDPOINT",
    "AZURE_OPENAI_ENDPOINT",
    "FOUNDRY_SMALL_MODEL_DEPLOYMENT",
    "FOUNDRY_LARGE_MODEL_DEPLOYMENT",
    "FOUNDRY_EMBEDDING_DEPLOYMENT",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["development", "test", "staging", "production"] = Field(
        default="development", validation_alias="CG_ENVIRONMENT"
    )

    # Azure AI Foundry (Microsoft Entra ID auth; no API keys).
    azure_ai_project_endpoint: str | None = None
    azure_openai_endpoint: str | None = None
    foundry_small_model_deployment: str | None = None
    foundry_large_model_deployment: str | None = None
    foundry_embedding_deployment: str | None = None

    # Langfuse Cloud.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str | None = None

    # Phase 5 application (local demo). The dev-auth secret signs local demo tokens; the app
    # refuses to start without it or outside development/test.
    cg_dev_auth_secret: SecretStr | None = None
    cg_app_db_path: str = "data/private/app.db"
    cg_api_base_url: str = "http://127.0.0.1:8000"

    def missing_live_keys(self) -> list[str]:
        """Names (never values) of live-connectivity settings that are unset."""
        return [key for key in LIVE_REQUIRED_KEYS if getattr(self, key.lower()) in (None, "")]

    @property
    def live_ready(self) -> bool:
        return not self.missing_live_keys()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
