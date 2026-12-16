"""PyMuPDF-based PDF validation for generated tailored resumes."""

from __future__ import annotations

import fitz

from app.tailoring.schemas import PDFValidationReport, TailoredResumeContent

_RAW_LATEX_MARKERS = ("\\begin{", "\\end{", "\\documentclass", "\\usepackage")


def validate_pdf_bytes(  # noqa: C901
    pdf_bytes: bytes,
    approved_content: TailoredResumeContent | None = None,
    *,
    max_pages: int = 2,
) -> PDFValidationReport:
    """Validate that a generated PDF opens, has extractable text, and is clean."""
    errors: list[str] = []
    warnings: list[str] = []

    if not pdf_bytes:
        return PDFValidationReport(passed=False, errors=["PDF content is empty."])

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        return PDFValidationReport(passed=False, errors=[f"Failed to open PDF: {exc}"])

    try:
        page_count = len(doc)
        if page_count == 0:
            return PDFValidationReport(
                passed=False, page_count=0, errors=["PDF has 0 pages."]
            )
        if page_count > max_pages:
            errors.append(
                f"PDF has {page_count} pages, exceeding template limit of {max_pages}."
            )

        all_text_parts: list[str] = []
        for idx in range(page_count):
            page_text = doc[idx].get_text("text").strip()
            if not page_text:
                errors.append(f"Page {idx + 1} is blank or has no extractable text.")
            all_text_parts.append(page_text)

        full_text = "\n".join(all_text_parts)
        for marker in _RAW_LATEX_MARKERS:
            if marker in full_text:
                errors.append(f"Raw LaTeX syntax '{marker}' leaked into PDF output.")

        if approved_content is not None:
            if approved_content.candidate_name not in full_text:
                warnings.append(
                    "Candidate name was not found verbatim in extracted PDF text."
                )

        return PDFValidationReport(
            passed=len(errors) == 0,
            page_count=page_count,
            extracted_char_count=len(full_text),
            errors=errors,
            warnings=warnings,
        )
    finally:
        doc.close()
