from pathlib import Path

import pytest

from splitter.services.jobs import JobStore, JobLockedError, ReviewValidationError


def test_job_persists_review_edits_and_recovers_from_disk(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    store = JobStore()
    job = store.create(source, page_count=6, method="standard", model_id=None)
    store.save_sections(job.id, [
        {"title": "Chapter 1", "start_page": 2, "source": "layout", "confidence": 0.8},
    ])

    recovered = JobStore().load(job.id, work_dir=job.work_dir)

    assert recovered.status == "ready_for_review"
    assert recovered.sections[0]["title"] == "Front matter"
    assert recovered.sections[1]["end_page"] == 5
    assert "source_fingerprint" in (job.work_dir / "job.json").read_text()


def test_review_rejects_duplicate_starts_and_restores_page_zero_coverage(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    job = JobStore().create(source, page_count=4, method="standard", model_id=None)

    with pytest.raises(ReviewValidationError, match="one section start"):
        JobStore().save_sections(job.id, [
            {"title": "Chapter 1", "start_page": 1},
            {"title": "Chapter 2", "start_page": 1},
        ], work_dir=job.work_dir)

    sections = JobStore().save_sections(job.id, [{"title": "Chapter 1", "start_page": 1}], work_dir=job.work_dir)
    assert [(section["title"], section["start_page"], section["end_page"]) for section in sections] == [
        ("Front matter", 0, 0), ("Chapter 1", 1, 3)
    ]


def test_job_lock_prevents_second_active_job_for_same_source(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    store = JobStore()
    store.create(source, page_count=1, method="standard", model_id=None)

    with pytest.raises(JobLockedError):
        store.create(source, page_count=1, method="standard", model_id=None)


def test_restart_recovers_job_from_persisted_index_and_keeps_error(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    index = tmp_path / "app-cache" / "jobs.json"
    created = JobStore(index).create(source, page_count=1, method="standard", model_id=None)

    restarted = JobStore(index)
    restarted.update(restarted.load(created.id), status="failed", error="Unreadable source")
    recovered = JobStore(index).load(created.id)

    assert recovered.status == "failed"
    assert recovered.error == "Unreadable source"


def test_review_add_move_delete_results_in_contiguous_full_coverage(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    job = JobStore().create(source, page_count=8, method="standard", model_id=None)

    sections = JobStore().save_sections(job.id, [
        {"title": "Part one", "start_page": 2},
        {"title": "Appendix", "start_page": 6},
    ], work_dir=job.work_dir)
    # Move Part one, delete Appendix, and add a new back-matter boundary.
    edited = JobStore().save_sections(job.id, [
        {"title": "Part one", "start_page": 3},
        {"title": "Index", "start_page": 7},
    ], work_dir=job.work_dir)

    assert [(item["title"], item["start_page"], item["end_page"]) for item in sections] == [
        ("Front matter", 0, 1), ("Part one", 2, 5), ("Appendix", 6, 7)
    ]
    assert [(item["title"], item["start_page"], item["end_page"]) for item in edited] == [
        ("Front matter", 0, 2), ("Part one", 3, 6), ("Index", 7, 7)
    ]


def test_job_status_transitions_are_written_to_a_local_log(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    source.write_bytes(b"source")
    store = JobStore()
    job = store.create(source, page_count=1, method="standard", model_id=None)
    store.update(job, status="reading_pdf")

    log = (job.work_dir / "logs" / "job.log").read_text()
    assert "queued" in log
    assert "reading_pdf" in log
