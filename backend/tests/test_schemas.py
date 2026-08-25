from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import ConversationCreate, ConversationMessage, ConversationUpdate, RuntimeSettingsUpdate


def test_runtime_settings_update_normalizes_url_and_model():
    update = RuntimeSettingsUpdate(
        main_model_base_url=" https://chat.example.com/v1/ ",
        main_model_id=" chat-model ",
        main_model_api_key="  sk-test  ",
    )
    assert update.main_model_base_url == "https://chat.example.com/v1"
    assert update.main_model_id == "chat-model"
    assert update.main_model_api_key == "sk-test"


def test_runtime_settings_update_rejects_non_http_url():
    with pytest.raises(ValidationError):
        RuntimeSettingsUpdate(main_model_base_url="ftp://chat.example.com", main_model_id="chat")


def test_runtime_settings_update_turns_blank_key_into_none():
    update = RuntimeSettingsUpdate(
        main_model_base_url="https://chat.example.com",
        main_model_id="chat",
        main_model_api_key="   ",
    )
    assert update.main_model_api_key is None


def test_conversation_create_strips_title_and_keeps_default():
    assert ConversationCreate(title="  聊聊规划  ").title == "聊聊规划"
    assert ConversationCreate(title="   ").title == "新对话"
    assert ConversationCreate().title == "新对话"


def test_conversation_update_accepts_partial_payload():
    update = ConversationUpdate(messages=[])
    assert update.title is None
    assert update.messages == []


def test_conversation_message_accepts_reasoning_history():
    message = ConversationMessage(id="reasoning-1", role="reasoning", content="检查工作区文件")
    assert message.role == "reasoning"
