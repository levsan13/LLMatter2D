"""Regenerate every figure, table and benchmark result of the manuscript.

    pip install -e ".[paper]"
    python experiments/reproduce.py                         # figures and tables (no data needed)
    python experiments/reproduce.py --data                  # + download MC2D and JARVIS-2D, build
                                                      #   the knowledge bases, retrieval table
    python experiments/reproduce.py --llm lmstudio:<model>  # + RAG vs closed-book answers
                                                      #   (needs the knowledge bases)

Outputs go to experiments/figures, experiments/tables and experiments/results. The data step needs network
access and `pip install -e ".[jarvis,embeddings]"`; the LLM step needs a running LM Studio
server (or another backend spec).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PAPER = Path(__file__).parent
ROOT = PAPER.parent
RAW = ROOT / "data" / "raw"
KB_HASHING = ROOT / "kb" / "hashing"
KB_DENSE = ROOT / "kb" / "bge-small"


def run(*args: str) -> None:
    print("$", " ".join(args))
    subprocess.run([sys.executable, *args], check=True, cwd=ROOT)


def build_data() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    run("-m", "llmatter2d.cli", "ingest", "mc2d", "-o", str(RAW / "mc2d.jsonl"))
    run("-m", "llmatter2d.cli", "ingest", "jarvis", "--path", str(RAW / "jarvis_store"),
        "-o", str(RAW / "jarvis.jsonl"))
    sources = [str(RAW / "mc2d.jsonl"), str(RAW / "jarvis.jsonl")]
    run("-m", "llmatter2d.cli", "index", *sources, "--seed", "--embedder", "hashing",
        "-o", str(KB_HASHING))
    run("-m", "llmatter2d.cli", "index", *sources, "--seed",
        "--embedder", "st:BAAI/bge-small-en-v1.5", "-o", str(KB_DENSE))
    # The committed question set is kept fixed; regenerate it only on purpose with
    # benchmarks/make_db_questions.py, because new database releases change the records.
    run(str(PAPER / "scripts" / "table_retrieval.py"),
        "--kb", f"hashing={KB_HASHING}", f"bge-small={KB_DENSE}")


QUESTION_SETS = ("seed_questions", "db_questions")
MODES = ("rag", "closed_book")


def answers_path(qset: str, tag: str, run_index: int = 1) -> Path:
    """Run 1 is answers_<set>_<tag>.jsonl; repeated runs add a _run<N> suffix."""
    suffix = "" if run_index == 1 else f"_run{run_index}"
    return PAPER / "results" / f"answers_{qset}_{tag}{suffix}.jsonl"


def run_answers(llm: str, kb: Path, k: str, limit: str | None, tag: str | None,
                sets=QUESTION_SETS, modes=MODES, run_index: int = 1) -> None:
    tag = tag or re.sub(r"[^A-Za-z0-9_.-]+", "_", llm.split(":", 1)[-1].split("/")[-1])
    for name in sets:
        args = ["-m", "llmatter2d.cli", "benchmark", str(ROOT / "benchmarks" / f"{name}.jsonl"),
                "--kb", str(kb), "-k", k, "--llm", llm, "--mode", *modes,
                "--resume", "-o", str(answers_path(name, tag, run_index))]
        if limit:
            args += ["--limit", limit]
        run(*args)
    run(str(PAPER / "scripts" / "table_answers.py"))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--data", action="store_true", help="download data and build the KBs")
    p.add_argument("--llm", help="LLM spec for the RAG vs closed-book benchmark")
    p.add_argument("--kb", default=str(KB_HASHING), help="KB for the LLM benchmark")
    p.add_argument("-k", default="8")
    p.add_argument("--limit", help="random subset of questions per benchmark file")
    p.add_argument("--tag", help="short model name used in result file names")
    p.add_argument("--run", type=int, default=1,
                   help="repetition index; runs >= 2 are written to *_run<N>.jsonl")
    p.add_argument("--sets", nargs="+", choices=QUESTION_SETS, default=list(QUESTION_SETS))
    p.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    a = p.parse_args()

    run(str(PAPER / "scripts" / "fig_archimedean.py"))
    run(str(PAPER / "scripts" / "table_archimedean.py"))
    run(str(PAPER / "scripts" / "table_candidates.py"))
    run(str(PAPER / "scripts" / "table_review.py"))  # stored verdicts vs results/dft_summary.json
    if a.data:
        build_data()
    if a.llm:
        run_answers(a.llm, Path(a.kb), a.k, a.limit, a.tag, a.sets, a.modes, a.run)


if __name__ == "__main__":
    main()
