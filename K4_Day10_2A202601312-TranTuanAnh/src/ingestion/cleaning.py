from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable

import pandas as pd

from core.utils import compact_join, normalize_whitespace
from ingestion.crossref import PaperRecord

DATE_FORMAT = "%Y-%m-%d"
MIN_SUMMARY_CHARS = 80
UNKNOWN_VALUE = "unknown"

# Thu tu cot nay cung la thu tu cot khi ghi CSV (xem docs/schema_contract.md muc 1).
CLEAN_COLUMNS: tuple[str, ...] = (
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
    "comment",
    "age_days",
    "authors_joined",
    "categories_joined",
    "summary_chars",
    "text_for_embedding",
)

EMBEDDING_TEMPLATE = (
    "Title: {title}\n"
    "Authors: {authors_joined}\n"
    "Published: {published}\n"
    "Categories: {categories_joined}\n"
    "Summary: {summary}"
)


def build_embedding_text(row: dict[str, Any] | pd.Series) -> str:
    """Dung chuoi `text_for_embedding` tu mot row cua cleaned dataframe.

    Input: dict hoac pd.Series co cac key `title`, `authors_joined`, `published`,
    `categories_joined`, `summary` (key thieu duoc coi nhu chuoi rong).
    Output: chuoi 5 dong theo dung format co dinh trong schema contract.

    Helper nay la nguon su that duy nhat cua format; `ingestion.corruption` import
    lai de rebuild text sau khi lam hong du lieu.
    """
    return EMBEDDING_TEMPLATE.format(
        title=_text_field(row, "title"),
        authors_joined=_text_field(row, "authors_joined"),
        published=_text_field(row, "published"),
        categories_joined=_text_field(row, "categories_joined"),
        summary=_text_field(row, "summary"),
    )


def build_clean_dataframe(records: list[PaperRecord], run_date: datetime) -> pd.DataFrame:
    """Chuyen list `PaperRecord` tho thanh dataframe sach san sang embed.

    Input:
        records: list PaperRecord doc tu Crossref snapshot.
        run_date: moc thoi gian chay pipeline, dung de tinh `age_days`.
    Output:
        pd.DataFrame gom dung cac cot trong `CLEAN_COLUMNS`, khong con NaN/None,
        khong trung `paper_id`, sap xep giam dan theo `published` roi `paper_id`.

    Quy tac loai row: thieu paper_id/title/summary/published, hoac summary ngan
    hon `MIN_SUMMARY_CHARS`. `age_days` co the AM khi Crossref ghi ngay xuat ban
    trong tuong lai - gia tri am duoc giu nguyen, khong abs() hay clamp.
    """
    cleaned_rows = [row for row in (_clean_record(record, run_date) for record in records) if row is not None]

    df = pd.DataFrame(cleaned_rows, columns=list(CLEAN_COLUMNS))
    df = _drop_duplicate_paper_ids(df)
    df = df.sort_values(by=["published", "paper_id"], ascending=False).reset_index(drop=True)
    return df.astype({"age_days": "int64", "summary_chars": "int64"})


def _text_field(row: dict[str, Any] | pd.Series, key: str) -> str:
    """Doc mot truong text tu dict/Series, tra ve "" khi thieu hoac NaN."""
    if key not in row:
        return ""
    value = row[key]
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


def _normalize_list(values: Iterable[str] | None) -> list[str]:
    """Normalize whitespace tung phan tu va bo phan tu rong."""
    if not values:
        return []
    normalized = (normalize_whitespace(str(value)) for value in values)
    return [value for value in normalized if value]


def _parse_iso_date(value: str | None) -> date | None:
    """Parse chuoi `YYYY-MM-DD`; tra ve None neu thieu hoac sai dinh dang."""
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip(), DATE_FORMAT).date()
    except ValueError:
        return None


def _joined_or_unknown(values: list[str]) -> str:
    """Noi list bang ", "; list rong tra ve "unknown" de metadata khong bi rong."""
    return compact_join(values) or UNKNOWN_VALUE


def _clean_record(record: PaperRecord, run_date: datetime) -> dict[str, Any] | None:
    """Clean mot `PaperRecord`; tra ve None neu record khong dat chuan chat luong."""
    paper_id = normalize_whitespace(record.paper_id or "")
    title = normalize_whitespace(record.title or "")
    summary = normalize_whitespace(record.summary or "")
    published_date = _parse_iso_date(record.published)

    if not paper_id or not title or not summary or published_date is None:
        return None
    if len(summary) < MIN_SUMMARY_CHARS:
        return None

    authors = _normalize_list(record.authors)
    categories = _normalize_list(record.categories)
    published = published_date.isoformat()
    updated_date = _parse_iso_date(record.updated)

    row: dict[str, Any] = {
        "paper_id": paper_id,
        "title": title,
        "summary": summary,
        "authors": authors,
        "categories": categories,
        "primary_category": categories[0] if categories else UNKNOWN_VALUE,
        "published": published,
        "updated": updated_date.isoformat() if updated_date else published,
        "abs_url": normalize_whitespace(record.abs_url or ""),
        "pdf_url": normalize_whitespace(record.pdf_url or ""),
        "comment": normalize_whitespace(record.comment or ""),
        "age_days": (run_date.date() - published_date).days,
        "authors_joined": _joined_or_unknown(authors),
        "categories_joined": _joined_or_unknown(categories),
        "summary_chars": len(summary),
    }
    row["text_for_embedding"] = build_embedding_text(row)
    return row


def _drop_duplicate_paper_ids(df: pd.DataFrame) -> pd.DataFrame:
    """Giu ban ghi dau tien cho moi `paper_id` (so khop khong phan biet hoa/thuong)."""
    if df.empty:
        return df
    is_duplicate = df["paper_id"].str.lower().duplicated(keep="first")
    return df.loc[~is_duplicate]
