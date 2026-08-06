"""Test tang retrieval: dung index Chroma that roi truy van.

Co dung embedding model that (`all-MiniLM-L6-v2`, da cache sau lan chay pipeline dau
tien) nhung KHONG goi LLM va KHONG goi mang. Index duoc ghi vao tmp chu khong vao
`data/chroma/` cua repo.
"""

from __future__ import annotations

import pandas as pd
import pytest

from core.utils import first_sentence
from retrieval.index import LocalEmbeddingIndex, SearchResult
from retrieval.qa import answer_question


@pytest.fixture(scope="module")
def manifest_path(tmp_path_factory):
    return tmp_path_factory.mktemp("embeddings") / "papers_embeddings_test.json"


@pytest.fixture(scope="module")
def index(small_df: pd.DataFrame, settings, manifest_path) -> LocalEmbeddingIndex:
    return LocalEmbeddingIndex.build(small_df, settings, manifest_path)


def test_index_contains_every_row(index, small_df):
    assert len(index.documents) == len(small_df)
    assert index.collection.count() == len(small_df)


def test_manifest_can_be_reloaded(index, settings, manifest_path, small_df):
    """Manifest phai du de dung lai index ma khong can dataframe goc."""
    reloaded = LocalEmbeddingIndex.load(settings, manifest_path)
    assert reloaded.collection_name == index.collection_name
    assert len(reloaded.documents) == len(small_df)

    query = small_df.iloc[0]["title"]
    assert [r.paper_id for r in reloaded.search(query, top_k=3)] == [
        r.paper_id for r in index.search(query, top_k=3)
    ]


def test_search_returns_scored_results(index, small_df):
    query = small_df.iloc[0]["title"]
    results = index.search(query, top_k=3)
    assert results
    assert all(isinstance(result, SearchResult) for result in results)
    assert all(0.0 <= result.score <= 1.0 for result in results)


def test_search_ranks_the_matching_paper_first(index, small_df):
    """Hoi bang chinh tieu de thi paper do phai dung dau bang xep hang."""
    for _, row in small_df.iterrows():
        top = index.search(row["title"], top_k=3)[0]
        assert top.paper_id == row["paper_id"]


def test_search_respects_top_k(index):
    assert len(index.search("machine learning", top_k=2)) <= 2


def test_search_result_metadata_matches_contract(index, small_df):
    result = index.search(small_df.iloc[0]["title"], top_k=1)[0]
    for key in ("paper_id", "title", "published", "authors_joined", "categories_joined", "summary"):
        assert key in result.metadata


def test_lookup_by_paper_id_and_title_is_case_insensitive(index, small_df):
    row = small_df.iloc[0]
    assert index.lookup(row["paper_id"].upper())["paper_id"] == row["paper_id"]
    assert index.lookup(row["title"].lower())["paper_id"] == row["paper_id"]


def test_lookup_returns_none_for_unknown_value(index):
    assert index.lookup("khong-ton-tai-trong-corpus") is None


def test_answer_question_routes_summary_questions(index, settings, small_df):
    row = small_df.iloc[0]
    result = answer_question(f"What is the main focus of '{row['title']}'?", settings=settings, index=index)
    assert result.answer == first_sentence(row["summary"])
    assert row["paper_id"] in result.retrieved_doc_ids


def test_answer_question_routes_author_questions(index, settings, small_df):
    row = small_df.iloc[0]
    result = answer_question(f"Who authored the paper '{row['title']}'?", settings=settings, index=index)
    assert result.answer == row["authors_joined"]


def test_answer_question_routes_date_questions(index, settings, small_df):
    row = small_df.iloc[0]
    result = answer_question(f"When was '{row['title']}' published on the record?", settings=settings, index=index)
    assert result.answer == row["published"]


def test_exact_title_lookup_wins_over_semantic_rank(index, settings, small_df):
    """Title trong nhay don phai duoc dua len dau du semantic search xep khac."""
    row = small_df.iloc[len(small_df) - 1]
    result = answer_question(f"Who authored the paper '{row['title']}'?", settings=settings, index=index)
    assert result.retrieved_doc_ids[0] == row["paper_id"]


def test_corrupted_index_loses_the_dropped_paper(small_df, settings, tmp_path_factory):
    """Bo mot paper khoi dataset thi cau hoi ve no khong con tra ve dung doc nua."""
    dropped = small_df.iloc[0]
    reduced = small_df.iloc[1:].reset_index(drop=True)
    manifest = tmp_path_factory.mktemp("embeddings_reduced") / "reduced.json"
    reduced_index = LocalEmbeddingIndex.build(reduced, settings, manifest)

    result = answer_question(
        f"What is the main focus of '{dropped['title']}'?", settings=settings, index=reduced_index
    )
    assert dropped["paper_id"] not in result.retrieved_doc_ids
    assert reduced_index.lookup(dropped["title"]) is None
