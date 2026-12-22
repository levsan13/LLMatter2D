"""Do the accuracies without retrieval depend on the way a range is graded?

    python experiments/scripts/range_sensitivity.py

An answer that starts with a range, such as "20-40 meV", is graded on the bound that carries the
unit (40 meV). This script grades the stored answers again on the lower bound, on the midpoint and
on the whole range, and writes experiments/results/range_sensitivity.json.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from statistics import mean

from llmatter2d import evaluation as ev

sys.path.insert(0, str(Path(__file__).parent))
from table_models import MODELS, RESULTS, ROOT, runs

WAYS = ("bound with the unit", "lower bound", "midpoint", "whole range")
_NUMBER = r"(?<![\w.])(\d+(?:[.,]\d+)?)(?:\s*(?:meV|eV|Å|nm|K))?"
_POWER = r"(?:\s*(?:[x×·*]\s*10\s*\^?\s*[+-]?\d+|e[+-]?\d+))?"
_LOWER = re.compile(rf"{_NUMBER}{_POWER}\s*(?:[-–—−‑]|to)\s*[~≈]?\s*$|between\s+{_NUMBER}\s+and\s*$")


def base_unit(unit: str | None) -> tuple[str, float]:
    u = ev._UNIT_ALIASES.get((unit or "").lower(), unit)
    return ev._TO_BASE.get(u, (u, 1.0))


def first_quantity(text: str, unit: str) -> tuple[float | None, float | None]:
    """(lower bound, value) of the first quantity with the unit; the lower bound is None if the
    quantity does not end a range."""
    text = ev._strip_latex(text.translate(ev._SUPERSCRIPT)).replace("Å", "Å")
    for m in ev._QUANTITY.finditer(text):
        found = ev.extract_quantities(m.group(0))
        if not found or found[0][1] != unit:
            continue
        value = found[0][0]
        before = _LOWER.search(text[: m.start()])
        if before:  # the lower bound has the unit and the power of ten of the upper one
            scale = value / float(m.group(1).replace(",", "."))
            low = float((before.group(1) or before.group(2)).replace(",", ".")) * scale
            if low < value:
                return low, value
        return None, value
    return None, None


def grade(item: ev.BenchmarkItem, row: dict, way: str) -> bool:
    if item.answer_value is None:  # textual question
        return bool(row["correct"])
    unit, factor = base_unit(item.unit)
    right = item.answer_value * factor
    tol = item.tolerance * factor if item.tolerance is not None else 0.05 * abs(right)
    tol *= 1 + 1e-9  # as in grade_answer
    low, value = first_quantity(row["answer"], unit)
    if value is None:
        return False
    if low is None or way == "bound with the unit":
        return abs(value - right) <= tol
    if way == "whole range":
        return low - tol <= right <= value + tol
    return abs((low if way == "lower bound" else (low + value) / 2) - right) <= tol


def sensitivity(results: Path = RESULTS) -> dict:
    out: dict = {}
    for qset, name in (("seed_questions", "curated"), ("db_questions", "database")):
        items = {i.id: i for i in ev.load_benchmark(ROOT / "benchmarks" / f"{qset}.jsonl")}
        for tag in MODELS:
            by_run = list(runs(tag, "closed_book", qset, None, results).values())
            if not by_run:
                continue
            pairs = [(items[i], r) for rows in by_run for i, r in rows.items()]
            assert all(grade(i, r, WAYS[0]) == bool(r["correct"]) for i, r in pairs), tag
            acc = {w: round(100 * mean(grade(i, r, w) for i, r in pairs), 1) for w in WAYS}
            ranges = mean(i.answer_value is not None
                          and first_quantity(r["answer"], base_unit(i.unit)[0])[0] is not None
                          for i, r in pairs)
            out.setdefault(name, {})[tag] = acc | {"starts with a range": round(100 * ranges, 1)}
    return out


if __name__ == "__main__":
    summary = sensitivity()
    (RESULTS / "range_sensitivity.json").write_text(json.dumps(summary, indent=1) + "\n",
                                                    encoding="utf-8")
    for name, models in summary.items():
        print(f"\nAccuracy without retrieval (%), {name} questions, by the way a range is graded")
        for tag, acc in models.items():
            print(f"  {tag:24s}", "  ".join(f"{k}: {v:5.1f}" for k, v in acc.items()))
