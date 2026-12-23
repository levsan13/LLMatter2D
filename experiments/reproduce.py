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
ALL_SETS = (*QUESTION_SETS, "db_questions_conventional", "db_questions_shuffled")
MODES = ("rag", "closed_book")


def answers_path(qset: str, tag: str, run_index: int = 1, match: str = "string",
                 usual_formula: bool = False, link_formula: bool = False) -> Path:
    """Run 1 is answers_<set>_<tag>.jsonl; repeated runs add a _run<N> suffix. The answers
    of the article are in results/; those with the composition match go to results/composition/
    and those to the usual formulas with the string match to results/string/. The suffix _usual
    marks answers from cards that also show the formula in the usual order, and _linked those from
    cards that say which records have the composition of the formula in the question."""
    suffix = "" if run_index == 1 else f"_run{run_index}"
    variant = match + ("_linked" if link_formula else "_usual" if usual_formula else "")
    of_article = variant == "string" and qset in QUESTION_SETS
    folder = PAPER / "results" / ("" if of_article else variant)
    return folder / f"answers_{qset}_{tag}{suffix}.jsonl"


def run_answers(llm: str, kb: Path, k: str, limit: str | None, tag: str | None,
                sets=QUESTION_SETS, modes=MODES, run_index: int = 1,
                match: str = "string", usual_formula: bool = False,
                link_formula: bool = False) -> None:
    tag = tag or re.sub(r"[^A-Za-z0-9_.-]+", "_", llm.split(":", 1)[-1].split("/")[-1])
    for name in sets:
        out = answers_path(name, tag, run_index, match, usual_formula, link_formula)
        out.parent.mkdir(parents=True, exist_ok=True)
        args = ["-m", "llmatter2d.cli", "benchmark", str(ROOT / "benchmarks" / f"{name}.jsonl"),
                "--kb", str(kb), "-k", k, "--llm", llm, "--mode", *modes,
                "--formula-match", match, "--resume", "-o", str(out)]
        if usual_formula:
            args.append("--usual-formula")
        if link_formula:
            args.append("--link-formula")
        if limit:
            args += ["--limit", limit]
        run(*args)
    run(str(PAPER / "scripts" / ("table_answers.py" if match == "string" else "table_models.py")))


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
    p.add_argument("--sets", nargs="+", choices=ALL_SETS, default=list(QUESTION_SETS))
    p.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    p.add_argument("--formula-match", choices=("string", "composition"), default="string",
                   help="how a formula in the question names a record")
    p.add_argument("--link-formula", action="store_true",
                   help="tell the model which records have the composition of the formula asked for")
    p.add_argument("--usual-formula", action="store_true",
                   help="show each formula to the model also in the usual order")
    p.add_argument("--answers-only", action="store_true", help="skip the figures and tables")
    a = p.parse_args()

    if a.answers_only:
        if not a.llm:
            p.error("--answers-only needs --llm")
        run_answers(a.llm, Path(a.kb), a.k, a.limit, a.tag, a.sets, a.modes, a.run,
                    a.formula_match, a.usual_formula, a.link_formula)
        return
    run(str(PAPER / "scripts" / "fig_archimedean.py"))
    run(str(PAPER / "scripts" / "arpes_synthetic.py"))
    run(str(PAPER / "scripts" / "table_archimedean.py"))
    run(str(PAPER / "scripts" / "table_candidates.py"))
    run(str(PAPER / "scripts" / "table_review.py"))  # stored verdicts vs results/dft_summary.json
    run(str(PAPER / "scripts" / "table_models.py"))  # stored answers of all models
    run(str(PAPER / "scripts" / "range_sensitivity.py"))  # the same answers, ranges graded in four ways
    if a.data:
        build_data()
    if a.llm:
        run_answers(a.llm, Path(a.kb), a.k, a.limit, a.tag, a.sets, a.modes, a.run,
                    a.formula_match, a.usual_formula, a.link_formula)


if __name__ == "__main__":
    main()
