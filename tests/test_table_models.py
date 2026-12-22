"""Table of the answers of all models: runs, paired tests, errors and the committed files."""

import json
import runpy
from pathlib import Path

PAPER = Path(__file__).parents[1] / "experiments"
T = runpy.run_path(str(PAPER / "scripts" / "table_models.py"))


def _row(i, ok, mode="rag", **extra):
    base = {"id": f"q{i}", "mode": mode, "correct": ok, "correct_lenient": ok, "answer": ""}
    if mode == "rag":
        base |= {"recall_at_k": 1.0, "citation_valid": 1.0, "citation_precise": 0.5}
    return {**base, **extra}


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_only_complete_runs_of_the_right_model_count(tmp_path):
    name = "answers_seed_questions_gemma-3-4b"
    _write(tmp_path / "composition_linked" / f"{name}.jsonl", [_row(i, i > 0) for i in range(25)])
    _write(tmp_path / "composition_linked" / f"{name}_run2.jsonl", [_row(i, True) for i in range(24)])
    _write(tmp_path / "composition_linked" / f"{name}_run3.jsonl", [_row(i, True) for i in range(25)])
    _write(tmp_path / "composition_linked" / f"{name}b.jsonl", [_row(i, False) for i in range(25)])
    runs = T["runs"]("gemma-3-4b", "rag", "seed_questions", "composition_linked", tmp_path)
    assert list(runs) == [1, 3]
    c = T["cell"](runs)
    assert (c["runs"], c["min"], c["max"]) == (2, 0.96, 1.0) and c["citation_precise"] == 0.5
    assert T["runs"]("gemma-3-4b", "closed_book", "seed_questions", None, tmp_path) == {}
    assert T["cell"]({}) is None


def test_mcnemar_uses_only_the_discordant_questions():
    a = {f"q{i}": _row(i, i >= 8) for i in range(20)}
    b = {f"q{i}": _row(i, True) for i in range(20)}
    assert T["mcnemar"](a, b) == {"only_first": 0, "only_second": 8, "p": 2 / 2**8}
    assert T["mcnemar"](a, a)["p"] == 1.0


def test_kinds_of_error():
    kind = T["kind_of_error"]
    args = ("eV", 0.05, [0.549, 1.12], [2.04])
    assert kind("The records do not contain this gap.", *args) == "no value"
    assert kind("The gap is 2.04 eV [2]; JARVIS-DFT gives 1.12 eV [1].", *args) == "other database"
    assert kind("It is 1.12 eV [1].", *args) == "other value of the record"
    assert kind("It is 7 eV.", *args) == "other"
    assert kind("It is 7 eV [4].", *args, [7.01]) == "another compound"


def test_warnings_that_the_record_is_missing():
    says = T["says_missing"]
    for text in ("The record for monolayer HgNH2Cl is not present in the context; AgInP2Se6 has 0.897 eV.",
                 "Unfortunately, there is no record of monolayer TmI3 in the provided database.",
                 "The lattice constants are not directly provided in the records given.",
                 "MC2D doesn’t contain a band-gap entry for MgI2; JARVIS-DFT gives 3.79 eV.",
                 "“TiTl4S4” does not appear in the provided MC2D database records."):
        assert says(text), text
    assert not says("The computed band gap of monolayer YbI2 in MC2D is 1.59 eV (DFT) [2].")


def test_committed_tables_match_the_stored_answers():
    summary = T["summarize"]()
    stored = json.loads((PAPER / "results" / "models_summary.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(summary)) == stored["models"]
    for name, make in (("models.md", T["to_markdown"]), ("models.tex", T["to_latex"])):
        assert make(summary) == (PAPER / "tables" / name).read_text(encoding="utf-8")
    tex = (PAPER / "tables" / "models.tex").read_text(encoding="utf-8").splitlines()
    body = [x for x in tex if x.startswith(("Gemma", "Qwen", "Llama", "gpt", "Mistral"))]
    assert body and all(x.count("&") == 10 for x in body)


def test_missing_record_counts_add_up():
    summary = json.loads((PAPER / "results" / "models_summary.json").read_text("utf-8"))
    for tag, e in summary["errors"].items():
        m = e["record_not_retrieved"]
        if m is None:
            continue
        parts = ("no value", "correct", "wrong, says it is missing", "wrong, no warning")
        assert sum(m[k] for k in parts) == m["questions"], tag
        assert 0 <= m["correct, by chance"] <= m["correct"], tag
