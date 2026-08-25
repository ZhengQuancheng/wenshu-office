from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
RUNTIME_CONFIG_FIELDS = {"main_model_base_url", "main_model_id"}
SECRET_CONFIG_FIELDS = {"main_model_api_key"}

# Smooth upgrades from the older DeepSeek-only variable names.
LEGACY_RUNTIME_FIELD_MAP = {
    "deepseek_base_url": "main_model_base_url",
    "deepseek_model": "main_model_id",
    "deepseek_api_key": "main_model_api_key",
}


class Settings(BaseSettings):
    """Runtime configuration loaded from environment and local UI overrides."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "文枢"
    app_env: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    frontend_origin: str = "http://localhost:3000"

    main_model_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("MAIN_MODEL_API_KEY", "DEEPSEEK_API_KEY"),
    )
    main_model_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias=AliasChoices("MAIN_MODEL_BASE_URL", "DEEPSEEK_BASE_URL"),
    )
    main_model_id: str = Field(
        default="deepseek-v4-flash",
        validation_alias=AliasChoices("MAIN_MODEL_ID", "DEEPSEEK_MODEL"),
    )

    data_dir: Path = ROOT_DIR / "data"

    max_upload_mb: int = 50
    max_attachment_chars: int = 50_000
    script_timeout_seconds: int = 90
    max_tool_output_chars: int = 30_000

    @field_validator("main_model_base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def conversations_dir(self) -> Path:
        return self.data_dir / "conversations"

    @property
    def sqlite_file(self) -> Path:
        return self.data_dir / "chat.db"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def prepare_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.conversations_dir.mkdir(parents=True, exist_ok=True)
        self.workspaces_dir.mkdir(parents=True, exist_ok=True)


def get_runtime_config_file() -> Path:
    configured = os.environ.get("WENSHU_RUNTIME_CONFIG_FILE")
    return Path(configured).expanduser() if configured else ROOT_DIR / "data" / "runtime-config.json"


def load_runtime_config() -> dict[str, Any]:
    path = get_runtime_config_file()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    migrated = {
        key: value
        for key, value in payload.items()
        if key in RUNTIME_CONFIG_FIELDS or key in SECRET_CONFIG_FIELDS
    }
    for legacy_field, replacement in LEGACY_RUNTIME_FIELD_MAP.items():
        if replacement not in migrated and legacy_field in payload:
            value = payload[legacy_field]
            if legacy_field == "deepseek_base_url" and isinstance(value, str):
                value = value.rstrip("/")
            migrated[replacement] = value
    return migrated


def save_runtime_config(settings: Settings, secret_updates: dict[str, str | None]) -> None:
    path = get_runtime_config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_runtime_config()
    payload = {field: getattr(settings, field) for field in sorted(RUNTIME_CONFIG_FIELDS)}
    for field in SECRET_CONFIG_FIELDS:
        replacement = secret_updates.get(field)
        if replacement:
            payload[field] = replacement
        elif field in existing:
            payload[field] = existing[field]

    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    path.chmod(0o600)


@lru_cache
def get_settings() -> Settings:
    settings = Settings(**load_runtime_config())
    settings.prepare_directories()
    return settings
