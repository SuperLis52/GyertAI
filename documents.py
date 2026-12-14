"""Extract a bounded plain-text preview for the existing shared attachment API."""
from io import BytesIO
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring
from fastapi import APIRouter, Form, HTTPException, UploadFile
from pypdf import PdfReader

import accounts

router = APIRouter()


@router.post("/api/document")
def document(file: UploadFile, token: str = Form("")):
    if not accounts.username_by_token(token):
        raise HTTPException(401, "Войдите в аккаунт для чтения документов.")
    raw = file.file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Документ должен быть до 5 МБ.")
    try:
        if file.filename.lower().endswith(".docx"):
            with ZipFile(BytesIO(raw)) as archive:
                entry = archive.getinfo("word/document.xml")
                if entry.file_size > 8 * 1024 * 1024:
                    raise ValueError
                root = fromstring(archive.read(entry))
                text = "\\n".join("".join(node.itertext()) for node in root.iter()
                                 if node.tag.endswith("}p"))
        elif file.filename.lower().endswith(".pdf"):
            pdf = PdfReader(BytesIO(raw))
            if len(pdf.pages) > 50:
                raise HTTPException(413, "Выберите PDF до 50 страниц.")
            text = "\\n".join(page.extract_text() for page in pdf.pages)
        else:
            raise ValueError
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Не удалось прочитать файл. Проверьте формат и защиту паролем.") from None
    content = text.replace("\\x00", "").strip().encode()
    if not content:
        raise HTTPException(422, "Нет текстового слоя. Прикрепите снимок страницы.")
    return {"text": content[:24576].decode(errors="ignore"), "truncated": len(content) > 24576}


@router.post("/api/export/docx")
def export_docx(text: str = Form(..., max_length=150000)):
    from docx import Document
    from fastapi.responses import Response

    doc = Document()
    doc.add_paragraph("".join(c for c in text if c.isprintable() or c in "\n\t"))
    output = BytesIO()
    doc.save(output)
    return Response(content=output.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": "attachment; filename=GyertAI.docx"})
