"""Grading of ranges: parsing and the committed summary."""

import json
import runpy
from pathlib import Path

import pytest

PAPER = Path(__file__).parents[1] / "experiments"
S = runpy.run_path(str(PAPER / "scripts" / "range_sensitivity.py"))


@pytest.mark.parametrize("text, expected", [
    ("The gap is 1.6–1.8 eV.", (1.6, 1.8)),
    ("about **20 - 40 meV**", (0.02, 0.04)),
    ("between 1.6 and 1.8 eV", (1.6, 1.8)),
    ("1.6 eV to 1.8 eV", (None, 1.6)),        # the first quantity already has its unit
    ("PBE gives 1.7 eV, HSE06 2.1 eV", (None, 1.7)),
    ("MoS2 has a direct gap of 1.8 eV", (None, 1.8)),
    ("no value", (None, None)),
])
def test_first_quantity(text, expected):
    low, value = S["first_quantity"](text, "eV")
    assert (low, value) == (pytest.approx(expected[0]) if expected[0] else None,
                            pytest.approx(expected[1]) if expected[1] else None)


def test_committed_summary_matches_the_stored_answers():
    stored = json.loads((PAPER / "results" / "range_sensitivity.json").read_text(encoding="utf-8"))
    assert S["sensitivity"]() == stored
