"""Formulas written in another order than in the database, and the retrieval baselines."""

import json
import runpy
from pathlib import Path

import numpy as np
import pytest

from llmatter2d.elements import FORMULA_ORDER
from llmatter2d.evaluation import BenchmarkItem
from llmatter2d.rag import KnowledgeBase
from llmatter2d.schema import composition_key, conventional_formula, parse_formula

ROOT = Path(__file__).parents[1]
TABLE = runpy.run_path(str(ROOT / "experiments" / "scripts" / "table_retrieval.py"))


def test_formula_order_lists_the_elements_once():
    assert len(FORMULA_ORDER) == len(set(FORMULA_ORDER)) == 112  # H to Cn


@pytest.mark.parametrize(("stored", "usual"), [
    ("I2Sr", "SrI2"), ("BrLaO", "LaOBr"), ("CrClO", "CrOCl"), ("TePb", "PbTe"), ("CSi", "SiC"),
    ("H3N", "NH3"), ("H4C", "CH4"), ("F6S", "SF6"), ("MoS2", "MoS2"), ("BN", "BN")])
def test_conventional_formula(stored, usual):
    assert conventional_formula(stored) == usual
    assert composition_key(stored) == composition_key(usual)


def test_composition_key_reduces_and_rejects_acronyms():
    assert composition_key("Sr2I4") == composition_key("I2Sr") != composition_key("SrI")
    assert [composition_key(x) for x in ("PBE", "DFT", "HSE06", "ARPES", "Xenes")] == [None] * 5


def test_composition_match_finds_a_formula_in_another_order():
    kb = KnowledgeBase.from_seed()
    query = "What is the magnetic order of I3Cr?"  # the record says CrI3
    base = KnowledgeBase(formula_boost=0.0)
    base.add(kb.materials.values())
    i = [m.uid for m in kb.materials.values()].index("seed:CrI3")
    assert np.allclose(kb.scores(query), base.scores(query))  # as a string: no bonus
    kb.formula_match = "composition"
    gain = kb.scores(query) - base.scores(query)
    assert gain[i] == pytest.approx(0.25) and np.count_nonzero(gain) == 1
    assert kb.search(query, 1)[0].uid == "seed:CrI3"
    with pytest.raises(ValueError):
        KnowledgeBase(formula_match="fuzzy")


def test_usual_formula_questions_differ_from_the_originals_only_in_the_formula():
    def load(name):
        lines = (ROOT / "benchmarks" / name).read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines]

    old, new = load("db_questions.jsonl"), load("db_questions_conventional.jsonl")
    assert len(old) == len(new) == 300
    changed = 0
    for a, b in zip(old, new, strict=True):
        assert {**a, "question": ""} == {**b, "question": ""}
        fa, fb = (q["question"].split("monolayer ")[1].split(" in ")[0] for q in (a, b))
        assert parse_formula(fa) == parse_formula(fb)
        assert a["question"].replace(fa, fb) == b["question"]
        changed += fa != fb
    assert changed == 163


def test_bm25_ignores_function_words_and_ranks_the_rare_term_first():
    texts = ["Material: MoS2 band gap 1.8 eV", "Material: WS2 band gap 2.0 eV",
             "The notes of the record describe the gap of the layer"]
    scores = TABLE["BM25"](texts).scores("What is the band gap of WS2?")
    assert scores.argmax() == 1 and scores[2] < scores[0]


def test_rank_fusion_and_mcnemar():
    fused = TABLE["rank_fusion"](np.array([3.0, 2.0, 1.0]), np.array([1.0, 3.0, 2.0]))
    assert list(np.argsort(-fused)) == [1, 0, 2]
    a = [{"ranks": [1]}] * 10
    b = [{"ranks": [2]}] * 4 + [{"ranks": [1]}] * 6
    assert TABLE["mcnemar"](a, b) == {"only_first": 4, "only_second": 0, "p": 0.125}


def test_ranks_agree_with_the_search_of_the_library():
    kb = KnowledgeBase.from_seed()
    item = BenchmarkItem(id="x", question="What is the band gap of WSe2?", category="",
                         relevant=["seed:WSe2-1H", "seed:MoSe2-1H"])
    row = TABLE["rank_questions"]([item], kb, kb.scores)[0]
    hits = [h.uid for h in kb.search(item.question, len(kb))]
    assert row["top"] == hits[0]
    assert row["ranks"] == sorted(hits.index(u) + 1 for u in item.relevant)
    item.filters = {"elements_all": ["Mo", "Se"]}
    assert TABLE["rank_questions"]([item], kb, kb.scores)[0]["top"] == "seed:MoSe2-1H"


