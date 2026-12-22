"""Language-model review of the short list, before DFT, for comparison with the DFT results.

    python experiments/scripts/review_candidates.py --llm lmstudio:google/gemma-3-12b \
        --tag gemma-3-12b --run 1

The twelve highest-ranked new candidates of Table III (same ranking as table_candidates.py) are
given to the model with the records retrieved from the knowledge base, as in `llmatter2d
predict`. The model ranks and discusses them and ends with one verdict per candidate:
plausible or implausible as a free-standing monolayer that keeps its tiling and is
dynamically stable. The model never sees the DFT results. Writes
experiments/results/review_<tag>[_run<N>].json and .md; table_review.py compares the
verdicts with DFT.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from llmatter2d.llm import get_llm
from llmatter2d.predict import review_with_llm
from llmatter2d.rag import KnowledgeBase, RAGPipeline

EXPERIMENTS = Path(__file__).parents[1]
ROOT = EXPERIMENTS.parent
RESULTS = EXPERIMENTS / "results"

QUESTION = (
    "Which of these candidates are the most promising new 2D materials, and how should each "
    "be validated? No DFT calculation has been done on them yet. For every candidate, judge "
    "whether it is likely to keep its tiling and to be dynamically stable as a free-standing "
    "monolayer after a DFT relaxation and a phonon calculation, considering the coordination, "
    "the bond angles imposed by the tiling and the bonding preferences of the element. After "
    "your discussion, end the answer with exactly one line per candidate, in the order of the "
    "list, of the form\n"
    "VERDICT Cn plausible\n"
    "or\n"
    "VERDICT Cn implausible\n"
    "where Cn is the candidate label (C1, C2, ...)."
)
VERDICT = re.compile(r"VERDICT\W*C\s*(\d+)\b\W*(implausible|plausible)\b", re.IGNORECASE)
# some answers write the word once, as a heading, and then one line per candidate
HEADING = re.compile(r"^\W*VERDICTS?\W*$", re.IGNORECASE | re.MULTILINE)
LISTED = re.compile(r"^\W*C\s*(\d+)\b\W*(implausible|plausible)\W*$", re.IGNORECASE | re.MULTILINE)


def shortlist(top: int = 12):
    """The candidates of Table III, ranked exactly as table_candidates.py ranks them."""
    import runpy

    table = runpy.run_path(str(EXPERIMENTS / "scripts" / "table_candidates.py"))
    novel = [c for c in table["ranked"](["B", "C", "N", "Si", "Ge", "Sn"]) if not c.known_as]
    return novel[:top]


def parse_verdicts(text: str, n: int) -> dict[int, str]:
    """Last verdict given for each candidate C1..Cn."""
    out: dict[int, str] = {}
    found = VERDICT.findall(text)
    if headings := list(HEADING.finditer(text)):
        found += LISTED.findall(text[headings[-1].end():])
    for num, verdict in found:
        if 1 <= int(num) <= n:
            out[int(num)] = verdict.lower()
    return out


def reparse(results: Path = RESULTS) -> list[str]:
    """Read the verdicts of the stored reviews again from their text; names of those that change."""
    changed = []
    for path in sorted(results.glob("review_*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        n = len(rec["candidates"])
        verdicts = parse_verdicts(rec["text"], n)
        new = {"verdicts": {str(k): v for k, v in sorted(verdicts.items())},
               "missing_verdicts": [i for i in range(1, n + 1) if i not in verdicts]}
        if any(rec[k] != v for k, v in new.items()):
            path.write_text(json.dumps({**rec, **new}, indent=1), encoding="utf-8")
            changed.append(path.name)
    return changed


def output_path(tag: str, run: int, suffix: str) -> Path:
    return RESULTS / f"review_{tag}{'' if run == 1 else f'_run{run}'}{suffix}"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--llm", help="e.g. lmstudio:google/gemma-3-12b")
    p.add_argument("--tag", help="short model name used in file names")
    p.add_argument("--reparse", action="store_true",
                   help="only read the verdicts of the stored reviews again")
    p.add_argument("--run", type=int, default=1)
    p.add_argument("--kb", default=str(ROOT / "kb" / "hashing"))
    p.add_argument("-k", type=int, default=8)
    p.add_argument("--top", type=int, default=12)
    a = p.parse_args()
    if a.reparse:
        print("changed:", reparse() or "none")
        return
    if not (a.llm and a.tag):
        p.error("--llm and --tag are required")

    cands = shortlist(a.top)
    pipe = RAGPipeline(KnowledgeBase.load(a.kb), get_llm(a.llm), k=a.k)
    t0 = time.perf_counter()
    ans = review_with_llm(cands, pipe, top=a.top, question=QUESTION, numbered=True)
    seconds = round(time.perf_counter() - t0, 1)
    verdicts = parse_verdicts(ans.raw_text, len(cands))
    record = {
        "model": ans.response.model, "llm": a.llm, "tag": a.tag, "run": a.run,
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "k": a.k,
        "kb": Path(a.kb).name, "seconds": seconds, "usage": ans.response.usage,
        "stop_reason": ans.response.stop_reason,
        "candidates": [{"n": i, "formula": c.formula, "tiling": c.lattice.name,
                        "alias": c.lattice.alias, "uid": c.uid}
                       for i, c in enumerate(cands, 1)],
        "retrieved": [h.uid for h in ans.hits],
        "verdicts": {str(n): v for n, v in sorted(verdicts.items())},
        "missing_verdicts": [i for i in range(1, len(cands) + 1) if i not in verdicts],
        "question": QUESTION, "text": ans.text,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    output_path(a.tag, a.run, ".json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    output_path(a.tag, a.run, ".md").write_text(
        f"# Review of the short list: {record['model']} (run {a.run})\n\n"
        f"{record['date']}, {seconds} s, retrieved: {', '.join(record['retrieved'])}\n\n"
        f"{ans.text}\n", encoding="utf-8")
    print(f"{a.tag} run {a.run}: {seconds} s, verdicts {record['verdicts']}, "
          f"missing {record['missing_verdicts']}")


if __name__ == "__main__":
    main()
