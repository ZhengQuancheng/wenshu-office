from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Literal

from agno.os.interfaces.agui import AGUI
from fastapi import FastAPI, File, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.chat import get_runtime
from app.config import get_settings, save_runtime_config
from app.files import SUPPORTED_EXTENSIONS, list_downloadable_files, save_upload, workspace_dir
from app.schemas import (
    ConnectionTestResult,
    Conversation,
    ConversationCreate,
    ConversationSummary,
    ConversationUpdate,
    HealthResponse,
    ParsedFile,
    PublicConfig,
    RuntimeSettingsUpdate,
    RuntimeSettingsView,
    WorkspaceFile,
)
from app.store import store

logger = logging.getLogger("wenshu.api")
settings = get_settings()
runtime = get_runtime()

app = FastAPI(
    title=f"{settings.app_name} API",
    description="Agno + AG-UI office document agent backend",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(AGUI(agent=runtime.agent).get_router())


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    statuses = runtime.provider_status()
    healthy = all(value in {"configured", "ready"} for value in statuses.values())
    return HealthResponse(status="ok" if healthy else "degraded", services=statuses)


@app.get("/api/config", response_model=PublicConfig)
async def public_config() -> PublicConfig:
    active = runtime.settings
    return PublicConfig(
        app_name=active.app_name,
        model=active.main_model_id,
        credentials={"main_model": bool(active.main_model_api_key)},
    )


def _runtime_settings_view() -> RuntimeSettingsView:
    active = runtime.settings
    return RuntimeSettingsView(
        main_model_base_url=active.main_model_base_url,
        main_model_id=active.main_model_id,
        credentials={"main_model": bool(active.main_model_api_key)},
    )


@app.get("/api/settings", response_model=RuntimeSettingsView)
async def get_runtime_settings() -> RuntimeSettingsView:
    return _runtime_settings_view()


@app.put("/api/settings", response_model=RuntimeSettingsView)
async def update_runtime_settings(payload: RuntimeSettingsUpdate) -> RuntimeSettingsView:
    try:
        await runtime.apply_settings(payload)
        save_runtime_config(runtime.settings, {"main_model_api_key": payload.main_model_api_key})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _runtime_settings_view()


@app.post("/api/settings/test/{component}", response_model=ConnectionTestResult)
async def test_runtime_component(
    component: Literal["main_model"],
) -> ConnectionTestResult:
    try:
        return await runtime.test_component(component)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接测试失败：{exc}") from exc


@app.post("/api/files/upload/{conversation_id}", response_model=list[ParsedFile], status_code=201)
async def upload_files(
    conversation_id: str,
    files: Annotated[list[UploadFile], File(...)],
) -> list[ParsedFile]:
    try:
        conversation = store.get_conversation(conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    if not files:
        raise HTTPException(status_code=400, detail="请选择至少一个文件")

    results: list[ParsedFile] = []
    for upload in files:
        filename = upload.filename or "未命名文件"
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件类型：{suffix or '未知'}，支持 {supported}",
            )
        data = await upload.read()
        if not data:
            raise HTTPException(status_code=400, detail=f"{filename} 是空文件")
        if len(data) > runtime.settings.max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{filename} 超过 {runtime.settings.max_upload_mb} MB 大小上限",
            )
        try:
            results.append(save_upload(conversation_id, filename, data, runtime.settings))
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"保存或预览 {filename} 失败：{exc}") from exc
    return results


@app.get("/api/workspaces/{conversation_id}/files", response_model=list[WorkspaceFile])
async def list_workspace_files(conversation_id: str) -> list[WorkspaceFile]:
    try:
        conversation = store.get_conversation(conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return list_downloadable_files(conversation_id, runtime.settings)


@app.get("/api/files/{conversation_id}/{relative_path:path}")
async def download_file(conversation_id: str, relative_path: str) -> FileResponse:
    try:
        root = workspace_dir(runtime.settings, conversation_id).resolve()
        path = (root / relative_path).resolve()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.is_relative_to(root) or not path.is_file() or path.is_symlink():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path, filename=path.name)


@app.get("/api/conversations", response_model=list[ConversationSummary])
async def list_conversations() -> list[ConversationSummary]:
    return store.list_conversations()


@app.post("/api/conversations", response_model=Conversation, status_code=201)
async def create_conversation(payload: ConversationCreate) -> Conversation:
    return store.create_conversation(payload)


@app.get("/api/conversations/{conversation_id}", response_model=Conversation)
async def get_conversation(conversation_id: str) -> Conversation:
    try:
        conversation = store.get_conversation(conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    agent_history = runtime.conversation_history(conversation_id)
    stored_user_messages = sum(message.role == "user" for message in conversation.messages)
    agent_user_messages = sum(message.role == "user" for message in agent_history)
    if agent_history and agent_user_messages >= stored_user_messages:
        conversation = conversation.model_copy(update={"messages": agent_history})
    return conversation


@app.put("/api/conversations/{conversation_id}", response_model=Conversation)
async def update_conversation(conversation_id: str, payload: ConversationUpdate) -> Conversation:
    try:
        conversation = store.update_conversation(conversation_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return conversation


@app.delete("/api/conversations/{conversation_id}", status_code=204)
async def remove_conversation(conversation_id: str) -> Response:
    try:
        deleted = store.delete_conversation(conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="对话不存在")
    runtime.delete_session(conversation_id)
    logger.info("Deleted conversation %s, its session and workspace", conversation_id)
    return Response(status_code=204)
