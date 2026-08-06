"""Test tang evaluation: token-F1, fallback cua LLM judge va evaluate_pipeline.

Khong goi LLM that: `build_llm` bi monkeypatch cho raise de ep `_judge_answer` roi ve
nhanh heuristic. Nho vay `evaluate_pipeline` van chay duoc end-to-end offline.
"""

from __future__ import annotations

import pandas as pd
import pytest

from evaluation import metrics as metrics_module
from evaluation.metrics import _token_f1, evaluate_pipeline
from evaluation.testset import build_test_set
from retrieval.index import LocalEmbeddingIndex


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """Chan moi loi goi LLM trong tang evaluation."""

    def explode(*args, **kwargs):
        raise RuntimeError("LLM bi chan trong test")

    monkeypatch.setattr(metrics_module, "build_llm", explode)


# --------------------------------------------------------------------------- token F1


def test_token_f1_is_one_for_identical_text():
    assert _token_f1("Ada Lovelace", "Ada Lovelace") == 1.0


def test_token_f1_ignores_case_and_extra_whitespace():
    assert _token_f1("Ada  Lovelace", "ada lovelace") == 1.0


def test_token_f1_is_zero_without_overlap():
    assert _token_f1("Ada Lovelace", "Alan Turing") == 0.0


def test_token_f1_is_zero_for_empty_input():
    assert _token_f1("", "anything") == 0.0
    assert _token_f1("anything", "") == 0.0


def test_token_f1_is_partial_for_partial_overlap():
    score = _token_f1("Ada Lovelace Turing", "Ada Lovelace")
    assert 0.0 < score < 1.0


# --------------------------------------------------------------------------- judge fallback


def test_judge_falls_back_when_llm_unavailable(real_settings):
    verdict = metrics_module._judge_answer(real_settings, "Q?", "Ada Lovelace", "Ada Lovelace")
    assert verdict.score == 5
    assert verdict.correct is True
    assert "Fallback" in verdict.reasoning


def test_judge_fallback_marks_wrong_answer_incorrect(real_settings):
    verdict = metrics_module._judge_answer(real_settings, "Q?", "Ada Lovelace", "Alan Turing")
    assert verdict.score == 1
    assert verdict.correct is False


def test_judge_verdict_score_is_bounded(real_settings):
    verdict = metrics_module._judge_answer(real_settings, "Q?", "a b c d", "a b")
    assert 1 <= verdict.score <= 5


# --------------------------------------------------------------------------- ragas


def test_ragas_is_skipped_unless_enabled(real_settings, monkeypatch):
    monkeypatch.delenv("RUN_RAGAS", raising=False)
    assert "skipped" in metrics_module._run_ragas(real_settings, [])


# --------------------------------------------------------------------------- evaluate_pipeline


@pytest.fixture(scope="module")
def evaluated(small_df: pd.DataFrame, settings, tmp_path_factory):
    """Chay evaluate_pipeline that tren index that + test set that."""
    tmp = tmp_path_factory.mktemp("evaluation")
    index = LocalEmbeddingIndex.build(small_df, settings, tmp / "embeddings.json")

    # build_test_set doi it nhat 5 paper; day la test set toi thieu dung dung khuon qa.py.
    test_set = []
    for position, (_, row) in enumerate(small_df.iterrows(), start=1):
        test_set.append(
            {
                "id": f"t{position:03d}",
                "question_type": "authors",
                "question": f"Who authored the paper '{row['title']}'?",
                "ground_truth": row["authors_joined"],
                "ground_truth_doc_ids": [row["paper_id"]],
            }
        )
    from core.utils import write_json

    test_set_path = tmp / "test_set.json"
    write_json(test_set_path, test_set)

    bundle = evaluate_pipeline(
        settings,
        index,
        test_set_path,
        tmp / "metrics.json",
        tmp / "answers.json",
    )
    return bundle, tmp, test_set


def test_evaluate_pipeline_scores_every_sample(evaluated):
    bundle, _, test_set = evaluated
    assert bundle.summary["samples"] == len(test_set)
    assert len(bundle.answers) == len(test_set)


def test_evaluate_pipeline_hits_ground_truth_docs(evaluated):
    bundle, _, _ = evaluated
    assert bundle.summary["retrieval_hit_rate"] == 1.0
    assert bundle.summary["mean_token_f1"] == 1.0


def test_evaluate_pipeline_writes_both_artifacts(evaluated):
    from core.utils import read_json

    bundle, tmp, _ = evaluated
    assert read_json(tmp / "metrics.json") == bundle.summary
    assert read_json(tmp / "answers.json") == bundle.answers


def test_answer_records_carry_full_evidence(evaluated):
    bundle, _, _ = evaluated
    for answer in bundle.answers:
        assert set(answer) >= {
            "id",
            "question_type",
            "question",
            "ground_truth",
            "ground_truth_doc_ids",
            "answer",
            "retrieved_doc_ids",
            "retrieved_contexts",
            "retrieval_hit",
            "token_f1",
            "judge",
        }
        assert answer["retrieved_contexts"], "phai luu context de con truy vet duoc"


def test_summary_metrics_match_answer_level_data(evaluated):
    bundle, _, _ = evaluated
    answers = bundle.answers
    expected_hit = sum(1 for a in answers if a["retrieval_hit"]) / len(answers)
    expected_f1 = sum(a["token_f1"] for a in answers) / len(answers)
    assert bundle.summary["retrieval_hit_rate"] == pytest.approx(expected_hit)
    assert bundle.summary["mean_token_f1"] == pytest.approx(expected_f1)


def test_missing_document_lowers_the_metrics(small_df, settings, tmp_path_factory):
    """Bo paper khoi index -> hit rate va token F1 phai giam, chung minh phep do co nhay."""
    from core.utils import write_json

    tmp = tmp_path_factory.mktemp("evaluation_degraded")
    dropped = small_df.iloc[0]
    reduced = small_df.iloc[1:].reset_index(drop=True)
    index = LocalEmbeddingIndex.build(reduced, settings, tmp / "embeddings.json")

    test_set = [
        {
            "id": "t001",
            "question_type": "authors",
            "question": f"Who authored the paper '{dropped['title']}'?",
            "ground_truth": dropped["authors_joined"],
            "ground_truth_doc_ids": [dropped["paper_id"]],
        }
    ]
    test_set_path = tmp / "test_set.json"
    write_json(test_set_path, test_set)

    bundle = evaluate_pipeline(settings, index, test_set_path, tmp / "metrics.json", tmp / "answers.json")
    assert bundle.summary["retrieval_hit_rate"] == 0.0
    assert bundle.summary["mean_token_f1"] < 1.0


# --------------------------------------------------------------------------- test set guards


def test_build_test_set_rejects_tiny_dataframe(small_df, tmp_path):
    with pytest.raises(ValueError):
        build_test_set(small_df.head(2), tmp_path / "test_set.json")


def test_build_test_set_is_deterministic(clean_df, tmp_path):
    first = build_test_set(clean_df, tmp_path / "a.json")
    second = build_test_set(clean_df, tmp_path / "b.json")
    assert first == second
