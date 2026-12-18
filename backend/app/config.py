"""Backend settings loaded from KAVACH_* environment variables or the repo-root .env.

Defaults match .env.example. Relative paths resolve from the repository root,
not the current working directory.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
OLLAMA_LOOPBACK_URL = "http://127.0.0.1:11434"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="forbid",
        frozen=True,
    )

    db_path: Path = Field(Path("./data/kavach.sqlite3"), validation_alias="KAVACH_DB")
    trust_registry_path: Path = Field(
        Path("./data/trusted_publishers.json"), validation_alias="KAVACH_TRUST_REGISTRY"
    )
    cedar_bin: str = Field("cedar", min_length=1, validation_alias="KAVACH_CEDAR_BIN")
    policy_path: Path = Field(
        Path("./backend/policies/policy.cedar"), validation_alias="KAVACH_POLICY"
    )
    schema_path: Path = Field(
        Path("./backend/policies/schema.cedarschema"), validation_alias="KAVACH_SCHEMA"
    )
    model: str = Field("gemma4:e2b", min_length=1, validation_alias="KAVACH_MODEL")
    ollama_url: str = Field(OLLAMA_LOOPBACK_URL, validation_alias="KAVACH_OLLAMA_URL")
    ai_timeout: int = Field(60, gt=0, le=60, validation_alias="KAVACH_AI_TIMEOUT")
    max_upload_bytes: int = Field(
        1_048_576, gt=0, le=1_048_576, validation_alias="KAVACH_MAX_UPLOAD_BYTES"
    )
    session_minutes: int = Field(60, gt=0, le=60, validation_alias="KAVACH_SESSION_MINUTES")

    @field_validator("db_path", "trust_registry_path", "policy_path", "schema_path")
    @classmethod
    def _resolve_path(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @field_validator("cedar_bin")
    @classmethod
    def _resolve_cedar_bin(cls, value: str) -> str:
        # A bare name is looked up on PATH; anything with a separator is a path.
        if "/" not in value and "\\" not in value:
            return value
        path = Path(value)
        return str(path if path.is_absolute() else (REPO_ROOT / path).resolve())

    @field_validator("ollama_url")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        if value.rstrip("/") != OLLAMA_LOOPBACK_URL:
            raise ValueError(f"KAVACH_OLLAMA_URL must be {OLLAMA_LOOPBACK_URL}")
        return OLLAMA_LOOPBACK_URL


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
