"""Bounded, validated AI visual-analysis batching independent of the web layer."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from dataclasses import dataclass
from typing import Awaitable, Callable
from urllib.request import Request, urlopen

from .detection import Candidate, is_major_heading


@dataclass(frozen=True)
class BatchAnalysis:
    candidates: list[Candidate]
    failed_batches: list[dict]


def parse_batch_response(content: str, *, start_page: int, end_page: int) -> list[Candidate]:
    """Accept only well-formed, in-batch major-section candidates from model JSON."""
    try:
        payload = json.loads(content.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
    except json.JSONDecodeError:
        return []
    raw_candidates = payload.get("candidates", payload.get("chapters", []))
    if not isinstance(raw_candidates, list):
        return []
    candidates: list[Candidate] = []
    for item in raw_candidates:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        page = item.get("page_index", item.get("pdf_page_index"))
        confidence = item.get("confidence", 0.7)
        if not isinstance(title, str) or not isinstance(page, int) or not isinstance(confidence, (int, float)):
            continue
        if not start_page <= page < end_page or not is_major_heading(title):
            continue
        candidates.append(Candidate(" ".join(title.split()), page, "ai", max(0.0, min(float(confidence), 1.0)), "AI visual analysis"))
    return candidates


async def analyse_batches(
    batches: list[tuple[int, int]], request_batch: Callable[[int, int], Awaitable[str]], *, retries: int = 1,
    concurrency: int = 3,
) -> BatchAnalysis:
    """Run bounded concurrent batches; a failed batch never erases valid results."""
    semaphore = asyncio.Semaphore(concurrency)

    async def one(start: int, end: int) -> tuple[list[Candidate], dict | None]:
        async with semaphore:
            last_error = "Unknown AI batch failure"
            for _ in range(retries + 1):
                try:
                    return parse_batch_response(await request_batch(start, end), start_page=start, end_page=end), None
                except Exception as exc:
                    last_error = str(exc)
            return [], {"start_page": start, "end_page": end, "error": last_error}

    results = await asyncio.gather(*(one(start, end) for start, end in batches))
    candidates = [candidate for batch, _ in results for candidate in batch]
    failed = [failure for _, failure in results if failure]
    return BatchAnalysis(candidates, failed)


def _post_openrouter(payload: dict, api_key: str) -> dict:
    request = Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=90) as response:
        return json.loads(response.read())


def make_openrouter_requester(
    source_path: str | Path, model_id: str, api_key: str, sender: Callable[[dict], Awaitable[dict]] | None = None,
) -> Callable[[int, int], Awaitable[str]]:
    """Create a batch requester without persisting API credentials or page images."""
    source = Path(source_path)

    async def request_batch(start_page: int, end_page: int) -> str:
        import fitz

        content: list[dict] = [{
            "type": "text",
            "text": (
                f"These are consecutive pages with zero-based PDF page indices: {', '.join(map(str, range(start_page, end_page)))}. "
                "Identify only pages that begin a major document division (chapter, part, contents, preface, "
                "introduction, appendix, bibliography, references, or index). Exclude running headers and subsections. "
                "Return JSON only: {\"candidates\":[{\"title\":string,\"page_index\":integer,\"confidence\":number}]}."
            ),
        }]
        with fitz.open(source) as document:
            for page_index in range(start_page, end_page):
                encoded = base64.b64encode(document[page_index].get_pixmap(matrix=fitz.Matrix(1.2, 1.2), alpha=False).tobytes("png")).decode()
                content.extend([
                    {"type": "text", "text": f"PAGE {page_index}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
                ])
        payload = {"model": model_id, "messages": [
            {"role": "system", "content": "You analyse visual PDF structure. Follow the requested JSON schema exactly."},
            {"role": "user", "content": content},
        ], "response_format": {"type": "json_object"}, "max_tokens": 2000}
        response = await sender(payload) if sender else await asyncio.to_thread(_post_openrouter, payload, api_key)
        return response["choices"][0]["message"]["content"]

    return request_batch
