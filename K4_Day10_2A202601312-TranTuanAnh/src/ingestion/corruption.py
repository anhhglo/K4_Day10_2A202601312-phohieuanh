from __future__ import annotations

import random
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.utils import now_utc, write_json
from ingestion.cleaning import DATE_FORMAT, build_embedding_text

CORRUPTION_SEED = 42
NOISE_TOKEN = "lorem ipsum ###ERR### \x00 <<<garbled-chunk>>>"

DROP_LATEST_RATIO = 0.20
DROP_LATEST_MINIMUM = 2
BLANK_SUMMARY_RATIO = 0.15
INJECT_NOISE_RATIO = 0.15
TRUNCATE_TITLE_RATIO = 0.15
STALE_DATE_RATIO = 0.20
TRUNCATED_TITLE_CHARS = 12
STALE_YEARS = 3
DUPLICATE_ROW_COUNT = 3


def corrupt_clean_dataframe(df: pd.DataFrame, output_log_path: Path) -> pd.DataFrame:
    """Mo phong sau dang su co du lieu tren cleaned dataframe.

    Input:
        df: cleaned dataframe theo schema contract muc 1 (khong bi mutate).
        output_log_path: duong dan JSON de ghi corruption log.
    Output:
        pd.DataFrame ban da bi lam hong, da rebuild `text_for_embedding` va
        `summary_chars`, index da reset.

    Cac thao tac: drop_latest_records, blank_summary, inject_noise,
    truncate_title, stale_dates, duplicate_rows. Toan bo lua chon row dung
    `random.Random(CORRUPTION_SEED)` nen ket qua deterministic giua cac lan chay.
    """
    rng = random.Random(CORRUPTION_SEED)
    working = df.copy(deep=True)
    input_rows = len(working)
    operations: list[dict[str, Any]] = []

    working, drop_log = _drop_latest_records(working)
    operations.append(drop_log)
    operations.append(_blank_summaries(working, rng))
    operations.append(_inject_noise(working, rng))
    operations.append(_truncate_titles(working, rng))
    operations.append(_make_dates_stale(working, rng))
    working, duplicate_log = _duplicate_rows(working, rng)
    operations.append(duplicate_log)

    corrupted = _rebuild_derived_columns(working)

    write_json(
        output_log_path,
        {
            "generated_at": now_utc().isoformat(),
            "seed": CORRUPTION_SEED,
            "input_rows": input_rows,
            "output_rows": len(corrupted),
            "operations": operations,
        },
    )
    return corrupted


def _log_entry(operation_type: str, paper_ids: list[str], description: str) -> dict[str, Any]:
    """Tao mot entry chuan cho corruption log."""
    return {
        "type": operation_type,
        "rows_affected": len(paper_ids),
        "paper_ids": paper_ids,
        "description": description,
    }


def _sample_labels(
    df: pd.DataFrame,
    rng: random.Random,
    ratio: float,
    candidate_labels: list[Any] | None = None,
    minimum: int = 1,
) -> list[Any]:
    """Chon ngau nhien (deterministic) mot tap index label theo ty le `ratio`."""
    labels = list(df.index) if candidate_labels is None else list(candidate_labels)
    if not labels:
        return []
    count = min(len(labels), max(minimum, round(len(labels) * ratio)))
    return sorted(rng.sample(labels, count), key=labels.index)


def _paper_ids(df: pd.DataFrame, labels: list[Any]) -> list[str]:
    """Lay danh sach paper_id tuong ung voi cac index label."""
    return [str(value) for value in df.loc[labels, "paper_id"].tolist()]


