"""Safe, page-preserving extraction primitives used by Phase 5."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from backend.app.core.config import MAX_IMAGE_PIXELS, get_ocr_engine, get_ocr_timeout_seconds


@dataclass(frozen=True)
class ExtractionSection:
    page_number: int | None
    text: str
    method: str
    confidence: float | None = None
    source_reference: str | None = None
    status: str = "extracted"
    error_message: str | None = None


class CorruptedOrEncryptedDocumentError(ValueError):
    """Raised when a document cannot be opened due to corruption or encryption."""


def extract_sections(file_path: str | Path) -> list[ExtractionSection]:
    path = Path(file_path)
    extension = path.suffix.lower()
    if extension == ".pdf":
        return _extract_pdf(path)
    if extension == ".docx":
        return _extract_docx(path)
    if extension in {".txt", ".csv"}:
        return _extract_text_file(path)
    if extension == ".xlsx":
        return _extract_xlsx(path)
    if extension in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        return _extract_image(path)
    raise ValueError("Unsupported document format")


def _extract_text_file(path: Path) -> list[ExtractionSection]:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw = path.read_text(encoding="latin-1")
        except Exception as error:
            raise CorruptedOrEncryptedDocumentError("Text file could not be decoded safely") from error
    cleaned = re.sub(r"\n{3,}", "\n\n", raw).strip()
    return [ExtractionSection(1, cleaned, "text", 1.0, "page:1", "extracted")]


def _extract_pdf(path: Path) -> list[ExtractionSection]:
    import pymupdf as fitz

    sections: list[ExtractionSection] = []
    try:
        document = fitz.open(path)
    except Exception as error:
        raise CorruptedOrEncryptedDocumentError("PDF document is corrupted or unreadable") from error

    try:
        if getattr(document, "needs_pass", False) or getattr(document, "is_encrypted", False):
            raise CorruptedOrEncryptedDocumentError(
                "Password-protected or encrypted PDF documents are not supported"
            )
        if document.page_count == 0:
            raise CorruptedOrEncryptedDocumentError("PDF document contains no pages")

        for index, page in enumerate(document, start=1):
            try:
                text = page.get_text("text").strip()
            except Exception:
                text = ""

            if len(re.sub(r"\s+", "", text)) >= 10:
                sections.append(
                    ExtractionSection(index, text, "embedded_pdf_text", 1.0, f"page:{index}", "extracted")
                )
            else:
                sections.append(_ocr_page(page, index))
    finally:
        document.close()
    return sections


def _run_tesseract(image: Any) -> tuple[str, float | None]:
    if get_ocr_engine() != "tesseract":
        raise RuntimeError("Configured OCR engine is not supported")
    import pytesseract

    timeout = get_ocr_timeout_seconds()
    text = pytesseract.image_to_string(image, lang="eng", timeout=timeout).strip()
    confidence = None
    try:
        data = pytesseract.image_to_data(
            image,
            lang="eng",
            timeout=timeout,
            output_type=pytesseract.Output.DICT,
        )
        scores = [
            float(val)
            for val in data.get("conf", [])
            if str(val).lstrip("-").isdigit() and float(val) >= 0
        ]
        if scores:
            confidence = round(sum(scores) / (len(scores) * 100.0), 3)
    except Exception:
        confidence = 0.0 if not text else None
    return text, confidence


def _ocr_page(page: Any, page_number: int) -> ExtractionSection:
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        pixmap = page.get_pixmap(dpi=150)
        image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
        text, confidence = _run_tesseract(image)
        return ExtractionSection(
            page_number,
            text,
            "ocr",
            confidence if text else 0.0,
            f"page:{page_number}",
            "extracted",
        )
    except Exception:
        return ExtractionSection(
            page_number,
            "",
            "ocr",
            0.0,
            f"page:{page_number}",
            "failed",
            f"OCR extraction failed on page {page_number}",
        )


def _extract_docx(path: Path) -> list[ExtractionSection]:
    try:
        from docx import Document

        document = Document(path)
        lines = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = "\t".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        text = "\n".join(lines).strip()
        return [ExtractionSection(1, text, "docx_text", 1.0, "page:1", "extracted")] if text else []
    except ImportError:
        pass
    except Exception as error:
        raise CorruptedOrEncryptedDocumentError("DOCX document is corrupted or unreadable") from error

    # Stdlib XML fallback when python-docx is not installed
    try:
        with zipfile.ZipFile(path, "r") as archive:
            if "word/document.xml" not in archive.namelist():
                raise CorruptedOrEncryptedDocumentError("Invalid DOCX structure")
            xml_bytes = archive.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs: list[str] = []
        for p in root.findall(".//w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            joined = "".join(texts).strip()
            if joined:
                paragraphs.append(joined)
        text = "\n".join(paragraphs).strip()
        return [ExtractionSection(1, text, "docx_xml", 1.0, "page:1", "extracted")] if text else []
    except CorruptedOrEncryptedDocumentError:
        raise
    except Exception as error:
        raise CorruptedOrEncryptedDocumentError("DOCX document is corrupted or unreadable") from error


def _extract_xlsx(path: Path) -> list[ExtractionSection]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:
        raise CorruptedOrEncryptedDocumentError("XLSX workbook is corrupted or unreadable") from error
    sections: list[ExtractionSection] = []
    try:
        for sheet_number, sheet in enumerate(workbook.worksheets, start=1):
            rows = [
                "\t".join("" if value is None else str(value) for value in row)
                for row in sheet.iter_rows(values_only=True)
            ]
            text = "\n".join(row for row in rows if row.strip())
            if text:
                sections.append(
                    ExtractionSection(
                        sheet_number,
                        text,
                        "xlsx_values",
                        1.0,
                        f"sheet:{sheet.title}",
                        "extracted",
                    )
                )
    finally:
        workbook.close()
    return sections


def _extract_image(path: Path) -> list[ExtractionSection]:
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            text, confidence = _run_tesseract(rgb)
        return [ExtractionSection(1, text, "ocr", confidence, "page:1", "extracted")]
    except Exception:
        return [
            ExtractionSection(
                1,
                "",
                "ocr",
                0.0,
                "page:1",
                "failed",
                "Image OCR extraction failed",
            )
        ]


def combine_sections(sections: list[ExtractionSection]) -> str:
    return "\n\n".join(section.text.strip() for section in sections if section.text.strip())
