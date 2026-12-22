"""Table: retrieval on the full knowledge base, against standard baselines.

    python experiments/scripts/table_retrieval.py --kb hashing=kb/hashing bge-small=kb/bge-small

Compares the two embedders of LLMatter2D, without the bonus for the material named in the
question and with it (formula matched as a string or as a composition), with BM25 and with the
reciprocal rank fusion of BM25 and the dense embedder. Needs knowledge bases built with
`llmatter2d index` (see experiments/README.md). Writes experiments/tables/retrieval.{md,tex},
experiments/results/retrieval_full.json (averages and paired tests) and
experiments/results/retrieval_ranks.jsonl (every question).
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np

from llmatter2d.evaluation import BenchmarkItem, load_benchmark
from llmatter2d.rag import KnowledgeBase

PAPER = Path(__file__).parents[1]
ROOT = PAPER.parent
BENCHMARKS = {"database order (300)": ROOT / "benchmarks" / "db_questions.jsonl",
              "usual order (300)": ROOT / "benchmarks" / "db_questions_conventional.jsonl",
              "random order (300)": ROOT / "benchmarks" / "db_questions_shuffled.jsonl",
              "curated (25)": ROOT / "benchmarks" / "seed_questions.jsonl"}
KS = (1, 3, 8)
LATEX_COLUMNS = ("R@1", "R@8", "MRR")
LABELS = {"hashing": "hashing", "bge-small": "BGE-small"}
BONUSES = {"none": (0.0, "string"), "string": (0.25, "string"),
           "composition": (0.25, "composition")}

# The cards are telegraphic: "the" or "of" occur in a handful of them and would dominate BM25.
# Lucene's English stop words plus the question words of the benchmarks.
STOP_WORDS = frozenset(["a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "if", "in", "into", "is", "it", "no", "not", "of", "on", "or", "such", "that", "the", "their", "then", "there", "these", "they", "this", "to", "was", "will", "with", "what", "which", "how", "does", "do"])


class BM25:
    """Okapi BM25 with Lucene's defaults (k1 = 1.2, b = 0.75) and idf."""

    def __init__(self, texts: list[str], k1: float = 1.2, b: float = 0.75):
        docs = [Counter(self.tokens(t)) for t in texts]
        length = np.array([sum(d.values()) for d in docs], dtype=float)
        self.n, self.k1 = len(docs), k1
        self.norm = k1 * (1 - b + b * length / length.mean())
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(docs):
            for word, count in d.items():
                self.postings.setdefault(word, []).append((i, count))

    @staticmethod
    def tokens(text: str) -> list[str]:
        return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP_WORDS]

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(self.n)
        for word in self.tokens(query):
            hits = self.postings.get(word, [])
            idx = [i for i, _ in hits]
            tf = np.array([c for _, c in hits], dtype=float)
            idf = math.log(1 + (self.n - len(hits) + 0.5) / (len(hits) + 0.5))
            out[idx] += idf * tf * (self.k1 + 1) / (tf + self.norm[idx])
        return out


def rank_fusion(a: np.ndarray, b: np.ndarray, k: int = 60) -> np.ndarray:
    """Reciprocal rank fusion of two rankings (Cormack et al., 2009), with its usual k = 60."""
    out = np.zeros(len(a))
    for s in (a, b):
        out[np.argsort(-s, kind="stable")] += 1 / (k + np.arange(1, len(s) + 1))
    return out


def methods(kbs: dict[str, KnowledgeBase]) -> dict[tuple[str, str], Callable[[str], np.ndarray]]:
    """Scoring functions by (ranking, bonus)."""
    def with_bonus(kb: KnowledgeBase, bonus: str) -> Callable[[str], np.ndarray]:
        @cache
        def scores(query: str) -> np.ndarray:
            kb.formula_boost, kb.formula_match = BONUSES[bonus]
            return kb.scores(query)
        return scores

    out: dict[tuple[str, str], Callable[[str], np.ndarray]] = {}
    bm25 = BM25(next(iter(kbs.values()))._texts)
    out["BM25", "none"] = bm25.scores
    if "bge-small" in kbs:
        dense = with_bonus(kbs["bge-small"], "none")
        out["BM25 + BGE-small", "none"] = lambda q: rank_fusion(bm25.scores(q), dense(q))
    for name, kb in kbs.items():
        for bonus in BONUSES:
            out[LABELS.get(name, name), bonus] = with_bonus(kb, bonus)
    return out


def rank_questions(items: list[BenchmarkItem], kb: KnowledgeBase,
                   score: Callable[[str], np.ndarray]) -> list[dict]:
    """Rank of every relevant record, and the record at the top, for each question. As in
    KnowledgeBase.search, the metadata filter of a question applies to every ranking."""
    rows, uids = [], kb._uids
    for item in items:
        keep = [item.filter_obj is None or item.filter_obj.matches(m) for m in kb._meta]
        order = np.argsort(-np.where(keep, score(item.question), -np.inf))
        rank = {uids[j]: r for r, j in enumerate(order, 1)}
        rows.append({"id": item.id, "ranks": sorted(rank[u] for u in item.relevant),
                     "top": uids[order[0]]})
    return rows


