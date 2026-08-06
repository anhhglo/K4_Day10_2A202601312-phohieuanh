"""Test tang reporting: markdown report tu payload JSON, khong goi mang/LLM.

`src/observability/reporting.py` tu nhan la "Defensive tuyet doi" trong docstring
cua no (moi truy cap dict deu dung `.get()`, thieu key thi in `n/a` chu khong
raise). Bo test nay khoa lai dung loi hua do: happy path phai ra so dung, va
payload rong/thieu key khong duoc lam crash.
"""

from __future__ import annotations

import pytest

from observability.reporting import (
    _as_float,
    _fmt_int,
    _fmt_num,
    _format_delta,
    _pass_fail,
    generate_corruption_report,
    generate_phase1_report,
)


# --------------------------------------------------------------------------- helpers


@pytest.mark.parametrize(
    "value,expected",
    [
        (1, 1.0),
        (1.5, 1.5),
        ("2.5", 2.5),
        (" 3 ", 3.0),
        (None, None),
        (True, None),
        (False, None),
        ("abc", None),
        (float("nan"), None),
        (float("inf"), None),
        (float("-inf"), None),
    ],
)
def test_as_float_coerces_or_rejects(value, expected):
    assert _as_float(value) == expected


def test_fmt_num_formats_with_requested_digits():
    assert _fmt_num(1.0 / 3, 4) == "0.3333"
    assert _fmt_num(None) == "n/a"
    assert _fmt_num("not-a-number") == "n/a"


def test_fmt_int_rounds_to_nearest():
    assert _fmt_int(2.6) == "3"
    assert _fmt_int(None) == "n/a"


def test_pass_fail_reads_bool_and_string_aliases():
    assert _pass_fail(True) == "PASS"
    assert _pass_fail(False) == "FAIL"
    assert _pass_fail("success") == "PASS"
    assert _pass_fail("error") == "FAIL"
    assert _pass_fail(None) == "n/a"


def test_format_delta_includes_percentage_when_baseline_nonzero():
    text = _format_delta(0.9, 1.0, 4)
    assert text.startswith("-0.1000")
    assert "%" in text


def test_format_delta_handles_zero_baseline():
    assert "baseline = 0" in _format_delta(1.0, 0.0, 4)


def test_format_delta_is_na_when_unparseable():
    assert _format_delta(None, 1.0) == "n/a"
    assert _format_delta(1.0, None) == "n/a"


# --------------------------------------------------------------------------- fixtures


def _metrics(hit_rate=1.0, f1=1.0, judge_acc=1.0, judge_score=5, samples=12):
    return {
        "samples": samples,
        "retrieval_hit_rate": hit_rate,
        "mean_token_f1": f1,
        "judge_accuracy": judge_acc,
        "mean_judge_score": judge_score,
        "ragas": {"skipped": "Set RUN_RAGAS=1 to enable the slower Ragas pass."},
    }


def _quality(success: bool, report_name: str = "unittest"):
    checks = [
        {"check": "row_count_minimum", "success": True, "observed": 12, "expected": ">= 10", "details": ""},
        {"check": "summary_min_length", "success": success, "observed": 0, "expected": ">= 80 chars", "details": ""},
    ]
    failed = [check["check"] for check in checks if not check["success"]]
    return {
        "report_name": report_name,
        "generated_at": "2026-08-06T00:00:00Z",
        "total_rows": 12,
        "checks": checks,
        "passed_checks": len(checks) - len(failed),
        "failed_checks": failed,
        "success_rate": (len(checks) - len(failed)) / len(checks),
        "success": success,
    }


def _freshness(stale_rows=0, total_rows=12):
    return {
        "generated_at": "2026-08-06T00:00:00Z",
        "total_rows": total_rows,
        "latest_published": "2028-06-15",
        "oldest_published": "2027-01-01",
        "max_age_days": 100,
        "min_age_days": -680,
        "median_age_days": -30,
        "freshness_threshold_days": 180,
        "stale_rows": stale_rows,
        "stale_ratio": stale_rows / total_rows,
        "is_fresh": stale_rows == 0,
        "status": "fresh" if stale_rows == 0 else "stale",
    }


# --------------------------------------------------------------------------- phase 1


