from pathlib import Path

from pypdf import PdfWriter

from splitter.services.pdf_info import render_thumbnail


def test_render_thumbnail_writes_a_png_for_requested_page(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with source.open("wb") as stream:
        writer.write(stream)

    thumbnail = render_thumbnail(source, 0, tmp_path / "thumbnails")

    assert thumbnail.suffix == ".png"
    assert thumbnail.exists()
