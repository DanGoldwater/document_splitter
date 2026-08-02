from __future__ import annotations

import hashlib
import json
import asyncio
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from threading import Thread

from django.conf import settings
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from .services.detection import detect_standard, normalise_candidates
from .services.ai_detection import analyse_batches, make_openrouter_requester
from .services.jobs import JobLockedError, JobStore
from .services.models import eligible_image_models, load_catalog
from .services.native_picker import choose_pdf
from .services.pdf_info import PdfValidationError, inspect_pdf_path
from .services.pdf_info import render_thumbnail
from .services.splitting import create_unique_output_dir, split_pdf


def _store() -> JobStore:
    return JobStore(settings.DOCUMENT_SPLITTER_JOB_INDEX)


def _model_context() -> dict:
    catalog, stale = load_catalog(settings.DOCUMENT_SPLITTER_MODEL_CACHE)
    labels = {
        "gemini-3.6-flash": "Recommended default",
        "claude-sonnet-5": "Quality",
        "claude-opus-5": "Premium accuracy",
        "gpt-5.6-terra": "Quality",
        "gemini-3.5-flash-lite": "Speed",
    }
    models = eligible_image_models(catalog)
    for model in models:
        model["recommendation"] = next((label for fragment, label in labels.items() if fragment in model["id"].casefold()), "")
    groups: dict[str, list[dict]] = {}
    for model in models:
        provider = model["id"].split("/", 1)[0].title()
        groups.setdefault(provider, []).append(model)
    disabled = [model for model in catalog if model.get("disabled_reason")]
    if not any(model.get("id", "").startswith("deepseek/") for model in disabled):
        disabled.append({"id": "deepseek/deepseek-v4-flash-0731", "name": "DeepSeek V4 Flash",
                         "disabled_reason": "not currently image-capable"})
    default_model = next((model["id"] for model in models if model["recommendation"] == "Recommended default"), "")
    return {"models": models, "model_groups": groups, "default_model": default_model,
            "catalog_stale": stale, "disabled_models": disabled}


def _analyse(job_id: str) -> None:
    store = _store()
    try:
        job = store.load(job_id)
        store.update(job, status="reading_pdf", progress={"current": 0, "total": job.page_count})
        thumbnail_dir = job.work_dir / "thumbnails"
        for page_index in range(job.page_count):
            render_thumbnail(job.source_path, page_index, thumbnail_dir)
            store.update(job, status="reading_pdf", progress={"current": page_index + 1, "total": job.page_count})
        candidates = detect_standard(str(job.source_path), job.page_count)
        store.update(job, status="detecting_sections", progress={"current": job.page_count, "total": job.page_count})
        ai_error = None
        if job.method == "ai":
            store.update(job, status="analysing_pages_with_ai", progress={"current": 0, "total": job.page_count})
            logs = job.work_dir / "logs"
            logs.mkdir(exist_ok=True)
            api_key = os.environ.get("OPENROUTER_API_KEY")
            if not api_key or not job.model_id:
                ai_error = "AI analysis was skipped: configure OPENROUTER_API_KEY and select an image-capable model."
                (logs / "ai-batches.json").write_text(json.dumps({"failed_batches": [], "skipped": ai_error}, indent=2), encoding="utf-8")
            else:
                batches = [(start, min(start + 10, job.page_count)) for start in range(0, job.page_count, 10)]
                result = asyncio.run(analyse_batches(batches, make_openrouter_requester(job.source_path, job.model_id, api_key)))
                candidates.extend(result.candidates)
                (logs / "ai-batches.json").write_text(json.dumps({"failed_batches": result.failed_batches}, indent=2), encoding="utf-8")
                if result.failed_batches:
                    ai_error = f"AI analysis had {len(result.failed_batches)} failed batch(es); standard detection remains available for review."
                store.update(job, status="analysing_pages_with_ai", progress={"current": job.page_count, "total": job.page_count}, error=ai_error)
        store.save_sections(job.id, normalise_candidates(candidates, job.page_count))
        if ai_error:
            store.update(store.load(job.id), status="ready_for_review", error=ai_error)
    except Exception as exc:
        try:
            store.update(store.load(job_id), status="failed", error=str(exc))
        except Exception:
            pass


