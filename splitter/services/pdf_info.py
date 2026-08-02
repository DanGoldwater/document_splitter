"""Safe PDF inspection and preview helpers."""

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PdfValidationError(ValueError):
    """Raised when a selected path cannot safely be used as a source PDF."""


@dataclass(frozen=True)
class PdfInfo:
    path: Path
    filename: str
    parent: Path
    size_bytes: int
    page_count: int


def inspect_pdf_path(path: str | Path) -> PdfInfo:
    source = Path(path).expanduser()
    if source.suffix.lower() != ".pdf":
        raise PdfValidationError("Select a file with a .pdf extension.")
    if not source.exists() or not source.is_file():
        raise PdfValidationError("The selected PDF does not exist or is not a file.")
    if not source.stat().st_size:
        raise PdfValidationError("The selected PDF is empty.")
    try:
        reader = PdfReader(source, strict=False)
        if reader.is_encrypted:
            raise PdfValidationError("Encrypted PDFs are not supported.")
        page_count = len(reader.pages)
    except PdfValidationError:
        raise
    except (PdfReadError, OSError, ValueError) as exc:
        raise PdfValidationError("The selected file is not a valid PDF.") from exc
    if page_count == 0:
        raise PdfValidationError("The selected PDF contains no pages.")
    resolved = source.resolve()
    return PdfInfo(resolved, resolved.name, resolved.parent, resolved.stat().st_size, page_count)


def render_thumbnail(source: str | Path, page_index: int, destination_dir: str | Path, *, scale: float = 0.35) -> Path:
    """Render a low-resolution local preview; source pages are never modified."""
    import fitz

    output = Path(destination_dir)
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{page_index + 1:04d}.png"
    with fitz.open(source) as document:
        if not 0 <= page_index < len(document):
            raise PdfValidationError("Thumbnail page is outside the source PDF.")
        pixmap = document[page_index].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        pixmap.save(target)
    return target
