from __future__ import annotations

from uuid import uuid4

import pytest
from agno.run import RunContext

from app.config import Settings
from app.workspace_tools import OfficeWorkspaceTools, _resolve_in


@pytest.fixture
def tool_context(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path, script_timeout_seconds=10)
    settings.prepare_directories()
    monkeypatch.setattr("app.workspace_tools.get_settings", lambda: settings)
    context = RunContext(run_id="test-run", session_id=str(uuid4()))
    return OfficeWorkspaceTools(), context, settings


def test_workspace_text_round_trip_and_publish(tool_context):
    tools, context, settings = tool_context
    tools.write_workspace_text(context, "notes/brief.md", "# 项目简报")

    listing = tools.list_workspace_files(context)
    content = tools.read_workspace_text(context, "notes/brief.md")
    published = tools.publish_workspace_file(context, "notes/brief.md")

    assert "notes/brief.md" in listing
    assert "项目简报" in content
    assert "/backend/files/" in published
    assert (settings.workspaces_dir / context.session_id / "notes/brief.md").is_file()


def test_workspace_python_script_can_create_an_artifact(tool_context):
    tools, context, settings = tool_context
    tools.write_workspace_text(
        context,
        "build.py",
        "from pathlib import Path\nPath('result.txt').write_text('done', encoding='utf-8')\n",
    )
    result = tools.run_workspace_script(context, "build.py")

    assert '"returncode": 0' in result
    assert "result.txt" in result
    assert (settings.workspaces_dir / context.session_id / "result.txt").read_text() == "done"


def test_path_traversal_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        _resolve_in(tmp_path, "../secret.txt", must_exist=False)


def test_absolute_script_arguments_are_rejected():
    with pytest.raises(ValueError):
        OfficeWorkspaceTools._safe_args(["--outdir", "/tmp"])
