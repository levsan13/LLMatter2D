"""The tables in experiments/ are generated from the code and committed; keep them in sync."""

import json
import runpy
from pathlib import Path

import pytest

PAPER = Path(__file__).parents[1] / "experiments"


def test_archimedean_table_matches_committed_version(tmp_path):
    script = runpy.run_path(str(PAPER / "scripts" / "table_archimedean.py"))
    script["main"](tmp_path)
    generated = (tmp_path / "archimedean.md").read_text(encoding="utf-8")
    assert generated == (PAPER / "tables" / "archimedean.md").read_text(encoding="utf-8")
    rows = {r["tiling"]: r for r in script["rows"]()}
    assert rows["3.6.3.6"]["flat"] == "+2"
    assert rows["6^3"]["dirac"] == "K"


def test_candidates_table_matches_committed_version(tmp_path):
    script = runpy.run_path(str(PAPER / "scripts" / "table_candidates.py"))
    script["main"](tmp_path, ["B", "C", "N", "Si", "Ge", "Sn"], 12)
    for name in ("candidates.md", "candidates.tex"):
        generated = (tmp_path / name).read_text(encoding="utf-8")
        assert generated == (PAPER / "tables" / name).read_text(encoding="utf-8")


def test_arpes_errors_match_the_stored_results():
    script = runpy.run_path(str(PAPER / "scripts" / "arpes_synthetic.py"))
    stored = json.loads((PAPER / "results" / "arpes_synthetic.json").read_text(encoding="utf-8"))
    for name, clean, error in (("fermi_velocity", "dirac_map", "velocity_error"),
                               ("effective_mass", "parabolic_map", "mass_error")):
        value = script[error](script[clean]())
        assert value == pytest.approx(stored[name]["error_without_noise"], rel=0.02)


def test_retrieval_and_dft_tables_match_the_stored_results():
    def stored(name):
        return json.loads((PAPER / "results" / name).read_text(encoding="utf-8"))

    for name, script, data in (
            ("retrieval", "scripts/table_retrieval.py", stored("retrieval_full.json")),
            ("dft", "dft/qe.py", stored("dft_summary.json")["structures"])):
        make = runpy.run_path(str(PAPER / script))
        for suffix, to_text in ((".md", make["to_markdown"]), (".tex", make["to_latex"])):
            committed = (PAPER / "tables" / (name + suffix)).read_text(encoding="utf-8")
            assert to_text(data) == committed, name + suffix
