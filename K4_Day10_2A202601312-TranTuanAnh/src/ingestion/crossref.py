from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

from core.config import Settings

CROSSREF_API_URL = "https://api.crossref.org/works"
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_RETRY_STATUS_CODES = {429, 503}


@dataclass(frozen=True)
class PaperRecord:
    paper_id: str
    title: str
    summary: str
    authors: list[str]
    categories: list[str]
    primary_category: str
    published: str
    updated: str
    abs_url: str
    pdf_url: str
    comment: str


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = _TAG_RE.sub(" ", value)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _date_from_parts(date_field: dict | None) -> str:
    if not date_field:
        return ""
    parts = date_field.get("date-parts")
    if not parts or not parts[0] or parts[0][0] is None:
        return ""
    year, *rest = parts[0]
    month = rest[0] if len(rest) > 0 and rest[0] else 1
    day = rest[1] if len(rest) > 1 and rest[1] else 1
    try:
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    except (TypeError, ValueError):
        return ""


def _best_published_date(item: dict) -> str:
    for key in ("published", "published-print", "published-online", "issued", "created"):
        date = _date_from_parts(item.get(key))
        if date:
            return date
    return ""


def _best_updated_date(item: dict) -> str:
    for key in ("deposited", "indexed"):
        date = _date_from_parts(item.get(key))
        if date:
            return date
    return _best_published_date(item)


def _author_names(item: dict) -> list[str]:
    names = []
    for author in item.get("author", []) or []:
        given = (author.get("given") or "").strip()
        family = (author.get("family") or "").strip()
        full = " ".join(part for part in (given, family) if part)
        if full:
            names.append(full)
        elif author.get("name"):
            names.append(author["name"].strip())
    return names


def _pdf_url(item: dict) -> str:
    for link in item.get("link", []) or []:
        if link.get("content-type") == "application/pdf" and link.get("URL"):
            return link["URL"]
    return ""


def parse_crossref_payload(payload: dict) -> list[PaperRecord]:
    """Parse Crossref `works` payload thanh list PaperRecord."""
    items = (payload.get("message") or {}).get("items") or []
    records: list[PaperRecord] = []

    for item in items:
        doi = (item.get("DOI") or "").strip()
        titles = item.get("title") or []
        title = _clean_text(titles[0]) if titles else ""
        summary = _clean_text(item.get("abstract"))

        if not doi or not title or not summary:
            continue

        categories = [c for c in (item.get("subject") or []) if c]
        published = _best_published_date(item)

        records.append(
            PaperRecord(
                paper_id=doi,
                title=title,
                summary=summary,
                authors=_author_names(item),
                categories=categories,
                primary_category=categories[0] if categories else "unknown",
                published=published,
                updated=_best_updated_date(item),
                abs_url=item.get("URL") or f"https://doi.org/{doi}",
                pdf_url=_pdf_url(item),
                comment=_clean_text((item.get("container-title") or [""])[0]) if item.get("container-title") else "",
            )
        )

    return records


def _request_with_retry(params: dict, max_retries: int = 5) -> dict:
    headers = {"User-Agent": "day10-data-pipeline-lab/1.0 (mailto:daitrong127@gmail.com)"}

    for attempt in range(max_retries):
        response = requests.get(CROSSREF_API_URL, params=params, headers=headers, timeout=30)

        if response.status_code == 200:
            return response.json()

        if response.status_code in _RETRY_STATUS_CODES and attempt < max_retries - 1:
            wait_seconds = 2**attempt
            time.sleep(wait_seconds)
            continue

        response.raise_for_status()

    raise RuntimeError(f"Crossref request failed after {max_retries} retries.")


def fetch_source_records(settings: Settings) -> list[PaperRecord]:
    """Goi Crossref API, luu raw response/records, tra ve list PaperRecord."""
    params = {
        "query.bibliographic": settings.source_query,
        "filter": settings.source_filter,
        "rows": settings.max_results,
        "sort": "published",
        "order": "desc",
        "mailto": "daitrong127@gmail.com",
    }

    payload = _request_with_retry(params)

    raw_response_path = settings.paths.raw_api_response
    raw_response_path.parent.mkdir(parents=True, exist_ok=True)
    raw_response_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    records = parse_crossref_payload(payload)

    raw_records_path = settings.paths.raw_records_json
    raw_records_path.parent.mkdir(parents=True, exist_ok=True)
    raw_records_path.write_text(
        json.dumps([asdict(r) for r in records], indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return records


def load_raw_records(path: Path) -> list[PaperRecord]:
    """Doc JSON snapshot va map thanh `PaperRecord`."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [PaperRecord(**item) for item in data]
