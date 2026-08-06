"""Demo truc quan: hoi CUNG mot cau tren ba trang thai du lieu.

Script nay chay agent LLM that (LangChain + tool semantic search) lan luot tren ba
collection Chroma da duoc hai pipeline sinh ra: baseline, corrupted, repaired. Muc dich
la cho thay bang mat thuong dieu ma bang metrics chi noi bang con so - du lieu hong lam
agent tra loi sai, va repair keo cau tra loi ve dung.

    .venv/bin/python script/demo_agent.py
    .venv/bin/python script/demo_agent.py --limit 3
    .venv/bin/python script/demo_agent.py --states baseline corrupted
    .venv/bin/python script/demo_agent.py --question "Who authored the paper 'X'?"

Yeu cau: da chay xong script/run_phase1.py va script/run_corruption_flow.py.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from core.config import Settings, load_settings
from core.utils import now_utc, read_json, write_json, write_text
from retrieval.agent import build_agent, run_agent_question
from retrieval.index import LocalEmbeddingIndex

STATE_LABELS = {
    "baseline": "Baseline (du lieu sach)",
    "corrupted": "Corrupted (du lieu bi lam hong)",
    "repaired": "Repaired (dung lai tu raw)",
}


def _manifest_path(settings: Settings, state: str) -> Path:
    paths = settings.paths
    return {
        "baseline": paths.embeddings_json,
        "corrupted": paths.corrupted_embeddings_json,
        "repaired": paths.repaired_embeddings_json,
    }[state]


def _require_manifest(settings: Settings, state: str) -> Path:
    path = _manifest_path(settings, state)
    if not path.exists():
        raise RuntimeError(
            f"Thieu embedding manifest cho trang thai '{state}': {path}\n"
            "Chay script/run_phase1.py roi script/run_corruption_flow.py truoc khi demo."
        )
    return path


def _load_questions(settings: Settings, explicit: list[str], limit: int) -> list[dict[str, Any]]:
    if explicit:
        return [{"id": f"cli{index + 1:03d}", "question": q, "ground_truth": ""} for index, q in enumerate(explicit)]

    test_set_path = settings.paths.eval_testset
    if not test_set_path.exists():
        raise RuntimeError(f"Chua co test set: {test_set_path}. Chay script/run_phase1.py truoc.")

    test_set = read_json(test_set_path)
    return [
        {"id": item["id"], "question": item["question"], "ground_truth": item["ground_truth"]}
        for item in test_set[:limit]
    ]


def _ask(agent: Any, question: str) -> tuple[str, str | None]:
    """Tra ve (answer, error). Loi LLM khong duoc lam sap demo."""
    try:
        return run_agent_question(agent, question), None
    except Exception as exc:  # pragma: no cover - phu thuoc mang/LLM
        return "", f"{type(exc).__name__}: {exc}"


def _render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Agent Demo — cung mot cau hoi tren ba trang thai du lieu",
        "",
        f"*Sinh tu dong luc {payload['generated_at']} boi `script/demo_agent.py`.*",
        "",
        f"LLM: `{payload['llm_provider']}` / `{payload['llm_model']}` · "
        f"Embedding: `{payload['embedding_model']}` · top_k = {payload['top_k']}",
        "",
        "Agent la LangChain agent that voi hai tool `semantic_search_papers` va `lookup_paper`, "
        "chay tren dung collection Chroma cua tung trang thai. Cau hoi giu nguyen giua ba lan chay, "
        "chi co du lieu ben duoi thay doi.",
        "",
        "---",
        "",
    ]

    for item in payload["questions"]:
        lines.append(f"## {item['id']} — {item['question']}")
        lines.append("")
        if item.get("ground_truth"):
            lines.append(f"**Ground truth:** {item['ground_truth']}")
            lines.append("")
        for state in payload["states"]:
            answer = item["answers"].get(state, {})
            label = STATE_LABELS.get(state, state)
            lines.append(f"### {label}")
            lines.append("")
            if answer.get("error"):
                lines.append(f"> Loi khi goi agent: `{answer['error']}`")
            else:
                lines.append(f"> {answer.get('answer', '').strip() or '(khong co noi dung)'}")
            docs = answer.get("retrieved_doc_ids") or []
            if docs:
                lines.append("")
                lines.append(f"*Top-{len(docs)} doc retrieval: {', '.join(f'`{d}`' for d in docs)}*")
            lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("## Doc ket qua nay the nao")
    lines.append("")
    lines.append(
        "Neu cau tra loi o cot corrupted lech khoi ground truth trong khi baseline va repaired "
        "van dung, thi do chinh la bang chung truc quan cho ket luan cua "
        "`data/reports/corruption_report.md`: chat luong du lieu chan tren chat luong cau tra loi, "
        "va repair tu nguon raw keo lai duoc chat luong do."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo agent tren baseline / corrupted / repaired.")
    parser.add_argument(
        "--states",
        nargs="+",
        default=["baseline", "corrupted", "repaired"],
        choices=["baseline", "corrupted", "repaired"],
        help="Cac trang thai du lieu can hoi (mac dinh: ca ba).",
    )
    parser.add_argument("--limit", type=int, default=2, help="So cau hoi lay tu test set (mac dinh 2).")
    parser.add_argument(
        "--question",
        action="append",
        default=[],
        dest="questions",
        help="Cau hoi tu dat; lap lai flag de hoi nhieu cau. Bo qua test set khi duoc dung.",
    )
    args = parser.parse_args()

    settings = load_settings()
    questions = _load_questions(settings, args.questions, args.limit)

    print("=" * 90)
    print("AGENT DEMO — cung cau hoi, ba trang thai du lieu")
    print("=" * 90)
    print(f"  LLM        : {settings.llm_provider} / {settings.model_name}")
    print(f"  Embedding  : {settings.embedding_model} (top_k = {settings.top_k})")
    print(f"  Trang thai : {', '.join(args.states)}")
    print(f"  So cau hoi : {len(questions)}")
    print()

    indexes: dict[str, LocalEmbeddingIndex] = {}
    agents: dict[str, Any] = {}
    for state in args.states:
        manifest = _require_manifest(settings, state)
        index = LocalEmbeddingIndex.load(settings, manifest)
        indexes[state] = index
        agents[state] = build_agent(settings, index)
        print(f"  [ready] {state:<10} collection={index.collection_name} documents={len(index.documents)}")
    print()

    results: list[dict[str, Any]] = []
    for item in questions:
        print("-" * 90)
        print(f"[{item['id']}] {item['question']}")
        if item.get("ground_truth"):
            print(f"    ground truth : {item['ground_truth']}")
        print()

        answers: dict[str, Any] = {}
        for state in args.states:
            retrieved = indexes[state].search(item["question"])
            answer, error = _ask(agents[state], item["question"])
            answers[state] = {
                "answer": answer,
                "error": error,
                "retrieved_doc_ids": [result.paper_id for result in retrieved],
            }
            print(f"    >>> {STATE_LABELS[state]}")
            if error:
                print(f"        LOI: {error}")
            else:
                text = " ".join(answer.split())
                print(f"        {text[:400]}{'...' if len(text) > 400 else ''}")
            print()

        results.append({**item, "answers": answers})

    payload = {
        "generated_at": now_utc().isoformat(),
        "llm_provider": settings.llm_provider,
        "llm_model": settings.model_name,
        "embedding_model": settings.embedding_model,
        "top_k": settings.top_k,
        "states": args.states,
        "questions": results,
    }

    json_path = settings.paths.project_dir / "data" / "results" / "agent_demo_side_by_side.json"
    markdown_path = settings.paths.project_dir / "data" / "reports" / "agent_demo.md"
    write_json(json_path, payload)
    write_text(markdown_path, _render_markdown(payload))

    print("=" * 90)
    print(f"  JSON     : {json_path}")
    print(f"  Markdown : {markdown_path}")
    print("=" * 90)


if __name__ == "__main__":
    main()
