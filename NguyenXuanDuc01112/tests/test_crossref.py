"""Test tang ingestion: parse payload Crossref va co che retry/backoff.

Khong goi mang that: payload doc tu snapshot `data/raw/crossref_response.json`, con
phan retry duoc kiem tra bang mot `requests.get` gia.
"""

from __future__ import annotations

from dataclasses import asdict
import json

import pytest

from ingestion import crossref
from ingestion.crossref import PaperRecord, load_raw_records, parse_crossref_payload


@pytest.fixture(scope="module")
def raw_payload(real_settings) -> dict:
    path = real_settings.paths.raw_api_response
    if not path.exists():
        pytest.skip("Chua co snapshot raw response; chay script/run_phase1.py truoc.")
    return json.loads(path.read_text(encoding="utf-8"))


def test_parse_real_payload_returns_records(raw_payload):
    records = parse_crossref_payload(raw_payload)
    assert records
    assert all(isinstance(record, PaperRecord) for record in records)


def test_parsed_records_match_saved_snapshot(raw_payload, real_settings):
    """Records luu tren dia phai la ket qua cua dung ham parse nay."""
    parsed = [asdict(record) for record in parse_crossref_payload(raw_payload)]
    saved = [asdict(record) for record in load_raw_records(real_settings.paths.raw_records_json)]
    assert parsed == saved


def test_parser_drops_items_missing_required_fields():
    payload = {
        "message": {
            "items": [
                {"DOI": "10.1/ok", "title": ["Good paper"], "abstract": "A useful abstract."},
                {"DOI": "10.1/no-title", "abstract": "Has abstract but no title."},
                {"DOI": "10.1/no-abstract", "title": ["Missing abstract"]},
                {"title": ["No DOI"], "abstract": "Has abstract but no DOI."},
            ]
        }
    }
    records = parse_crossref_payload(payload)
    assert [record.paper_id for record in records] == ["10.1/ok"]


def test_parser_strips_jats_markup_and_whitespace():
    payload = {
        "message": {
            "items": [
                {
                    "DOI": "10.1/markup",
                    "title": ["<i>Title</i>   with\n tags"],
                    "abstract": "<jats:p>Abstract   body</jats:p>",
                }
            ]
        }
    }
    record = parse_crossref_payload(payload)[0]
    assert record.title == "Title with tags"
    assert record.summary == "Abstract body"
    assert "<" not in record.summary


def test_parser_picks_the_best_available_date():
    """Uu tien published > published-print > published-online > issued > created."""
    payload = {
        "message": {
            "items": [
                {
                    "DOI": "10.1/dates",
                    "title": ["Dated"],
                    "abstract": "Body.",
                    "issued": {"date-parts": [[2020, 5]]},
                    "published-online": {"date-parts": [[2021, 3, 9]]},
                }
            ]
        }
    }
    record = parse_crossref_payload(payload)[0]
    assert record.published == "2021-03-09"


def test_parser_fills_missing_month_and_day():
    payload = {
        "message": {
            "items": [
                {"DOI": "10.1/year", "title": ["Year only"], "abstract": "Body.", "issued": {"date-parts": [[2026]]}}
            ]
        }
    }
    assert parse_crossref_payload(payload)[0].published == "2026-01-01"


def test_parser_builds_author_names_and_falls_back_to_name():
    payload = {
        "message": {
            "items": [
                {
                    "DOI": "10.1/authors",
                    "title": ["Authored"],
                    "abstract": "Body.",
                    "author": [
                        {"given": "Ada", "family": "Lovelace"},
                        {"family": "Turing"},
                        {"name": "Some Institute"},
                        {},
                    ],
                }
            ]
        }
    }
    assert parse_crossref_payload(payload)[0].authors == ["Ada Lovelace", "Turing", "Some Institute"]


def test_parser_defaults_primary_category_to_unknown():
    payload = {
        "message": {"items": [{"DOI": "10.1/nosubject", "title": ["No subject"], "abstract": "Body."}]}
    }
    record = parse_crossref_payload(payload)[0]
    assert record.categories == []
    assert record.primary_category == "unknown"


def test_parser_handles_empty_payload():
    assert parse_crossref_payload({}) == []
    assert parse_crossref_payload({"message": {}}) == []


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        raise RuntimeError(f"HTTP {self.status_code}")


def test_request_retries_on_rate_limit_then_succeeds(monkeypatch):
    responses = [_FakeResponse(429), _FakeResponse(503), _FakeResponse(200, {"message": {"items": []}})]
    calls = {"get": 0, "sleep": []}

    def fake_get(*args, **kwargs):
        calls["get"] += 1
        return responses.pop(0)

    monkeypatch.setattr(crossref.requests, "get", fake_get)
    monkeypatch.setattr(crossref.time, "sleep", lambda seconds: calls["sleep"].append(seconds))

    assert crossref._request_with_retry({}) == {"message": {"items": []}}
    assert calls["get"] == 3
    assert calls["sleep"] == [1, 2], "backoff phai tang theo luy thua 2^attempt"


def test_request_does_not_retry_on_client_error(monkeypatch):
    calls = {"get": 0}

    def fake_get(*args, **kwargs):
        calls["get"] += 1
        return _FakeResponse(404)

    monkeypatch.setattr(crossref.requests, "get", fake_get)
    monkeypatch.setattr(crossref.time, "sleep", lambda seconds: None)

    with pytest.raises(RuntimeError):
        crossref._request_with_retry({})
    assert calls["get"] == 1, "404 khong nam trong nhom duoc retry"
