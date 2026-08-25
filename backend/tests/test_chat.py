from __future__ import annotations

import pytest
from ag_ui.core import EventType
from agno.models.message import Message
from agno.os.interfaces.agui.state import StreamState
from agno.run.agent import RunContentEvent, RunOutput
from agno.session.agent import AgentSession

from app.chat import WenshuRuntime, _run_content_with_reasoning, _session_conversation_messages
from app.config import Settings
from app.schemas import RuntimeSettingsUpdate


@pytest.fixture
def runtime(tmp_path, monkeypatch) -> WenshuRuntime:
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    monkeypatch.setattr("app.chat.get_settings", lambda: settings)
    return WenshuRuntime()


def test_runtime_builds_agent_with_configured_model(runtime):
    assert runtime.settings.app_name == "文枢"
    assert runtime.model.id == runtime.settings.main_model_id
    assert runtime.agent.id == "wenshu-office-agent"
    assert runtime.agent.model is runtime.model
    assert runtime.provider_status() == {
        "main_model": "configured",
        "office_skills": "ready",
    }
    assert set(runtime.skills.get_skill_names()) == {"docx", "pptx", "pdf", "xlsx"}
    blocked = runtime.skills._get_skill_script("xlsx", "recalc.py", execute=True)
    assert "Direct Skill execution is disabled" in blocked


async def test_apply_settings_hot_swaps_the_model(runtime):
    updated = RuntimeSettingsUpdate(
        main_model_base_url="https://chat.example.com/v1",
        main_model_id="example-chat-model",
        main_model_api_key="sk-example",
    )
    await runtime.apply_settings(updated)

    assert runtime.settings.main_model_id == "example-chat-model"
    assert runtime.settings.main_model_base_url == "https://chat.example.com/v1"
    assert runtime.settings.main_model_api_key == "sk-example"
    assert runtime.agent.model is runtime.model
    assert runtime.agent.model.id == "example-chat-model"


async def test_apply_settings_keeps_existing_key_when_blank(runtime):
    original_key = runtime.settings.main_model_api_key
    updated = RuntimeSettingsUpdate(
        main_model_base_url="https://chat.example.com/v1",
        main_model_id="example-chat-model",
        main_model_api_key=None,
    )
    await runtime.apply_settings(updated)

    assert runtime.settings.main_model_api_key == original_key


def _content_chunk(reasoning: str | None, content: str | None) -> RunContentEvent:
    return RunContentEvent(
        session_id="s1",
        agent_id="a1",
        agent_name="文枢",
        run_id="r1",
        content=content,
        reasoning_content=reasoning,
    )


def test_reasoning_deltas_become_reasoning_events_before_text():
    state = StreamState(thread_id="t1", run_id="r1")

    first = _run_content_with_reasoning(_content_chunk("先想想", None), state)
    assert [event.type for event in first] == [
        EventType.REASONING_START,
        EventType.REASONING_MESSAGE_START,
        EventType.REASONING_MESSAGE_CONTENT,
    ]

    second = _run_content_with_reasoning(_content_chunk("再想想", None), state)
    assert [event.type for event in second] == [EventType.REASONING_MESSAGE_CONTENT]

    third = _run_content_with_reasoning(_content_chunk(None, "答案是 42"), state)
    assert [event.type for event in third] == [
        EventType.REASONING_MESSAGE_END,
        EventType.REASONING_END,
        EventType.TEXT_MESSAGE_START,
        EventType.TEXT_MESSAGE_CONTENT,
    ]
    assert state.reasoning_message_id is None


def test_content_chunks_without_reasoning_stay_unchanged():
    state = StreamState(thread_id="t2", run_id="r2")

    events = _run_content_with_reasoning(_content_chunk(None, "纯文本回答"), state)

    assert [event.type for event in events] == [
        EventType.TEXT_MESSAGE_START,
        EventType.TEXT_MESSAGE_CONTENT,
    ]
    assert state.reasoning_message_id is None


def test_agno_session_history_restores_reasoning_before_assistant_content():
    session = AgentSession(
        session_id="session-1",
        runs=[
            RunOutput(
                run_id="run-1",
                agent_id="agent-1",
                messages=[
                    Message(id="user-1", role="user", content="创建周报"),
                    Message(
                        id="assistant-1",
                        role="assistant",
                        reasoning_content="先读取 DOCX Skill，再生成并验证文档。",
                        content="我来创建周报。",
                    ),
                    Message(id="tool-1", role="tool", content="完成"),
                ],
            )
        ],
    )

    history = _session_conversation_messages(session)

    assert [message.role for message in history] == ["user", "reasoning", "assistant"]
    assert history[1].content == "先读取 DOCX Skill，再生成并验证文档。"
    assert history[2].content == "我来创建周报。"


def test_runtime_recovers_reasoning_from_legacy_session_table(runtime):
    session = AgentSession(
        session_id="legacy-session",
        agent_id="agent-1",
        created_at=1,
        updated_at=1,
        runs=[
            RunOutput(
                run_id="legacy-run",
                agent_id="agent-1",
                messages=[
                    Message(id="user-legacy", role="user", content="生成预算"),
                    Message(
                        id="assistant-legacy",
                        role="assistant",
                        reasoning_content="先建立公式和条件格式。",
                        content="预算已完成。",
                    ),
                ],
            )
        ],
    )
    runtime.legacy_db.upsert_session(session)

    history = runtime.conversation_history("legacy-session")

    assert [message.role for message in history] == ["user", "reasoning", "assistant"]
