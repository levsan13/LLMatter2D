"""Table: answers of all models, with formulas written in three ways, and the errors that remain.

    python experiments/scripts/table_models.py

Reads the stored answers: without retrieval, results/answers_*.jsonl and, for the models added
later, results/composition_linked/; with retrieval, results/string/, results/composition/ and
results/composition_linked/ (see experiments/README.md). Writes experiments/tables/models.{md,tex}
and experiments/results/models_summary.json. Needs data/raw or kb/ only to classify the errors
(option --kb).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from itertools import pairwise
from pathlib import Path
from statistics import mean

from llmatter2d.evaluation import extract_quantities, load_benchmark

sys.path.insert(0, str(Path(__file__).parent))
from table_answers import is_refusal

PAPER = Path(__file__).parents[1]
ROOT = PAPER.parent
RESULTS = PAPER / "results"
MODELS = {  # tag: (label, quantization)
    "gemma-3-4b": ("Gemma-3-4B", "Q4_K_M"),
    "qwen2.5-7b": ("Qwen2.5-7B-Instruct", "Q4_K_M"),
    "llama-3.1-8b": ("Llama-3.1-8B-Instruct", "Q4_K_M"),
    "gemma-3-12b": ("Gemma-3-12B", "Q4_K_M"),
    "gpt-oss-20b": ("gpt-oss-20b", "MXFP4"),
    "mistral-small-3.2-24b": ("Mistral-Small-3.2-24B", "Q4_K_M"),
    "gemma-3-27b": ("Gemma-3-27B", "Q4_K_M"),
}
SIZE = {"seed_questions": 25, "db_questions": 300, "db_questions_conventional": 300,
        "db_questions_shuffled": 300}
FINAL = "composition_linked"
VARIANTS = ("string", "composition", FINAL)  # the three ways of matching, on the usual formulas
COLUMNS = {  # key: (mode, question set, variant)
    "closed_curated": ("closed_book", "seed_questions", None),
    "closed_database": ("closed_book", "db_questions", None),
    "rag_curated": ("rag", "seed_questions", FINAL),
    "rag_database": ("rag", "db_questions", FINAL),
    "rag_random": ("rag", "db_questions_shuffled", FINAL),
    "usual_string": ("rag", "db_questions_conventional", "string"),
    "usual_composition": ("rag", "db_questions_conventional", "composition"),
    "usual_linked": ("rag", "db_questions_conventional", FINAL),
}


def runs(tag: str, mode: str, qset: str, variant: str | None,
         results: Path = RESULTS) -> dict[int, dict[str, dict]]:
    """Complete runs, {run: {question id: row}}. Answers without retrieval do not depend on the
    variant: those of the first three models are in results/, the others in the final variant."""
    folders = [results, results / FINAL] if variant is None else [results / variant]
    out: dict[int, dict[str, dict]] = {}
    for folder in folders:
        for path in sorted(folder.glob(f"answers_{qset}_{tag}*.jsonl")):
            m = re.fullmatch(rf"answers_{qset}_{re.escape(tag)}(?:_run(\d+))?\.jsonl", path.name)
            if not m:
                continue
            lines = path.read_text(encoding="utf-8").splitlines()
            rows = {r["id"]: r for r in map(json.loads, filter(None, lines))
                    if r["mode"] == mode and not r.get("error")}
            if len(rows) == SIZE[qset]:
                out.setdefault(int(m.group(1) or 1), rows)
    return dict(sorted(out.items()))


def cell(by_run: dict[int, dict[str, dict]]) -> dict | None:
    if not by_run:
        return None
    acc = [mean(float(r["correct"]) for r in rows.values()) for rows in by_run.values()]
    out = {"runs": len(acc), "accuracy": mean(acc), "min": min(acc), "max": max(acc),
           "lenient": mean(mean(float(r["correct_lenient"]) for r in rows.values())
                           for rows in by_run.values())}
    answers = [r for rows in by_run.values() for r in rows.values()]
    if answers[0]["mode"] == "closed_book":
        out["declined"] = mean(is_refusal(r["answer"]) for r in answers)
    else:
        cited = [r for r in answers if r.get("citation_valid") is not None]
        out |= {"cited": len(cited) / len(answers),
                "citation_valid": mean(r["citation_valid"] for r in cited),
                "citation_precise": mean(r["citation_precise"] for r in cited),
                "retrieved": mean(r["recall_at_k"] for r in answers)}
    return out


def mcnemar(a: dict[str, dict], b: dict[str, dict]) -> dict:
    """Exact two-sided McNemar test on the questions answered correctly in only one of two runs."""
    only_a = sum(a[i]["correct"] and not b[i]["correct"] for i in a)
    only_b = sum(b[i]["correct"] and not a[i]["correct"] for i in a)
    n = only_a + only_b
    tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
    return {"only_first": only_a, "only_second": only_b, "p": min(1.0, 2 * tail)}


def summarize(results: Path = RESULTS) -> dict:
    out: dict = {}
    for tag in MODELS:
        cells = {k: cell(runs(tag, *c, results)) for k, c in COLUMNS.items()}
        if not any(cells.values()):
            continue
        first = {v: runs(tag, "rag", "db_questions_conventional", v, results).get(1)
                 for v in VARIANTS}
        tests = {f"{a} vs {b}": mcnemar(first[a], first[b])
                 for a, b in pairwise(VARIANTS) if first[a] and first[b]}
        out[tag] = {"cells": cells, "mcnemar_usual_order": tests}
        usual = runs(tag, "closed_book", "db_questions_conventional", "string", results)
        if usual:  # does the odd spelling of the database hurt the answers without retrieval?
            stored = runs(tag, "closed_book", "db_questions", None, results)
            out[tag]["no_retrieval_usual_order"] = {
                **cell(usual), "vs_database_order": mcnemar(stored[1], usual[1])}
    return out


# ------------------------------------------------------------------------------- errors

NOT_FOUND = re.compile(
    r"\b(is|are|was|were) not (\w+ly )?(provided|present|listed|available|given|mentioned|"
    r"specified|included|found|stated|reported|among|in the)\b|"
    r"\b(no|not a|not any) (\w+ )?(record|entry|information|data|mention)|"
    r"\b(do|does|did) not (\w+ly )?(contain|include|provide|have|list|mention|find|specify|report|appear)\b|"
    r"\b(could|can|cannot) ?(not)? (be )?(find|found|determined|answer)|\bnone of the\b|\bmissing\b",
    re.IGNORECASE)


def says_missing(answer: str) -> bool:
    """Whether the answer says that the compound or its value is not in the records."""
    text = answer.replace("’", "'").replace("n't", " not").replace("ca not", "can not")
    return bool(NOT_FOUND.search(text))


def kind_of_error(answer: str, unit: str, tolerance: float, right: list[float],
                  others: list[float], context: list[float] = ()) -> str:
    """What a wrong answer states first: no value, the value of the same compound in the other
    database, another value of the right record, the value of another compound in the context, or
    something else."""
    values = [v for v, u in extract_quantities(answer) if u == unit]
    if not values:
        return "no value"
    if any(abs(values[0] - x) <= tolerance for x in others):
        return "other database"
    if any(abs(values[0] - x) <= tolerance for x in right):
        return "other value of the record"
    if any(abs(values[0] - x) <= tolerance for x in context):
        return "another compound"
    return "other"


def _stored(material, unit: str) -> list[float]:
    if unit == "eV":
        return [g.value_eV for g in material.electronic.band_gaps]
    s = material.structure
    return [s.a, s.b] if s else []


def by_chance(row: dict, item, kb) -> bool:
    """Whether an answer counted as right states a value that no record of the compound in the
    context has (the right record is missing, another compound has a similar value)."""
    from llmatter2d.schema import composition_key

    key = composition_key(kb.get(item.relevant[0]).formula)
    known = [x for m in map(kb.get, row["retrieved"]) if composition_key(m.formula) == key
             for x in _stored(m, item.unit)]
    return kind_of_error(row["answer"], item.unit, item.tolerance, [], known) != "other database"


def classify(kb, results: Path = RESULTS) -> dict:
    """Errors and imprecise citations of the final variant in the three sets of 300 questions (all
    runs), and what the models do with the string match when the right record does not reach them."""
    from llmatter2d.schema import composition_key

    asked = {i.id: i for i in load_benchmark(ROOT / "benchmarks" / "db_questions_conventional.jsonl")}
    out: dict = {}
    for tag in MODELS:
        kinds: dict[str, int] = {}
        cites = {"answers with a citation": 0, "another record cited": 0,
                 "all of the same compound": 0, "with the right value": 0,
                 "only record 2, another compound": 0}
        total = 0
        for qset in ("db_questions", "db_questions_conventional", "db_questions_shuffled"):
            items = {i.id: i for i in load_benchmark(ROOT / "benchmarks" / f"{qset}.jsonl")}
            for rows in runs(tag, "rag", qset, FINAL, results).values():
                total += len(rows)
                for i, r in rows.items():
                    item, right = items[i], kb.get(items[i].relevant[0])
                    if r.get("citation_valid") is not None:
                        cites["answers with a citation"] += 1
                        wrong = [u for u in r["cited"] if u != right.uid]
                        alike = [composition_key(kb.get(u).formula) == composition_key(right.formula)
                                 for u in wrong]
                        cites["another record cited"] += bool(wrong)
                        cites["all of the same compound"] += bool(wrong) and all(alike)
                        cites["with the right value"] += bool(wrong) and bool(r["correct"])
                        cites["only record 2, another compound"] += (
                            r["cited"] == [r["retrieved"][1]] and alike == [False])
                    if r["correct"]:
                        continue
                    same: list[float] = []  # values of the same compound in the other database
                    rest: list[float] = []  # values of the other compounds in the context
                    for m in (kb.get(u) for u in r["retrieved"] if u != right.uid):
                        alike = composition_key(m.formula) == composition_key(right.formula)
                        (same if alike else rest).extend(_stored(m, item.unit))
                    k = kind_of_error(r["answer"], item.unit, item.tolerance,
                                      _stored(right, item.unit), same, rest)
                    kinds[k] = kinds.get(k, 0) + 1
        control = runs(tag, "rag", "db_questions_conventional", "string", results).get(1)
        missing = None
        if control:
            lost = [r for r in control.values() if r["recall_at_k"] == 0]
            wrong = [r for r in lost if r["n_values"] and not r["correct"]]
            missing = {"questions": len(lost), "no value": sum(r["n_values"] == 0 for r in lost),
                       "correct": sum(bool(r["correct"]) for r in lost),
                       "correct, by chance": sum(by_chance(r, asked[r["id"]], kb)
                                                 for r in lost if r["correct"]),
                       "wrong, says it is missing": sum(says_missing(r["answer"]) for r in wrong),
                       "wrong, no warning": sum(not says_missing(r["answer"]) for r in wrong)}
        if total:
            out[tag] = {"answers": total, "errors": dict(sorted(kinds.items())),
                        "citations": cites, "record_not_retrieved": missing}
    return out


# ------------------------------------------------------------------------------- output

def _pct(c: dict | None, key: str = "accuracy") -> str:
    return "-" if not c or c.get(key) is None else f"{100 * c[key]:.1f}"


def _with_range(c: dict | None) -> str:
    text = _pct(c)
    if c and c["runs"] > 1:
        lo, hi = f"{100 * c['min']:.1f}", f"{100 * c['max']:.1f}"
        text += f" ({lo}-{hi}, {c['runs']} runs)" if lo != hi else f" ({c['runs']} runs)"
    return text


def to_markdown(summary: dict) -> str:
    head = ["Model", "No retrieval: curated", "No retrieval: database", "Curated",
            "Database order", "Random order", "Usual order: string", "Usual order: composition",
            "Usual order: marked", "Answers with a citation", "Citations precise"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for tag, s in summary.items():
        c, (label, quant) = s["cells"], MODELS[tag]
        lines.append(f"| {label} ({quant}) | " + " | ".join(_with_range(c[k]) for k in COLUMNS)
                     + f" | {_pct(c['usual_linked'], 'cited')} "
                     f"| {_pct(c['usual_linked'], 'citation_precise')} |")
    note = ("Accuracy in %, first value stated; mean over the complete runs, with their range. "
            "Curated: 25 questions; database: 300 questions, with the formulas in the order of "
            "the database, in the usual order (IUPAC) and in a random order. Usual order: records "
            "found by string match, by composition match, and by composition match with the "
            "matching records marked for the model (the setting of the other columns with "
            "retrieval). Citations: usual order, marked. k = 8, temperature 0.2.")
    return "\n".join([*lines, "", note]) + "\n"


def to_latex(summary: dict) -> str:
    head = (r" & \multicolumn{2}{c}{No retrieval} & \multicolumn{6}{c}{With retrieval} & "
            r"\multicolumn{2}{c}{Citations} \\")
    groups = (r" & & & & \multicolumn{2}{c}{Element order} & "
              r"\multicolumn{3}{c}{Usual order, match by} & & \\")
    names = (r"Model & Curated & Database & Curated & database & random & string & comp. & marked "
             r"& given & precise \\")
    # at this spacing no group title is wider than its columns, which would push the last one away
    lines = [r"\setlength{\tabcolsep}{4pt}%", r"\begin{tabular}{lrrrrrrrrrr}", r"\toprule", head,
             r"\cmidrule(lr){2-3}\cmidrule(lr){4-9}\cmidrule(l){10-11}", groups,
             r"\cmidrule(lr){5-6}\cmidrule(lr){7-9}", names, r"\midrule"]
    for tag, s in summary.items():
        c = s["cells"]
        cells = [_pct(c[k]) for k in COLUMNS] + [_pct(c["usual_linked"], "cited"),
                                                 _pct(c["usual_linked"], "citation_precise")]
        lines.append(f"{MODELS[tag][0]} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def main(kb_dir: Path | None = None, results: Path = RESULTS,
         tables: Path = PAPER / "tables") -> dict:
    summary = summarize(results)
    out = {"models": summary}
    stored = results / "models_summary.json"
    if kb_dir:
        from llmatter2d.rag import KnowledgeBase

        out["errors"] = classify(KnowledgeBase.load(kb_dir), results)
    elif stored.exists():  # without a knowledge base, keep the stored classification
        out["errors"] = json.loads(stored.read_text(encoding="utf-8")).get("errors")
    stored.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    (tables / "models.md").write_text(to_markdown(summary), encoding="utf-8")
    (tables / "models.tex").write_text(to_latex(summary), encoding="utf-8")
    print(to_markdown(summary))
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--kb", type=Path, help="knowledge base (kb/hashing), to classify the errors")
    main(p.parse_args().kb)
