from pathlib import Path

import pytest
from pypdf import PdfWriter

from splitter.services.pdf_info import PdfValidationError, inspect_pdf_path


def test_inspect_pdf_path_returns_source_metadata_for_valid_pdf(tmp_path: Path) -> None:
    """A user-selected PDF exposes the information needed on the start screen."""
    source = tmp_path / "book.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with source.open("wb") as destination:
        writer.write(destination)

    info = inspect_pdf_path(source)

    assert info.path == source.resolve()
    assert info.filename == "book.pdf"
    assert info.parent == tmp_path
    assert info.page_count == 1


def test_inspect_pdf_path_rejects_non_pdf_paths(tmp_path: Path) -> None:
    source = tmp_path / "book.txt"
    source.write_text("not a PDF")

    with pytest.raises(PdfValidationError, match=".pdf"):
        inspect_pdf_path(source)
