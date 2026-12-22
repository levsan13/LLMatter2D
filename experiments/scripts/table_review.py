"""Table: language-model verdicts on the short list (before DFT) against the DFT outcome.

    python experiments/scripts/table_review.py

Reads experiments/results/review_<tag>[_run<N>].json (review_candidates.py) and
experiments/results/dft_summary.json (experiments/dft/qe.py analyze or merge) and writes
review.md and review.tex to experiments/tables. For each candidate the table gives the DFT
outcome and, per model, the number of runs in which the model called it plausible.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

EXPERIMENTS = Path(__file__).parents[1]
RESULTS = EXPERIMENTS / "results"
TABLES = EXPERIMENTS / "tables"
MODELS = {"gemma-3-4b": "Gemma-3-4B", "qwen2.5-7b": "Qwen2.5-7B", "llama-3.1-8b": "Llama-3.1-8B",
          "gemma-3-12b": "Gemma-3-12B", "gpt-oss-20b": "gpt-oss-20b",
          "mistral-small-3.2-24b": "Mistral-Small-3.2-24B", "gemma-3-27b": "Gemma-3-27B"}


def load_reviews(results: Path = RESULTS) -> dict[str, list[dict]]:
    runs: dict[str, list[dict]] = defaultdict(list)
    for path in sorted(results.glob("review_*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        runs[rec["tag"]].append(rec)
    for recs in runs.values():
        recs.sort(key=lambda r: r["run"])
    return dict(sorted(runs.items(), key=lambda kv: list(MODELS).index(kv[0])
                       if kv[0] in MODELS else len(MODELS)))


def dft_outcome(row: dict | None) -> str:
    """stable, unstable (keeps the tiling, imaginary phonons), lost (tiling lost) or pending."""
    if not row or row.get("status") != "relaxed":
        return "pending"
    if row.get("tiling_kept") == "no":
        return "lost"
    if "dyn_stable" not in row:
        return "pending"
    return "stable" if row["dyn_stable"] else "unstable"


def compare(reviews: dict[str, list[dict]], dft_rows: dict[str, dict]) -> list[dict]:
    first = next(iter(reviews.values()))[0]
    rows = []
    for c in first["candidates"]:
        n = str(c["n"])
        row = {"n": c["n"], "formula": c["formula"], "tiling": c["tiling"],
               "dft": dft_outcome(dft_rows.get(f"{c['formula']}_{c['alias']}"))}
        for tag, recs in reviews.items():  # (plausible, runs that gave a verdict)
            given = [r["verdicts"][n] for r in recs if n in r["verdicts"]]
            row[tag] = (given.count("plausible"), len(given))
        rows.append(row)
    return rows


def agreement(rows: list[dict], tag: str, always_implausible: bool = False) -> tuple[int, int]:
    """Verdicts (over all runs) that match DFT: plausible = stable, implausible = otherwise.

    With ``always_implausible`` the same count for a reviewer that rejects every candidate,
    the baseline to beat when most candidates fail.
    """
    good = total = 0
    for r in rows:
        if r["dft"] == "pending":
            continue
        plausible, n = r[tag]
        if always_implausible:
            plausible = 0
        good += plausible if r["dft"] == "stable" else n - plausible
        total += n
    return good, total


def to_markdown(rows: list[dict], tags: list[str]) -> str:
    names = [MODELS.get(t, t) for t in tags]
    lines = ["| # | Formula | Tiling | DFT | " + " | ".join(f"{m} (plausible)" for m in names) + " |",
             "|---|---|---|---|" + "---|" * len(tags)]
    for r in rows:
        lines.append(f"| {r['n']} | {r['formula']} | {r['tiling']} | {r['dft']} | "
                     + " | ".join(f"{r[t][0]}/{r[t][1]}" for t in tags) + " |")
    lines.append("")
    for t, m in zip(tags, names):
        good, total = agreement(rows, t)
        base, _ = agreement(rows, t, always_implausible=True)
        lines.append(f"{m}: {good} of {total} verdicts agree with DFT "
                     "(plausible = stable after relaxation and phonons); answering "
                     f"implausible every time would give {base} of {total}.")
    lines += ["", "DFT: stable = keeps the tiling, no imaginary phonons; unstable = keeps the "
              "tiling, imaginary phonons; lost = the relaxation destroys the tiling.", ""]
    return "\n".join(lines)


def to_latex(rows: list[dict], tags: list[str]) -> str:
    def sym(name: str) -> str:
        return "$" + name.replace(".", r"\!\cdot\!") + "$"

    head = " & ".join(MODELS.get(t, t) for t in tags)
    lines = [r"\begin{tabular}{rlll" + "c" * len(tags) + "}", r"\toprule",
             rf"\# & Formula & Tiling & DFT & {head} \\", r"\midrule"]
    for r in rows:
        cells = " & ".join(f"{r[t][0]}/{r[t][1]}" for t in tags)
        lines.append(f"{r['n']} & {r['formula']} & {sym(r['tiling'])} & {r['dft']} & {cells} \\\\")
    lines += [r"\midrule"]
    agree = " & ".join("{}/{}".format(*agreement(rows, t)) for t in tags)
    base = " & ".join("{}/{}".format(*agreement(rows, t, always_implausible=True)) for t in tags)
    lines += [rf"\multicolumn{{4}}{{l}}{{Verdicts that agree with DFT}} & {agree} \\",
              rf"\multicolumn{{4}}{{l}}{{Same, answering always implausible}} & {base} \\",
              r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    reviews = load_reviews()
    if not reviews:
        raise SystemExit("no review_*.json in experiments/results: run review_candidates.py")
    summary = RESULTS / "dft_summary.json"
    dft_rows = ({r["name"]: r for r in json.loads(summary.read_text(encoding="utf-8"))["structures"]}
                if summary.exists() else {})
    rows = compare(reviews, dft_rows)
    tags = list(reviews)
    TABLES.mkdir(parents=True, exist_ok=True)
    (TABLES / "review.md").write_text(to_markdown(rows, tags), encoding="utf-8")
    (TABLES / "review.tex").write_text(to_latex(rows, tags), encoding="utf-8")
    print(to_markdown(rows, tags))


if __name__ == "__main__":
    main()
