"""Analyse a new (user-supplied) 2D structure against the knowledge base."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from itertools import product

import numpy as np

from .elements import COVALENT_RADII
from .lattices.archimedean import ARCHIMEDEAN
from .lattices.tightbinding import analyze_bands
from .rag.knowledge_base import KnowledgeBase
from .rag.pipeline import Answer, RAGPipeline
from .schema import Structure2D

# Two atoms are bonded when they are closer than this multiple of the sum of their covalent radii:
# one limit for every pair of elements (B-B 2.02, C-C 1.75, N-N 1.70, Si-Si 2.66, Ge-Ge 2.88 and
# Sn-Sn 3.34 A).
BOND_FACTOR = 1.2
SHELLS = 8  # bonds followed from every atom to compare two networks


@dataclass
class StructureReport:
    formula: str
    bravais: str
    descriptors: dict[str, float]
    coordination: dict[str, list[int]]
    archimedean_matches: list[str]
    neighbors: list[tuple[str, float]] = field(default_factory=list)
    answer: Answer | None = None

    def as_text(self) -> str:
        lines = [f"Formula: {self.formula}", f"Bravais lattice: {self.bravais}"]
        lines += [f"{k}: {v:.3f}" for k, v in self.descriptors.items()]
        lines.append("Coordination (covalent-radius criterion): " + "; ".join(
            f"{el}: {sorted(set(z))}" for el, z in self.coordination.items()))
        if self.archimedean_matches:
            lines.append("Projected network consistent with Archimedean tiling(s): "
                         + ", ".join(self.archimedean_matches))
            for name in self.archimedean_matches:
                lines.append("  " + analyze_bands(ARCHIMEDEAN[name]).summary())
        else:
            lines.append("Projected network matches no Archimedean tiling")
        if self.neighbors:
            lines.append("Structurally closest known materials: " + ", ".join(
                f"{u} ({s:.2f})" for u, s in self.neighbors))
        return "\n".join(lines)


def _periodic_neighbors(cell2: np.ndarray, pos: np.ndarray, cutoff_fn) -> list[list[int]]:
    out = []
    for i, ri in enumerate(pos):
        nb = []
        for j, rj in enumerate(pos):
            for n1 in (-1, 0, 1):
                for n2 in (-1, 0, 1):
                    if i == j and n1 == 0 and n2 == 0:
                        continue
                    d = np.linalg.norm(rj + n1 * cell2[0] + n2 * cell2[1] - ri)
                    if cutoff_fn(i, j, d):
                        nb.append(j)
        out.append(nb)
    return out


def pair_distances(structure: Structure2D, reach: float = 2.0):
    """Pairs of atoms (i, j, n1, n2, d, limit) with d < reach * limit, distances in three
    dimensions: atom j sits in the cell n1 a1 + n2 a2 from atom i, and limit is the sum of the
    covalent radii of both. Every pair appears twice, once from each of its atoms."""
    a = structure.cell[:2]
    dual = np.linalg.pinv(a).T  # b_k . a_l = delta_kl: |n_k + b_k . r| <= d |b_k|
    pos = structure.positions
    radius = [COVALENT_RADII.get(el, 1.5) for el in structure.species]
    for i, ri in enumerate(pos):
        for j, rj in enumerate(pos):
            limit = radius[i] + radius[j]
            span = reach * limit * np.linalg.norm(dual, axis=1)
            shift = dual @ (rj - ri)
            images = [range(int(np.ceil(-s - w)), int(np.floor(w - s)) + 1)
                      for s, w in zip(shift, span)]
            for n1, n2 in product(*images):
                if i == j and n1 == 0 and n2 == 0:
                    continue
                d = float(np.linalg.norm(rj + n1 * a[0] + n2 * a[1] - ri))
                if d < reach * limit:
                    yield i, j, n1, n2, d, limit


def bond_network(structure: Structure2D,
                 tol: float = BOND_FACTOR) -> list[list[tuple[int, int, int]]]:
    """The atoms (j, n1, n2) bonded to every atom of the cell, d < tol (r_i + r_j)."""
    out: list[list[tuple[int, int, int]]] = [[] for _ in structure.sites]
    for i, j, n1, n2, _, _ in pair_distances(structure, tol):
        out[i].append((j, n1, n2))
    return out


def coordination(structure: Structure2D, tol: float = BOND_FACTOR) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for el, nb in zip(structure.species, bond_network(structure, tol)):
        out.setdefault(el, []).append(len(nb))
    return out


def network_shells(network: list[list[tuple[int, int, int]]], i: int,
                   shells: int = SHELLS) -> tuple[tuple[int, int], ...]:
    """Atoms one, two, ... bonds away from atom i of a periodic network, and the bonds among the
    atoms of each of these shells. Both numbers depend only on which atoms are bonded, not on
    distances, angles or the choice of cell."""
    level = {(i, 0, 0): 0}
    front, out = [(i, 0, 0)], []
    for shell in range(1, shells + 1):
        new = []
        for atom in front:
            for other in _bonded_to(network, atom):
                if other not in level:
                    level[other] = shell
                    new.append(other)
        among = sum(level.get(other) == shell for atom in new
                    for other in _bonded_to(network, atom))
        out.append((len(new), among // 2))
        front = new
    return tuple(out)


def _bonded_to(network, atom):
    j, m1, m2 = atom
    return [(k, m1 + n1, m2 + n2) for k, n1, n2 in network[j]]


@cache
def tiling_shells(name: str) -> tuple[tuple[int, int], ...]:
    """:func:`network_shells` of an Archimedean tiling, the same for all its vertices."""
    lattice = ARCHIMEDEAN[name]
    network: list[list[tuple[int, int, int]]] = [[] for _ in range(lattice.n_sites)]
    for b in lattice.bonds:
        network[b.i].append((b.j, *b.R))
        network[b.j].append((b.i, -b.R[0], -b.R[1]))
    return network_shells(network, 0)


def network_match(structure: Structure2D, tol: float = BOND_FACTOR) -> list[str]:
    """The tiling whose network the bonds of the structure form, in a list (empty if none).

    :func:`archimedean_match` compares distances projected on the plane, which shrink when a
    sheet buckles. This test follows the bonds in three dimensions instead: a buckled sheet
    keeps its tiling as long as no bond breaks and no other one forms. Two networks are compared
    through the :func:`network_shells` of all atoms, which differ for the eleven tilings (the
    numbers of atoms alone are the same for 4^4 and 3.4.6.4).
    """
    network = bond_network(structure, tol)
    found = {network_shells(network, i) for i in range(len(network))}
    return [name for name in ARCHIMEDEAN if found == {tiling_shells(name)}]


def archimedean_match(structure: Structure2D, tol: float = 0.03) -> list[str]:
    """Tilings consistent with the in-plane projection of the atomic network.

    Atoms are projected on the plane, coincident projections merged, and the
    nearest-neighbour graph compared with each tiling through the vertex degree
    and the scale-free site density n*d^2/area (supercell independent).
    """
    cell = structure.cell
    normal = np.cross(cell[0], cell[1])
    normal /= np.linalg.norm(normal)
    proj = structure.positions - np.outer(structure.positions @ normal, normal)
    pts: list[np.ndarray] = []
    for p in proj:
        if all(np.linalg.norm(p - q) > 0.1 for q in pts):
            pts.append(p)
    pts_arr = np.array(pts)
    dists = [np.linalg.norm(pj + n1 * cell[0] + n2 * cell[1] - pi)
             for i, pi in enumerate(pts_arr) for j, pj in enumerate(pts_arr)
             for n1 in (-1, 0, 1) for n2 in (-1, 0, 1) if not (i == j and n1 == 0 and n2 == 0)]
    dmin = min(dists)
    nbs = _periodic_neighbors(cell[:2], pts_arr, lambda i, j, d: d < dmin * (1 + tol))
    degrees = {len(nb) for nb in nbs}
    if len(degrees) != 1:
        return []
    z = degrees.pop()
    rho = len(pts_arr) * dmin**2 / structure.area
    return [name for name, lat in ARCHIMEDEAN.items()
            if int(lat.coordination()[0]) == z
            and abs(rho - lat.n_sites / lat.area) / (lat.n_sites / lat.area) < tol]


def describe_structure(structure: Structure2D, kb: KnowledgeBase | None = None,
                       k: int = 5) -> StructureReport:
    return StructureReport(
        formula=structure.formula,
        bravais=structure.bravais_lattice(),
        descriptors={"a (A)": structure.a, "b (A)": structure.b, "gamma (deg)": structure.gamma,
                     "atoms per cell": float(len(structure.sites)),
                     "thickness (A)": structure.thickness},
        coordination=coordination(structure),
        archimedean_matches=archimedean_match(structure),
        neighbors=kb.structural_neighbors(structure, k) if kb is not None else [],
    )


def analyze_structure(structure: Structure2D, pipeline: RAGPipeline,
                      question: str | None = None) -> StructureReport:
    """Descriptors + nearest known materials + LLM report (task ``analyze``)."""
    report = describe_structure(structure, pipeline.kb)
    extra = "<analysis>\n" + report.as_text() + "\n</analysis>"
    neighbor_formulas = " ".join(pipeline.kb.get(u).formula for u, _ in report.neighbors[:3])
    query = (f"{structure.formula} {' '.join(structure.elements)} {report.bravais} "
             f"{' '.join(ARCHIMEDEAN[m].alias for m in report.archimedean_matches)} "
             f"{neighbor_formulas}")
    q = question or f"Analyse this new 2D material ({structure.formula})."
    report.answer = pipeline.ask(q, task="analyze", extra=extra, retrieval_query=query)
    return report
