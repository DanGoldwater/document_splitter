from pathlib import Path

from pypdf import PdfWriter

from splitter.services.detection import Candidate, detect_standard, normalise_candidates, section_ranges


def test_normalise_candidates_keeps_major_boundaries_and_inserts_front_matter() -> None:
    candidates = [
        Candidate("Chapter 2: Methods", 8, "outline", 0.9),
        Candidate("2.1 Details", 9, "layout", 0.9),
        Candidate("Chapter 1: Start", 3, "layout", 0.8),
        Candidate("Chapter 1: Better title", 3, "ai", 0.95),
        Candidate("Chapter 1: Better title", 4, "layout", 0.4),
    ]

    sections = normalise_candidates(candidates, page_count=12)

    assert [(section["start_page"], section["title"], section["source"])
            for section in sections] == [
        (0, "Front matter", "automatic"),
        (3, "Chapter 1: Better title", "ai"),
        (8, "Chapter 2: Methods", "outline"),
    ]


def test_section_ranges_are_contiguous_and_inclusive() -> None:
    sections = [
        {"title": "Front matter", "start_page": 0},
        {"title": "Chapter 1", "start_page": 3},
        {"title": "Index", "start_page": 8},
    ]

    assert section_ranges(sections, 10) == [
        {"title": "Front matter", "start_page": 0, "end_page": 2},
        {"title": "Chapter 1", "start_page": 3, "end_page": 7},
        {"title": "Index", "start_page": 8, "end_page": 9},
    ]


def test_standard_detector_uses_no_ocr_layout_then_ocr_only_for_image_pdf(tmp_path: Path) -> None:
    source = tmp_path / "image-only.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with source.open("wb") as stream:
        writer.write(stream)
    calls = []

    def layout_detector(_: str, *, ocr: bool) -> list[Candidate]:
        calls.append(ocr)
        return [Candidate("Introduction", 0, "docling_ocr" if ocr else "docling", 0.7)] if ocr else []

    found = detect_standard(str(source), layout_detector=layout_detector)

    assert calls == [False, True]
    assert [(item.title, item.source) for item in found] == [("Introduction", "docling_ocr")]
