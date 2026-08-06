from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.utils import first_sentence, write_json

#: So row toi thieu cua cleaned dataframe de co the sinh test set co y nghia.
MIN_DATAFRAME_ROWS = 5
#: So paper dai dien toi da duoc lay mau (trai deu tren index cua dataframe).
MAX_SAMPLED_PAPERS = 6
#: Gia tri sentinel cua `categories_joined` khi record khong co subject (Crossref).
UNKNOWN_CATEGORIES = "unknown"

# Cac nhom keyword duoi day PHAI khop 1-1 voi `retrieval.qa._extract_answer`
# (code co san, khong duoc sua). Thu tu tuple cung chinh la thu tu uu tien
# ma `_extract_answer` kiem tra: authors -> date -> categories -> summary.
QUESTION_TYPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("authors", ("who authored", "list the authors")),
    ("date", ("when was", "publication date", "published on")),
    ("categories", ("what categories",)),
)

#: Khuon cau hoi cho tung question_type. Title luon nam trong dau nhay don de
#: `qa.answer_question` bat duoc bang regex `'([^']+)'` va lookup exact theo title.
QUESTION_TEMPLATES: dict[str, str] = {
    "authors": "Who authored the paper '{title}'?",
    "date": "When was '{title}' published on the record?",
    "categories": "What categories are assigned to '{title}'?",
    "summary": "What is the main focus of '{title}'?",
}

#: Cot cua cleaned dataframe duoc dung lam ground truth cho tung question_type.
GROUND_TRUTH_COLUMNS: dict[str, str] = {
    "authors": "authors_joined",
    "date": "published",
    "categories": "categories_joined",
    "summary": "summary",
}


def route_question_type(question: str) -> str:
    """Mo phong chinh xac `retrieval.qa._extract_answer` de biet cau hoi se roi vao nhanh nao.

    `qa.py` khong parse cau hoi, no chi do keyword theo dung thu tu
    authors -> date -> categories -> summary va tra ve metadata tuong ung.
    Ham nay tai hien logic do de test set co the *tu kiem chung*: neu cau hoi
    sinh ra bi route sai nhanh (vi du title co chua cum "published on") thi
    ground_truth se lech va `token_f1` tut ve 0.

    Returns:
        Ten question_type ma `qa._extract_answer` se chon cho `question`.
    """
    lowered = question.lower()
    for question_type, keywords in QUESTION_TYPE_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return question_type
    return "summary"


def _is_usable_title(title: Any) -> bool:
    """Title dung duoc khi khong rong va khong chua dau nhay don.

    Dau `'` se pha regex `'([^']+)'` trong `qa.answer_question` (bat nham doan
    title bi cat), lam index.lookup miss va retrieval_hit_rate giam oan.
    """
    if not isinstance(title, str):
        return False
    cleaned = title.strip()
    return bool(cleaned) and "'" not in cleaned


def _eligible_papers(df: pd.DataFrame) -> pd.DataFrame:
    """Loc ra cac row du dieu kien lam nguon sinh cau hoi."""
    required = {"paper_id", "title", "summary", "published", "authors_joined", "categories_joined"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Cleaned dataframe thieu cot bat buoc de sinh test set: {sorted(missing)}")

    mask = (
        df["title"].map(_is_usable_title)
        & df["paper_id"].map(lambda value: isinstance(value, str) and bool(value.strip()))
        & df["summary"].map(lambda value: isinstance(value, str) and bool(value.strip()))
    )
    return df.loc[mask].reset_index(drop=True)


def _select_representative_rows(df: pd.DataFrame, max_papers: int) -> list[pd.Series]:
    """Lay mau trai deu tren index (numpy.linspace), khong lay N dong dau.

    Dataframe da duoc sort giam dan theo `published`, nen lay N dong dau se cho
    ra mot test set chi gom cac paper moi nhat -> khong dai dien cho corpus.
    """
    sample_size = min(max_papers, len(df))
    positions = np.linspace(0, len(df) - 1, num=sample_size)
    unique_positions = sorted({int(round(position)) for position in positions})
    return [df.iloc[position] for position in unique_positions]


def _build_sample(row: pd.Series, question_type: str) -> dict[str, Any] | None:
    """Sinh mot sample; tra ve None neu cau hoi bi route sang nhanh khac y muon."""
    question = QUESTION_TEMPLATES[question_type].format(title=row["title"].strip())
    if route_question_type(question) != question_type:
        return None

    raw_value = str(row[GROUND_TRUTH_COLUMNS[question_type]])
    ground_truth = first_sentence(raw_value) if question_type == "summary" else raw_value.strip()
    if not ground_truth:
        return None

    return {
        "question_type": question_type,
        "question": question,
        "ground_truth": ground_truth,
        "ground_truth_doc_ids": [row["paper_id"]],
    }


def _question_types_for(row: pd.Series, position: int) -> list[str]:
    """summary + luan phien authors/date, them categories khi dataset that su co subject."""
    types = ["summary", "authors" if position % 2 == 0 else "date"]
    categories = str(row.get("categories_joined", UNKNOWN_CATEGORIES)).strip()
    if categories and categories.lower() != UNKNOWN_CATEGORIES:
        types.append("categories")
    return types


def build_test_set(df: pd.DataFrame, output_path: Path) -> list[dict[str, Any]]:
    """Sinh evaluation set tu cleaned dataframe va ghi ra `output_path`.

    Test set nay duoc `evaluation.metrics.evaluate_pipeline` tieu thu, nen moi
    sample bat buoc co day du: `id`, `question_type`, `question`, `ground_truth`,
    `ground_truth_doc_ids`.

    Rang buoc cung (xem docs/schema_contract.md muc 2.1): cau hoi phai khop khuon
    ma `retrieval.qa` mong doi — title dat trong dau nhay don, va moi cau chi
    chua keyword cua *dung mot* nhom (authors / date / categories / khong nhom
    nao = summary). Moi sample deu duoc kiem lai bang `route_question_type`
    truoc khi nhan; sample bi route sai se bi loai thay vi lam hong metric.

    Args:
        df: Cleaned dataframe theo schema contract muc 1.
        output_path: Duong dan JSON dau ra (thuong la `settings.paths.eval_testset`).

    Returns:
        Danh sach sample da ghi ra file, `id` danh so `q001`, `q002`, ...

    Raises:
        ValueError: Khi dataframe co it hon `MIN_DATAFRAME_ROWS` row, hoac khi so
            paper du dieu kien (title hop le) it hon nguong do — khong du de sinh
            mot test set co y nghia thong ke.
    """
    if len(df) < MIN_DATAFRAME_ROWS:
        raise ValueError(
            f"Cleaned dataframe chi co {len(df)} row, can toi thieu {MIN_DATAFRAME_ROWS} row de sinh test set."
        )

    eligible = _eligible_papers(df)
    if len(eligible) < MIN_DATAFRAME_ROWS:
        raise ValueError(
            f"Chi co {len(eligible)}/{len(df)} row du dieu kien sinh cau hoi "
            f"(title rong hoac chua dau nhay don), can toi thieu {MIN_DATAFRAME_ROWS}."
        )

    test_set: list[dict[str, Any]] = []
    for position, row in enumerate(_select_representative_rows(eligible, MAX_SAMPLED_PAPERS)):
        for question_type in _question_types_for(row, position):
            sample = _build_sample(row, question_type)
            if sample is None:
                continue
            test_set.append({"id": f"q{len(test_set) + 1:03d}", **sample})

    write_json(output_path, test_set)
    return test_set