def test_composition_answers_are_kept_apart_from_those_of_the_article():
    path = runpy.run_path(str(ROOT / "experiments" / "reproduce.py"))["answers_path"]
    assert path("db_questions", "m").parent.name == "results"
    assert path("db_questions", "m", 2, "composition").parts[-2:] == (
        "composition", "answers_db_questions_m_run2.jsonl")
    assert path("db_questions_conventional", "m").parent.name == "string"


def test_cli_option_reaches_the_knowledge_base(capsys):
    from llmatter2d import cli

    questions = str(ROOT / "benchmarks" / "seed_questions.jsonl")
    for match in ("string", "composition"):
        cli.main(["benchmark", questions, "--kb", "", "--formula-match", match])
        assert ("composition match" in capsys.readouterr().out) == (match == "composition")


def test_usual_formula_is_shown_to_the_model_without_changing_the_ranking():
    from llmatter2d.schema import Material2D

    mats = [Material2D(uid="x:1", formula="Br2Mg"), Material2D(uid="x:2", formula="MoS2")]
    plain, shown = KnowledgeBase(formula_match="composition"), KnowledgeBase(
        formula_match="composition", usual_formula=True)
    plain.add(mats)
    shown.add(mats)
    a, b = (kb.search("band gap of MgBr2", 2) for kb in (plain, shown))
    assert [(h.uid, h.score) for h in a] == [(h.uid, h.score) for h in b]
    assert b[0].text.startswith("Material: Br2Mg (usual formula: MgBr2)\nID: x:1")
    assert b[1].text == a[1].text  # MoS2 is already in the usual order
    path = runpy.run_path(str(ROOT / "experiments" / "reproduce.py"))["answers_path"]
    assert path("db_questions", "m", 1, "composition", True).parent.name == "composition_usual"


def test_shuffled_questions_keep_the_composition_and_are_reproducible():
    gen = runpy.run_path(str(ROOT / "benchmarks" / "make_db_questions.py"))
    old, new = ([json.loads(x) for x in (ROOT / "benchmarks" / name).read_text(
        encoding="utf-8").splitlines()] for name in ("db_questions.jsonl",
                                                     "db_questions_shuffled.jsonl"))
    assert gen["with_shuffled_formulas"](old) == new
    for a, b in zip(old, new, strict=True):
        fa, fb = (q["question"].split("monolayer ")[1].split(" in ")[0] for q in (a, b))
        assert parse_formula(fa) == parse_formula(fb) and {**a, "question": b["question"]} == b


def test_linked_cards_repeat_the_spelling_of_the_question_for_every_record_of_the_compound():
    from llmatter2d.schema import Material2D

    mats = [Material2D(uid="x:1", formula="P2S6Sn"), Material2D(uid="x:2", formula="SnP2S6"),
            Material2D(uid="x:3", formula="SnS6P2"), Material2D(uid="x:4", formula="SnS2")]
    plain, linked = KnowledgeBase(formula_match="composition"), KnowledgeBase(
        formula_match="composition", link_formula=True)
    plain.add(mats)
    linked.add(mats)
    query = "What is the TBmBJ band gap of monolayer SnS6P2 in JARVIS-DFT?"
    a, b = (kb.search(query, 4) for kb in (plain, linked))
    assert [(h.uid, h.score) for h in a] == [(h.uid, h.score) for h in b]
    first = {h.uid: h.text.splitlines()[0] for h in b}
    assert first["x:1"] == "Material: P2S6Sn (same composition as SnS6P2)"
    assert first["x:2"] == "Material: SnP2S6 (same composition as SnS6P2)"
    assert first["x:3"] == "Material: SnS6P2" and first["x:4"] == "Material: SnS2"
    assert {h.uid: h.text.split("\n", 1)[1] for h in a} == {h.uid: h.text.split("\n", 1)[1] for h in b}
    path = runpy.run_path(str(ROOT / "experiments" / "reproduce.py"))["answers_path"]
    assert path("db_questions", "m", 1, "composition", False, True).parent.name == "composition_linked"
