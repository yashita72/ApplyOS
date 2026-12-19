from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.services.skill_matching import detect_canonical_skills_in_text

MAX_RESUME_PDF_BYTES = 10 * 1024 * 1024
MAX_RESUME_TEXT_CHARACTERS = 30_000
MAX_RESUME_PAGES = 30


def extract_resume_context(pdf_bytes: bytes) -> tuple[str, list[str]]:
    if len(pdf_bytes) > MAX_RESUME_PDF_BYTES:
        raise ValueError("Resume PDF must be 10 MB or smaller")
    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted:
            raise ValueError("Password-protected PDF resumes are not supported")
        pages = reader.pages[:MAX_RESUME_PAGES]
        text = "\n".join(page.extract_text() or "" for page in pages)
    except (PdfReadError, OSError) as exc:
        raise ValueError("Could not read this PDF. Please upload a valid resume.") from exc

    text = text.strip()[:MAX_RESUME_TEXT_CHARACTERS]
    if not text:
        raise ValueError("No readable text found. Upload a text-based PDF resume.")
    return text, detect_canonical_skills_in_text(text)
