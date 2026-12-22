"""Language-model review of the short list against DFT (experiments/scripts)."""

import json
import runpy
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "experiments" / "scripts"
REVIEW = runpy.run_path(str(SCRIPTS / "review_candidates.py"))
TABLE = runpy.run_path(str(SCRIPTS / "table_review.py"))


def test_verdicts_are_read_by_candidate_label_not_by_citation():
    text = ("C1 looks fine [2].\nVERDICT C1 plausible\n**VERDICT C2: Implausible**\n"
            "VERDICT [3] plausible\nVERDICT C13 plausible\nVERDICT C1 implausible")
    assert REVIEW["parse_verdicts"](text, 12) == {1: "implausible", 2: "implausible"}


def test_shortlist_is_table_two():
    names = [(c.formula, c.lattice.name) for c in REVIEW["shortlist"](12)]
    assert names[0] == ("B", "3.6.3.6") and names[6] == ("C", "3.12^2")
    assert names[-1] == ("B", "3^2.4.3.4") and len(names) == 12


def test_comparison_counts_runs_and_baseline():
    cands = [{"n": 1, "formula": "C", "tiling": "3.12^2", "alias": "truncated-hexagonal"},
             {"n": 2, "formula": "N", "tiling": "3.12^2", "alias": "truncated-hexagonal"},
             {"n": 3, "formula": "B", "tiling": "3.6.3.6", "alias": "kagome"}]
    runs = [{"run": r, "candidates": cands, "verdicts": v} for r, v in
            ((1, {"1": "plausible", "2": "plausible", "3": "plausible"}),
             (2, {"1": "plausible", "2": "implausible"}))]
    dft = {"C_truncated-hexagonal": {"status": "relaxed", "tiling_kept": "yes", "dyn_stable": True},
           "N_truncated-hexagonal": {"status": "relaxed", "tiling_kept": "no"}}
    rows = TABLE["compare"]({"m": runs}, dft)
    assert [r["dft"] for r in rows] == ["stable", "lost", "pending"]
    assert rows[2]["m"] == (1, 1)  # run 2 gave no verdict for candidate 3
    assert rows[0]["m"] == (2, 2) and rows[1]["m"] == (1, 2)
    assert TABLE["agreement"](rows, "m") == (3, 4)
    assert TABLE["agreement"](rows, "m", always_implausible=True) == (2, 4)
    assert "Same, answering always implausible} & 2/4" in TABLE["to_latex"](rows, ["m"])


def test_parse_verdicts_below_a_heading():
    text = "C1 plausible as a sheet, see above.\n\n**VERDICT**\nC1 implausible\n- C2: plausible\nC4 plausible\n"
    assert REVIEW["parse_verdicts"](text, 4) == {1: "implausible", 2: "plausible", 4: "plausible"}
    # without the heading, a line in the discussion is not a verdict
    assert REVIEW["parse_verdicts"]("C2 plausible\nVERDICT C1 plausible", 4) == {1: "plausible"}


def test_stored_verdicts_match_the_text():
    for path in sorted((SCRIPTS.parent / "results").glob("review_*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        read = REVIEW["parse_verdicts"](rec["text"], len(rec["candidates"]))
        assert rec["verdicts"] == {str(k): v for k, v in sorted(read.items())}, path.name
