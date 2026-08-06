"""Corruption flow (Phase 2): corrupt -> evaluate -> repair -> compare.

Pipeline này chạy SAU `pipelines/phase1.py` và tái sử dụng:
- `settings.paths.clean_json`      : dataset baseline đã clean,
- `settings.paths.baseline_metrics`: metrics baseline để so sánh,
- `settings.paths.eval_testset`    : CÙNG một test set cho cả 3 trạng thái.

Ba trạng thái baseline/corrupted/repaired dùng 3 manifest embeddings khác nhau nên
mỗi trạng thái có collection Chroma riêng.
Xem hợp đồng ở `docs/schema_contract.md` mục 6.2.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from core.config import Settings, load_settings, normalized_provider
from core.utils import now_utc, read_json, write_csv, write_json
from evaluation.metrics import evaluate_pipeline
from ingestion.cleaning import build_clean_dataframe
from ingestion.corruption import corrupt_clean_dataframe
from ingestion.crossref import load_raw_records
from observability.quality import build_freshness_report, run_data_quality_checks
from observability.reporting import generate_corruption_report
from retrieval.index import LocalEmbeddingIndex

TOTAL_STEPS = 9
CORRUPTED_FRESHNESS_FILENAME = "freshness_report_corrupted.json"
REPAIRED_FRESHNESS_FILENAME = "freshness_report_repaired.json"
COMPARED_METRICS = (
    "retrieval_hit_rate",
    "mean_token_f1",
    "judge_accuracy",
    "mean_judge_score",
)


# --------------------------------------------------------------------------------------
# Logging helpers
# --------------------------------------------------------------------------------------
def _log_banner(title: str) -> None:
    print("=" * 92, flush=True)
    print(title, flush=True)
    print("=" * 92, flush=True)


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


def _format_delta(current: Any, baseline: Any) -> str:
    if isinstance(current, bool) or isinstance(baseline, bool):
        return "n/a"
    if not isinstance(current, (int, float)) or not isinstance(baseline, (int, float)):
        return "n/a"
    return f"{float(current) - float(baseline):+.4f}"


# --------------------------------------------------------------------------------------
# Step functions
# --------------------------------------------------------------------------------------
def _require_phase1_artifacts(settings: Settings) -> None:
    """Fail sớm với thông báo rõ ràng nếu phase 1 chưa được chạy."""
    required: list[tuple[str, Path]] = [
        ("dataset clean baseline", settings.paths.clean_json),
        ("metrics baseline", settings.paths.baseline_metrics),
        ("test set đánh giá", settings.paths.eval_testset),
        ("snapshot raw records (cần cho bước repair)", settings.paths.raw_records_json),
    ]
    missing = [(label, path) for label, path in required if not Path(path).exists()]
    if missing:
        details = "\n".join(f"  - thiếu {label}: {path}" for label, path in missing)
        raise RuntimeError(
            "Chạy script/run_phase1.py trước khi chạy corruption flow.\n"
            "Các artifact bắt buộc sau đang thiếu:\n"
            f"{details}\n"
            "Lệnh gợi ý: .venv/bin/python script/run_phase1.py"
        )
    _log_detail("Đã có đủ artifact của phase 1")


def _load_baseline_state(settings: Settings) -> tuple[pd.DataFrame, dict[str, Any]]:
    baseline_df = pd.DataFrame(read_json(settings.paths.clean_json))
    baseline_metrics = read_json(settings.paths.baseline_metrics)
    if baseline_df.empty:
        raise RuntimeError(
            f"Dataset baseline rỗng: {settings.paths.clean_json}. "
            "Hãy chạy lại script/run_phase1.py để sinh lại dữ liệu clean."
        )
    _log_detail(f"Baseline rows   : {len(baseline_df)} ({settings.paths.clean_json})")
    _log_detail(
        f"Baseline metrics: samples={baseline_metrics.get('samples')} ({settings.paths.baseline_metrics})"
    )
    return baseline_df, baseline_metrics


def _persist_dataframe(df: pd.DataFrame, csv_path: Path, json_path: Path) -> None:
    """CSV chỉ để người đọc; JSON là nguồn đọc lại chính thức (giữ nguyên cột list)."""
    write_csv(df, csv_path)
    write_json(json_path, df.to_dict(orient="records"))
    _log_detail(f"CSV : {csv_path}")
    _log_detail(f"JSON: {json_path}")


def _build_corrupted_dataset(baseline_df: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    corrupted_df = corrupt_clean_dataframe(baseline_df, settings.paths.corruption_log)
    _log_detail(f"Rows sau corruption: {len(corrupted_df)} (baseline {len(baseline_df)})")
    _log_detail(f"Corruption log     : {settings.paths.corruption_log}")
    _persist_dataframe(
        corrupted_df,
        settings.paths.corrupted_clean_csv,
        settings.paths.corrupted_clean_json,
    )
    return corrupted_df


def _rebuild_from_raw(settings: Settings) -> pd.DataFrame:
    """Repair = chạy lại pipeline clean từ raw records, KHÔNG vá tay corrupted dataframe."""
    records = load_raw_records(settings.paths.raw_records_json)
    repaired_df = build_clean_dataframe(records, now_utc())
    if repaired_df.empty:
        raise RuntimeError(
            "Repair thất bại: build_clean_dataframe() trả về DataFrame rỗng từ "
            f"{settings.paths.raw_records_json}."
        )
    _log_detail(f"Raw records: {len(records)} -> repaired rows: {len(repaired_df)}")
    _persist_dataframe(
        repaired_df,
        settings.paths.repaired_clean_csv,
        settings.paths.repaired_clean_json,
    )
    return repaired_df


def _index_and_evaluate(
    df: pd.DataFrame,
    settings: Settings,
    embeddings_output_path: Path,
    metrics_output_path: Path,
    answers_output_path: Path,
) -> dict[str, Any]:
    """Mỗi trạng thái có collection Chroma riêng nhưng dùng CHUNG settings.paths.eval_testset."""
    index = LocalEmbeddingIndex.build(df, settings, embeddings_output_path)
    _log_detail(f"Collection: {index.collection_name} ({len(index.documents)} document)")
    _log_detail(f"Manifest  : {embeddings_output_path}")

    bundle = evaluate_pipeline(
        settings,
        index,
        settings.paths.eval_testset,
        metrics_output_path,
        answers_output_path,
    )
    _log_detail(f"Test set  : {settings.paths.eval_testset} ({bundle.summary.get('samples')} sample)")
    _log_detail(f"Metrics   : {metrics_output_path}")
    _log_detail(f"Answers   : {answers_output_path}")
    return bundle.summary


def _run_observability(
    df: pd.DataFrame,
    settings: Settings,
    report_name: str,
    freshness_path: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    quality = run_data_quality_checks(df, settings, report_name)
    freshness = build_freshness_report(df, settings, freshness_path)
    _log_detail(
        f"Quality  : passed={quality.get('passed_checks', 'n/a')} | "
        f"failed={quality.get('failed_checks', [])} | success={quality.get('success')}"
    )
    _log_detail(f"Quality file  : {settings.paths.quality_dir / f'{report_name}.json'}")
    _log_detail(f"Freshness: status={freshness.get('status')} | stale_rows={freshness.get('stale_rows')}")
    _log_detail(f"Freshness file: {freshness_path}")
    return quality, freshness


def _print_comparison_table(
    settings: Settings,
    baseline_metrics: dict[str, Any],
    corrupted_metrics: dict[str, Any],
    repaired_metrics: dict[str, Any],
    corrupted_quality: dict[str, Any],
    repaired_quality: dict[str, Any],
    corrupted_freshness: dict[str, Any],
    repaired_freshness: dict[str, Any],
) -> None:
    print("\n" + "=" * 92, flush=True)
    print("SO SÁNH BASELINE / CORRUPTED / REPAIRED", flush=True)
    print("=" * 92, flush=True)

    print(
        f"{'metric':<22}{'baseline':>12}{'corrupted':>12}{'repaired':>12}"
        f"{'delta corr':>16}{'delta rep':>16}",
        flush=True,
    )
    print("-" * 92, flush=True)
    for metric in COMPARED_METRICS:
        baseline_value = baseline_metrics.get(metric)
        corrupted_value = corrupted_metrics.get(metric)
        repaired_value = repaired_metrics.get(metric)
        print(
            f"{metric:<22}"
            f"{_format_number(baseline_value):>12}"
            f"{_format_number(corrupted_value):>12}"
            f"{_format_number(repaired_value):>12}"
            f"{_format_delta(corrupted_value, baseline_value):>16}"
            f"{_format_delta(repaired_value, baseline_value):>16}",
            flush=True,
        )

    print("-" * 92, flush=True)
    print(
        f"{'quality_success':<22}{'-':>12}"
        f"{_format_number(corrupted_quality.get('success')):>12}"
        f"{_format_number(repaired_quality.get('success')):>12}",
        flush=True,
    )
    print(
        f"{'quality_failed_checks':<22}"
        f"corrupted=[{', '.join(corrupted_quality.get('failed_checks', [])) or 'none'}] "
        f"repaired=[{', '.join(repaired_quality.get('failed_checks', [])) or 'none'}]",
        flush=True,
    )
    print(
        f"{'freshness_status':<22}{'-':>12}"
        f"{_format_number(corrupted_freshness.get('status')):>12}"
        f"{_format_number(repaired_freshness.get('status')):>12}",
        flush=True,
    )
    print(
        f"{'stale_rows':<22}{'-':>12}"
        f"{_format_number(corrupted_freshness.get('stale_rows')):>12}"
        f"{_format_number(repaired_freshness.get('stale_rows')):>12}",
        flush=True,
    )

    print("-" * 92, flush=True)
    print(f"  Report so sánh: {settings.paths.comparison_report}", flush=True)
    print("=" * 92, flush=True)


# --------------------------------------------------------------------------------------
# Entrypoint
# --------------------------------------------------------------------------------------
def main() -> None:
    """Chạy flow corruption -> evaluate -> repair -> compare và sinh artifact cho phase 2."""
    _log_banner("PHASE 2 - CORRUPTION / REPAIR FLOW")

    _log_step(1, "Load settings và kiểm tra artifact của phase 1")
    settings = load_settings()
    _log_detail(f"Project dir : {settings.paths.project_dir}")
    _log_detail(f"LLM         : {normalized_provider(settings)} / {settings.model_name}")
    _require_phase1_artifacts(settings)

    _log_step(2, "Load dataset baseline và baseline metrics")
    baseline_df, baseline_metrics = _load_baseline_state(settings)

    _log_step(3, "Sinh corrupted dataset và ghi artifact")
    corrupted_df = _build_corrupted_dataset(baseline_df, settings)

    _log_step(4, "Build index corrupted + evaluate (cùng test set với baseline)")
    corrupted_metrics = _index_and_evaluate(
        corrupted_df,
        settings,
        settings.paths.corrupted_embeddings_json,
        settings.paths.corrupted_metrics,
        settings.paths.corrupted_answers,
    )

    _log_step(5, "Data quality + freshness trên corrupted dataset")
    corrupted_quality, corrupted_freshness = _run_observability(
        corrupted_df,
        settings,
        "corrupted",
        settings.paths.quality_dir / CORRUPTED_FRESHNESS_FILENAME,
    )

    _log_step(6, "Repair: chạy lại cleaning từ raw records (không vá tay corrupted df)")
    repaired_df = _rebuild_from_raw(settings)

    _log_step(7, "Build index repaired + evaluate (cùng test set với baseline)")
    repaired_metrics = _index_and_evaluate(
        repaired_df,
        settings,
        settings.paths.repaired_embeddings_json,
        settings.paths.repaired_metrics,
        settings.paths.repaired_answers,
    )

    _log_step(8, "Data quality + freshness trên repaired dataset")
    repaired_quality, repaired_freshness = _run_observability(
        repaired_df,
        settings,
        "repaired",
        settings.paths.quality_dir / REPAIRED_FRESHNESS_FILENAME,
    )

    _log_step(9, "Sinh markdown report so sánh 3 trạng thái")
    generate_corruption_report(
        settings.paths.comparison_report,
        baseline_metrics,
        corrupted_metrics,
        repaired_metrics,
        corrupted_quality,
        repaired_quality,
        corrupted_freshness,
        repaired_freshness,
    )
    _log_detail(f"Report: {settings.paths.comparison_report}")

    _print_comparison_table(
        settings,
        baseline_metrics,
        corrupted_metrics,
        repaired_metrics,
        corrupted_quality,
        repaired_quality,
        corrupted_freshness,
        repaired_freshness,
    )
    print("\nCorruption flow hoàn tất.\n", flush=True)