def test_generate_phase1_report_renders_real_numbers(tmp_path):
    report_path = tmp_path / "phase1_report.md"
    source_summary = {
        "source_api": "Crossref REST API",
        "query": "agentic rag",
        "filter": "from-pub-date:2026-02-07",
        "raw_records": 60,
        "clean_rows": 58,
        "dropped_rows": 2,
        "collection": "papers-baseline",
    }
    generate_phase1_report(report_path, source_summary, _metrics(), _quality(True), _freshness())

    text = report_path.read_text(encoding="utf-8")
    assert "# Phase 1" in text
    assert "1.0000" in text  # retrieval_hit_rate / mean_token_f1 / judge_accuracy formatted to 4 digits
    assert "papers-baseline" in text
    assert "PASS" in text


def test_generate_phase1_report_is_defensive_with_empty_payloads(tmp_path):
    """Report khong duoc crash du 4 payload deu rong."""
    report_path = tmp_path / "phase1_report.md"
    generate_phase1_report(report_path, {}, {}, {}, {})

    text = report_path.read_text(encoding="utf-8")
    assert "# Phase 1" in text
    assert "n/a" in text


def test_generate_phase1_report_flags_low_retrieval_hit_rate(tmp_path):
    report_path = tmp_path / "phase1_report.md"
    generate_phase1_report(
        report_path,
        {"raw_records": 10, "clean_rows": 10},
        _metrics(hit_rate=0.3, samples=10),
        _quality(True),
        _freshness(),
    )
    assert "CẢNH BÁO NẶNG" in report_path.read_text(encoding="utf-8")


def test_generate_phase1_report_surfaces_failed_quality_checks(tmp_path):
    report_path = tmp_path / "phase1_report.md"
    generate_phase1_report(
        report_path,
        {"raw_records": 12, "clean_rows": 12},
        _metrics(),
        _quality(False),
        _freshness(),
    )
    text = report_path.read_text(encoding="utf-8")
    assert "Data quality FAIL" in text
    assert "summary_min_length" in text


# --------------------------------------------------------------------------- corruption comparison


def test_generate_corruption_report_shows_drop_then_recovery(tmp_path):
    report_path = tmp_path / "corruption_report.md"
    baseline = _metrics(hit_rate=1.0, f1=1.0, judge_acc=1.0, judge_score=5, samples=12)
    corrupted = _metrics(hit_rate=0.8, f1=0.75, judge_acc=0.7, judge_score=4, samples=12)
    repaired = _metrics(hit_rate=1.0, f1=1.0, judge_acc=1.0, judge_score=5, samples=12)

    generate_corruption_report(
        report_path,
        baseline_metrics=baseline,
        corrupted_metrics=corrupted,
        repaired_metrics=repaired,
        corrupted_quality=_quality(False),
        repaired_quality=_quality(True),
        corrupted_freshness=_freshness(stale_rows=2),
        repaired_freshness=_freshness(stale_rows=0),
    )

    text = report_path.read_text(encoding="utf-8")
    assert "-0.2000" in text  # corrupted retrieval_hit_rate delta vs baseline
    assert "Corruption CÓ làm giảm chất lượng" in text
    assert "Repair phục hồi" in text
    assert "Gãy khi corrupt → repair phục hồi" in text


def test_generate_corruption_report_warns_when_sample_counts_differ(tmp_path):
    report_path = tmp_path / "corruption_report.md"
    generate_corruption_report(
        report_path,
        baseline_metrics=_metrics(samples=12),
        corrupted_metrics=_metrics(samples=10),
        repaired_metrics=_metrics(samples=12),
        corrupted_quality=_quality(True),
        repaired_quality=_quality(True),
        corrupted_freshness=_freshness(),
        repaired_freshness=_freshness(),
    )
    assert "Cảnh báo so sánh" in report_path.read_text(encoding="utf-8")


def test_generate_corruption_report_is_defensive_with_empty_payloads(tmp_path):
    report_path = tmp_path / "corruption_report.md"
    generate_corruption_report(report_path, {}, {}, {}, {}, {}, {}, {})

    text = report_path.read_text(encoding="utf-8")
    assert "Corruption vs Repair" in text
    assert "n/a" in text
