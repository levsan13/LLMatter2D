import json

import pytest

from llmatter2d.analysis import (
    analyze_structure,
    archimedean_match,
    bond_network,
    describe_structure,
    network_match,
)
from llmatter2d.cli import main
from llmatter2d.lattices import ARCHIMEDEAN
from llmatter2d.llm import get_llm
from llmatter2d.predict import (
    enumerate_candidates,
    review_with_llm,
    score_candidates,
    write_candidates,
)
from llmatter2d.rag import KnowledgeBase, RAGPipeline


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.from_seed()


def test_enumeration_counts():
    cands = enumerate_candidates(["B", "C", "N"])
    bipartite = [lat for lat in ARCHIMEDEAN.values() if lat.sublattice_coloring() is not None]
    assert len(cands) == 3 * len(ARCHIMEDEAN) + 3 * len(bipartite)


def test_known_materials_are_flagged(kb):
    cands = score_candidates(enumerate_candidates(["C", "B", "N"]), kb=kb)
    by_uid = {c.uid: c for c in cands}
    assert by_uid["candidate:C@6^3"].known_as == "seed:graphene"
    assert by_uid["candidate:BN@6^3"].known_as == "seed:hBN"
    assert by_uid["candidate:C@4.6.12"].known_as == "seed:graphenylene"
    assert by_uid["candidate:C@3.6.3.6"].known_as is None


def test_scoring_prefers_plausible_coordination(kb):
    cands = score_candidates(enumerate_candidates(["C"]), kb=kb)
    z_of = {c.lattice.name: int(c.lattice.coordination()[0]) for c in cands}
    # carbon on 6-fold triangular net is penalised relative to 3-fold nets
    scores = {c.lattice.name: c.score for c in cands}
    assert scores["3^6"] < scores["4.6.12"]
    assert all(z_of[c.lattice.name] in (3, 4) for c in cands[:3])


def test_write_and_review(kb, tmp_path):
    cands = score_candidates(enumerate_candidates(["B", "N"], lattices=["4.6.12", "kagome"]),
                             kb=kb)
    summary = write_candidates(cands[:3], tmp_path)
    data = json.loads(summary.read_text())
    assert len(data) == 3 and (tmp_path / data[0]["file"]).exists()
    ans = review_with_llm(cands, RAGPipeline(kb, get_llm("offline"), k=3), top=3)
    assert "<candidates>" in ans.prompt and "candidate:" in ans.prompt


def test_archimedean_match_on_known_structures(kb):
    assert archimedean_match(kb.get("seed:graphene").structure) == ["6^3"]
    assert archimedean_match(kb.get("seed:silicene").structure) == ["6^3"]  # buckled
    # MoS2 projects onto a honeycomb (Mo + S2 columns)
    assert archimedean_match(kb.get("seed:MoS2-1H").structure) == ["6^3"]
    kagome = ARCHIMEDEAN["3.6.3.6"].to_structure("Fe", 2.5)
    assert archimedean_match(kagome) == ["3.6.3.6"]


def test_network_match_recognizes_every_tiling():
    """4^4 and 3.4.6.4 have the same number of atoms in every shell: only the bonds differ."""
    for name, lattice in ARCHIMEDEAN.items():
        for element, d in (("B", 1.68), ("Si", 2.28), ("Sn", 2.83)):
            assert network_match(lattice.to_structure(element, d)) == [name]


def test_network_match_follows_the_bonds_of_buckled_sheets(kb):
    assert network_match(kb.get("seed:silicene").structure) == ["6^3"]
    # Ge on the kagome tiling after 26 steps of its relaxation: every atom keeps its four
    # neighbors at 2.70-2.71 A, but two of the bonds are 2.16 A long in the projection
    cell = [[4.277524233, 0.651272859, 0], [2.702799850, 4.681357059, 0], [0, 0, 20]]
    z = 10.6267211386
    top, low, other = (0, 0, z), (2.1387621166, 0.3256364294, 8.9965577227), \
        (1.3513999251, 2.3406785296, z)
    ge = _sheet("Ge", cell, [top, low, other])
    assert [len(nb) for nb in bond_network(ge)] == [4, 4, 4]
    assert network_match(ge) == ["3.6.3.6"]
    assert archimedean_match(ge, 0.15) == []
    # the lower atom 1.4 A further down: its bonds are broken, although the projection is the same
    assert network_match(_sheet("Ge", cell, [top, (*low[:2], low[2] - 1.4), other])) == []


def test_network_match_rejects_broken_and_additional_bonds():
    # six atoms per cell like 3.12^2, at the density that B reaches in its relaxation from it:
    # five neighbors each, the network of another tiling
    dense = ARCHIMEDEAN["3^4.6"].to_structure("B", 4.55 / 7**0.5)
    assert [len(nb) for nb in bond_network(dense)] == [5] * 6
    assert network_match(dense) == ["3^4.6"]
    # N on 3.12^2 falls apart into molecules
    a = 7.39
    cell = [[a, 0, 0], [a / 2, a * 3**0.5 / 2, 0], [0, 0, 20]]
    pairs = [p for x, y in ((0.0, 0.0), (3.5, 0.0), (3.0, 3.0))
             for p in ((x, y, 10.0), (x + 1.1, y, 10.0))]
    n2 = _sheet("N", cell, pairs)
    assert [len(nb) for nb in bond_network(n2)] == [1] * 6 and network_match(n2) == []


def _sheet(element, cell, positions):
    from llmatter2d.schema import Site, Structure2D

    return Structure2D(lattice=cell, sites=[Site(species=element, position=p) for p in positions])


def test_supercell_invariance():
    s = ARCHIMEDEAN["4.8^2"].to_structure("C", 1.42)
    import numpy as np

    from llmatter2d.schema import Site, Structure2D

    cell = s.cell.copy()
    sites = [Site(species=x.species, position=tuple(np.add(x.position, shift)))
             for shift in ([0, 0, 0], cell[0]) for x in s.sites]
    big = Structure2D(lattice=[list(2 * cell[0]), list(cell[1]), list(cell[2])], sites=sites)
    assert archimedean_match(big) == ["4.8^2"] and network_match(big) == ["4.8^2"]


def test_analyze_new_structure(kb):
    s = ARCHIMEDEAN["4.6.12"].to_structure(("B", "N"), 1.45)
    report = analyze_structure(s, RAGPipeline(kb, get_llm("offline"), k=4))
    assert report.archimedean_matches == ["4.6.12"]
    assert report.coordination == {"B": [3] * 6, "N": [3] * 6}
    assert "<analysis>" in report.answer.prompt
    assert describe_structure(s).formula == "BN"


def test_cli_smoke(tmp_path, capsys):
    main(["archimedean"])
    assert "kagome" in capsys.readouterr().out
    main(["archimedean", "kagome", "--species", "Fe", "--bond", "2.5",
          "--poscar", str(tmp_path / "k.vasp"), "--bands", str(tmp_path / "b.csv")])
    out = capsys.readouterr().out
    assert "flat band" in out and (tmp_path / "k.vasp").exists()
    main(["index", "--seed", "-o", str(tmp_path / "kb")])
    main(["ask", "Which materials are magnetic?", "--kb", str(tmp_path / "kb"), "--magnetic",
          "--llm", "offline"])
    assert "seed:CrI3" in capsys.readouterr().out
    main(["predict", "--elements", "C", "Si", "--top", "3", "--kb", str(tmp_path / "kb"),
          "-o", str(tmp_path / "cands"), "--llm", "offline"])
    assert (tmp_path / "cands" / "candidates.json").exists()
