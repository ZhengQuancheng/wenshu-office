from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

from app.config import Settings
from app.schemas import ParsedFile, WorkspaceFile

SUPPORTED_EXTENSIONS = {
    ".csv",
    ".docx",
    ".html",
    ".htm",
    ".json",
    ".markdown",
    ".md",
    ".pdf",
    ".pptx",
    ".txt",
    ".xlsm",
    ".xlsx",
    ".xltx",
}
HTML_EXTENSIONS = {".html", ".htm"}
DOWNLOADABLE_EXTENSIONS = SUPPORTED_EXTENSIONS | {
    ".jpeg",
    ".jpg",
    ".png",
    ".svg",
    ".webp",
    ".zip",
}
TRUNCATION_NOTICE = "……（预览内容过长，已截断；完整原文件已保存在当前工作区）"


def file_kind(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".docx"}:
        return "docx"
    if suffix in {".pptx"}:
        return "pptx"
    if suffix in {".xlsx", ".xlsm", ".xltx"}:
        return "xlsx"
    if suffix == ".pdf":
        return "pdf"
    if suffix in HTML_EXTENSIONS:
        return "html"
    return "text"


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"## 第 {number} 页\n{text}")
    return "\n\n".join(pages)


def _extract_docx(data: bytes) -> str:
    from docx import Document

    document = Document(io.BytesIO(data))
    blocks = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                blocks.append(" | ".join(cells))
    return "\n".join(blocks)


def _extract_pptx(data: bytes) -> str:
    from pptx import Presentation

    presentation = Presentation(io.BytesIO(data))
    slides: list[str] = []
    for number, slide in enumerate(presentation.slides, 1):
        lines = []
        for shape in slide.shapes:
            text = getattr(shape, "text", "").strip()
            if text:
                lines.append(text)
        if lines:
            slides.append(f"## 幻灯片 {number}\n" + "\n".join(lines))
    return "\n\n".join(slides)


def _extract_xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    sheets: list[str] = []
    try:
        for worksheet in workbook.worksheets:
            rows: list[str] = []
            for row_number, row in enumerate(worksheet.iter_rows(values_only=True), 1):
                values = ["" if value is None else str(value) for value in row]
                if any(values):
                    rows.append(f"{row_number}: " + " | ".join(values))
                if len(rows) >= 80:
                    rows.append("……（该工作表预览到前 80 个非空行）")
                    break
            sheets.append(f"## 工作表：{worksheet.title}\n" + "\n".join(rows))
    finally:
        workbook.close()
    return "\n\n".join(sheets)


def _extract_html(data: bytes) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()
    return "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())


def extract_text(data: bytes, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(data)
    if suffix == ".docx":
        return _extract_docx(data)
    if suffix == ".pptx":
        return _extract_pptx(data)
    if suffix in {".xlsx", ".xlsm", ".xltx"}:
        return _extract_xlsx(data)
    if suffix in HTML_EXTENSIONS:
        return _extract_html(data)
    return _decode_text(data)


def _safe_filename(filename: str) -> str:
    name = Path(filename).name.strip().replace("\x00", "") or "未命名文件"
    name = re.sub(r"[\\/:*?\"<>|]", "_", name)
    if name in {".", ".."}:
        name = "未命名文件"
    return name[:180]


def workspace_dir(settings: Settings, conversation_id: str) -> Path:
    try:
        normalized = str(UUID(conversation_id))
    except ValueError as exc:
        raise ValueError("无效的对话标识符") from exc
    path = settings.workspaces_dir / normalized
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_upload(
    conversation_id: str,
    filename: str,
    data: bytes,
    settings: Settings,
) -> ParsedFile:
    root = workspace_dir(settings, conversation_id)
    safe_name = _safe_filename(filename)
    target = root / safe_name
    if target.exists():
        target = root / f"{target.stem}-{uuid4().hex[:8]}{target.suffix}"
    target.write_bytes(data)

    text = extract_text(data, safe_name)
    truncated = len(text) > settings.max_attachment_chars
    if truncated:
        text = text[: settings.max_attachment_chars] + "\n" + TRUNCATION_NOTICE
    relative_path = target.relative_to(root).as_posix()
    return ParsedFile(
        id=str(uuid4()),
        name=target.name,
        kind=file_kind(target.name),
        size=len(data),
        char_count=len(text),
        truncated=truncated,
        text=text,
        path=relative_path,
        download_url=f"/backend/files/{conversation_id}/{quote(relative_path, safe='/')}",
    )


def list_downloadable_files(conversation_id: str, settings: Settings) -> list[WorkspaceFile]:
    root = workspace_dir(settings, conversation_id)
    results: list[WorkspaceFile] = []
    for path in root.rglob("*"):
        if (
            not path.is_file()
            or path.is_symlink()
            or path.name.startswith(".")
            or path.suffix.lower() not in DOWNLOADABLE_EXTENSIONS
        ):
            continue
        relative_path = path.relative_to(root).as_posix()
        stat = path.stat()
        results.append(
            WorkspaceFile(
                name=path.name,
                path=relative_path,
                kind=file_kind(path.name),
                size=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                download_url=(
                    f"/backend/files/{conversation_id}/{quote(relative_path, safe='/')}"
                ),
            )
        )
    return sorted(results, key=lambda item: item.modified_at, reverse=True)
