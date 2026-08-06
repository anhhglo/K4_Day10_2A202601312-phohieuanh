"""Baseline pipeline (Phase 1): ingest -> clean -> index -> evaluate -> observe -> report.

Toàn bộ path artifact đều lấy từ `settings.paths` (`src/core/config.py`).
Xem hợp đồng ở `docs/schema_contract.md` mục 6.1.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.config import Settings, load_settings, normalized_provider
from core.utils import now_utc, read_json, write_csv, write_json
from evaluation.metrics import evaluate_pipeline
from evaluation.testset import build_test_set
from ingestion.cleaning import build_clean_dataframe
from ingestion.crossref import PaperRecord, fetch_source_records, load_raw_records
from observability.quality import build_freshness_report, run_data_quality_checks
from observability.reporting import generate_phase1_report
from retrieval.agent import build_agent, run_agent_question
from retrieval.index import LocalEmbeddingIndex

TOTAL_STEPS = 9
DEMO_QUESTION_COUNT = 2


# --------------------------------------------------------------------------------------
# Logging helpers
# --------------------------------------------------------------------------------------
def _log_banner(title: str) -> None:
    print("=" * 78, flush=True)
    print(title, flush=True)
    print("=" * 78, flush=True)


def _log_step(step: int, title: str) -> None:
    print(f"\n[BƯỚC {step}/{TOTAL_STEPS}] {title}", flush=True)


def _log_detail(message: str) -> None:
    print(f"    - {message}", flush=True)


def _format_number(value: Any) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.4f}"
    if value is None:
        return "n/a"
    return str(value)


# --------------------------------------------------------------------------------------
# Step functions
# --------------------------------------------------------------------------------------
def _load_records(settings: Settings) -> list[PaperRecord]:
    """Fetch từ Crossref khi được yêu cầu refresh hoặc chưa có snapshot, ngược lại đọc lại file."""
    raw_path = settings.paths.raw_records_json
    if settings.refresh_source or not raw_path.exists():
        reason = "REFRESH_SOURCE đang bật" if settings.refresh_source else "chưa có snapshot raw"
        _log_detail(f"Gọi {settings.source_api} ({reason})")
        _log_detail(f"query='{settings.source_query}' | filter='{settings.source_filter}'")
        records = fetch_source_records(settings)
        _log_detail(f"Đã lưu raw response: {settings.paths.raw_api_response}")
    else:
        _log_detail(f"Đọc lại snapshot có sẵn: {raw_path}")
        records = load_raw_records(raw_path)

    if not records:
        raise RuntimeError(
            "Không lấy được record nào từ nguồn dữ liệu. "
            "Hãy chạy lại với REFRESH_SOURCE=1 để gọi lại Crossref API."
        )

    _log_detail(f"Raw records: {len(records)}")
    return records


def _build_clean_dataset(records: list[PaperRecord]) -> pd.DataFrame:
    df = build_clean_dataframe(records, now_utc())
    if df.empty:
        raise RuntimeError(
            "build_clean_dataframe() trả về DataFrame rỗng - không thể build index. "
            "Kiểm tra lại dữ liệu raw hoặc các rule cleaning."
        )
    _log_detail(f"Clean rows: {len(df)} (loại bỏ {len(records) - len(df)} row)")
    return df


def _persist_clean_dataset(df: pd.DataFrame, settings: Settings) -> None:
    """CSV chỉ để người đọc; JSON mới là nguồn đọc lại chính thức (giữ nguyên cột list)."""
    write_csv(df, settings.paths.clean_csv)
    write_json(settings.paths.clean_json, df.to_dict(orient="records"))
    _log_detail(f"CSV : {settings.paths.clean_csv}")
    _log_detail(f"JSON: {settings.paths.clean_json}")


def _build_baseline_index(df: pd.DataFrame, settings: Settings) -> LocalEmbeddingIndex:
    index = LocalEmbeddingIndex.build(df, settings, settings.paths.embeddings_json)
    _log_detail(f"Collection Chroma: {index.collection_name} ({len(index.documents)} document)")
    _log_detail(f"Embedding model  : {settings.embedding_model}")
    _log_detail(f"Manifest         : {settings.paths.embeddings_json}")
    return index


def _resolve_test_set(df: pd.DataFrame, settings: Settings) -> list[dict[str, Any]]:
    """Test set được dùng CHUNG cho baseline/corrupted/repaired nên chỉ sinh mới khi thực sự cần."""
    testset_path = settings.paths.eval_testset
    if settings.refresh_test_set or not testset_path.exists():
        reason = "REFRESH_TEST_SET đang bật" if settings.refresh_test_set else "chưa có file test set"
        _log_detail(f"Sinh test set mới ({reason})")
        test_set = build_test_set(df, testset_path)
    else:
        _log_detail("Dùng lại test set đã có (giữ nguyên để so sánh giữa các phase)")
        test_set = read_json(testset_path)

    _log_detail(f"Số sample: {len(test_set)} | file: {testset_path}")
    return test_set


def _evaluate_baseline(settings: Settings, index: LocalEmbeddingIndex) -> dict[str, Any]:
    bundle = evaluate_pipeline(
        settings,
        index,
        settings.paths.eval_testset,
        settings.paths.baseline_metrics,
        settings.paths.baseline_answers,
    )
    _log_detail(f"Metrics: {settings.paths.baseline_metrics}")
    _log_detail(f"Answers: {settings.paths.baseline_answers}")
    return bundle.summary


def _run_observability(df: pd.DataFrame, settings: Settings) -> tuple[dict[str, Any], dict[str, Any]]:
    quality = run_data_quality_checks(df, settings, "baseline")
    freshness = build_freshness_report(df, settings, settings.paths.freshness_report)
    _log_detail(
        f"Quality  : passed={quality.get('passed_checks', 'n/a')} | "
        f"failed={quality.get('failed_checks', [])} | success={quality.get('success')}"
    )
    _log_detail(f"Freshness: status={freshness.get('status')} | stale_rows={freshness.get('stale_rows')}")
    _log_detail(f"Thư mục quality: {settings.paths.quality_dir}")
    return quality, freshness


def _build_source_summary(
    settings: Settings,
    index: LocalEmbeddingIndex,
    raw_count: int,
    clean_count: int,
    test_set_size: int,
) -> dict[str, Any]:
    return {
        "source_api": settings.source_api,
        "query": settings.source_query,
        "filter": settings.source_filter,
        "raw_records": raw_count,
        "clean_rows": clean_count,
        "dropped_rows": raw_count - clean_count,
        "collection": index.collection_name,
        "embedding_model": settings.embedding_model,
        "llm_provider": normalized_provider(settings),
        "llm_model": settings.model_name,
        "test_set_size": test_set_size,
        "generated_at": now_utc().isoformat(),
    }


def _run_agent_demo(
    settings: Settings,
    index: LocalEmbeddingIndex,
    test_set: list[dict[str, Any]],
) -> None:
    """Demo agent là phần "nice to have": lỗi LLM không được làm sập pipeline."""
    questions = [item["question"] for item in test_set[:DEMO_QUESTION_COUNT]]
    if not questions:
        write_json(settings.paths.demo_answers, {"error": "Test set rỗng, không có câu hỏi để demo."})
        _log_detail("Bỏ qua demo: test set rỗng")
        return

    try:
        agent = build_agent(settings, index)
        demo_answers: list[dict[str, Any]] = []
        for question in questions:
            try:
                answer = run_agent_question(agent, question)
                demo_answers.append({"question": question, "answer": answer})
                _log_detail(f"OK  | {question[:70]}")
            except Exception as exc:  # noqa: BLE001 - lỗi LLM không được làm sập pipeline
                demo_answers.append({"question": question, "error": f"{type(exc).__name__}: {exc}"})
                _log_detail(f"LỖI | {question[:70]} -> {type(exc).__name__}: {exc}")

        if any("answer" in item for item in demo_answers):
            write_json(settings.paths.demo_answers, demo_answers)
        else:
            write_json(
                settings.paths.demo_answers,
                {"error": "Tất cả câu hỏi demo đều lỗi khi gọi LLM.", "attempts": demo_answers},
            )
    except Exception as exc:  # noqa: BLE001 - không khởi tạo được LLM/agent
        write_json(settings.paths.demo_answers, {"error": f"{type(exc).__name__}: {exc}"})
        _log_detail(
            f"Không khởi tạo được agent ({type(exc).__name__}: {exc}) - đã ghi error vào demo_answers"
        )

    _log_detail(f"Demo answers: {settings.paths.demo_answers}")


def _print_summary_table(
    settings: Settings,
    source_summary: dict[str, Any],
    metrics: dict[str, Any],
    quality: dict[str, Any],
    freshness: dict[str, Any],
) -> None:
    print("\n" + "=" * 78, flush=True)
    print("TÓM TẮT BASELINE (PHASE 1)", flush=True)
    print("=" * 78, flush=True)

    rows: list[tuple[str, Any]] = [
        ("raw_records", source_summary.get("raw_records")),
        ("clean_rows", source_summary.get("clean_rows")),
        ("dropped_rows", source_summary.get("dropped_rows")),
        ("collection", source_summary.get("collection")),
        ("test_set_size", source_summary.get("test_set_size")),
        ("samples", metrics.get("samples")),
        ("retrieval_hit_rate", metrics.get("retrieval_hit_rate")),
        ("mean_token_f1", metrics.get("mean_token_f1")),
        ("judge_accuracy", metrics.get("judge_accuracy")),
        ("mean_judge_score", metrics.get("mean_judge_score")),
        ("quality_success", quality.get("success")),
        ("quality_success_rate", quality.get("success_rate")),
        ("quality_failed_checks", ", ".join(quality.get("failed_checks", [])) or "none"),
        ("freshness_status", freshness.get("status")),
        ("freshness_stale_rows", freshness.get("stale_rows")),
    ]
    for label, value in rows:
        print(f"  {label:<24}: {_format_number(value)}", flush=True)

    print("-" * 78, flush=True)
    print(f"  {'report_markdown':<24}: {settings.paths.baseline_report}", flush=True)
    print("=" * 78, flush=True)


# --------------------------------------------------------------------------------------
# Entrypoint
# --------------------------------------------------------------------------------------
def main() -> None:
    """Chạy toàn bộ baseline pipeline và sinh artifact cho phase 1."""
    _log_banner("PHASE 1 - BASELINE DATA PIPELINE")

    _log_step(1, "Load settings")
    settings = load_settings()
    _log_detail(f"Project dir : {settings.paths.project_dir}")
    _log_detail(f"LLM         : {normalized_provider(settings)} / {settings.model_name}")
    _log_detail(f"Freshness threshold: {settings.freshness_threshold_days} ngày")

    _log_step(2, "Lấy raw records từ nguồn dữ liệu")
    records = _load_records(settings)

    _log_step(3, "Clean dữ liệu và ghi artifact")
    df = _build_clean_dataset(records)
    _persist_clean_dataset(df, settings)

    _log_step(4, "Build embedding index (Chroma - collection baseline)")
    index = _build_baseline_index(df, settings)

    _log_step(5, "Chuẩn bị evaluation test set")
    test_set = _resolve_test_set(df, settings)

    _log_step(6, "Chạy evaluation pipeline (retrieval + QA + LLM judge)")
    metrics = _evaluate_baseline(settings, index)

    _log_step(7, "Data quality checks + freshness report")
    quality, freshness = _run_observability(df, settings)

    _log_step(8, "Sinh markdown report cho phase 1")
    source_summary = _build_source_summary(settings, index, len(records), len(df), len(test_set))
    generate_phase1_report(
        settings.paths.baseline_report,
        source_summary,
        metrics,
        quality,
        freshness,
    )
    _log_detail(f"Report: {settings.paths.baseline_report}")

    _log_step(9, "Demo agent trên vài câu hỏi lấy từ test set")
    _run_agent_demo(settings, index, test_set)

    _print_summary_table(settings, source_summary, metrics, quality, freshness)
    print(
        "\nPhase 1 hoàn tất. Bước tiếp theo: .venv/bin/python script/run_corruption_flow.py\n",
        flush=True,
    )
