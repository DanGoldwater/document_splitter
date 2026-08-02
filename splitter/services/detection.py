"""Candidate extraction and review-plan normalisation for major PDF divisions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable

from pypdf import PdfReader


MAJOR_HEADING = re.compile(
    r"^(?:(?:chapter|part|appendix)\s+(?:[\divxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b|"
    r"(?:preface|foreword|contents|table of contents|introduction|bibliography|references|index|"
    r"acknowledg(?:e)?ments?|notes|afterword|epilogue|prologue)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Candidate:
    title: str
    page_index: int
    source: str
    confidence: float
    reason: str = ""


def is_major_heading(title: str) -> bool:
    return bool(MAJOR_HEADING.match(title.strip()))


def normalise_candidates(candidates: Iterable[Candidate], page_count: int) -> list[dict]:
    """Return one confident major boundary per page, including page-zero coverage."""
    by_page: dict[int, Candidate] = {}
    seen_titles: set[str] = set()
    for candidate in sorted(candidates, key=lambda item: (-item.confidence, item.page_index)):
        title = " ".join(candidate.title.split())
        title_key = title.casefold()
        if not (0 <= candidate.page_index < page_count) or not is_major_heading(title):
            continue
        # A repeated heading on a later page is a running header, not a boundary.
        if title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        existing = by_page.get(candidate.page_index)
        if existing is None or candidate.confidence > existing.confidence:
            by_page[candidate.page_index] = Candidate(
                title, candidate.page_index, candidate.source, candidate.confidence, candidate.reason
            )
    result = [
        {"title": item.title, "start_page": item.page_index, "source": item.source,
         "confidence": item.confidence, "reason": item.reason, "front_matter": item.page_index == 0}
        for _, item in sorted(by_page.items())
    ]
    if not result or result[0]["start_page"] != 0:
        result.insert(0, {"title": "Front matter", "start_page": 0, "source": "automatic",
                          "confidence": 1.0, "reason": "Covers pages before the first major section.",
                          "front_matter": True})
    return result


def section_ranges(sections: list[dict], page_count: int) -> list[dict]:
    ordered = sorted(sections, key=lambda item: item["start_page"])
    ranged: list[dict] = []
    for index, section in enumerate(ordered):
        start = section["start_page"]
        end = ordered[index + 1]["start_page"] - 1 if index + 1 < len(ordered) else page_count - 1
        ranged.append({**section, "start_page": start, "end_page": end})
    return ranged


def _docling_layout_candidates(source_path: str, *, ocr: bool) -> list[Candidate]:
    """Extract major layout headers from Docling, retaining its page provenance."""
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
    except ImportError:
        return []
    options = PdfPipelineOptions()
    options.do_ocr = ocr
    converter = DocumentConverter(allowed_formats=[InputFormat.PDF], format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    try:
        document = converter.convert(source_path).document
    except Exception:
        return []
    candidates: list[Candidate] = []
    for item, level in document.iterate_items():
        title = getattr(item, "text", "")
        provenance = getattr(item, "prov", None)
        if getattr(item, "label", None) == "section_header" and provenance and is_major_heading(title):
            candidates.append(Candidate(" ".join(title.split()), provenance[0].page_no - 1,
                                        "docling_ocr" if ocr else "docling", 0.75 if ocr else 0.8,
                                        f"Docling section header at hierarchy level {level}"))
    return candidates


def detect_standard(
    source_path: str, page_count: int | None = None, *,
    layout_detector: Callable[[str], list[Candidate]] | Callable[..., list[Candidate]] | None = None,
) -> list[Candidate]:
    """Use PDF outlines first, then text headings where available.

    Docling is deliberately not required for the normal text-PDF fast path. A future
    OCR fallback can append candidates through this same public representation.
    """
    reader = PdfReader(source_path)
    candidates: list[Candidate] = []
    try:
        for item in reader.outline:
            if isinstance(item, list):
                continue
            title = getattr(item, "title", "")
            try:
                page = reader.get_destination_page_number(item)
            except Exception:
                continue
            candidates.append(Candidate(str(title), page, "outline", 0.95, "PDF outline"))
    except Exception:
        pass
    has_extractable_text = False
    for page_index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        has_extractable_text = has_extractable_text or bool(text.strip())
        for line in text.splitlines()[:12]:
            title = " ".join(line.split())
            if is_major_heading(title):
                candidates.append(Candidate(title, page_index, "text", 0.65, "Heading near page start"))
                break
    detector = layout_detector or _docling_layout_candidates
    candidates.extend(detector(source_path, ocr=False))
    if not has_extractable_text:
        candidates.extend(detector(source_path, ocr=True))
    return candidates
