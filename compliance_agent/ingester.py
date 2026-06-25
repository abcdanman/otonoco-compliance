"""
Handles reading text content from different file formats.
Supports PDF, DOCX, XLSX, images (OCR), and plain text.
"""
import io
import os
from pathlib import Path


def extract_text(file_path: str, file_bytes: bytes = None) -> str:
    """Extract raw text from a file. Returns concatenated text content."""
    ext = Path(file_path).suffix.lower()

    if file_bytes is None:
        with open(file_path, "rb") as f:
            file_bytes = f.read()

    if ext == ".pdf":
        return _extract_pdf(file_bytes)
    elif ext in (".docx", ".doc"):
        return _extract_docx(file_bytes)
    elif ext in (".xlsx", ".xls"):
        return _extract_xlsx(file_bytes)
    elif ext in (".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".gif", ".webp"):
        return _extract_image(file_bytes)
    elif ext in (".txt", ".md", ".csv"):
        return file_bytes.decode("utf-8", errors="replace")
    elif ext == ".html":
        return _extract_html(file_bytes)
    else:
        # Try decode as text fallback
        try:
            return file_bytes.decode("utf-8", errors="replace")
        except Exception:
            return ""


def _extract_pdf(data: bytes) -> str:
    import fitz  # PyMuPDF
    parts = []
    doc = fitz.open(stream=data, filetype="pdf")
    for page in doc:
        text = page.get_text()
        if text.strip():
            parts.append(text)
        else:
            # Scanned page — render and OCR
            pix = page.get_pixmap(dpi=200)
            img_bytes = pix.tobytes("png")
            ocr_text = _extract_image(img_bytes)
            if ocr_text.strip():
                parts.append(ocr_text)
    doc.close()
    return "\n".join(parts)


def _extract_docx(data: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(data))
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                parts.append(row_text)
    return "\n".join(parts)


def _extract_xlsx(data: bytes) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for sheet in wb.worksheets:
        parts.append(f"[Sheet: {sheet.title}]")
        for row in sheet.iter_rows(values_only=True):
            row_text = " | ".join(str(v) for v in row if v is not None)
            if row_text.strip():
                parts.append(row_text)
    wb.close()
    return "\n".join(parts)


def _extract_image(data: bytes) -> str:
    try:
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        return pytesseract.image_to_string(img)
    except ImportError:
        return "[OCR unavailable — install tesseract and pytesseract]"
    except Exception as e:
        return f"[OCR failed: {e}]"


def _extract_html(data: bytes) -> str:
    try:
        from html.parser import HTMLParser

        class _Strip(HTMLParser):
            def __init__(self):
                super().__init__()
                self.parts = []
                self._skip = False

            def handle_starttag(self, tag, attrs):
                if tag in ("script", "style"):
                    self._skip = True

            def handle_endtag(self, tag):
                if tag in ("script", "style"):
                    self._skip = False

            def handle_data(self, data):
                if not self._skip and data.strip():
                    self.parts.append(data.strip())

        parser = _Strip()
        parser.feed(data.decode("utf-8", errors="replace"))
        return "\n".join(parser.parts)
    except Exception as e:
        return data.decode("utf-8", errors="replace")
