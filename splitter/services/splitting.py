"""Page-preserving output generation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader, PdfWriter


@dataclass(frozen=True)
class GeneratedFile:
    path: Path
    filename: str


def _safe_title(title: str) -> str:
    clean = re.sub(r"[^\w\s-]", "", title, flags=re.UNICODE)
    return " ".join(clean.split()) or "Untitled section"


def create_unique_output_dir(source: str | Path) -> Path:
    source_path = Path(source).resolve()
    base = source_path.parent / f"{source_path.stem} — split"
    candidate = base
    suffix = 2
    while True:
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            candidate = source_path.parent / f"{source_path.stem} — split ({suffix})"
            suffix += 1


def split_pdf(source: str | Path, output_dir: str | Path, sections: list[dict]) -> list[GeneratedFile]:
    reader = PdfReader(source)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    generated: list[GeneratedFile] = []
    for position, section in enumerate(sections, start=1):
        start, end = section["start_page"], section["end_page"]
        if not (0 <= start <= end < len(reader.pages)):
            raise ValueError("Section page ranges must be valid inclusive source ranges.")
        filename = f"{position:02d}_{_safe_title(section['title'])}.pdf"
        writer = PdfWriter()
        for page_index in range(start, end + 1):
            writer.add_page(reader.pages[page_index])
        path = destination / filename
        with path.open("wb") as stream:
            writer.write(stream)
        generated.append(GeneratedFile(path, filename))
    return generated
