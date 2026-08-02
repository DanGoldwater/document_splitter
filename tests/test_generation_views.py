import json
from pathlib import Path

from django.test import Client, override_settings
from pypdf import PdfWriter

from splitter.services.jobs import JobStore


def _pdf(path: Path, count: int) -> None:
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(width=72, height=72)
    with path.open("wb") as stream:
        writer.write(stream)


def test_review_save_then_generation_writes_manifest_without_zip(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source, 3)
    cache = tmp_path / "cache" / "jobs.json"
    with override_settings(DOCUMENT_SPLITTER_JOB_INDEX=cache):
        job = JobStore(cache).create(source, page_count=3, method="standard", model_id=None)
        client = Client()
        saved = client.post(f"/jobs/{job.id}/", data=json.dumps({"sections": [{"title": "Chapter 1", "start_page": 1}]}), content_type="application/json")
        generated = client.post(f"/jobs/{job.id}/generate/")

    assert saved.status_code == 200
    assert generated.status_code == 302
    output = next(tmp_path.glob("book — split*"))
    assert (output / "manifest.json").exists()
    assert not list(output.glob("*.zip"))


def test_no_zip_download_route_is_exposed() -> None:
    assert Client().get("/download/book.zip").status_code == 404


def test_completion_screen_lists_generated_files(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source, 2)
    cache = tmp_path / "cache" / "jobs.json"
    with override_settings(DOCUMENT_SPLITTER_JOB_INDEX=cache):
        job = JobStore(cache).create(source, page_count=2, method="standard", model_id=None)
        store = JobStore(cache)
        store.save_sections(job.id, [{"title": "Chapter 1", "start_page": 1}])
        response = Client().post(f"/jobs/{job.id}/generate/", follow=True)

    assert response.status_code == 200
    assert "01_Front matter.pdf" in response.content.decode()
    assert "02_Chapter 1.pdf" in response.content.decode()
