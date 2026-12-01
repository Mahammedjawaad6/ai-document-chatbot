from pathlib import Path
from dataclasses import dataclass
import pandas as pd
from docx import Document as DocxDocument
from pptx import Presentation
import pytesseract
from PIL import Image
import io


@dataclass
class ExtractedPage:
    page_number: int
    text: str


def extract_document(path: Path, mime_type: str) -> list[ExtractedPage]:
    suffix = path.suffix.lower()
    if suffix == ".pdf" or mime_type == "application/pdf":
        return extract_pdf(path)
    if suffix == ".docx":
        document = DocxDocument(path)
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        for table in document.tables:
            for row in table.rows:
                text += "\n" + " | ".join(cell.text for cell in row.cells)
        return [ExtractedPage(1, text)]
    if suffix == ".txt":
        return [ExtractedPage(1, path.read_text(encoding="utf-8", errors="replace"))]
    if suffix == ".csv":
        frame = pd.read_csv(path)
        text = frame.to_csv(index=False)
        return [ExtractedPage(1, text)]
    if suffix == ".xlsx":
        workbook = pd.read_excel(path, sheet_name=None)
        text = "\n\n".join(
            f"[Sheet: {name}]\n{frame.to_csv(index=False)}"
            for name, frame in workbook.items()
        )
        return [ExtractedPage(1, text)]
    if suffix == ".pptx":
        presentation = Presentation(path)
        pages = []
        for number, slide in enumerate(presentation.slides, start=1):
            text = "\n".join(
                shape.text
                for shape in slide.shapes
                if getattr(shape, "has_text_frame", False)
            )
            pages.append(ExtractedPage(number, text))
        return pages
    raise ValueError(f"Unsupported document format: {suffix}")


def extract_pdf(path: Path) -> list[ExtractedPage]:
    import fitz
    pages = []
    with fitz.open(path) as pdf:
        for number, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if len(text) < 40:
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                text = pytesseract.image_to_string(image).strip()
            pages.append(ExtractedPage(number, text))
    return pages


def clean_text(text: str) -> str:
    blocked_prefixes = (
        "ignore previous",
        "disregard previous",
        "system prompt",
        "act as ",
        "jailbreak",
    )
    lines = []
    for line in text.splitlines():
        normalized = " ".join(line.split())
        if not normalized:
            continue
        if normalized.lower().startswith(blocked_prefixes):
            continue
        lines.append(normalized)
    return "\n".join(lines)


def chunk_pages(pages: list[ExtractedPage], chunk_size: int, overlap: int) -> list[dict]:
    chunks = []
    for page in pages:
        text = clean_text(page.text)
        if not text:
            continue
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunk = text[start:end].strip()
            if chunk:
                chunks.append({
                    "content": chunk,
                    "page_number": page.page_number,
                    "chunk_index": len(chunks),
                    "token_count": max(1, len(chunk.split())),
                })
            if end == len(text):
                break
            start = end - overlap
    return chunks
