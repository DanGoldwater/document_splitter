"""OpenRouter model catalogue caching and image-capability filtering."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable
from urllib.request import Request, urlopen


def _fetch_openrouter_catalog() -> dict:
    with urlopen(Request("https://openrouter.ai/api/v1/models", headers={"Accept": "application/json"}), timeout=15) as response:
        return json.loads(response.read())


def _decorate(models: list[dict]) -> list[dict]:
    result = []
    for model in models:
        item = dict(model)
        modalities = item.get("architecture", {}).get("input_modalities", [])
        if "image" not in modalities:
            item["disabled_reason"] = "not currently image-capable"
        result.append(item)
    return result


def load_catalog(cache_path: str | Path, *, fetcher: Callable[[], dict] = _fetch_openrouter_catalog,
                 ttl_seconds: int = 3600) -> tuple[list[dict], bool]:
    """Fetch current data, using last known data if network retrieval fails."""
    cache = Path(cache_path)
    cached = json.loads(cache.read_text()) if cache.exists() else None
    if cached and time.time() - cached.get("fetched_at", 0) < ttl_seconds:
        return _decorate(cached["data"]), False
    try:
        payload = fetcher()
        data = payload.get("data", [])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"fetched_at": time.time(), "data": data}), encoding="utf-8")
        return _decorate(data), False
    except Exception:
        if cached:
            return _decorate(cached["data"]), True
        return [], True


def eligible_image_models(catalog: list[dict]) -> list[dict]:
    return [model for model in catalog if not model.get("disabled_reason")]