def start(request: HttpRequest) -> HttpResponse:
    if request.method in {"GET", "HEAD"}:
        return render(request, "splitter/start.html", {**_model_context(), "path": request.GET.get("path", "")})
    path = request.POST.get("path", "")
    try:
        info = inspect_pdf_path(path)
        if request.POST.get("action") == "inspect":
            return render(request, "splitter/start.html", {
                **_model_context(), "path": str(info.path), "preview": {
                    "filename": info.filename, "parent": str(info.parent), "size_bytes": info.size_bytes,
                    "page_count": info.page_count,
                },
            })
        method, model_id = request.POST.get("method", "standard"), request.POST.get("model_id") or None
        if method == "ai":
            model_ids = {model["id"] for model in _model_context()["models"]}
            if not model_id:
                raise PdfValidationError("Choose an image-capable model for AI visual detection.")
            if model_ids and model_id not in model_ids:
                raise PdfValidationError("The selected model is not currently image-capable.")
        job = _store().create(info.path, page_count=info.page_count, method=method, model_id=model_id)
    except (PdfValidationError, JobLockedError) as exc:
        return render(request, "splitter/start.html", {**_model_context(), "error": str(exc), "path": path}, status=400)
    if settings.DOCUMENT_SPLITTER_START_WORKER:
        Thread(target=_analyse, args=(job.id,), daemon=True).start()
    return redirect("review", job_id=job.id)


def choose_pdf_path(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return HttpResponse(status=405)
    selected = choose_pdf()
    return redirect(f"{reverse('start')}?{urlencode({'path': selected})}" if selected else reverse("start"))


def _job_or_404(job_id: str):
    try:
        return _store().load(job_id)
    except (KeyError, FileNotFoundError):
        from django.http import Http404
        raise Http404("Job not found")


def status(request: HttpRequest, job_id: str) -> JsonResponse:
    job = _job_or_404(job_id)
    labels = {"queued": "Queued", "reading_pdf": "Reading PDF", "detecting_sections": "Detecting sections",
              "analysing_pages_with_ai": "Analysing pages with AI", "ready_for_review": "Ready for review",
              "generating_files": "Generating files", "completed": "Completed", "failed": "Failed"}
    return JsonResponse({"id": job.id, "status": job.status, "stage": labels.get(job.status, job.status), "progress": job.progress, "error": job.error,
                         "review_url": reverse("review", args=[job.id])})


def review(request: HttpRequest, job_id: str) -> HttpResponse:
    job = _job_or_404(job_id)
    if request.method == "POST":
        try:
            payload = json.loads(request.body)
            sections = _store().save_sections(job.id, payload["sections"])
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        return JsonResponse({"sections": sections})
    return render(request, "splitter/review.html", {"job": job, "pages": range(1, job.page_count + 1)})


def generate(request: HttpRequest, job_id: str) -> HttpResponse:
    if request.method != "POST":
        return HttpResponse(status=405)
    store = _store()
    job = _job_or_404(job_id)
    if not job.sections:
        return HttpResponse("Save a section plan before generating files.", status=400)
    try:
        store.update(job, status="generating_files")
        destination = create_unique_output_dir(job.source_path)
        generated = split_pdf(job.source_path, destination, job.sections)
        manifest = {
            "schema_version": 1, "source_path": str(job.source_path),
            "source_sha256": hashlib.sha256(job.source_path.read_bytes()).hexdigest(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "method": job.method, "model_id": job.model_id,
            "sections": [{**section, "filename": file.filename} for section, file in zip(job.sections, generated)],
        }
        (destination / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        payload = json.loads((job.work_dir / "job.json").read_text())
        payload["output_dir"] = str(destination)
        (job.work_dir / "job.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        store.update(job, status="completed")
    except Exception as exc:
        store.update(job, status="failed", error=str(exc))
        return HttpResponse(f"Could not generate split files: {exc}", status=500)
    return redirect("completed", job_id=job.id)


def completed(request: HttpRequest, job_id: str) -> HttpResponse:
    job = _job_or_404(job_id)
    payload = json.loads((job.work_dir / "job.json").read_text())
    manifest_path = Path(payload["output_dir"]) / "manifest.json" if payload.get("output_dir") else None
    manifest = json.loads(manifest_path.read_text()) if manifest_path and manifest_path.is_file() else {"sections": []}
    return render(request, "splitter/completed.html", {"job": job, "output_dir": payload.get("output_dir"),
                                                        "files": [section["filename"] for section in manifest["sections"]]})


def reveal(request: HttpRequest, job_id: str) -> HttpResponse:
    if request.method != "POST":
        return HttpResponse(status=405)
    job = _job_or_404(job_id)
    payload = json.loads((job.work_dir / "job.json").read_text())
    output_dir = payload.get("output_dir")
    if not output_dir or not os.path.isdir(output_dir):
        return HttpResponse("Output folder is not available.", status=404)
    try:
        subprocess.Popen(["open", output_dir])
    except OSError as exc:
        return HttpResponse(f"Could not reveal folder: {exc}", status=500)
    return redirect("completed", job_id=job.id)


def thumbnail(request: HttpRequest, job_id: str, page_number: int) -> FileResponse:
    job = _job_or_404(job_id)
    if not 1 <= page_number <= job.page_count:
        from django.http import Http404
        raise Http404("Page not found")
    image = job.work_dir / "thumbnails" / f"{page_number:04d}.png"
    if not image.is_file():
        from django.http import Http404
        raise Http404("Thumbnail not available yet")
    return FileResponse(image.open("rb"), content_type="image/png")
