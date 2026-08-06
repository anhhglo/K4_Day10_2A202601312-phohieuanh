"""Kiem thu hop dong giua cac module (xem docs/schema_contract.md).

Bo test nay khong goi LLM va khong goi Crossref: no chay tren raw snapshot da luu
trong data/raw/ nen co the chay lai offline bat ky luc nao.

    .venv/bin/python -m pytest tests -q
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import re

import pandas as pd
import pytest

from core.utils import first_sentence
from evaluation.testset import build_test_set
from ingestion.cleaning import build_clean_dataframe
from ingestion.corruption import corrupt_clean_dataframe
from ingestion.crossref import load_raw_records
from observability.quality import build_freshness_report, run_data_quality_checks

RUN_DATE = datetime(2026, 8, 6, tzinfo=UTC)

REQUIRED_COLUMNS = {
    "paper_id",
    "title",
    "summary",
    "authors",
    "categories",
    "primary_category",
    "published",
    "updated",
    "abs_url",
    "pdf_url",
    "age_days",
    "authors_joined",
    "categories_joined",
    "summary_chars",
    "text_for_embedding",
}

# Cac cot ma retrieval/index.py::_build_documents doc truc tiep khi build metadata.
INDEX_METADATA_COLUMNS = {
    "paper_id",
    "title",
    "published",
    "authors_joined",
    "categories_joined",
    "summary",
    "abs_url",
    "pdf_url",
    "text_for_embedding",
}

EXPECTED_QUALITY_CHECKS = {
    "row_count_minimum",
    "paper_id_not_null",
    "paper_id_unique",
    "title_not_null",
    "summary_not_empty",
    "summary_min_length",
    "text_for_embedding_not_empty",
    "freshness_within_threshold",
}


# Fixture `settings`, `real_settings`, `clean_df` nam trong tests/conftest.py.


# --------------------------------------------------------------------------- cleaning


def test_clean_dataframe_has_contract_columns(clean_df):
    assert REQUIRED_COLUMNS <= set(clean_df.columns)
    assert INDEX_METADATA_COLUMNS <= set(clean_df.columns)


def test_clean_dataframe_is_not_empty(clean_df):
    assert len(clean_df) >= 10


def test_clean_dataframe_has_no_missing_values(clean_df):
    """Chroma metadata chi nhan str/int/float/bool nen khong duoc co NaN/None."""
    assert not clean_df.isna().any().any()


def test_paper_id_is_unique(clean_df):
    assert clean_df["paper_id"].duplicated().sum() == 0


def test_published_is_iso_date(clean_df):
    assert clean_df["published"].map(lambda v: bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)))).all()


def test_age_days_matches_published(clean_df):
    """age_days phai giu dau am cho paper co ngay xuat ban o tuong lai."""
    for _, row in clean_df.iterrows():
        expected = (RUN_DATE.date() - datetime.strptime(row["published"], "%Y-%m-%d").date()).days
        assert int(row["age_days"]) == expected


def test_text_for_embedding_contains_key_fields(clean_df):
    row = clean_df.iloc[0]
    text = row["text_for_embedding"]
    assert row["title"] in text
    assert row["summary"][:60] in text
    assert row["published"] in text


def test_summary_chars_matches_summary(clean_df):
    assert (clean_df["summary_chars"] == clean_df["summary"].str.len()).all()


# --------------------------------------------------------------------------- test set


@pytest.fixture(scope="module")
def test_set(clean_df, tmp_path_factory) -> list[dict]:
    output = tmp_path_factory.mktemp("eval") / "test_set.json"
    built = build_test_set(clean_df, output)
    assert json.loads(output.read_text(encoding="utf-8")) == built
    return built


def test_test_set_schema(test_set):
    assert len(test_set) >= 10
    for item in test_set:
        assert set(item) >= {"id", "question_type", "question", "ground_truth", "ground_truth_doc_ids"}
        assert item["ground_truth"], f"ground_truth rong o {item['id']}"
        assert item["ground_truth_doc_ids"]


def test_test_set_ids_are_unique(test_set):
    ids = [item["id"] for item in test_set]
    assert len(ids) == len(set(ids))


def test_questions_quote_the_title_for_exact_lookup(test_set, clean_df):
    """qa.py::answer_question dung regex '([^']+)' de lookup title chinh xac."""
    titles = set(clean_df["title"])
    for item in test_set:
        match = re.search(r"'([^']+)'", item["question"])
        assert match, f"cau hoi {item['id']} thieu title trong dau nhay don"
        assert match.group(1) in titles