def _drop_latest_records(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Xoa ~20% row moi nhat theo `published` de mo phong ingestion job fail."""
    if df.empty:
        return df, _log_entry("drop_latest_records", [], "Dataframe rong, khong co row de xoa.")

    count = min(len(df), max(DROP_LATEST_MINIMUM, round(len(df) * DROP_LATEST_RATIO)))
    latest_labels = list(
        df.sort_values(by=["published", "paper_id"], ascending=False).head(count).index
    )
    dropped_ids = _paper_ids(df, latest_labels)

    return df.drop(index=latest_labels).copy(), _log_entry(
        "drop_latest_records",
        dropped_ids,
        f"Xoa {len(dropped_ids)} row moi nhat theo published (~{DROP_LATEST_RATIO:.0%}).",
    )


def _blank_summaries(df: pd.DataFrame, rng: random.Random) -> dict[str, Any]:
    """Xoa trang `summary` cua ~15% row de mo phong parser tra ve rong."""
    labels = _sample_labels(df, rng, BLANK_SUMMARY_RATIO)
    affected_ids = _paper_ids(df, labels)
    for label in labels:
        df.at[label, "summary"] = ""
        df.at[label, "summary_chars"] = 0
    return _log_entry(
        "blank_summary",
        affected_ids,
        f"Set summary rong cho {len(affected_ids)} row (~{BLANK_SUMMARY_RATIO:.0%}).",
    )


def _inject_noise(df: pd.DataFrame, rng: random.Random) -> dict[str, Any]:
    """Chen token rac vao giua `summary` cua ~15% row con noi dung."""
    candidates = [label for label in df.index if str(df.at[label, "summary"]).strip()]
    labels = _sample_labels(df, rng, INJECT_NOISE_RATIO, candidate_labels=candidates)
    affected_ids = _paper_ids(df, labels)
    for label in labels:
        summary = str(df.at[label, "summary"])
        middle = len(summary) // 2
        df.at[label, "summary"] = f"{summary[:middle]} {NOISE_TOKEN} {summary[middle:]}"
    return _log_entry(
        "inject_noise",
        affected_ids,
        f"Chen token rac vao giua summary cua {len(affected_ids)} row (~{INJECT_NOISE_RATIO:.0%}).",
    )


def _truncate_titles(df: pd.DataFrame, rng: random.Random) -> dict[str, Any]:
    """Cat `title` con 12 ky tu dau cho ~15% row de mo phong field bi truncate."""
    labels = _sample_labels(df, rng, TRUNCATE_TITLE_RATIO)
    affected_ids = _paper_ids(df, labels)
    for label in labels:
        df.at[label, "title"] = str(df.at[label, "title"])[:TRUNCATED_TITLE_CHARS]
    return _log_entry(
        "truncate_title",
        affected_ids,
        f"Cat title con {TRUNCATED_TITLE_CHARS} ky tu cho {len(affected_ids)} row.",
    )


def _shift_years_back(value: date, years: int) -> date:
    """Lui ngay ve `years` nam truoc, xu ly truong hop 29/02."""
    try:
        return value.replace(year=value.year - years)
    except ValueError:
        return value.replace(year=value.year - years, day=28)


def _make_dates_stale(df: pd.DataFrame, rng: random.Random) -> dict[str, Any]:
    """Tru 3 nam khoi `published` cua ~20% row va cap nhat lai `age_days`."""
    labels = _sample_labels(df, rng, STALE_DATE_RATIO)
    affected_ids = _paper_ids(df, labels)
    for label in labels:
        published = datetime.strptime(str(df.at[label, "published"]), DATE_FORMAT).date()
        stale_published = _shift_years_back(published, STALE_YEARS)
        df.at[label, "published"] = stale_published.isoformat()
        # age_days tang dung bang so ngay da lui lai, giu nguyen dau am neu con am.
        df.at[label, "age_days"] = int(df.at[label, "age_days"]) + (published - stale_published).days
    return _log_entry(
        "stale_dates",
        affected_ids,
        f"Lui published {STALE_YEARS} nam cho {len(affected_ids)} row va cap nhat age_days.",
    )


def _duplicate_rows(df: pd.DataFrame, rng: random.Random) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Nhan ban 3 row (giu nguyen `paper_id`) de pha check paper_id_unique."""
    if df.empty:
        return df, _log_entry("duplicate_rows", [], "Dataframe rong, khong co row de nhan ban.")

    labels = list(df.index)
    count = min(DUPLICATE_ROW_COUNT, len(labels))
    duplicated_labels = sorted(rng.sample(labels, count), key=labels.index)
    duplicated_ids = _paper_ids(df, duplicated_labels)

    combined = pd.concat([df, df.loc[duplicated_labels]], ignore_index=True)
    return combined, _log_entry(
        "duplicate_rows",
        duplicated_ids,
        f"Nhan ban {len(duplicated_ids)} row voi paper_id trung lap.",
    )


def _rebuild_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Cap nhat lai `summary_chars` va `text_for_embedding` cho toan bo row."""
    if df.empty:
        return df.reset_index(drop=True)

    rebuilt = df.reset_index(drop=True)
    rebuilt["summary"] = rebuilt["summary"].fillna("").astype(str)
    rebuilt["summary_chars"] = rebuilt["summary"].str.len().astype("int64")
    rebuilt["age_days"] = rebuilt["age_days"].astype("int64")
    rebuilt["text_for_embedding"] = [build_embedding_text(row) for row in rebuilt.to_dict(orient="records")]
    return rebuilt
