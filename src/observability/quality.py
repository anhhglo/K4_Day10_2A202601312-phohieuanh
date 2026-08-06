from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from core.config import Settings
from core.utils import now_utc, write_json

#: Nguong row toi thieu de coi dataset la dung duoc cho evaluation.
MIN_ROW_COUNT = 10
#: Do dai abstract toi thieu (dong bo voi quy tac cleaning muc 1.2).
MIN_SUMMARY_CHARS = 80


def _make_check(check: str, success: bool, observed: Any, expected: str, details: str) -> dict[str, Any]:
    """Dong goi mot check theo dung schema contract muc 3.1.

    `observed` luon la con so thuc do duoc (so row vi pham, gia tri min/max...),
    khong bao gio chi la true/false — nguoi cham can nhin thay bang chung.
    """
    return {
        "check": check,
        "success": bool(success),
        "observed": observed,
        "expected": expected,
        "details": details,
    }


def _blank_count(df: pd.DataFrame, column: str) -> int | None:
    """Dem so row co `column` bi NaN/None hoac chuoi rong. None = thieu cot."""
    if column not in df.columns:
        return None
    series = df[column]
    return int((series.isna() | series.fillna("").astype(str).str.strip().eq("")).sum())


def _missing_column_check(check: str, column: str, expected: str) -> dict[str, Any]:
    """Check that bai khi cleaned dataframe khong co cot can kiem tra."""
    return _make_check(
        check=check,
        success=False,
        observed=None,
        expected=expected,
        details=f"Thieu cot '{column}' trong dataframe — khong the kiem tra.",
    )


def _not_null_check(df: pd.DataFrame, check: str, column: str) -> dict[str, Any]:
    """Check chung cho cac cot text bat buoc khong rong."""
    expected = f"0 row co '{column}' rong/NaN"
    violations = _blank_count(df, column)
    if violations is None:
        return _missing_column_check(check, column, expected)
    return _make_check(
        check=check,
        success=violations == 0,
        observed=violations,
        expected=expected,
        details=f"{violations}/{len(df)} row co '{column}' rong hoac NaN.",
    )


def _row_count_check(total_rows: int) -> dict[str, Any]:
    return _make_check(
        check="row_count_minimum",
        success=total_rows >= MIN_ROW_COUNT,
        observed=total_rows,
        expected=f">= {MIN_ROW_COUNT}",
        details=f"Dataset co {total_rows} row (nguong toi thieu {MIN_ROW_COUNT}).",
    )


def _paper_id_unique_check(df: pd.DataFrame) -> dict[str, Any]:
    expected = "0 paper_id trung lap"
    if "paper_id" not in df.columns:
        return _missing_column_check("paper_id_unique", "paper_id", expected)
    duplicates = int(df["paper_id"].duplicated().sum())
    return _make_check(
        check="paper_id_unique",
        success=duplicates == 0,
        observed=duplicates,
        expected=expected,
        details=f"{duplicates} row co paper_id da xuat hien truoc do (tren tong {len(df)} row).",
    )


def _summary_min_length_check(df: pd.DataFrame) -> dict[str, Any]:
    expected = f"moi summary_chars >= {MIN_SUMMARY_CHARS}"
    if "summary_chars" not in df.columns:
        return _missing_column_check("summary_min_length", "summary_chars", expected)
    lengths = pd.to_numeric(df["summary_chars"], errors="coerce").fillna(0)
    violations = int((lengths < MIN_SUMMARY_CHARS).sum())
    shortest = int(lengths.min()) if len(lengths) else 0
    return _make_check(
        check="summary_min_length",
        success=violations == 0,
        observed=violations,
        expected=expected,
        details=f"{violations}/{len(df)} row co abstract ngan hon {MIN_SUMMARY_CHARS} ky tu; ngan nhat = {shortest}.",
    )


def _freshness_check(df: pd.DataFrame, threshold_days: int) -> dict[str, Any]:
    """Chi row co `age_days` > threshold moi bi coi la stale.

    `age_days` AM nghia la ngay xuat ban nam o tuong lai (dac thu metadata
    Crossref, dataset hien tai co published 2027-2028) — van la FRESH, khong
    duoc `abs()` hay clamp truoc khi so sanh.
    """
    expected = f"0 row co age_days > {threshold_days}"
    if "age_days" not in df.columns:
        return _missing_column_check("freshness_within_threshold", "age_days", expected)
    ages = pd.to_numeric(df["age_days"], errors="coerce")
    stale_rows = int((ages > threshold_days).sum())
    max_age = int(ages.max()) if ages.notna().any() else 0
    return _make_check(
        check="freshness_within_threshold",
        success=stale_rows == 0,
        observed=stale_rows,
        expected=expected,
        details=(
            f"{stale_rows}/{len(df)} row cu hon {threshold_days} ngay; age_days lon nhat = {max_age}. "
            "age_days am = ngay xuat ban tuong lai, van tinh la fresh."
        ),
    )


