"""Search tool tests. They never call the network."""

from __future__ import annotations

import io
import json
from typing import Any
from urllib.error import HTTPError

import pytest
from src.agents import research
from src.agents.research import DuckDuckGoSearchTool, ExaSearchTool, default_search_tool


class FakeResponse(io.BytesIO):
    """BytesIO already supports the context manager protocol used by urlopen."""


def _respond_with(monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any]) -> list[Any]:
    requests: list[Any] = []

    def fake_urlopen(request: Any, timeout: float) -> FakeResponse:
        requests.append(request)
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(research, "urlopen", fake_urlopen)
    return requests


def test_exa_results_keep_their_source_url(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = _respond_with(
        monkeypatch,
        {
            "results": [
                {"title": "Paper", "url": "https://example.com/a", "highlights": ["One\n\n two"]},
                {"title": None, "url": "https://example.com/b", "highlights": None},
                {"title": "No link"},
            ]
        },
    )

    results = ExaSearchTool("secret").search("agent memory", max_results=3)

    assert results == [
        "Paper: One two (source: https://example.com/a)",
        "https://example.com/b (source: https://example.com/b)",
    ]
    assert json.loads(requests[0].data)["numResults"] == 3
    assert requests[0].get_header("X-api-key") == "secret"


def test_exa_long_excerpts_are_cut_but_keep_the_url(monkeypatch: pytest.MonkeyPatch) -> None:
    _respond_with(
        monkeypatch,
        {"results": [{"title": "T", "url": "https://example.com", "highlights": ["x" * 5000]}]},
    )

    [result] = ExaSearchTool("secret").search("topic")

    assert result.count("x") == ExaSearchTool.max_excerpt_chars + "https://example.com".count("x")
    assert result.endswith("(source: https://example.com)")


def test_exa_reports_empty_results(monkeypatch: pytest.MonkeyPatch) -> None:
    _respond_with(monkeypatch, {"results": []})

    assert ExaSearchTool("secret").search("topic") == [
        "No direct search results were returned for: topic"
    ]


def test_exa_http_error_is_clear_and_hides_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_urlopen(request: Any, timeout: float) -> None:
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(research, "urlopen", failing_urlopen)

    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        ExaSearchTool("top-secret-key").search("topic")
    assert "top-secret-key" not in str(error.value)


@pytest.mark.parametrize(
    ("key", "expected"),
    [("secret", ExaSearchTool), ("", DuckDuckGoSearchTool), ("  ", DuckDuckGoSearchTool)],
)
def test_default_tool_depends_on_the_key(
    monkeypatch: pytest.MonkeyPatch, key: str, expected: type
) -> None:
    monkeypatch.setenv("EXA_API_KEY", key)

    assert isinstance(default_search_tool(), expected)
