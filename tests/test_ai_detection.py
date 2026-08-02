import asyncio

from pathlib import Path

from pypdf import PdfWriter

from splitter.services.ai_detection import analyse_batches, make_openrouter_requester, parse_batch_response


def test_parse_batch_response_discards_invalid_page_indices_and_subsections() -> None:
    candidates = parse_batch_response(
        '{"candidates":[{"title":"Chapter 1","page_index":3,"confidence":0.9},'
        '{"title":"1.1 Detail","page_index":4,"confidence":0.9},'
        '{"title":"Chapter 2","page_index":9,"confidence":0.9}]}',
        start_page=3,
        end_page=5,
    )

    assert [(candidate.title, candidate.page_index) for candidate in candidates] == [("Chapter 1", 3)]


def test_batch_failure_is_recorded_while_other_batches_are_retained() -> None:
    attempts = {"first": 0}

    async def request_batch(start: int, end: int) -> str:
        if start == 0:
            attempts["first"] += 1
            raise RuntimeError("temporary failure")
        return '{"candidates":[{"title":"Chapter 2","page_index":2,"confidence":0.8}]}'

    result = asyncio.run(analyse_batches([(0, 2), (2, 4)], request_batch, retries=1))

    assert [(candidate.title, candidate.page_index) for candidate in result.candidates] == [("Chapter 2", 2)]
    assert result.failed_batches == [{"start_page": 0, "end_page": 2, "error": "temporary failure"}]
    assert attempts["first"] == 2


def test_openrouter_requester_sends_explicit_zero_based_page_labels(tmp_path: Path) -> None:
    source = tmp_path / "book.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with source.open("wb") as stream:
        writer.write(stream)
    sent = []

    async def sender(payload: dict) -> dict:
        sent.append(payload)
        return {"choices": [{"message": {"content": '{"candidates":[]}'}}]}

    result = asyncio.run(make_openrouter_requester(source, "vendor/model", "secret", sender)(0, 1))

    assert result == '{"candidates":[]}'
    assert sent[0]["model"] == "vendor/model"
    assert "zero-based PDF page indices: 0" in sent[0]["messages"][1]["content"][0]["text"]