def averages(rows: list[dict]) -> dict[str, float]:
    out = {f"R@{k}": float(np.mean([np.mean([r <= k for r in q["ranks"]]) for q in rows]))
           for k in KS}
    out["MRR"] = float(np.mean([1 / q["ranks"][0] if q["ranks"][0] <= KS[-1] else 0.0
                                for q in rows]))
    return out


def mcnemar(a: list[dict], b: list[dict]) -> dict[str, float]:
    """Exact two-sided McNemar test on 'the first record is a relevant one'."""
    first = [(x["ranks"][0] == 1, y["ranks"][0] == 1) for x, y in zip(a, b, strict=True)]
    only_a, only_b = sum(x and not y for x, y in first), sum(y and not x for x, y in first)
    n = only_a + only_b
    tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
    return {"only_first": only_a, "only_second": only_b, "p": min(1.0, 2 * tail)}


def evaluate(paths: dict[str, Path]) -> tuple[dict, list[dict]]:
    kbs = {name: KnowledgeBase.load(p) for name, p in paths.items()}
    first = next(iter(kbs.values()))
    if any(kb._uids != first._uids for kb in kbs.values()):
        raise SystemExit("the knowledge bases hold different records")
    ranks: dict[tuple[str, str, str], list[dict]] = {}
    for bench, path in BENCHMARKS.items():
        items = load_benchmark(path)
        for (ranking, bonus), score in methods(kbs).items():
            ranks[bench, ranking, bonus] = rank_questions(items, first, score)
    table = [{"benchmark": b, "ranking": r, "bonus": s, **averages(rows)}
             for (b, r, s), rows in ranks.items()]
    default = ("hashing", "string")
    tests = [{"benchmark": b, "first": list(default), "second": [r, s],
              **mcnemar(ranks[(b, *default)], ranks[b, r, s])}
             for b, r, s in ranks if (b, *default) in ranks and (r, s) != default]
    detail = [{"benchmark": b, "ranking": r, "bonus": s, **q}
              for (b, r, s), rows in ranks.items() for q in rows]
    return {"n_records": len(first), "averages": table, "mcnemar_first_record": tests}, detail


def _rows(summary: dict, cols: tuple[str, ...]
          ) -> tuple[list[str], list[tuple[str, str, list[float]]]]:
    by_method: dict[tuple[str, str], dict[str, dict]] = {}
    for a in summary["averages"]:
        by_method.setdefault((a["ranking"], a["bonus"]), {})[a["benchmark"]] = a
    benches = list(dict.fromkeys(a["benchmark"] for a in summary["averages"]))
    return benches, [(r, s, [m[b][c] for b in benches for c in cols])
                     for (r, s), m in by_method.items()]


def to_markdown(summary: dict) -> str:
    cols = (*(f"R@{k}" for k in KS), "MRR")
    benches, rows = _rows(summary, cols)
    head = ["Ranking", "Bonus"] + [f"{b} {c}" for b in benches for c in cols]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += [f"| {r} | {s} | " + " | ".join(f"{c:.3f}" for c in cells) + " |"
              for r, s, cells in rows]
    note = (f"Knowledge base: {summary['n_records']} records. R@k = recall@k; MRR over the top "
            f"{KS[-1]}. Bonus: 0.25 for records of the material named in the question, its formula "
            "matched as a string or as a composition. BM25 + BGE-small: reciprocal rank fusion.")
    lines += ["", note]
    return "\n".join(lines) + "\n"


def to_latex(summary: dict) -> str:
    benches, rows = _rows(summary, LATEX_COLUMNS)
    n = len(LATEX_COLUMNS)
    # the caption gives the number of questions: with it the titles are wider than their columns
    titles = [b.split(" (")[0] for b in benches]
    rules = "".join(rf"\cmidrule(lr){{{3 + n * i}-{2 + n * (i + 1)}}}" for i in range(len(benches)))
    lines = [r"\setlength{\tabcolsep}{4pt}%",
             rf"\begin{{tabular}}{{ll{('r' * n) * len(benches)}}}", r"\toprule",
             " & & " + " & ".join(rf"\multicolumn{{{n}}}{{c}}{{{t}}}" for t in titles) + r" \\",
             rules,
             "Ranking & Bonus & " + " & ".join(" & ".join(LATEX_COLUMNS) for _ in benches) + r" \\",
             r"\midrule"]
    previous = None
    for r, s, cells in rows:
        if previous and s == "none" and not r.startswith("BM25"):
            lines.append(r"\midrule")
        previous = r
        lines.append(f"{r} & {s} & " + " & ".join(f"{c:.3f}" for c in cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def main(kbs: dict[str, Path]) -> None:
    summary, detail = evaluate(kbs)
    results = PAPER / "results"
    results.mkdir(exist_ok=True)
    (results / "retrieval_full.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (results / "retrieval_ranks.jsonl").write_text(
        "".join(json.dumps(d) + "\n" for d in detail), encoding="utf-8")
    (PAPER / "tables" / "retrieval.md").write_text(to_markdown(summary), encoding="utf-8")
    (PAPER / "tables" / "retrieval.tex").write_text(to_latex(summary), encoding="utf-8")
    print(to_markdown(summary))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--kb", nargs="+", required=True, help="name=path pairs")
    a = p.parse_args()
    main({k: Path(v) for k, v in (item.split("=", 1) for item in a.kb)})
