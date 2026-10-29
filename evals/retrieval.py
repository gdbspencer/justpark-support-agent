"""Score help-centre search on the retrieval set: no model, no cost.

    uv run python -m evals.retrieval

For each question in evals/retrieval.json, search_kb ranks the help-centre sections, and a
hit is a section from one of the articles the question expects. It prints:
- recall@1: how often the top result is from a right article;
- recall@3: how often one of the top three is (the agent sees the top four);
- MRR: the average of 1 / the rank of the first right result (1 if it's first, 0.5 if
  second, and so on, 0 if it isn't in the top 10);
and every question that misses the top three, with what ranked above the right article.
This is the baseline that spec 12's embeddings search will be measured against.
"""

import json

from agent.kb import search_kb
from evals.cases import EVALS_DIR

RETRIEVAL_FILE = EVALS_DIR / "retrieval.json"
DEPTH = 10              # how far down the ranking MRR looks


def load_questions():
    return json.loads(RETRIEVAL_FILE.read_text(encoding="utf-8"))["questions"]


def first_hit(question):
    """(the rank of the first right result, or None; the doc ids ranked, best first)."""
    ranked = [result["doc_id"] for result in search_kb(question["question"], top_k=DEPTH)["results"]]
    rank = next((number for number, doc_id in enumerate(ranked, start=1) if doc_id in question["expect"]), None)
    return rank, ranked


def score(questions):
    ranks = [first_hit(question)[0] for question in questions]
    return {"n": len(questions),
            "recall@1": sum(rank == 1 for rank in ranks) / len(ranks),
            "recall@3": sum(rank is not None and rank <= 3 for rank in ranks) / len(ranks),
            "mrr": sum(1 / rank for rank in ranks if rank) / len(ranks)}


def main():
    questions = load_questions()
    result = score(questions)
    print(f"{result['n']} questions: recall@1 {result['recall@1']:.0%}, recall@3 {result['recall@3']:.0%}, "
          f"MRR {result['mrr']:.2f}")
    for question in questions:
        rank, ranked = first_hit(question)
        if rank is None or rank > 3:
            above = ranked[:rank - 1] if rank else ranked[:3]
            where = f"first right result at rank {rank}" if rank else f"no right result in the top {DEPTH}"
            print(f"  miss: {question['question']!r} wants {' or '.join(question['expect'])}; {where}; "
                  f"ranked above it: {', '.join(above)}")


if __name__ == "__main__":
    main()
