from __future__ import annotations

import io
from uuid import uuid4

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pypdf import PdfWriter

from app.config import Settings
from app.files import (
    SUPPORTED_EXTENSIONS,
    TRUNCATION_NOTICE,
    extract_text,
    file_kind,
    list_downloadable_files,
    save_upload,
)


def test_extract_text_plain_and_gb18030():
    assert extract_text("你好，世界".encode(), "a.txt") == "你好，世界"
    assert extract_text("中文内容".encode("gb18030"), "b.txt") == "中文内容"


def test_extract_text_docx():
    document = Document()
    document.add_paragraph("Word 文档第一段")
    document.add_table(rows=1, cols=2).cell(0, 0).text = "单元格"
    buffer = io.BytesIO()
    document.save(buffer)
    text = extract_text(buffer.getvalue(), "example.docx")
    assert "Word 文档第一段" in text
    assert "单元格" in text


def test_extract_text_pptx():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "季度复盘"
    buffer = io.BytesIO()
    presentation.save(buffer)
    assert "季度复盘" in extract_text(buffer.getvalue(), "deck.pptx")


def test_extract_text_xlsx():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "预算"
    worksheet["A1"] = "部门"
    worksheet["B1"] = "金额"
    buffer = io.BytesIO()
    workbook.save(buffer)
    text = extract_text(buffer.getvalue(), "budget.xlsx")
    assert "工作表：预算" in text
    assert "部门 | 金额" in text


def test_extract_text_pdf_blank_page():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    assert extract_text(buffer.getvalue(), "blank.pdf") == ""


def test_file_kind_mapping():
    assert file_kind("a.PDF") == "pdf"
    assert file_kind("a.docx") == "docx"
    assert file_kind("a.pptx") == "pptx"
    assert file_kind("a.xlsm") == "xlsx"
    assert file_kind("a.markdown") == "text"


def test_save_upload_persists_and_truncates_preview(tmp_path):
    settings = Settings(data_dir=tmp_path, max_attachment_chars=20)
    settings.prepare_directories()
    conversation_id = str(uuid4())
    parsed = save_upload(conversation_id, "../long.txt", ("一" * 100).encode(), settings)
    saved = settings.workspaces_dir / conversation_id / parsed.path

    assert saved.is_file()
    assert parsed.name == "long.txt"
    assert parsed.truncated is True
    assert parsed.text.endswith(TRUNCATION_NOTICE)
    assert parsed.download_url.endswith(f"/{conversation_id}/long.txt")


def test_supported_extensions_cover_four_office_formats():
    assert {".docx", ".pptx", ".pdf", ".xlsx", ".xlsm"} <= SUPPORTED_EXTENSIONS


def test_workspace_listing_includes_deliverables_and_hides_scripts(tmp_path):
    settings = Settings(data_dir=tmp_path)
    settings.prepare_directories()
    conversation_id = str(uuid4())
    root = settings.workspaces_dir / conversation_id
    root.mkdir()
    (root / "季度报告.docx").write_bytes(b"document")
    (root / "build.py").write_text("print('internal')", encoding="utf-8")

    files = list_downloadable_files(conversation_id, settings)

    assert [item.name for item in files] == ["季度报告.docx"]
    assert "%E5%AD%A3%E5%BA%A6%E6%8A%A5%E5%91%8A.docx" in files[0].download_url
