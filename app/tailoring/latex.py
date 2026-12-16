"""Controlled Jinja2 LaTeX resume generation and sandboxed PDF compilation."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, StrictUndefined

from app.tailoring.schemas import TailoredResumeContent

_LATEX_SPECIAL_CHARS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

_LATEX_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in _LATEX_SPECIAL_CHARS))

ATS_CLASSIC_TEMPLATE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=0.65in]{geometry}
\usepackage[hidelinks]{hyperref}
\usepackage{enumitem}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlist[itemize]{noitemsep, topsep=2pt, leftmargin=1.2em}

\begin{document}

\begin{center}
{\LARGE \textbf{ {{ candidate_name }} }} \\
\vspace{2pt}
{{ contact_line }}
\end{center}

\section*{Summary}
{{ summary_text }}

{% if skills %}
\section*{Skills}
{{ skills_line }}
{% endif %}

{% if experience %}
\section*{Experience}
{% for exp in experience %}
\textbf{ {{ exp.title }} } \hfill {{ exp.dates }} \\
\textit{ {{ exp.company }}{% if exp.location %} --- {{ exp.location }}{% endif %} }
\begin{itemize}
{% for bullet in exp.bullets %}
  \item {{ bullet }}
{% endfor %}
\end{itemize}
\vspace{4pt}
{% endfor %}
{% endif %}

{% if projects %}
\section*{Projects}
{% for proj in projects %}
\textbf{ {{ proj.name }} }{% if proj.technologies %} ({{ proj.technologies }}){% endif %}
\begin{itemize}
{% for bullet in proj.bullets %}
  \item {{ bullet }}
{% endfor %}
\end{itemize}
\vspace{4pt}
{% endfor %}
{% endif %}

{% if education %}
\section*{Education}
{% for edu in education %}
\textbf{ {{ edu.degree }} } \hfill {{ edu.dates }} \\
\textit{ {{ edu.institution }} }{% if edu.details %} --- {{ edu.details }}{% endif %} \\
{% endfor %}
{% endif %}

{% if certifications %}
\section*{Certifications}
\begin{itemize}
{% for cert in certifications %}
  \item {{ cert }}
{% endfor %}
\end{itemize}
{% endif %}

\end{document}
"""


class CompilerUnavailableError(RuntimeError):
    """Raised when no LaTeX compiler (tectonic/pdflatex) is installed."""


class LatexCompilationError(RuntimeError):
    """Raised when LaTeX compilation fails or times out."""


def escape_latex(text: str | None) -> str:
    """Escape LaTeX special characters to prevent command injection."""
    if not text:
        return ""
    return _LATEX_ESCAPE_RE.sub(lambda m: _LATEX_SPECIAL_CHARS[m.group(0)], text)


def validate_safe_url(url: str | None) -> str | None:
    """Allow only http/https URLs."""
    if not url:
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return url.strip()
    return None


def render_latex_resume(
    content: TailoredResumeContent,
    template_id: str = "ats_classic",
) -> str:
    """Render validated TailoredResumeContent into a safe LaTeX document."""
    _ = template_id
    env = Environment(autoescape=False, undefined=StrictUndefined)
    tmpl = env.from_string(ATS_CLASSIC_TEMPLATE)

    contact_parts = [
        escape_latex(p) for p in [content.email, content.phone, content.location] if p
    ]
    for raw_url in [content.linkedin_url, content.github_url]:
        safe = validate_safe_url(raw_url)
        if safe:
            contact_parts.append(escape_latex(safe))

    context = {
        "candidate_name": escape_latex(content.candidate_name),
        "contact_line": " | ".join(contact_parts),
        "summary_text": escape_latex(content.summary.claim_text),
        "skills": [escape_latex(s) for s in content.skills],
        "skills_line": ", ".join(escape_latex(s) for s in content.skills),
        "experience": [
            {
                "company": escape_latex(exp.company),
                "title": escape_latex(exp.title),
                "dates": escape_latex(exp.dates),
                "location": escape_latex(exp.location) if exp.location else None,
                "bullets": [escape_latex(b.claim_text) for b in exp.bullets],
            }
            for exp in content.experience
        ],
        "projects": [
            {
                "name": escape_latex(proj.name),
                "technologies": ", ".join(escape_latex(t) for t in proj.technologies),
                "bullets": [escape_latex(b.claim_text) for b in proj.bullets],
            }
            for proj in content.projects
        ],
        "education": [
            {
                "institution": escape_latex(edu.institution),
                "degree": escape_latex(edu.degree),
                "dates": escape_latex(edu.dates),
                "details": escape_latex(edu.details) if edu.details else None,
            }
            for edu in content.education
        ],
        "certifications": [escape_latex(c) for c in content.certifications],
    }
    return tmpl.render(**context)


def find_latex_compiler() -> tuple[str, list[str]] | None:
    """Return (compiler_name, base_args) if tectonic or pdflatex is on PATH."""
    tectonic = shutil.which("tectonic")
    if tectonic:
        return ("tectonic", [tectonic, "--chatter", "minimal"])
    pdflatex = shutil.which("pdflatex")
    if pdflatex:
        return (
            "pdflatex",
            [pdflatex, "-no-shell-escape", "-interaction=nonstopmode"],
        )
    return None


def compile_latex_to_pdf(
    tex_source: str,
    *,
    timeout_seconds: int = 30,
) -> bytes:
    """Compile LaTeX source to PDF in an isolated temporary directory."""
    compiler = find_latex_compiler()
    if compiler is None:
        raise CompilerUnavailableError(
            "No LaTeX compiler (tectonic or pdflatex) is installed in this environment."
        )

    name, base_args = compiler
    with tempfile.TemporaryDirectory(prefix="landr_latex_") as tmpdir:
        tmp_path = Path(tmpdir)
        tex_file = tmp_path / "resume.tex"
        tex_file.write_text(tex_source, encoding="utf-8")

        cmd = [*base_args, str(tex_file)]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise LatexCompilationError(
                f"LaTeX compiler ({name}) timed out after {timeout_seconds}s."
            ) from exc

        pdf_file = tmp_path / "resume.pdf"
        if proc.returncode != 0 or not pdf_file.exists():
            raise LatexCompilationError(
                f"LaTeX compilation failed ({name}, exit {proc.returncode})."
            )
        return pdf_file.read_bytes()