def _collect_checks(df: pd.DataFrame, settings: Settings) -> list[dict[str, Any]]:
    """Bo check toi thieu theo contract muc 3.1 — ten check la khoa so sanh giua cac phase."""
    return [
        _row_count_check(len(df)),
        _not_null_check(df, "paper_id_not_null", "paper_id"),
        _paper_id_unique_check(df),
        _not_null_check(df, "title_not_null", "title"),
        _not_null_check(df, "summary_not_empty", "summary"),
        _summary_min_length_check(df),
        _not_null_check(df, "text_for_embedding_not_empty", "text_for_embedding"),
        _freshness_check(df, settings.freshness_threshold_days),
    ]


def run_data_quality_checks(df: pd.DataFrame, settings: Settings, report_name: str) -> dict[str, Any]:
    """Chay bo data quality check tren mot dataframe va ghi report JSON.

    Report duoc ghi ra `settings.paths.quality_dir / f"{report_name}.json"`
    (`report_name` thuong la "baseline" / "corrupted" / "repaired"). Cac phase
    so sanh voi nhau bang *ten check*, nen ten trong `_collect_checks` la mot
    phan cua hop dong, khong duoc doi.

    Args:
        df: Dataframe can kiem tra (cleaned / corrupted / repaired).
        settings: Settings da load — cung cap `paths.quality_dir` va
            `freshness_threshold_days`.
        report_name: Ten phase, dong thoi la ten file JSON dau ra.

    Returns:
        Payload theo schema contract muc 3.1, gom `checks` (moi check co
        `observed` la con so thuc do), `passed_checks`, `failed_checks`,
        `success_rate` va `success`.
    """
    checks = _collect_checks(df, settings)
    failed_checks = [check["check"] for check in checks if not check["success"]]
    passed_checks = len(checks) - len(failed_checks)

    payload: dict[str, Any] = {
        "report_name": report_name,
        "generated_at": now_utc().isoformat(),
        "total_rows": len(df),
        "checks": checks,
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "success_rate": round(passed_checks / len(checks), 3) if checks else 0.0,
        "success": not failed_checks,
    }

    write_json(settings.paths.quality_dir / f"{report_name}.json", payload)
    return payload


def _published_bounds(df: pd.DataFrame) -> tuple[str | None, str | None]:
    """Lay ngay xuat ban moi nhat / cu nhat (chuoi `YYYY-MM-DD` sort duoc theo lexicographic)."""
    if "published" not in df.columns:
        return None, None
    published = df["published"].dropna().astype(str).str.strip()
    published = published[published != ""]
    if published.empty:
        return None, None
    return published.max(), published.min()


def build_freshness_report(df: pd.DataFrame, settings: Settings, report_path: Path) -> dict[str, Any]:
    """Tong hop freshness cua dataset va ghi JSON ra `report_path`.

    Quy uoc ve `age_days` (dac thu dataset Crossref hien tai): `age_days` AM
    nghia la paper co ngay xuat ban trong TUONG LAI (2027-2028) — day van duoc
    tinh la FRESH. Chi row co `age_days > settings.freshness_threshold_days`
    moi bi dem vao `stale_rows`. Khong `abs()`, khong clamp gia tri am.

    Args:
        df: Dataframe can do freshness.
        settings: Settings da load — cung cap `freshness_threshold_days`.
        report_path: Duong dan JSON dau ra (vi du
            `settings.paths.freshness_report` hoac
            `settings.paths.quality_dir / "freshness_report_corrupted.json"`).

    Returns:
        Payload theo schema contract muc 3.2, voi `is_fresh = stale_rows == 0`
        va `status` la "fresh" / "stale".
    """
    threshold = settings.freshness_threshold_days
    total_rows = len(df)
    latest_published, oldest_published = _published_bounds(df)

    ages = pd.to_numeric(df.get("age_days", pd.Series(dtype="float64")), errors="coerce").dropna()
    stale_rows = int((ages > threshold).sum())

    payload: dict[str, Any] = {
        "generated_at": now_utc().isoformat(),
        "total_rows": total_rows,
        "latest_published": latest_published,
        "oldest_published": oldest_published,
        "max_age_days": int(ages.max()) if not ages.empty else None,
        "min_age_days": int(ages.min()) if not ages.empty else None,
        "median_age_days": int(round(float(ages.median()))) if not ages.empty else None,
        "freshness_threshold_days": threshold,
        "stale_rows": stale_rows,
        "stale_ratio": round(stale_rows / total_rows, 3) if total_rows else 0.0,
        "is_fresh": stale_rows == 0,
        "status": "fresh" if stale_rows == 0 else "stale",
    }

    write_json(report_path, payload)
    return payload