def test_question_keywords_route_to_the_right_answer_branch(test_set, clean_df):
    """Mo phong qa.py::_extract_answer de chac chan ground_truth khop nhanh xu ly."""
    by_paper_id = {row["paper_id"]: row for _, row in clean_df.iterrows()}

    for item in test_set:
        lowered = item["question"].lower()
        row = by_paper_id[item["ground_truth_doc_ids"][0]]

        if "who authored" in lowered or "list the authors" in lowered:
            branch, expected = "authors", row["authors_joined"]
        elif "when was" in lowered or "publication date" in lowered or "published on" in lowered:
            branch, expected = "date", row["published"]
        elif "what categories" in lowered:
            branch, expected = "categories", row["categories_joined"]
        else:
            branch, expected = "summary", first_sentence(row["summary"])

        assert branch == item["question_type"], f"{item['id']}: keyword tro toi nhanh {branch}"
        assert item["ground_truth"] == expected, f"{item['id']}: ground_truth khong khop nhanh {branch}"


# --------------------------------------------------------------------------- quality


def test_quality_checks_cover_contract(clean_df, settings):
    report = run_data_quality_checks(clean_df, settings, "unittest")
    names = {check["check"] for check in report["checks"]}
    assert EXPECTED_QUALITY_CHECKS <= names
    assert report["total_rows"] == len(clean_df)
    assert report["success"] is True, f"clean data phai pass het: {report.get('failed_checks')}"
    for check in report["checks"]:
        assert set(check) >= {"check", "success", "observed", "expected"}


def test_quality_checks_detect_broken_data(clean_df, settings):
    broken = pd.concat([clean_df, clean_df.head(2)], ignore_index=True)
    broken.loc[0, "summary"] = ""
    broken.loc[0, "summary_chars"] = 0
    report = run_data_quality_checks(broken, settings, "unittest_broken")
    assert report["success"] is False
    assert {"paper_id_unique", "summary_not_empty"} <= set(report["failed_checks"])


def test_freshness_report(clean_df, settings, tmp_path):
    payload = build_freshness_report(clean_df, settings, tmp_path / "freshness.json")
    assert set(payload) >= {
        "latest_published",
        "oldest_published",
        "stale_rows",
        "total_rows",
        "is_fresh",
        "status",
    }
    assert payload["total_rows"] == len(clean_df)
    assert payload["latest_published"] >= payload["oldest_published"]
    assert payload["is_fresh"] is (payload["stale_rows"] == 0)
    assert json.loads((tmp_path / "freshness.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- corruption


@pytest.fixture(scope="module")
def corrupted(clean_df, tmp_path_factory):
    log_path = tmp_path_factory.mktemp("corrupt") / "corruption_log.json"
    df = corrupt_clean_dataframe(clean_df, log_path)
    return df, json.loads(log_path.read_text(encoding="utf-8"))


def test_corruption_does_not_mutate_input(clean_df, corrupted, settings):
    records = load_raw_records(settings.paths.raw_records_json)
    pristine = build_clean_dataframe(records, run_date=RUN_DATE)
    pd.testing.assert_frame_equal(clean_df.reset_index(drop=True), pristine.reset_index(drop=True))


def test_corruption_log_lists_every_operation(corrupted):
    _, log = corrupted
    types = {operation["type"] for operation in log["operations"]}
    assert types >= {
        "drop_latest_records",
        "blank_summary",
        "inject_noise",
        "truncate_title",
        "stale_dates",
        "duplicate_rows",
    }
    assert log["input_rows"] > 0


def test_corruption_is_deterministic(clean_df, corrupted, tmp_path):
    first, _ = corrupted
    second = corrupt_clean_dataframe(clean_df, tmp_path / "log.json")
    pd.testing.assert_frame_equal(first.reset_index(drop=True), second.reset_index(drop=True))


def test_corrupted_data_fails_quality_checks(corrupted, settings):
    df, _ = corrupted
    report = run_data_quality_checks(df, settings, "unittest_corrupted")
    assert report["success"] is False


def test_corrupted_data_keeps_index_schema(corrupted):
    df, _ = corrupted
    assert INDEX_METADATA_COLUMNS <= set(df.columns)
    assert not df.isna().any().any()
