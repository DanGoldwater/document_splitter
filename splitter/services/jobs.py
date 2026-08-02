"""Durable filesystem-backed jobs; no database history is required."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .detection import section_ranges


class JobLockedError(RuntimeError):
    pass


class ReviewValidationError(ValueError):
    pass


@dataclass
class Job:
    id: str
    work_dir: Path
    source_path: Path
    page_count: int
    method: str
    model_id: str | None
    status: str
    sections: list[dict]
    error: str | None = None
    progress: dict | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def _source_fingerprint(source: Path) -> str:
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _log(work_dir: Path, event: str, **details: object) -> None:
    logs = work_dir / "logs"
    logs.mkdir(exist_ok=True)
    entry = {"at": _now(), "event": event, **details}
    with (logs / "job.log").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, sort_keys=True) + "\n")


class JobStore:
    schema_version = 1

    def __init__(self, index_path: str | Path | None = None) -> None:
        self._known_work_dirs: dict[str, Path] = {}
        self.index_path = Path(index_path or Path.cwd() / ".document-splitter-cache" / "jobs.json")

    def _remember(self, job_id: str, work_dir: Path) -> None:
        self._known_work_dirs[job_id] = work_dir
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        existing = json.loads(self.index_path.read_text()) if self.index_path.exists() else {}
        existing[job_id] = str(work_dir)
        _write_json(self.index_path, existing)

    def _find_work_dir(self, job_id: str) -> Path:
        known = self._known_work_dirs.get(job_id)
        if known is not None:
            return known
        if self.index_path.exists():
            indexed = json.loads(self.index_path.read_text()).get(job_id)
            if indexed:
                return Path(indexed)
        raise KeyError("The job could not be found.")

    def _work_dir(self, source: Path) -> Path:
        fingerprint = hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12]
        return source.parent / ".document-splitter" / f"{source.stem}-{fingerprint}"

    def create(self, source: str | Path, *, page_count: int, method: str, model_id: str | None) -> Job:
        source_path = Path(source).resolve()
        work_dir = self._work_dir(source_path)
        work_dir.mkdir(parents=True, exist_ok=True)
        lock = work_dir / "job.lock"
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(descriptor)
        except FileExistsError as exc:
            raise JobLockedError("This PDF is already being processed.") from exc
        job = Job(uuid.uuid4().hex, work_dir, source_path, page_count, method, model_id, "queued", [])
        _write_json(work_dir / "job.json", {
            "schema_version": self.schema_version, "id": job.id, "source_path": str(source_path),
            "source_fingerprint": _source_fingerprint(source_path),
            "page_count": page_count, "method": method, "model_id": model_id, "status": "queued",
            "created_at": _now(), "updated_at": _now(), "progress": {"current": 0, "total": page_count},
            "error": None,
        })
        _log(work_dir, "queued")
        self._remember(job.id, work_dir)
        return job

    def load(self, job_id: str, *, work_dir: str | Path | None = None) -> Job:
        root = Path(work_dir) if work_dir is not None else self._find_work_dir(job_id)
        payload = json.loads((root / "job.json").read_text(encoding="utf-8"))
        if payload["id"] != job_id:
            raise KeyError("Job identifier does not match its manifest.")
        sections_path = root / "sections.json"
        sections = json.loads(sections_path.read_text()) if sections_path.exists() else []
        self._remember(job_id, root)
        return Job(job_id, root, Path(payload["source_path"]), payload["page_count"], payload["method"],
                   payload.get("model_id"), payload["status"], sections, payload.get("error"), payload.get("progress"))

    def update(self, job: Job, *, status: str, progress: dict | None = None, error: str | None = None) -> Job:
        path = job.work_dir / "job.json"
        payload = json.loads(path.read_text())
        payload.update({"status": status, "updated_at": _now(), "error": error})
        if progress is not None:
            payload["progress"] = progress
        _write_json(path, payload)
        _log(job.work_dir, status, progress=payload.get("progress"), error=error)
        job.status, job.error, job.progress = status, error, payload.get("progress")
        if status in {"completed", "failed"}:
            (job.work_dir / "job.lock").unlink(missing_ok=True)
        return job

    def save_sections(self, job_id: str, sections: list[dict], *, work_dir: str | Path | None = None) -> list[dict]:
        if work_dir is None:
            work_dir = self._find_work_dir(job_id)
        job = self.load(job_id, work_dir=work_dir)
        starts: set[int] = set()
        cleaned: list[dict] = []
        for section in sections:
            title = str(section.get("title", "")).strip()
            start = section.get("start_page")
            if not title:
                raise ReviewValidationError("Every section needs a title.")
            if not isinstance(start, int) or not 0 <= start < job.page_count:
                raise ReviewValidationError("Section starts must be valid source pages.")
            if start in starts:
                raise ReviewValidationError("There can be only one section start per page.")
            starts.add(start)
            cleaned.append({"title": title, "start_page": start, "source": section.get("source", "manual"),
                            "confidence": section.get("confidence"), "front_matter": bool(section.get("front_matter", False))})
        if 0 not in starts:
            cleaned.append({"title": "Front matter", "start_page": 0, "source": "automatic",
                            "confidence": 1.0, "front_matter": True})
        ranged = section_ranges(cleaned, job.page_count)
        _write_json(job.work_dir / "sections.json", ranged)
        self.update(job, status="ready_for_review")
        return ranged
