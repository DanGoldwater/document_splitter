from pathlib import Path

import pytest
from django.test import Client, override_settings
from unittest.mock import patch
from pypdf import PdfWriter


def _pdf(path: Path) -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with path.open("wb") as stream:
        writer.write(stream)


def test_start_path_validation_and_status_polling(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source)
    cache = tmp_path / "cache" / "jobs.json"
    with override_settings(DOCUMENT_SPLITTER_JOB_INDEX=cache, DOCUMENT_SPLITTER_START_WORKER=False):
        client = Client()
        response = client.post("/", {"path": str(source), "method": "standard"})

        assert response.status_code == 302
        status_url = response["Location"] + "status/"
        status = client.get(status_url)

    assert status.status_code == 200
    assert status.json()["status"] == "queued"


def test_start_rejects_invalid_selected_path(tmp_path: Path) -> None:
    with override_settings(DOCUMENT_SPLITTER_JOB_INDEX=tmp_path / "jobs.json"):
        response = Client().post("/", {"path": str(tmp_path / "missing.pdf"), "method": "standard"})

    assert response.status_code == 400
    assert "does not exist" in response.content.decode()


def test_start_can_preview_source_metadata_before_creating_job(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    _pdf(source)
    with override_settings(DOCUMENT_SPLITTER_JOB_INDEX=tmp_path / "jobs.json"):
        response = Client().post("/", {"path": str(source), "action": "inspect"})

    assert response.status_code == 200
    body = response.content.decode()
    assert "book.pdf" in body
    assert str(tmp_path) in body
    assert "1 page" in body


def test_native_picker_redirect_encodes_selected_path() -> None:
    with patch("splitter.views.choose_pdf", return_value="/Books/My Book & Notes.pdf"):
        response = Client().post("/choose-pdf/")

    assert response.status_code == 302
    assert response["Location"] == "/?path=%2FBooks%2FMy+Book+%26+Notes.pdf"
