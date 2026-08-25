from __future__ import annotations

import pytest

from app.config import Settings
from app.schemas import ConversationCreate, ConversationMessage, ConversationUpdate
from app.store import ConversationStore


@pytest.fixture
def store(tmp_path) -> ConversationStore:
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    return ConversationStore(settings)


def test_conversations_are_listed_most_recently_updated_first(store):
    first = store.create_conversation(ConversationCreate(title="第一个对话"))
    second = store.create_conversation(ConversationCreate(title="第二个对话"))

    store.update_conversation(first.id, ConversationUpdate(title="改过名的对话"))

    listed = store.list_conversations()
    assert [item.id for item in listed] == [first.id, second.id]
    assert listed[0].title == "改过名的对话"


def test_conversation_messages_round_trip(store):
    conversation = store.create_conversation(ConversationCreate(title="新对话"))

    updated = store.update_conversation(
        conversation.id,
        ConversationUpdate(
            title="学习计划",
            messages=[
                ConversationMessage(id="m1", role="user", content="帮我规划学习计划"),
                ConversationMessage(id="m2", role="reasoning", content="先拆解目标与时间范围"),
                ConversationMessage(id="m3", role="assistant", content="好的，以下是三周计划……"),
            ],
        ),
    )

    assert updated is not None
    assert updated.title == "学习计划"
    assert [message.id for message in updated.messages] == ["m1", "m2", "m3"]
    fetched = store.get_conversation(conversation.id)
    assert fetched is not None
    assert fetched.messages[1].role == "reasoning"
    assert fetched.messages[1].content == "先拆解目标与时间范围"
    assert fetched.messages[2].content == "好的，以下是三周计划……"
    assert store.list_conversations()[0].message_count == 2


def test_deleting_a_conversation_removes_its_file(store):
    conversation = store.create_conversation(ConversationCreate(title="要删的对话"))
    workspace = store.settings.workspaces_dir / conversation.id
    workspace.mkdir(parents=True)
    (workspace / "draft.docx").write_bytes(b"draft")

    assert store.delete_conversation(conversation.id) is True
    assert not workspace.exists()
    assert store.get_conversation(conversation.id) is None
    assert store.list_conversations() == []
    assert store.delete_conversation(conversation.id) is False


def test_invalid_identifiers_are_rejected(store):
    with pytest.raises(ValueError):
        store.get_conversation("not-a-uuid")
