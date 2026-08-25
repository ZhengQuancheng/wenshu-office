from __future__ import annotations

import json
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from app.config import Settings, get_settings
from app.schemas import (
    Conversation,
    ConversationCreate,
    ConversationSummary,
    ConversationUpdate,
)

MAX_STORED_MESSAGES = 400


def now_utc() -> datetime:
    return datetime.now(UTC)


class ConversationStore:
    """Atomic JSON store: every conversation is one self-contained file."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()

    @staticmethod
    def _validated_id(value: str) -> str:
        try:
            return str(UUID(value))
        except ValueError as exc:
            raise ValueError("无效的标识符") from exc

    def _conversation_path(self, conversation_id: str) -> Path:
        return self.settings.conversations_dir / f"{self._validated_id(conversation_id)}.json"

    @staticmethod
    def _write_atomic(path: Path, payload: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(path)

    def list_conversations(self) -> list[ConversationSummary]:
        results: list[ConversationSummary] = []
        with self._lock:
            for path in self.settings.conversations_dir.glob("*.json"):
                try:
                    conversation = Conversation.model_validate_json(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                results.append(
                    ConversationSummary(
                        id=conversation.id,
                        title=conversation.title,
                        message_count=sum(
                            message.role != "reasoning" for message in conversation.messages
                        ),
                        created_at=conversation.created_at,
                        updated_at=conversation.updated_at,
                    )
                )
        return sorted(results, key=lambda item: item.updated_at, reverse=True)

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        path = self._conversation_path(conversation_id)
        if not path.is_file():
            return None
        with self._lock:
            return Conversation.model_validate_json(path.read_text(encoding="utf-8"))

    def save_conversation(self, conversation: Conversation) -> Conversation:
        payload = json.dumps(conversation.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        with self._lock:
            self._write_atomic(self._conversation_path(conversation.id), payload)
        return conversation

    def create_conversation(self, request: ConversationCreate) -> Conversation:
        timestamp = now_utc()
        conversation = Conversation(
            id=str(uuid4()),
            title=request.title,
            created_at=timestamp,
            updated_at=timestamp,
        )
        return self.save_conversation(conversation)

    def update_conversation(
        self, conversation_id: str, request: ConversationUpdate
    ) -> Conversation | None:
        conversation = self.get_conversation(conversation_id)
        if conversation is None:
            return None
        updates: dict[str, object] = {"updated_at": now_utc()}
        if request.title:
            updates["title"] = request.title
        if request.messages is not None:
            updates["messages"] = request.messages[-MAX_STORED_MESSAGES:]
        return self.save_conversation(conversation.model_copy(update=updates))

    def delete_conversation(self, conversation_id: str) -> bool:
        validated_id = self._validated_id(conversation_id)
        path = self.settings.conversations_dir / f"{validated_id}.json"
        if not path.is_file():
            return False
        with self._lock:
            path.unlink(missing_ok=True)
            shutil.rmtree(self.settings.workspaces_dir / validated_id, ignore_errors=True)
        return True


store = ConversationStore()
