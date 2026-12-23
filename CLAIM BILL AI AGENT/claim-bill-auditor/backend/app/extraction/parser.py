"""Layout-aware PDF parser using PyMuPDF4LLM with OCR fallback for scanned image pages."""

from __future__ import annotations

import io
import os
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
import pymupdf
import pymupdf4llm
import pytesseract
from PIL import Image

from app.llm import ocr_image_bytes

MIN_DIGITAL_CHARS = 50


@dataclass
class ParsedPage:
    """Extracted text for a single PDF page plus whether OCR was required."""

    page_number: int
    text: str
    used_ocr: bool = False


def _find_tesseract_binary() -> str | None:
    """Locate local Tesseract executable if installed (Docker installs it on PATH)."""
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    ):
        if Path(candidate).exists():
            return candidate
    return None


def _ocr_png_bytes(png_bytes: bytes) -> str:
    """Run Tesseract OCR when available; otherwise fall back to Gemini Vision OCR."""
    tesseract_exe = _find_tesseract_binary()
    if tesseract_exe:
        pytesseract.pytesseract.tesseract_cmd = tesseract_exe
        img = Image.open(io.BytesIO(png_bytes))
        return pytesseract.image_to_string(img).strip()
    return ocr_image_bytes(png_bytes)


def parse_document(pdf_path: Path) -> list[ParsedPage]:
    """Extract Markdown/tables via PyMuPDF4LLM, falling back to OCR on scanned pages."""
    md_chunks = pymupdf4llm.to_markdown(str(pdf_path), page_chunks=True)
    parsed_pages: list[ParsedPage] = []

    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            chunk_text = md_chunks[idx - 1].get("text", "") if idx - 1 < len(md_chunks) else ""
            normalized = unicodedata.normalize("NFKC", chunk_text).strip()

            if len(normalized.replace(" ", "").replace("\n", "")) >= MIN_DIGITAL_CHARS:
                parsed_pages.append(ParsedPage(page_number=idx, text=normalized, used_ocr=False))
                continue

            # Scanned / image-only page detected: rasterize at 200 DPI and run OCR.
            pix = page.get_pixmap(dpi=200)
            ocr_text = unicodedata.normalize("NFKC", _ocr_png_bytes(pix.tobytes("png"))).strip()
            parsed_pages.append(ParsedPage(page_number=idx, text=ocr_text, used_ocr=True))

    return parsed_pages
