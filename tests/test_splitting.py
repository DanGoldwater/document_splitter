from pathlib import Path

from pypdf import PdfReader, PdfWriter

from splitter.services.splitting import create_unique_output_dir, split_pdf


def _pdf(path: Path, count: int) -> None:
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(width=72, height=72)
    with path.open("wb") as output:
        writer.write(output)


def test_split_pdf_preserves_requested_original_page_ranges(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source, 4)
    output = tmp_path / "book — split"

    generated = split_pdf(source, output, [
        {"title": "Front matter", "start_page": 0, "end_page": 0},
        {"title": "Chapter 1: Start", "start_page": 1, "end_page": 3},
    ])

    assert [item.filename for item in generated] == ["01_Front matter.pdf", "02_Chapter 1 Start.pdf"]
    assert [len(PdfReader(item.path).pages) for item in generated] == [1, 3]


def test_unique_output_directory_never_reuses_existing_sibling(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source, 1)
    (tmp_path / "book — split").mkdir()

    destination = create_unique_output_dir(source)

    assert destination.name == "book — split (2)"
    assert destination.is_dir()
