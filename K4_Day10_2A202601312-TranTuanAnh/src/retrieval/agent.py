from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain.tools import tool

from core.config import Settings
from retrieval.index import LocalEmbeddingIndex
from retrieval.llm import build_llm


def build_agent(settings: Settings, index: LocalEmbeddingIndex):
    @tool
    def semantic_search_papers(query: str, top_k: int = 4) -> str:
        """Search the local paper corpus with embeddings and return the most relevant papers."""
        results = index.search(query, top_k=top_k)
        lines = []
        for result in results:
            lines.append(
                f"paper_id: {result.paper_id}\n"
                f"title: {result.title}\n"
                f"score: {result.score:.4f}\n"
                f"{result.content}"
            )
        return "\n\n".join(lines)

    @tool
    def lookup_paper(paper_id_or_title: str) -> str:
        """Look up a paper by exact paper_id or exact title from the local corpus."""
        record = index.lookup(paper_id_or_title)
        if not record:
            return "No exact paper match found."
        return (
            f"paper_id: {record['paper_id']}\n"
            f"title: {record['title']}\n"
            f"{record['content']}"
        )

    @tool
    def list_papers_by_date(n: int = 5, newest_first: bool = True) -> str:
        """List papers sorted by publication date (field `published`, format YYYY-MM-DD).

        Use this for any question about the newest/latest/most recent papers, the
        oldest papers, or "how many papers were published ...". Semantic search
        CANNOT sort by date and must not be used for these questions.
        """
        docs = sorted(
            index.documents,
            key=lambda document: document["metadata"]["published"],
            reverse=newest_first,
        )[: max(1, n)]
        if not docs:
            return "No papers found in the corpus."
        lines = []
        for document in docs:
            metadata = document["metadata"]
            lines.append(
                f"paper_id: {metadata['paper_id']}\n"
                f"title: {metadata['title']}\n"
                f"published: {metadata['published']}"
            )
        return "\n\n".join(lines)

    llm = build_llm(settings=settings, temperature=0.0)
    return create_agent(
        model=llm,
        tools=[semantic_search_papers, lookup_paper, list_papers_by_date],
        system_prompt=(
            "You answer questions about the indexed scholarly paper corpus sourced from Crossref. "
            "Use tools before answering factual questions. "
            "For questions about the newest/latest/most recent or oldest paper(s), or counts over "
            "publication date, ALWAYS use `list_papers_by_date` instead of `semantic_search_papers` — "
            "semantic search ranks by topical relevance, not by date, and will give wrong answers "
            "for these questions. "
            "If the indexed corpus does not support the answer, say so clearly."
        ),
        name="paper_corpus_agent",
    )


def run_agent_question(agent: Any, question: str) -> str:
    result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    messages = result.get("messages", [])
    if not messages:
        return ""
    final_message = messages[-1]
    return getattr(final_message, "content", str(final_message))
