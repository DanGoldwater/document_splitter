import json
from pathlib import Path

from splitter.services.models import eligible_image_models, load_catalog


def test_catalog_keeps_image_models_and_shows_text_only_deepseek_disabled(tmp_path: Path) -> None:
    cache = tmp_path / "models.json"
    payload = {"data": [
        {"id": "google/gemini", "name": "Gemini", "architecture": {"input_modalities": ["text", "image"]}, "context_length": 1000},
        {"id": "deepseek/deepseek-v4-flash-0731", "name": "DeepSeek V4 Flash", "architecture": {"input_modalities": ["text"]}},
    ]}
    cache.write_text(json.dumps({"fetched_at": 0, "data": payload["data"]}))

    catalog, stale = load_catalog(cache, fetcher=lambda: payload, ttl_seconds=3600)

    assert not stale
    assert [model["id"] for model in eligible_image_models(catalog)] == ["google/gemini"]
    assert catalog[1]["disabled_reason"] == "not currently image-capable"


def test_catalog_uses_stale_cached_data_when_refresh_fails(tmp_path: Path) -> None:
    cache = tmp_path / "models.json"
    cache.write_text(json.dumps({"fetched_at": 0, "data": [
        {"id": "google/gemini", "architecture": {"input_modalities": ["image"]}},
    ]}))

    catalog, stale = load_catalog(cache, fetcher=lambda: (_ for _ in ()).throw(OSError("offline")), ttl_seconds=1)

    assert stale is True
    assert catalog[0]["id"] == "google/gemini"
