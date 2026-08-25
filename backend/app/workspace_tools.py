from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

from agno.run import RunContext
from agno.tools import Toolkit

from app.config import get_settings
from app.files import extract_text, workspace_dir

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = PROJECT_ROOT / "skills"
TEXT_EXTENSIONS = {".css", ".csv", ".html", ".js", ".json", ".md", ".py", ".svg", ".txt", ".xml"}
OFFICE_EXTENSIONS = {".docx", ".pdf", ".pptx", ".xlsm", ".xlsx", ".xltx"}
SKILL_NAMES = {"docx", "pdf", "pptx", "xlsx"}


def _session_id(run_context: RunContext) -> str:
    if not run_context.session_id:
        raise ValueError("当前 AG-UI 会话没有 session_id")
    return run_context.session_id


def _workspace(run_context: RunContext) -> Path:
    return workspace_dir(get_settings(), _session_id(run_context))


def _resolve_in(root: Path, relative_path: str, *, must_exist: bool = True) -> Path:
    normalized = relative_path.strip().replace("\\", "/").lstrip("/")
    if not normalized or normalized in {".", ".."}:
        raise ValueError("请提供工作区内的相对文件路径")
    candidate = (root / normalized).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError("路径必须位于当前对话工作区内")
    if must_exist and not candidate.is_file():
        raise ValueError(f"文件不存在：{normalized}")
    return candidate


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {
        path.relative_to(root).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def _limited(value: str) -> tuple[str, bool]:
    limit = get_settings().max_tool_output_chars
    return (value[:limit], True) if len(value) > limit else (value, False)


def _result(
    completed: subprocess.CompletedProcess[str],
    root: Path,
    before: dict[str, tuple[int, int]],
) -> str:
    after = _snapshot(root)
    changed = sorted(path for path, stat in after.items() if before.get(path) != stat)
    stdout, stdout_truncated = _limited(completed.stdout)
    stderr, stderr_truncated = _limited(completed.stderr)
    return json.dumps(
        {
            "returncode": completed.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "stdout_truncated": stdout_truncated,
            "stderr_truncated": stderr_truncated,
            "created_or_changed_files": changed,
        },
        ensure_ascii=False,
    )


class OfficeWorkspaceTools(Toolkit):
    """Conversation-scoped file and script tools used by the document skills."""

    def __init__(self) -> None:
        super().__init__(
            name="office_workspace",
            tools=[
                self.list_workspace_files,
                self.inspect_workspace_file,
                self.read_workspace_text,
                self.write_workspace_text,
                self.run_workspace_script,
                self.run_skill_script,
                self.read_skill_resource,
                self.publish_workspace_file,
            ],
        )

    def list_workspace_files(self, run_context: RunContext) -> str:
        """List every file available in the current conversation's private workspace."""
        root = _workspace(run_context)
        files = []
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.is_symlink():
                files.append(
                    {
                        "path": path.relative_to(root).as_posix(),
                        "size": path.stat().st_size,
                        "download_url": self._download_url(run_context, path.relative_to(root)),
                    }
                )
        return json.dumps({"files": files}, ensure_ascii=False)

    def inspect_workspace_file(
        self,
        run_context: RunContext,
        relative_path: str,
        max_chars: int = 20_000,
    ) -> str:
        """Extract a readable preview from a PDF, DOCX, PPTX, XLSX or text file.

        Args:
            relative_path: Path returned by list_workspace_files.
            max_chars: Maximum preview characters, from 1000 to 30000.
        """
        root = _workspace(run_context)
        path = _resolve_in(root, relative_path)
        if path.suffix.lower() not in OFFICE_EXTENSIONS | TEXT_EXTENSIONS:
            raise ValueError("该文件类型不支持文本预览")
        content = extract_text(path.read_bytes(), path.name)
        limit = max(1_000, min(max_chars, 30_000))
        truncated = len(content) > limit
        return json.dumps(
            {
                "path": path.relative_to(root).as_posix(),
                "content": content[:limit],
                "truncated": truncated,
            },
            ensure_ascii=False,
        )

    def read_workspace_text(self, run_context: RunContext, relative_path: str) -> str:
        """Read a UTF-8 text, Markdown, CSV, JSON, HTML, XML, Python or JavaScript file."""
        root = _workspace(run_context)
        path = _resolve_in(root, relative_path)
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            raise ValueError("该工具只读取文本或脚本文件；办公文件请使用 inspect_workspace_file")
        content, truncated = _limited(path.read_text(encoding="utf-8"))
        return json.dumps({"content": content, "truncated": truncated}, ensure_ascii=False)

    def write_workspace_text(
        self,
        run_context: RunContext,
        relative_path: str,
        content: str,
    ) -> str:
        """Create or replace a text, data, Python or JavaScript file in this workspace.

        Use this to write generator scripts, then call run_workspace_script. Binary office
        files must be produced by a script, not written through this tool.
        """
        root = _workspace(run_context)
        path = _resolve_in(root, relative_path, must_exist=False)
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            raise ValueError("只允许写入文本、数据或脚本文件")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return json.dumps(
            {"path": path.relative_to(root).as_posix(), "chars": len(content)},
            ensure_ascii=False,
        )

    def run_workspace_script(
        self,
        run_context: RunContext,
        relative_path: str,
        args: list[str] | None = None,
        timeout_seconds: int | None = None,
    ) -> str:
        """Run a Python or Node.js generator script from the current workspace.

        Args:
            relative_path: A .py or .js path previously written in this workspace.
            args: Optional literal arguments; shell syntax and pipes are not supported.
            timeout_seconds: Maximum runtime, capped at 180 seconds.
        """
        root = _workspace(run_context)
        script = _resolve_in(root, relative_path)
        if script.suffix.lower() == ".py":
            command = [sys.executable, str(script)]
        elif script.suffix.lower() == ".js":
            command = ["node", str(script)]
        else:
            raise ValueError("只能执行 .py 或 .js 脚本")
        return self._run(command + self._safe_args(args), root, timeout_seconds)

    def run_skill_script(
        self,
        run_context: RunContext,
        skill_name: str,
        script_path: str,
        args: list[str] | None = None,
        timeout_seconds: int | None = None,
    ) -> str:
        """Run a bundled office skill's Python script against current workspace files.

        Args:
            skill_name: One of docx, pdf, pptx, xlsx.
            script_path: Relative path below that skill's scripts directory.
            args: Script arguments. Use workspace-relative paths; they run with the workspace as cwd.
        """
        if skill_name not in SKILL_NAMES:
            raise ValueError("未知 Skill；可用值：docx、pdf、pptx、xlsx")
        scripts_root = (SKILLS_ROOT / skill_name / "scripts").resolve()
        script = _resolve_in(scripts_root, script_path)
        if script.suffix.lower() != ".py":
            raise ValueError("Skill 执行器只允许运行 Python 脚本")
        return self._run(
            [sys.executable, str(script), *self._safe_args(args)],
            _workspace(run_context),
            timeout_seconds,
        )

    def read_skill_resource(
        self,
        skill_name: str,
        relative_path: str,
    ) -> str:
        """Read a bundled skill reference such as pdf/forms.md or pdf/reference.md."""
        if skill_name not in SKILL_NAMES:
            raise ValueError("未知 Skill；可用值：docx、pdf、pptx、xlsx")
        skill_root = (SKILLS_ROOT / skill_name).resolve()
        path = _resolve_in(skill_root, relative_path)
        if path.suffix.lower() not in {".md", ".txt"}:
            raise ValueError("只能读取 Skill 中的 Markdown 或文本参考资料")
        content, truncated = _limited(path.read_text(encoding="utf-8"))
        return json.dumps({"content": content, "truncated": truncated}, ensure_ascii=False)

    def publish_workspace_file(self, run_context: RunContext, relative_path: str) -> str:
        """Return a user-facing download link for a completed workspace artifact."""
        root = _workspace(run_context)
        path = _resolve_in(root, relative_path)
        relative = path.relative_to(root)
        return json.dumps(
            {
                "path": relative.as_posix(),
                "size": path.stat().st_size,
                "download_url": self._download_url(run_context, relative),
                "markdown": f"[下载 {path.name}]({self._download_url(run_context, relative)})",
            },
            ensure_ascii=False,
        )

    @staticmethod
    def _safe_args(args: list[str] | None) -> list[str]:
        values = args or []
        if len(values) > 40 or any("\x00" in value for value in values):
            raise ValueError("脚本参数无效或过多")
        for value in values:
            normalized = str(value).replace("\\", "/")
            if (
                normalized.startswith(("/", "file:"))
                or "=/" in normalized
                or ".." in normalized.split("/")
            ):
                raise ValueError("脚本参数中的路径必须相对于当前工作区")
        return [str(value) for value in values]

    @staticmethod
    def _download_url(run_context: RunContext, relative_path: Path) -> str:
        encoded_path = quote(relative_path.as_posix(), safe="/")
        return f"/backend/files/{_session_id(run_context)}/{encoded_path}"

    @staticmethod
    def _run(command: list[str], root: Path, timeout_seconds: int | None) -> str:
        settings = get_settings()
        timeout = max(5, min(timeout_seconds or settings.script_timeout_seconds, 180))
        before = _snapshot(root)
        environment: dict[str, Any] = dict(os.environ)
        environment["WENSHU_WORKSPACE"] = str(root)
        environment["WENSHU_SKILLS_DIR"] = str(SKILLS_ROOT)
        node_modules = PROJECT_ROOT / "node_modules"
        environment["NODE_PATH"] = str(node_modules)
        try:
            completed = subprocess.run(
                command,
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"脚本执行超过 {timeout} 秒，已停止") from exc
        return _result(completed, root, before)
