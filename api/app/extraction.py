"""Reads a document as a list of lines, each with its place in the document."""
import re
from pathlib import Path

import docx
from pypdf import PdfReader


def read_document(path: Path) -> list[dict]:
    """Lines as {"text": ..., "anchor": {"kind": "page", "value": 3}}, without the empty ones."""
    kind, read = READERS[path.suffix.lower()]
    lines = ((re.sub(r"\s+", " ", text).strip(), place) for text, place in read(path))
    return [{"text": text, "anchor": {"kind": kind, "value": place}} for text, place in lines if text]


def read_pdf(path: Path):
    for number, page in enumerate(PdfReader(path).pages, start=1):
        for line in (page.extract_text() or "").splitlines():
            yield line, number


def read_docx(path: Path):
    for number, paragraph in enumerate(docx.Document(path).paragraphs, start=1):
        yield paragraph.text, number


def read_text(path: Path):
    with path.open(encoding="utf-8", errors="ignore") as file:
        for number, line in enumerate(file, start=1):
            yield line, number


READERS = {
    ".pdf": ("page", read_pdf),
    ".docx": ("paragraph", read_docx),
    ".txt": ("line", read_text),
    ".md": ("line", read_text),
}
