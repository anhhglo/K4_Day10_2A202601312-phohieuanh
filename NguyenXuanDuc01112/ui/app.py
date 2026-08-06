"""Streamlit MVP demo cho Day 10 RAG pipeline.

Chay:

    .venv/Scripts/streamlit.exe run ui/app.py          (Windows)
    .venv/bin/streamlit run ui/app.py                  (macOS/Linux)

Trang gom hai phan:
  1. Dashboard so sanh metrics/quality/freshness giua baseline/corrupted/repaired,
     doc truc tiep tu artifact JSON da co san trong data/ (khong tinh toan lai).
  2. Hoi dap tuong tac: chon cau hoi, chon cac trang thai muon so sanh, xem agent
     tra loi khac nhau the nao khi du lieu nen sach/hong/da repair.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.config import Settings, load_settings
from core.utils import read_json
from retrieval.agent import build_agent, run_agent_question
from retrieval.index import LocalEmbeddingIndex
from retrieval.qa import answer_question

STATE_LABELS = {
    "baseline": "Baseline (dữ liệu sạch)",
    "corrupted": "Corrupted (dữ liệu bị làm hỏng)",
    "repaired": "Repaired (dựng lại từ raw)",
}

METRIC_KEYS = ("samples", "retrieval_hit_rate", "mean_token_f1", "judge_accuracy", "mean_judge_score")


def _read_json_safe(path) -> dict[str, Any] | None:
    try:
        if path.exists():
            return read_json(path)
    except Exception:
        pass
    return None


def _embeddings_path(settings: Settings, state: str):
    return {
        "baseline": settings.paths.embeddings_json,
        "corrupted": settings.paths.corrupted_embeddings_json,
        "repaired": settings.paths.repaired_embeddings_json,
    }[state]


def _metrics_path(settings: Settings, state: str):
    return {
        "baseline": settings.paths.baseline_metrics,
        "corrupted": settings.paths.corrupted_metrics,
        "repaired": settings.paths.repaired_metrics,
    }[state]


def _quality_path(settings: Settings, state: str):
    return settings.paths.quality_dir / f"{state}.json"


def _freshness_path(settings: Settings, state: str):
    if state == "baseline":
        return settings.paths.freshness_report
    return settings.paths.quality_dir / f"freshness_report_{state}.json"


@st.cache_resource
def _settings() -> Settings:
    return load_settings()


@st.cache_resource(show_spinner="Đang load embedding index...")
def _load_index(state: str) -> LocalEmbeddingIndex | None:
    settings = _settings()
    manifest = _embeddings_path(settings, state)
    if not manifest.exists():
        return None
    return LocalEmbeddingIndex.load(settings, manifest)


@st.cache_resource(show_spinner="Đang khởi tạo agent...")
def _load_agent(state: str):
    settings = _settings()
    index = _load_index(state)
    if index is None:
        return None
    return build_agent(settings, index)


def _available_states(settings: Settings) -> list[str]:
    return [state for state in STATE_LABELS if _embeddings_path(settings, state).exists()]


def _metrics_dataframe(settings: Settings, states: list[str]) -> pd.DataFrame:
    rows = []
    for key in METRIC_KEYS:
        row = {"metric": key}
        for state in states:
            payload = _read_json_safe(_metrics_path(settings, state)) or {}
            row[STATE_LABELS[state]] = payload.get(key, "—")
        rows.append(row)
    return pd.DataFrame(rows).set_index("metric")


def _quality_freshness_dataframe(settings: Settings, states: list[str]) -> pd.DataFrame:
    rows = []
    for state in states:
        quality = _read_json_safe(_quality_path(settings, state)) or {}
        freshness = _read_json_safe(_freshness_path(settings, state)) or {}
        rows.append(
            {
                "trạng_thái": STATE_LABELS[state],
                "data_quality": "PASS" if quality.get("success") else "FAIL" if quality else "—",
                "failed_checks": ", ".join(quality.get("failed_checks", []) or []) or "—",
                "freshness": freshness.get("status", "—"),
                "stale_rows": freshness.get("stale_rows", "—"),
            }
        )
    return pd.DataFrame(rows).set_index("trạng_thái")


def _render_dashboard(settings: Settings, states: list[str]) -> None:
    st.subheader("📊 So sánh Baseline / Corrupted / Repaired")
    if not states:
        st.warning("Chưa có artifact nào. Chạy `script/run_phase1.py` rồi `script/run_corruption_flow.py` trước.")
        return

    col1, col2 = st.columns([3, 2])
    with col1:
        st.dataframe(_metrics_dataframe(settings, states), width="stretch")
    with col2:
        st.dataframe(_quality_freshness_dataframe(settings, states), width="stretch")


def _render_qa(settings: Settings, states: list[str]) -> None:
    st.subheader("💬 Hỏi đáp trực tiếp")
    if not states:
        return

    source = st.radio("Nguồn câu hỏi", ["Chọn từ test set", "Tự nhập"], horizontal=True)
    question = ""
    if source == "Chọn từ test set":
        test_set = _read_json_safe(settings.paths.eval_testset) or []
        if not test_set:
            st.info("Chưa có test set. Chạy `script/run_phase1.py` trước.")
        else:
            options = {f"[{item['question_type']}] {item['question']}": item["question"] for item in test_set}
            picked = st.selectbox("Câu hỏi", list(options))
            question = options[picked]
    else:
        question = st.text_input("Nhập câu hỏi (dùng dấu nháy đơn quanh title nếu hỏi về 1 bài cụ thể)")

    selected_states = st.multiselect(
        "So sánh trên các trạng thái", states, default=states, format_func=lambda s: STATE_LABELS[s]
    )
    use_real_agent = st.checkbox(
        "Dùng agent LLM thật (chậm hơn, gọi API)", value=True,
        help="Bỏ chọn để dùng câu trả lời rule-based nhanh, không tốn API call.",
    )

    if st.button("Hỏi", type="primary", disabled=not question or not selected_states):
        columns = st.columns(len(selected_states))
        for column, state in zip(columns, selected_states, strict=False):
            with column:
                st.markdown(f"**{STATE_LABELS[state]}**")
                index = _load_index(state)
                if index is None:
                    st.warning("Chưa có index cho trạng thái này.")
                    continue

                retrieved = index.search(question)
                try:
                    if use_real_agent:
                        agent = _load_agent(state)
                        answer_text = run_agent_question(agent, question)
                    else:
                        answer_text = answer_question(question, settings, index).answer
                except Exception as exc:  # pragma: no cover - phu thuoc mang/LLM
                    st.error(f"{type(exc).__name__}: {exc}")
                    continue

                st.success(answer_text or "(không có nội dung)")
                if retrieved:
                    st.caption("Top tài liệu truy xuất:")
                    for result in retrieved[:3]:
                        st.caption(f"`{result.paper_id}` · score={result.score:.3f} · {result.title}")


def main() -> None:
    st.set_page_config(page_title="Day 10 RAG Pipeline — MVP Demo", page_icon="📚", layout="wide")
    st.title("📚 Day 10 — Data Pipeline & Data Observability")
    st.caption(
        "Demo trực quan: dữ liệu xấu làm RAG trả lời sai/không tìm thấy tài liệu, "
        "và repair từ raw source khôi phục lại chất lượng."
    )

    settings = _settings()
    states = _available_states(settings)

    _render_dashboard(settings, states)
    st.divider()
    _render_qa(settings, states)


if __name__ == "__main__":
    main()
