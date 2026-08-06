"""Fixture dung chung cho ca bo test.

Nguyen tac: khong test nao duoc ghi vao `data/` cua repo va khong test nao duoc goi mang
hay goi LLM. Moi artifact do test sinh ra deu di vao tmp thong qua `dataclasses.replace`
tren `Settings`/`Paths`.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pandas as pd
import pytest

from core.config import Settings, load_settings
from ingestion.cleaning import build_clean_dataframe
from ingestion.crossref import load_raw_records

RUN_DATE = datetime(2026, 8, 6, tzinfo=UTC)


@pytest.fixture(scope="session")
def real_settings() -> Settings:
    """Settings that, dung de doc raw snapshot va kiem tra artifact da sinh."""
    return load_settings()


@pytest.fixture(scope="module")
def settings(real_settings: Settings, tmp_path_factory) -> Settings:
    """Settings da chuyen huong moi duong dan ghi sang tmp."""
    tmp = tmp_path_factory.mktemp("artifacts")
    return replace(
        real_settings,
        paths=replace(
            real_settings.paths,
            quality_dir=tmp / "quality",
            chroma_dir=tmp / "chroma",
        ),
    )


@pytest.fixture(scope="module")
def clean_df(real_settings: Settings) -> pd.DataFrame:
    """Cleaned dataframe dung tu raw snapshot that trong data/raw/."""
    records = load_raw_records(real_settings.paths.raw_records_json)
    return build_clean_dataframe(records, run_date=RUN_DATE)


@pytest.fixture(scope="module")
def small_df(clean_df: pd.DataFrame) -> pd.DataFrame:
    """Ba dong dau, du de dung index that ma van nhanh."""
    return clean_df.head(3).reset_index(drop=True)
