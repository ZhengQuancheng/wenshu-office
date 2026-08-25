from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ConversationRole = Literal["user", "assistant", "reasoning"]


class ConversationMessage(BaseModel):
    id: str
    role: ConversationRole
    content: str


class Conversation(BaseModel):
    id: str
    title: str
    messages: list[ConversationMessage] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationCreate(BaseModel):
    title: str = Field(default="新对话", min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip() or "新对话"


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    messages: list[ConversationMessage] | None = None

    @field_validator("title")
    @classmethod
    def strip_optional_title(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class PublicConfig(BaseModel):
    app_name: str
    model: str
    credentials: dict[str, bool]


class HealthResponse(BaseModel):
    status: str
    services: dict[str, str]


class RuntimeSettingsView(BaseModel):
    main_model_base_url: str
    main_model_id: str
    credentials: dict[str, bool]


class RuntimeSettingsUpdate(BaseModel):
    main_model_base_url: str = Field(min_length=8, max_length=500)
    main_model_id: str = Field(min_length=1, max_length=200)
    main_model_api_key: str | None = Field(default=None, max_length=1000, repr=False)

    @field_validator("main_model_base_url")
    @classmethod
    def validate_provider_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("服务地址必须以 http:// 或 https:// 开头")
        return normalized

    @field_validator("main_model_id")
    @classmethod
    def strip_model_id(cls, value: str) -> str:
        return value.strip()

    @field_validator("main_model_api_key", mode="before")
    @classmethod
    def normalize_optional_key(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class ConnectionTestResult(BaseModel):
    component: Literal["main_model"]
    ok: bool
    message: str
    latency_ms: int


class ParsedFile(BaseModel):
    id: str
    name: str
    kind: str
    size: int
    char_count: int
    truncated: bool = False
    text: str
    path: str
    download_url: str


class WorkspaceFile(BaseModel):
    name: str
    path: str
    kind: str
    size: int
    modified_at: datetime
    download_url: str
