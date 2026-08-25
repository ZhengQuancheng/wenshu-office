from __future__ import annotations

from pathlib import Path

import pytest

import app.main as main_module
from app.config import Settings
from app.schemas import ConversationCreate, ConversationMessage, ConversationUpdate
from app.store import ConversationStore


def test_api_exposes_agui_upload_download_and_conversations():
    paths = set(main_module.app.openapi()["paths"])
    assert "/agui" in paths
    assert "/api/files/upload/{conversation_id}" in paths
    assert "/api/files/{conversation_id}/{relative_path}" in paths
    assert "/api/workspaces/{conversation_id}/files" in paths
    assert "/api/conversations" in paths


@pytest.mark.asyncio
async def test_workspace_file_can_be_listed_and_downloaded(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    test_store = ConversationStore(settings)
    conversation = test_store.create_conversation(ConversationCreate(title="下载测试"))
    workspace = settings.workspaces_dir / conversation.id
    workspace.mkdir(parents=True, exist_ok=True)
    content = b"wenshu-download-smoke"
    (workspace / "deliverable.pdf").write_bytes(content)
    (workspace / "generator.py").write_text("print('hidden')", encoding="utf-8")

    monkeypatch.setattr(main_module, "store", test_store)
    monkeypatch.setattr(main_module.runtime, "settings", settings)

    listing = await main_module.list_workspace_files(conversation.id)
    assert [item.name for item in listing] == ["deliverable.pdf"]

    download = await main_module.download_file(conversation.id, "deliverable.pdf")
    assert download.status_code == 200
    assert Path(download.path).read_bytes() == content
    assert 'filename="deliverable.pdf"' in download.headers["content-disposition"]


@pytest.mark.asyncio
async def test_get_conversation_prefers_agno_history_with_reasoning(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    test_store = ConversationStore(settings)
    conversation = test_store.create_conversation(ConversationCreate(title="思考恢复测试"))
    test_store.update_conversation(
        conversation.id,
        ConversationUpdate(
            messages=[ConversationMessage(id="user-json", role="user", content="创建周报")]
        ),
    )
    agent_history = [
        ConversationMessage(id="user-agno", role="user", content="创建周报"),
        ConversationMessage(id="reasoning-agno", role="reasoning", content="先加载技能"),
        ConversationMessage(id="assistant-agno", role="assistant", content="周报已完成"),
    ]

    monkeypatch.setattr(main_module, "store", test_store)
    monkeypatch.setattr(main_module.runtime, "conversation_history", lambda _: agent_history)

    restored = await main_module.get_conversation(conversation.id)

    assert [message.role for message in restored.messages] == ["user", "reasoning", "assistant"]
