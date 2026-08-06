"""Test tang agent: xac minh 3 tool cua LangChain agent noi dung dung du lieu index that.

Khong goi LLM that: `build_llm` va `create_agent` deu bi monkeypatch. `create_agent`
gia chi bat lai (model, tools, system_prompt, name) de test tu goi truc tiep tool,
thay vi chay ca vong lap agent that (can mang + API key).
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from retrieval import agent as agent_module
from retrieval.agent import build_agent, run_agent_question
from retrieval.index import LocalEmbeddingIndex


class _FakeAgent:
    """Dung lai object `create_agent` tra ve that su, chi de kiem tra build_agent goi dung tham so."""


@pytest.fixture
def captured_agent_kwargs(monkeypatch):
    captured: dict[str, Any] = {}

    def fake_build_llm(**kwargs):
        captured["build_llm_kwargs"] = kwargs
        return object()

    def fake_create_agent(**kwargs):
        captured["create_agent_kwargs"] = kwargs
        return _FakeAgent()

    monkeypatch.setattr(agent_module, "build_llm", fake_build_llm)
    monkeypatch.setattr(agent_module, "create_agent", fake_create_agent)
    return captured


@pytest.fixture(scope="module")
def manifest_path(tmp_path_factory):
    return tmp_path_factory.mktemp("agent_embeddings") / "papers_embeddings_test.json"


@pytest.fixture(scope="module")
def index(small_df: pd.DataFrame, settings, manifest_path) -> LocalEmbeddingIndex:
    return LocalEmbeddingIndex.build(small_df, settings, manifest_path)


def _tools_by_name(create_agent_kwargs: dict[str, Any]) -> dict[str, Any]:
    return {tool.name: tool for tool in create_agent_kwargs["tools"]}


# --------------------------------------------------------------------------- build_agent wiring


def test_build_agent_registers_all_tools(settings, index, captured_agent_kwargs):
    build_agent(settings, index)

    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])
    assert set(tools) == {"semantic_search_papers", "lookup_paper", "list_papers_by_date"}


def test_build_agent_uses_the_llm_from_build_llm(settings, index, monkeypatch):
    fake_llm = object()
    captured: dict[str, Any] = {}

    def fake_build_llm(**kwargs):
        captured["build_llm_kwargs"] = kwargs
        return fake_llm

    def fake_create_agent(**kwargs):
        captured["create_agent_kwargs"] = kwargs
        return _FakeAgent()

    monkeypatch.setattr(agent_module, "build_llm", fake_build_llm)
    monkeypatch.setattr(agent_module, "create_agent", fake_create_agent)

    build_agent(settings, index)

    assert captured["create_agent_kwargs"]["model"] is fake_llm
    assert captured["build_llm_kwargs"]["temperature"] == 0.0


def test_build_agent_names_the_agent_and_requires_tool_use(settings, index, captured_agent_kwargs):
    build_agent(settings, index)
    kwargs = captured_agent_kwargs["create_agent_kwargs"]
    assert kwargs["name"] == "paper_corpus_agent"
    assert "tool" in kwargs["system_prompt"].lower()


# --------------------------------------------------------------------------- tool behaviour


def test_semantic_search_tool_returns_matching_paper(settings, index, small_df, captured_agent_kwargs):
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])
    row = small_df.iloc[0]

    output = tools["semantic_search_papers"].invoke({"query": row["title"], "top_k": 2})

    assert f"paper_id: {row['paper_id']}" in output
    assert f"title: {row['title']}" in output
    assert "score:" in output


def test_lookup_tool_finds_paper_by_id(settings, index, small_df, captured_agent_kwargs):
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])
    row = small_df.iloc[0]

    output = tools["lookup_paper"].invoke({"paper_id_or_title": row["paper_id"]})

    assert f"paper_id: {row['paper_id']}" in output
    assert f"title: {row['title']}" in output


def test_lookup_tool_reports_no_match_for_unknown_value(settings, index, captured_agent_kwargs):
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])

    output = tools["lookup_paper"].invoke({"paper_id_or_title": "khong-ton-tai-trong-corpus"})

    assert output == "No exact paper match found."


def test_list_papers_by_date_returns_newest_first_by_default(settings, index, small_df, captured_agent_kwargs):
    """Regression: semantic search khong sort duoc theo ngay, tool nay phai lam dung viec do."""
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])

    output = tools["list_papers_by_date"].invoke({"n": len(small_df), "newest_first": True})

    expected_order = small_df.sort_values("published", ascending=False, kind="stable")["paper_id"].tolist()
    actual_order = [line.split("paper_id: ", 1)[1] for line in output.splitlines() if line.startswith("paper_id: ")]
    assert actual_order == expected_order


def test_list_papers_by_date_respects_oldest_first(settings, index, small_df, captured_agent_kwargs):
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])

    output = tools["list_papers_by_date"].invoke({"n": len(small_df), "newest_first": False})

    expected_order = small_df.sort_values("published", ascending=True)["paper_id"].tolist()
    actual_order = [line.split("paper_id: ", 1)[1] for line in output.splitlines() if line.startswith("paper_id: ")]
    assert actual_order == expected_order


def test_list_papers_by_date_respects_n(settings, index, captured_agent_kwargs):
    build_agent(settings, index)
    tools = _tools_by_name(captured_agent_kwargs["create_agent_kwargs"])

    output = tools["list_papers_by_date"].invoke({"n": 1})

    assert output.count("paper_id:") == 1


# --------------------------------------------------------------------------- run_agent_question


class _FakeMessage:
    def __init__(self, content: str):
        self.content = content


class _InvokeAgent:
    def __init__(self, messages: list[Any]):
        self._messages = messages

    def invoke(self, _payload):
        return {"messages": self._messages}


def test_run_agent_question_returns_last_message_content():
    agent = _InvokeAgent([_FakeMessage("intermediate"), _FakeMessage("final answer")])
    assert run_agent_question(agent, "Any question?") == "final answer"


def test_run_agent_question_returns_empty_string_when_no_messages():
    agent = _InvokeAgent([])
    assert run_agent_question(agent, "Any question?") == ""


def test_run_agent_question_falls_back_to_str_without_content_attribute():
    agent = _InvokeAgent(["raw-string-message"])
    assert run_agent_question(agent, "Any question?") == "raw-string-message"
