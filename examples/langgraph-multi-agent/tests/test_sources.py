"""Saved findings must carry source URLs that really came from the search."""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.agents.research import ResearchAgent, attach_sources

A = "https://example.com/a"
B = "https://example.com/b_(draft)"
RESULTS = [f"Alpha: one (source: {A})", f"Beta: two (source: {B})"]
KNOWN = {A, B}


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({"text": "Claim", "sources": [1]}, f"Claim (source: {A})"),
        ({"text": "Claim", "sources": [2, "1", 2]}, f"Claim (source: {B}, {A})"),
        ({"text": "Claim", "sources": 1}, f"Claim (source: {A})"),
        ({"text": f"Claim, see {A}.", "sources": [1]}, f"Claim, see {A}."),
        ({"text": "Claim", "sources": []}, "Claim (source not identified)"),
        ({"text": "Claim", "sources": [0, 3, -1, True, None, "x"]}, "Claim (source not identified)"),
        ("Plain string", "Plain string (source not identified)"),
        (RESULTS[1], RESULTS[1]),
        ({"text": "  ", "sources": [1]}, ""),
    ],
)
def test_sources_come_from_the_cited_results(item: Any, expected: str) -> None:
    assert attach_sources(item, RESULTS, KNOWN) == expected


def test_invented_links_are_removed() -> None:
    finding = attach_sources(
        {"text": "Claim (https://invented.example/x).", "sources": [1]}, RESULTS, KNOWN
    )

    assert finding == f"Claim ([unverified link removed]). (source: {A})"


def test_a_link_that_starts_like_another_does_not_count_as_it() -> None:
    results = [f"One (source: {A})", f"Two (source: {A}bc)"]

    finding = attach_sources({"text": f"See {A}bc", "sources": [1]}, results, {A, f"{A}bc"})

    assert finding == f"See {A}bc (source: {A})"


def test_results_without_links_are_saved_unchanged() -> None:
    assert attach_sources({"text": "Claim", "sources": [1]}, ["No link here"], set()) == "Claim"


class FakeMemory:
    def __init__(self, prior: list[str]) -> None:
        self.prior = prior
        self.saved: list[str] = []

    def previous_feedback(self, topic: str) -> list[str]:
        return []

    def research_findings(self, topic: str) -> list[str]:
        return self.prior

    def write_memory(self, *, content: str, **_: Any) -> None:
        self.saved.append(content)


class FakeSearch:
    def search(self, topic: str) -> list[str]:
        return RESULTS


class FakeLLM:
    def __init__(self, response: str) -> None:
        self.response = response
        self.prompt = ""

    def invoke(self, prompt: str) -> str:
        self.prompt = prompt
        return self.response


def _run(response: str, prior: list[str] | None = None) -> tuple[list[str], str]:
    memory, llm = FakeMemory(prior or []), FakeLLM(response)
    state = ResearchAgent(llm=llm, memory=memory, search_tool=FakeSearch()).run({"topic": "t"})
    assert state["research_findings"] == memory.saved
    return memory.saved, llm.prompt


def test_agent_saves_the_link_when_the_model_leaves_it_out() -> None:
    saved, prompt = _run(json.dumps({"findings": [{"text": "Paraphrase", "sources": [2]}]}))

    assert saved == [f"Paraphrase (source: {B})"]
    assert f"[2] {RESULTS[1]}" in prompt


def test_agent_keeps_links_from_earlier_findings() -> None:
    old = "https://example.com/old_(page)"
    restated = f"Restated (source: {old})"

    saved, _ = _run(
        json.dumps({"findings": [{"text": restated, "sources": []}]}),
        prior=[f"Earlier (source: {A}, {old})"],
    )

    assert saved == [restated]


@pytest.mark.parametrize("response", ["not json", '{"findings": null}', '{"findings": "oops"}'])
def test_agent_falls_back_to_sourced_results(response: str) -> None:
    saved, _ = _run(response)

    assert saved == RESULTS
