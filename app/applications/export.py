"""CSV and XLSX export utilities with formula-injection protection."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from openpyxl import Workbook

from app.applications.schemas import ApplicationResponse

# Characters that trigger formula evaluation in Excel/Sheets/Calc.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

EXPORT_COLUMNS = [
    "Company",
    "Job Title",
    "Location",
    "Job URL",
    "Source",
    "Status",
    "Discovered At",
    "Application Date",
    "Last Status Update",
    "Deadline",
    "Next Action",
    "Next Action Date",
    "Notes",
]


def sanitize_cell(value: Any) -> str:
    """Sanitize a cell value to prevent spreadsheet formula injection."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def _application_row(app: ApplicationResponse) -> list[str]:
    return [
        sanitize_cell(app.company_name),
        sanitize_cell(app.job_title),
        sanitize_cell(app.job_location),
        sanitize_cell(app.job_url),
        sanitize_cell(app.source),
        sanitize_cell(app.application_status.value),
        sanitize_cell(app.discovered_at),
        sanitize_cell(app.application_date),
        sanitize_cell(app.last_status_update),
        sanitize_cell(app.deadline),
        sanitize_cell(app.next_action),
        sanitize_cell(app.next_action_date),
        sanitize_cell(app.notes),
    ]


def export_applications_csv(applications: list[ApplicationResponse]) -> bytes:
    """Export applications to UTF-8 CSV bytes with formula-injection protection."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(EXPORT_COLUMNS)
    for app in applications:
        writer.writerow(_application_row(app))
    return buf.getvalue().encode("utf-8")


def export_applications_xlsx(applications: list[ApplicationResponse]) -> bytes:
    """Export applications to XLSX bytes with formula-injection protection."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Applications"
    ws.append(EXPORT_COLUMNS)
    for app in applications:
        ws.append(_application_row(app))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
