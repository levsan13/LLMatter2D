"""Quantum ESPRESSO workflow for the DFT validation of the Archimedean candidates.

    python experiments/dft/qe.py setup --pseudo-dir DIR [--pseudo-dir-fr DIR] [--top 12]
    bash experiments/dft/run.sh [JOB ...]          # pw.x, ph.x, bands.x, q2r.x, matdyn.x
    python experiments/dft/qe.py restart JOB       # continue an unfinished relaxation
    python experiments/dft/qe.py steps OUT ...     # bond network along a relaxation
    python experiments/dft/qe.py analyze

setup
    Writes experiments/dft/runs/<job>/ for
    * the top-ranked candidates of Table III, absent from the knowledge base (same ranking as
      experiments/scripts/table_candidates.py),
    * five benchmarks with known answers (graphene, silicene, germanene, stanene, hBN),
    * the elemental references for the energetics (diamond C, Si, Ge, alpha-Sn, N2,
      alpha-B12 from Materials Project mp-160).
    2D jobs get two relaxations (vc-relax of the in-plane cell, cell_dofree='2Dxy'): one from
    the planar first-guess geometry and one with alternating +/-0.25 A displacements out of
    the plane, so that buckled minima are found when the planar structure is a saddle point.
post JOB
    Called by run.sh after the relaxations: keeps the lower-energy relaxed structure and
    writes scf, bands (nscf + bands.x), phonons (ph.x on a q mesh, q2r.x, matdyn.x along the
    band path) and, for Si, Ge and Sn with fully relativistic pseudopotentials, spin-orbit
    scf and bands. A structure that lost its tiling (see tiling_kept) stops here.
restart JOB
    Writes the input of every relaxation of the job that stopped before convergence again, from
    its last geometry; run.sh then continues it.
steps OUT ...
    Prints the energy, the cell and the bonds of every step of vc-relax outputs, to see whether
    and when a sheet loses its tiling.
analyze
    Reads the outputs and writes experiments/results/dft_summary.json and
    experiments/tables/dft.{md,tex}: relaxed lattice constant and buckling, whether the tiling
    survives the relaxation, energy above the elemental reference, lowest phonon frequency,
    band gap with and without spin-orbit coupling, flat bands near the Fermi level.

Settings: PBE (from the pseudopotentials; SSSP efficiency recommended), 60/480 Ry cutoffs
(90/360 Ry for fully relativistic norm-conserving pseudopotentials), Marzari-Vanderbilt
smearing of 0.01 Ry, k spacing 0.15 1/A, 20 A of vacuum. Check the convergence of the
cutoffs and k mesh on one job before production.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
EXPERIMENTS = HERE.parent
RUNS = HERE / "runs"
REFERENCES = HERE / "references"

RY_TO_EV = 13.605693122994
BOHR_TO_A = 0.529177210903

ELEMENTS = ["B", "C", "N", "Si", "Ge", "Sn"]
MASS = {"B": 10.811, "C": 12.011, "N": 14.007, "Si": 28.086, "Ge": 72.630, "Sn": 118.71}
SOC_ELEMENTS = {"Si", "Ge", "Sn"}
VACUUM = 20.0      # A
KSPACING = 0.15    # 1/A (2 pi included): n_i = ceil(|b_i| / KSPACING)
BUCKLE = 0.25      # A, out-of-plane displacement of the buckled starting geometry
ECUT = (60.0, 480.0)
ECUT_FR = (90.0, 360.0)
DEGAUSS = 0.01     # Ry
FLAT_WIDTH = 0.10  # eV: bands narrower than this along the path count as flat
GAP_TOL = 0.01     # eV: band overlap below this is a touching point (zero gap), not a metal
ACCEPT_UNCONVERGED = 0.1  # eV/cell: see relaxed_choice
IMAG_TOL = -20.0   # cm^-1: lowest phonon frequency still counted as dynamically stable

BENCHMARKS = [("graphene", ["C"]), ("silicene", ["Si"]), ("germanene", ["Ge"]),
              ("stanene", ["Sn"]), ("hBN", ["B", "N"])]
DIAMOND_A = {"C": 3.57, "Si": 5.47, "Ge": 5.76, "Sn": 6.65}  # first guesses, relaxed by vc-relax


# --------------------------------------------------------------------------- structures

@dataclass
class Struct:
    cell: np.ndarray        # (3, 3) rows a1, a2, a3 in A
    species: list[str]
    pos: np.ndarray         # (n, 3) Cartesian A

    @property
    def nat(self) -> int:
        return len(self.species)


def from_structure2d(s) -> Struct:
    return Struct(np.asarray(s.cell, float), [x.species for x in s.sites],
                  np.asarray(s.positions, float))


def buckled(st: Struct, delta: float = BUCKLE) -> Struct:
    """Alternating +/-delta out-of-plane displacements (site order), breaking mirror symmetry."""
    pos = st.pos.copy()
    pos[:, 2] += [delta if k % 2 == 0 else -delta for k in range(st.nat)]
    return Struct(st.cell.copy(), list(st.species), pos)


def diamond(el: str) -> Struct:
    a = DIAMOND_A[el]
    cell = a / 2 * np.array([[0.0, 1.0, 1.0], [1.0, 0.0, 1.0], [1.0, 1.0, 0.0]])
    return Struct(cell, [el, el], np.array([[0.0, 0.0, 0.0], [a / 4, a / 4, a / 4]]))


def nitrogen_molecule(box: float = 12.0) -> Struct:
    c = box / 2
    return Struct(np.eye(3) * box, ["N", "N"], np.array([[c, c, c - 0.55], [c, c, c + 0.55]]))


def read_vasp(path: Path) -> Struct:
    lines = path.read_text(encoding="utf-8").splitlines()
    scale = float(lines[1])
    cell = np.array([[float(x) for x in lines[i].split()[:3]] for i in (2, 3, 4)]) * scale
    names, counts = lines[5].split(), [int(x) for x in lines[6].split()]
    species = [n for n, c in zip(names, counts) for _ in range(c)]
    coords = np.array([[float(x) for x in lines[8 + k].split()[:3]] for k in range(len(species))])
    pos = coords * scale if lines[7].strip().lower()[0] in "ck" else coords @ cell
    return Struct(cell, species, pos)


def ranked_candidates(top: int):
    from llmatter2d.predict import enumerate_candidates, score_candidates
    from llmatter2d.rag import KnowledgeBase

    cands = score_candidates(enumerate_candidates(ELEMENTS), kb=KnowledgeBase.from_seed())
    return [c for c in cands if c.known_as is None][:top]


def jobs_2d(top: int) -> list[dict]:
    from llmatter2d.elements import bond_length
    from llmatter2d.lattices.archimedean import archimedean_lattice

    jobs = []
    for rank, c in enumerate(ranked_candidates(top), 1):
        jobs.append({"name": f"{c.formula}_{c.lattice.alias}", "kind": "candidate", "rank": rank,
                     "tiling": c.lattice.name, "structure": from_structure2d(c.structure)})
    honeycomb = archimedean_lattice("6^3")
    for name, species in BENCHMARKS:
        d = bond_length(species[0], species[-1])
        sp = species if len(species) == 2 else species * 2
        jobs.append({"name": name, "kind": "benchmark", "tiling": "6^3",
                     "structure": from_structure2d(honeycomb.to_structure(sp, d, vacuum=VACUUM))})
    return jobs


def reference_jobs() -> list[dict]:
    refs = [{"name": f"ref_{el}_diamond", "element": el, "structure": diamond(el),
             "periodic": (True, True, True)} for el in ("C", "Si", "Ge", "Sn")]
    refs.append({"name": "ref_N2", "element": "N", "structure": nitrogen_molecule(),
                 "periodic": (False, False, False)})
    refs.append({"name": "ref_B_alpha", "element": "B",
                 "structure": read_vasp(REFERENCES / "B_alpha_mp-160.vasp"),
                 "periodic": (True, True, True)})
    return refs


# --------------------------------------------------------------------------- QE input

def reciprocal(cell: np.ndarray) -> np.ndarray:
    return 2 * np.pi * np.linalg.inv(cell).T


def is_hexagonal(cell: np.ndarray, tol: float = 1e-3) -> bool:
    a1, a2 = cell[0], cell[1]
    n1, n2 = np.linalg.norm(a1), np.linalg.norm(a2)
    return abs(n1 - n2) < tol * n1 and abs(abs(a1 @ a2) / (n1 * n2) - 0.5) < tol


def kgrid(cell: np.ndarray, periodic=(True, True, False), spacing: float = KSPACING) -> list[int]:
    """Monkhorst-Pack mesh with at most `spacing` between k points.

    On hexagonal cells the in-plane divisions are rounded up to a multiple of 3, so that the
    mesh contains K. Without K a Dirac semimetal (silicene, stanene) has almost no states at
    the Fermi level, and the Fermi-energy shift that ph.x computes at Gamma diverges, giving
    spurious imaginary frequencies of thousands of cm^-1 for the fully symmetric mode.
    """
    b = reciprocal(cell)
    k = [max(1, math.ceil(np.linalg.norm(b[i]) / spacing)) if periodic[i] else 1
         for i in range(3)]
    if periodic[0] and periodic[1] and is_hexagonal(cell):
        k[0] = k[1] = 3 * math.ceil(max(k[0], k[1]) / 3)
    return k


def kpath(cell: np.ndarray, npts: int = 160) -> list[tuple[str, tuple[float, float, float], int]]:
    """High-symmetry path in crystal coordinates (same paths as the tight-binding figure)."""
    b1, b2 = reciprocal(cell)[:2]
    cos = np.dot(b1, b2) / (np.linalg.norm(b1) * np.linalg.norm(b2))
    hexagonal = (np.isclose(np.linalg.norm(b1), np.linalg.norm(b2), rtol=2e-3)
                 and np.isclose(abs(cos), 0.5, atol=2e-3))
    if hexagonal:
        K = (1 / 3, 1 / 3) if cos > 0 else (2 / 3, 1 / 3)
        pts = [("G", (0.0, 0.0)), ("M", (0.5, 0.0)), ("K", K), ("G", (0.0, 0.0))]
    else:
        pts = [("G", (0.0, 0.0)), ("X", (0.5, 0.0)), ("M", (0.5, 0.5)), ("Y", (0.0, 0.5)),
               ("G", (0.0, 0.0))]
    cart = [f[0] * b1 + f[1] * b2 for _, f in pts]
    seg = [np.linalg.norm(cart[i + 1] - cart[i]) for i in range(len(pts) - 1)]
    out = []
    for i, (label, f) in enumerate(pts):
        n = max(2, round(npts * seg[i] / sum(seg))) if i < len(seg) else 1
        out.append((label, (float(f[0]), float(f[1]), 0.0), n))
    return out


def _fmt(v) -> str:
    if isinstance(v, bool):
        return ".true." if v else ".false."
    if isinstance(v, str):
        return f"'{v}'"
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


def namelist(name: str, values: dict) -> str:
    return "\n".join([f"&{name}"] + [f"  {k} = {_fmt(v)}" for k, v in values.items()] + ["/"])


def find_pseudo(directory: Path, element: str, override: dict[str, str] | None = None) -> str:
    if override and element in override:
        return override[element]
    # Si.upf, si_pbe_v1.uspp.F.UPF, Si-sp.upf ... but not S.upf or Sb.upf for Si
    pat = re.compile(rf"^{element.lower()}([._-].*)?\.upf$")
    hits = sorted(p.name for p in directory.iterdir() if pat.match(p.name.lower()))
    if len(hits) != 1:
        raise SystemExit(f"{'no' if not hits else 'several'} pseudopotential(s) for {element} in "
                         f"{directory}: {hits}; choose one with --pseudo {element}=FILE")
    return hits[0]


def z_valence(path: Path) -> float:
    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'z_valence\s*=\s*"\s*([-+0-9.EeDd]+)', text) or \
        re.search(r"([-+0-9.EeDd]+)\s+Z valence", text)
    if not m:
        raise SystemExit(f"cannot read z_valence from {path}")
    return float(m.group(1).replace("D", "E").replace("d", "e"))


def _good_fft(n: int) -> bool:
    for p in (2, 3, 5):
        while n % p == 0:
            n //= p
    return n == 1


def fft_dims(cell: np.ndarray, ecut_ry: float, multiple: int = 12) -> list[int]:
    """FFT dimensions for a cutoff (as pw.x estimates them: 2 sqrt(ecut) |a| / 2pi + 1, in
    bohr), rounded up to a multiple of `multiple` with prime factors 2, 3 and 5 only. Relaxed
    cells keep symmetry operations with fractional translations (1/2 in the kagome cells,
    2/3 in buckled germanene); with dimensions not divisible by their denominators, ph.x
    stops with "FFT grid incompatible with symmetry" or "scale_sym_ops: incompatible FFT
    grid". Multiples of 12 cover halves, thirds and quarters."""
    dims = []
    for v in np.asarray(cell, float):
        n = 2 * int(math.sqrt(ecut_ry) * np.linalg.norm(v) / BOHR_TO_A / (2 * math.pi)) + 3
        while n % multiple or not _good_fft(n):
            n += 1
        dims.append(n)
    return dims


def pw_input(calc: str, st: Struct, pseudo: dict, *, prefix: str = "pw", periodic=(True, True, False),
             kpts: list[int] | None = None, path=None, nbnd: int | None = None, soc: bool = False,
             cell_dofree: str | None = None, fixed_fft: bool = False,
             nosym: bool = False) -> str:
    ecutwfc, ecutrho = ECUT_FR if soc else ECUT
    control = {"calculation": calc, "prefix": prefix, "outdir": "./tmp",
               "pseudo_dir": pseudo["dir"], "tprnfor": True, "tstress": True}
    if calc in ("relax", "vc-relax"):
        control.update({"forc_conv_thr": 1e-4, "etot_conv_thr": 1e-6, "nstep": 200})
    if calc == "bands":  # wavefunctions in memory: bands.x (lsym=False) reads only eigenvalues
        control.update({"verbosity": "high", "disk_io": "low"})
    system = {"ibrav": 0, "nat": st.nat, "ntyp": len(dict.fromkeys(st.species)),
              "ecutwfc": ecutwfc, "ecutrho": ecutrho,
              "occupations": "smearing", "smearing": "mv", "degauss": DEGAUSS}
    if nbnd:
        system["nbnd"] = nbnd
    if soc:
        system.update({"noncolin": True, "lspinorb": True})
    if nosym:
        system["nosym"] = True
    if fixed_fft:  # same even grids in scf, bands and ph.x (see fft_dims)
        system.update(dict(zip(("nr1", "nr2", "nr3"), fft_dims(st.cell, ecutrho))))
        if ecutrho > 4 * ecutwfc:
            system.update(dict(zip(("nr1s", "nr2s", "nr3s"), fft_dims(st.cell, 4 * ecutwfc))))
    parts = [namelist("CONTROL", control), namelist("SYSTEM", system),
             namelist("ELECTRONS", {"conv_thr": 1e-10, "mixing_beta": 0.3})]
    if calc in ("relax", "vc-relax"):
        parts.append(namelist("IONS", {"ion_dynamics": "bfgs"}))
    if calc == "vc-relax":
        parts.append(namelist("CELL", {"cell_dynamics": "bfgs", "press_conv_thr": 0.1,
                                       "cell_dofree": cell_dofree or "all"}))
    lines = ["\n".join(parts), "ATOMIC_SPECIES"]
    for el in dict.fromkeys(st.species):
        lines.append(f"  {el} {MASS[el]:.4f} {pseudo['files'][el]}")
    return "\n".join(lines) + "\n" + geometry_cards(st, periodic, kpts, path)


def geometry_cards(st: Struct, periodic=(True, True, False), kpts: list[int] | None = None,
                   path=None) -> str:
    """Cell, positions and k points: the end of a pw.x input."""
    lines = ["CELL_PARAMETERS angstrom"]
    lines += ["  " + "  ".join(f"{x:.10f}" for x in v) for v in st.cell]
    lines.append("ATOMIC_POSITIONS angstrom")
    lines += [f"  {s} " + "  ".join(f"{x:.10f}" for x in p) for s, p in zip(st.species, st.pos)]
    if path is not None:
        lines.append("K_POINTS crystal_b")
        lines.append(f"  {len(path)}")
        lines += [f"  {f[0]:.8f} {f[1]:.8f} {f[2]:.8f} {n}  ! {label}" for label, f, n in path]
    elif not any(periodic):
        lines.append("K_POINTS gamma")
    else:
        k = kpts or kgrid(st.cell, periodic)
        lines += ["K_POINTS automatic", f"  {k[0]} {k[1]} {k[2]} 0 0 0"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- QE output

def parse_pw(text: str, input_cell: np.ndarray | None = None) -> dict:
    out: dict = {"job_done": "JOB DONE" in text, "bfgs_converged": "bfgs converged" in text,
                 # pw.x prints JOB DONE even after an SCF cycle that did not converge
                 "scf_failed": "convergence NOT achieved" in text}
    energies = re.findall(r"^!\s+total energy\s+=\s+([-0-9.]+)\s+Ry", text, re.M)
    out["energy_eV"] = float(energies[-1]) * RY_TO_EV if energies else None
    fermi = re.findall(r"the Fermi energy is\s+([-0-9.]+)\s+ev", text)
    out["fermi_eV"] = float(fermi[-1]) if fermi else None
    block = re.search(r"Begin final coordinates(.*?)End final coordinates", text, re.S)
    if block:
        out["cell"], out["species"], out["pos"] = _final_coordinates(block.group(1), input_cell)
    elif "ATOMIC_POSITIONS" in text:
        # relaxation stopped before convergence: the geometry of its last BFGS step
        at = text.rindex("ATOMIC_POSITIONS")
        cp = text.rfind("CELL_PARAMETERS", 0, at)
        start = cp if cp >= 0 and "ATOMIC_POSITIONS" not in text[cp:at] else at
        out["cell"], out["species"], out["pos"] = _final_coordinates(text[start:], input_cell)
        out["last_step_geometry"] = True
    return out


def _final_coordinates(block: str, input_cell):
    cell = None if input_cell is None else np.asarray(input_cell, float)
    m = re.search(r"CELL_PARAMETERS\s*\(?\s*(\w+)\s*=?\s*([-0-9.]*)\s*\)?\s*\n"
                  r"((?:\s*[-0-9.Ee+]+\s+[-0-9.Ee+]+\s+[-0-9.Ee+]+\s*\n){3})", block)
    if m:
        unit, alat = m.group(1).lower(), m.group(2)
        cell = np.array([[float(x) for x in ln.split()] for ln in m.group(3).strip().splitlines()])
        if unit == "bohr":
            cell *= BOHR_TO_A
        elif unit == "alat":
            cell *= float(alat) * BOHR_TO_A
    m = re.search(r"ATOMIC_POSITIONS\s*\(?\s*(\w+)\s*\)?\s*\n((?:\s*[A-Z][a-z]?\s+[-0-9.Ee+]+\s+"
                  r"[-0-9.Ee+]+\s+[-0-9.Ee+]+.*\n?)+)", block)
    species, coords = [], []
    for ln in m.group(2).strip().splitlines():
        f = ln.split()
        species.append(f[0])
        coords.append([float(x) for x in f[1:4]])
    coords, unit = np.array(coords), m.group(1).lower()
    if unit == "crystal":
        coords = coords @ cell
    elif unit == "bohr":
        coords = coords * BOHR_TO_A
    return cell, species, coords


def relax_steps(text: str) -> list[tuple[float | None, Struct]]:
    """Energy (eV) and geometry of every step of a vc-relax output after the first guess.

    pw.x prints a geometry before computing its energy, so the last geometry of a run that was
    stopped has none."""
    starts = [m.start() for m in re.finditer(r"^CELL_PARAMETERS", text, re.M)]
    steps = []
    for start, end in zip(starts, [*starts[1:], len(text)]):
        cell, species, pos = _final_coordinates(text[start:end], None)
        steps.append((parse_pw(text[start:end])["energy_eV"], Struct(cell, species, pos)))
    return steps


def read_matdyn_gp(path: Path) -> np.ndarray:
    """matdyn.freq.gp: path coordinate followed by the frequencies (cm^-1) of every mode."""
    return np.loadtxt(path, ndmin=2)


def _nonempty(path: Path) -> bool:
    """True if the file exists and has content (a step killed by a full disk leaves 0-byte files)."""
    return path.exists() and path.stat().st_size > 0


def read_bands_gnu(path: Path) -> np.ndarray:
    """bands.x *.gnu file -> array (nbands, nk) of energies in eV."""
    blocks, cur = [], []
    for ln in path.read_text().splitlines():
        if ln.strip():
            cur.append(float(ln.split()[1]))
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return np.array(blocks)


# --------------------------------------------------------------------------- setup / post

def _pseudos(directory: str, elements, override) -> dict:
    d = Path(directory).expanduser().resolve()
    files = {el: find_pseudo(d, el, override) for el in elements}
    return {"dir": str(d), "files": files,
            "zval": {el: z_valence(d / f) for el, f in files.items()}}


def setup(pseudo_dir: str, pseudo_dir_fr: str | None, top: int, override: dict,
          runs: Path = RUNS) -> list[Path]:
    pseudo = _pseudos(pseudo_dir, ELEMENTS, override)
    written = []
    for job in jobs_2d(top):
        d = runs / job["name"]
        d.mkdir(parents=True, exist_ok=True)
        st = job["structure"]
        for tag, s in (("planar", st), ("buckled", buckled(st))):
            # with an odd number of atoms the +/- displacements leave a few symmetry
            # operations that the distorting cell breaks mid-relaxation ("checkallsym:
            # not orthogonal operation", Ge and Sn kagome): relax without symmetry
            nosym = tag == "buckled" and st.nat % 2 == 1
            (d / f"relax_{tag}.in").write_text(
                pw_input("vc-relax", s, pseudo, prefix=tag, cell_dofree="2Dxy", nosym=nosym),
                encoding="utf-8")
        meta = {k: v for k, v in job.items() if k != "structure"}
        meta.update({"pseudo": pseudo, "pseudo_dir_fr": pseudo_dir_fr, "species": st.species,
                     "nelec": sum(pseudo["zval"][el] for el in st.species)})
        (d / "job.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        written.append(d)
    for ref in reference_jobs():
        d = runs / ref["name"]
        d.mkdir(parents=True, exist_ok=True)
        periodic = ref["periodic"]
        calc = "vc-relax" if all(periodic) else "relax"
        (d / "relax.in").write_text(pw_input(calc, ref["structure"], pseudo, prefix="ref",
                                             periodic=periodic), encoding="utf-8")
        (d / "job.json").write_text(json.dumps({"name": ref["name"], "kind": "reference",
                                                "element": ref["element"],
                                                "species": ref["structure"].species},
                                               indent=1), encoding="utf-8")
        written.append(d)
    return written


def _converged(res: dict) -> bool:
    return (res["job_done"] and res["bfgs_converged"] and not res["scf_failed"]
            and not res.get("last_step_geometry"))


def restart(d: Path) -> list[str]:
    """Continue the relaxations of a 2D job that stopped before convergence.

    Each input is written again with the last geometry of its output and a k mesh for that
    cell; its other settings stay, also those changed by hand. The files of the interrupted run
    are kept as relax_<tag>.<n>.in and relax_<tag>.<n>.out."""
    if (d / "scf.in").exists():
        raise SystemExit(f"{d.name}: remove the scf, phonon and band files of the former "
                         "geometry before restarting its relaxation")
    written = []
    for tag in ("planar", "buckled"):
        inp, out = d / f"relax_{tag}.in", d / f"relax_{tag}.out"
        if not out.exists():
            continue
        res = parse_pw(out.read_text(encoding="utf-8", errors="replace"))
        if _converged(res) or "pos" not in res:
            continue
        head = inp.read_text(encoding="utf-8").split("CELL_PARAMETERS")[0]
        n = 1
        while (d / f"relax_{tag}.{n}.out").exists():
            n += 1
        inp.rename(d / f"relax_{tag}.{n}.in")
        out.rename(d / f"relax_{tag}.{n}.out")
        inp.write_text(head + geometry_cards(Struct(res["cell"], res["species"], res["pos"])),
                       encoding="utf-8")
        written.append(inp.name)
    return written


def relaxed_choice(d: Path) -> tuple[str, Struct, dict]:
    """The lower-energy relaxation of a 2D job.

    Converged relaxations count. A relaxation stopped before convergence counts as well when
    it is already more than ACCEPT_UNCONVERGED eV per cell below every converged one and has
    lost the tiling: a small out-of-plane displacement then went downhill into another
    structure, so the converged (planar) one is a saddle point and the candidate fails
    whatever the end point of the reconstruction is. The returned tag says so."""
    meta_path = d / "job.json"
    tiling = json.loads(meta_path.read_text(encoding="utf-8")).get("tiling") \
        if meta_path.exists() else None
    results, partial = {}, {}
    for tag in ("planar", "buckled"):
        out = d / f"relax_{tag}.out"
        if not out.exists():
            continue
        res = parse_pw(out.read_text(encoding="utf-8", errors="replace"))
        if res["energy_eV"] is None or "pos" not in res:
            continue
        if _converged(res):
            results[tag] = res
        else:
            partial[tag] = res
    if not results:
        raise SystemExit(f"{d.name}: no completed relaxation")
    best = min(r["energy_eV"] for r in results.values())
    unconverged = set()
    for tag, res in partial.items():
        if res["energy_eV"] >= best - ACCEPT_UNCONVERGED:
            continue
        lost = tiling and tiling_kept(Struct(res["cell"], res["species"], res["pos"]),
                                      tiling) == "no"
        if not lost:
            # a stopped or failed relaxation already well below the converged one, with the
            # tiling kept: the converged structure is not the minimum, so phonons on it would
            # be wrong (stanene on Apolo). Finish this relaxation first.
            why = "SCF did not converge" if res["scf_failed"] else "not converged"
            raise SystemExit(
                f"{d.name}: relax_{tag} ({why}) is {best - res['energy_eV']:.2f} eV per cell "
                f"below the converged relaxation and keeps the tiling; continue it with "
                f"'qe.py restart' and run.sh (e.g. with a lower mixing_beta) before post")
        results[tag] = res
        unconverged.add(tag)
    tag = min(results, key=lambda t: results[t]["energy_eV"])
    r = results[tag]
    label = f"{tag} (stopped before convergence)" if tag in unconverged else tag
    return label, Struct(r["cell"], r["species"], r["pos"]), {
        t: v["energy_eV"] for t, v in results.items()}


def post(d: Path) -> list[str]:
    meta = json.loads((d / "job.json").read_text(encoding="utf-8"))
    tag, st, energies = relaxed_choice(d)
    meta.update({"relaxed_from": tag, "relax_energies_eV": energies})
    meta.pop("skipped", None)  # from an earlier geometry
    if meta.get("tiling") and tiling_kept(st, meta["tiling"]) == "no":
        # the candidate fails already (bonds broken, molecules formed): no phonons or bands;
        # run.sh skips the steps whose inputs do not exist
        meta["skipped"] = "tiling lost in the relaxation: no phonons, bands or SOC"
        (d / "job.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        return []
    pseudo = meta["pseudo"]
    nelec = meta["nelec"]
    nbnd = int(nelec / 2) + 2 * st.nat + 8
    path = kpath(st.cell)
    kq = kgrid(st.cell)
    nq = [max(2, math.ceil(n / 3)) for n in kq[:2]] + [1]
    files = {
        "scf.in": pw_input("scf", st, pseudo, prefix="pw", fixed_fft=True),
        "bands.in": pw_input("bands", st, pseudo, prefix="pw", path=path, nbnd=nbnd,
                             fixed_fft=True),
        "bands_pp.in": namelist("BANDS", {"prefix": "pw", "outdir": "./tmp",
                                          "filband": "bands.dat", "lsym": False}) + "\n",
        "ph.in": "phonons\n" + namelist("INPUTPH", {
            "prefix": "pw", "outdir": "./tmp", "fildyn": "dyn", "tr2_ph": 1e-16,
            "ldisp": True, "nq1": nq[0], "nq2": nq[1], "nq3": 1}) + "\n",
        "q2r.in": namelist("INPUT", {"fildyn": "dyn", "zasr": "crystal",
                                     "flfrc": "fc"}) + "\n",
        "matdyn.in": namelist("INPUT", {"asr": "crystal", "flfrc": "fc",
                                        "flfrq": "matdyn.freq", "q_in_band_form": True,
                                        "q_in_cryst_coord": True}) + "\n"
        + f"{len(path)}\n" + "".join(f"{f[0]:.8f} {f[1]:.8f} {f[2]:.8f} {n}\n"
                                     for _, f, n in path),
    }
    fr_dir = meta.get("pseudo_dir_fr")
    if fr_dir and set(st.species) & SOC_ELEMENTS:
        fr = _pseudos(fr_dir, sorted(set(st.species)), None)
        nelec_fr = sum(fr["zval"][el] for el in st.species)
        files["scf_soc.in"] = pw_input("scf", st, fr, prefix="soc", soc=True, fixed_fft=True)
        files["bands_soc.in"] = pw_input("bands", st, fr, prefix="soc", path=path, soc=True,
                                         nbnd=int(nelec_fr) + 4 * st.nat + 16, fixed_fft=True)
        files["bands_soc_pp.in"] = namelist("BANDS", {"prefix": "soc", "outdir": "./tmp",
                                                      "filband": "bands_soc.dat", "lsym": False}) + "\n"
        meta["nelec_soc"] = nelec_fr
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    meta.update({"relaxed_from": tag, "relax_energies_eV": energies, "path": path,
                 "q_mesh": nq, "k_mesh": kq})
    (d / "job.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return sorted(files)


# --------------------------------------------------------------------------- analysis

def band_summary(bands: np.ndarray, fermi: float, nocc: float, path, flat_window=3.0) -> dict:
    """Gap from the occupied band count (metal if the filling is fractional or the bands
    overlap by more than GAP_TOL; a touching point such as a Dirac cone gives a zero gap),
    and flat bands within +/-flat_window eV of the Fermi level."""
    out: dict = {}
    n = int(round(nocc))
    if abs(nocc - n) > 1e-6 or n <= 0 or n >= len(bands):
        out["metal"], out["gap_eV"] = True, 0.0
    else:
        vb, cb = bands[n - 1], bands[n]
        gap = float(cb.min() - vb.max())
        out["metal"] = gap < -GAP_TOL
        out["gap_eV"] = max(gap, 0.0)
        out["direct_gap_eV"] = float((cb - vb).min())
    width = bands.max(axis=1) - bands.min(axis=1)
    centre = bands.mean(axis=1) - fermi
    out["flat_bands_eV"] = [round(float(c), 3) for w, c in zip(width, centre)
                            if w < FLAT_WIDTH and abs(c) < flat_window]
    return out


def _structure2d(st: Struct):
    from llmatter2d.schema import Site, Structure2D

    return Structure2D(lattice=st.cell.tolist(),
                       sites=[Site(species=s, position=tuple(map(float, p)))
                              for s, p in zip(st.species, st.pos)])


def tiling_kept(st: Struct, tiling: str) -> str:
    """"yes" while the bonds form the network of the tiling, whatever the buckling.

    Atoms are bonded below 1.2 times the sum of their covalent radii, measured in three
    dimensions. The first version of this test compared distances projected on the plane, which
    shrink when a sheet buckles: it called the kagome sheet of Ge lost while every atom still had
    its four neighbors at 2.70-2.71 A."""
    from llmatter2d.analysis import network_match

    return "yes" if tiling in network_match(_structure2d(st)) else "no"


def bonding(st: Struct) -> dict:
    """What tiling_kept looks at: the tiling whose network the bonds form (None for another
    network), the neighbors of every atom, the shortest and the longest bond, and the shortest
    distance between atoms that are not bonded."""
    from llmatter2d.analysis import BOND_FACTOR, bond_network, network_match, pair_distances

    s2d = _structure2d(st)
    pairs = [(d, d < BOND_FACTOR * limit) for *_, d, limit in pair_distances(s2d)]
    bonds = [d for d, bonded in pairs if bonded]
    rest = [d for d, bonded in pairs if not bonded]
    return {"network": next(iter(network_match(s2d)), None),
            "neighbors": [len(nb) for nb in bond_network(s2d)],
            "bonds_A": [round(min(bonds), 3), round(max(bonds), 3)] if bonds else None,
            "next_distance_A": round(min(rest), 3) if rest else None}


def print_steps(out: Path) -> None:
    """One line per step: energy relative to the converged flat sheet (or to the first step if
    there is none), cell, buckling, bonds and network."""
    steps = relax_steps(out.read_text(encoding="utf-8", errors="replace"))
    zero = next((e for e, _ in steps if e is not None), None)
    planar = out.parent / "relax_planar.out"
    if planar.exists():
        res = parse_pw(planar.read_text(encoding="utf-8", errors="replace"))
        zero = res["energy_eV"] if _converged(res) else zero
    print(f"{out.parent.name}/{out.name}: {len(steps)} steps")
    for n, (energy, st) in enumerate(steps, 1):
        (a, b), info = np.linalg.norm(st.cell[:2], axis=1), bonding(st)
        gamma = math.degrees(math.acos(st.cell[0] @ st.cell[1] / (a * b)))
        dE = "      -" if energy is None else f"{energy - zero:7.3f}"
        bonds = "-".join(f"{d:.3f}" for d in info["bonds_A"] or [])
        print(f"{n:4d} {dE} eV  a {a:.3f} b {b:.3f} A  gamma {gamma:5.1f}  "
              f"dz {np.ptp(st.pos[:, 2]):.3f} A  bonds {bonds} A, next {info['next_distance_A']} A  "
              f"neighbors {info['neighbors']}  {info['network'] or 'another network'}")


def analyze_job(d: Path, refs: dict[str, float]) -> dict:
    meta = json.loads((d / "job.json").read_text(encoding="utf-8"))
    row = {"name": meta["name"], "kind": meta["kind"], "tiling": meta.get("tiling"),
           "rank": meta.get("rank")}
    try:
        tag, st, energies = relaxed_choice(d)
    except SystemExit as reason:
        print(reason, file=sys.stderr)
        row["status"] = "relaxation missing"
        return row
    cell = st.cell
    row.update({"status": "relaxed", "relaxed_from": tag,
                "a_A": round(float(np.linalg.norm(cell[0])), 4),
                "b_A": round(float(np.linalg.norm(cell[1])), 4),
                "buckling_A": round(float(np.ptp(st.pos[:, 2])), 3),
                "tiling_kept": tiling_kept(st, meta["tiling"]) if meta.get("tiling") else None,
                **bonding(st)})
    if meta.get("skipped"):
        row["skipped"] = meta["skipped"]
    e_atom = min(energies.values()) / st.nat
    els = set(st.species)
    if len(els) == 1 and next(iter(els)) in refs:
        row["dE_ref_meV"] = round(1000 * (e_atom - refs[next(iter(els))]), 1)
    elif els <= set(refs):
        row["dH_f_meV"] = round(1000 * (e_atom - sum(refs[s] for s in st.species) / st.nat), 1)
    gp = d / "matdyn.freq.gp"
    if _nonempty(gp):
        freqs = read_matdyn_gp(gp)[:, 1:]
        row["min_freq_cm"] = round(float(freqs.min()), 1)
        row["dyn_stable"] = bool(freqs.min() > IMAG_TOL)
    scf = d / "scf.out"
    gnu = d / "bands.dat.gnu"
    if scf.exists() and _nonempty(gnu):
        fermi = parse_pw(scf.read_text(encoding="utf-8", errors="replace"))["fermi_eV"]
        row.update(band_summary(read_bands_gnu(gnu), fermi, meta["nelec"] / 2, meta.get("path")))
    scf_soc, gnu_soc = d / "scf_soc.out", d / "bands_soc.dat.gnu"
    if scf_soc.exists() and _nonempty(gnu_soc) and "nelec_soc" in meta:
        fermi = parse_pw(scf_soc.read_text(encoding="utf-8", errors="replace"))["fermi_eV"]
        soc = band_summary(read_bands_gnu(gnu_soc), fermi, meta["nelec_soc"], meta.get("path"))
        row["gap_soc_eV"] = soc["gap_eV"]
        row["metal_soc"] = soc["metal"]
    return row


def reference_energies(runs: Path) -> dict[str, float]:
    """Lowest energy per atom of every element among the references (and graphene for C)."""
    best: dict[str, float] = {}
    for d in sorted(runs.iterdir()):
        meta_path = d / "job.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta["kind"] == "reference":
            out = d / "relax.out"
            if not out.exists():
                continue
            res = parse_pw(out.read_text(encoding="utf-8", errors="replace"))
            if not res["job_done"] or res["energy_eV"] is None:
                continue
            el, e = meta["element"], res["energy_eV"] / len(meta["species"])
        elif meta["name"] == "graphene":
            try:
                _, st, energies = relaxed_choice(d)
            except SystemExit:
                continue
            el, e = "C", min(energies.values()) / st.nat
        else:
            continue
        best[el] = min(e, best.get(el, math.inf))
    return best


def _cell(v, fmt="{:.2f}"):
    if v is None:
        return "-"
    text = fmt.format(v)
    return text[1:] if text.startswith("-") and float(text) == 0 else text  # no "-0"


def _soc_meV(r: dict) -> str:
    """Spin-orbit gap in meV (the Xene gaps are a few meV: 0.002 eV would hide 1.6 meV)."""
    if r.get("metal_soc"):
        return "metal"
    gap = r.get("gap_soc_eV")
    return _cell(None if gap is None else 1000 * gap, "{:.1f}")


def _stopped(r: dict, mark: str = "*") -> str:
    return mark if "stopped" in (r.get("relaxed_from") or "") else ""


def to_markdown(rows: list[dict]) -> str:
    head = ("| Structure | Tiling | a (A) | Buckling (A) | Tiling kept | dE vs element (meV/atom) "
            "| Lowest phonon (cm^-1) | Gap PBE (eV) | Gap PBE+SOC (meV) | Flat bands - E_F (eV) |")
    lines = [head, "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        gap = "metal" if r.get("metal") else _cell(r.get("gap_eV"), "{:.3f}")
        soc = _soc_meV(r)
        de = r.get("dE_ref_meV", r.get("dH_f_meV"))
        flat = ", ".join(f"{x:+.2f}" for x in r.get("flat_bands_eV", [])) or "-"
        lines.append(f"| {r['name']} | {r.get('tiling') or '-'} | {_cell(r.get('a_A'), '{:.3f}')} "
                     f"| {_cell(r.get('buckling_A'))} | {r.get('tiling_kept') or '-'} "
                     f"| {_cell(de, '{:.0f}')}{_stopped(r)} | {_cell(r.get('min_freq_cm'), '{:.0f}')} "
                     f"| {gap} | {soc} | {flat} |")
    lines += ["", "dE: energy per atom above the lowest elemental reference computed with the same "
              "settings (diamond C/Si/Ge/alpha-Sn, graphene, N2, alpha-B12); for hBN the formation "
              "energy from alpha-B12 and N2. Lowest phonon frequency along the band path; values "
              f"below {IMAG_TOL:.0f} cm^-1 indicate a dynamical instability. * relaxation stopped "
              "after the tiling was lost, well below the planar structure: dE is an upper bound.", ""]
    return "\n".join(lines)


def _minus(cell: str) -> str:
    """A negative number gets a typographic minus sign in LaTeX (the '-' placeholder stays)."""
    return "$-$" + cell[1:] if len(cell) > 1 and cell.startswith("-") else cell


def to_latex(rows: list[dict]) -> str:
    lines = [r"\begin{tabular}{llrrlrrrr}", r"\toprule",
             r"Structure & Tiling & $a$ (\AA) & $\Delta z$ (\AA) & Tiling kept & "
             r"$\Delta E$ (meV/atom) & $\omega_\mathrm{min}$ (cm$^{-1}$) & "
             r"$E_g$ (eV) & $E_g^\mathrm{SOC}$ (meV) \\", r"\midrule"]
    for i, r in enumerate(rows):
        if i and r["kind"] != rows[i - 1]["kind"]:
            lines.append(r"\midrule")
        gap = "metal" if r.get("metal") else _cell(r.get("gap_eV"), "{:.3f}")
        soc = _soc_meV(r)
        de = r.get("dE_ref_meV", r.get("dH_f_meV"))
        tiling = f"${r.get('tiling') or '-'}$"
        kept = (r.get("tiling_kept") or "-").split(" ")[0]
        name = r["name"].split("_")[0] if r["kind"] == "candidate" else r["name"]
        de_cell, freq = _minus(_cell(de, "{:.0f}")), _minus(_cell(r.get("min_freq_cm"), "{:.0f}"))
        lines.append(f"{name} & {tiling} & {_cell(r.get('a_A'), '{:.3f}')} "
                     f"& {_cell(r.get('buckling_A'))} & {kept} & {de_cell}{_stopped(r, '$^*$')} "
                     f"& {freq} & {gap} & {soc} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def _write_summary(summary: dict, results: Path, tables: Path) -> None:
    rows = summary["structures"]
    order = {name: i for i, (name, _) in enumerate(BENCHMARKS)}
    order["hBN"] = 0.5  # after graphene: the two flat honeycombs, then the buckled ones
    rows.sort(key=lambda r: (r["kind"] != "candidate", r.get("rank") or order.get(r["name"], 99),
                             r["name"]))
    results.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    (results / "dft_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (tables / "dft.md").write_text(to_markdown(rows), encoding="utf-8")
    (tables / "dft.tex").write_text(to_latex(rows), encoding="utf-8")
    print(to_markdown(rows))


def analyze(runs: Path = RUNS, results: Path = EXPERIMENTS / "results",
            tables: Path = EXPERIMENTS / "tables") -> list[dict]:
    refs = reference_energies(runs)
    rows = []
    for d in sorted(runs.iterdir()):
        meta_path = d / "job.json"
        if meta_path.exists() and json.loads(meta_path.read_text(encoding="utf-8"))["kind"] != "reference":
            rows.append(analyze_job(d, refs))
    _write_summary({"reference_energies_eV_per_atom": refs, "structures": rows}, results, tables)
    return rows


def _completeness(row: dict) -> int:
    """How far the workflow got for one structure (a skipped job is complete after relaxing)."""
    if row.get("status") != "relaxed":
        return 0
    if row.get("skipped"):
        return 4
    return 1 + sum(k in row for k in ("min_freq_cm", "gap_eV", "gap_soc_eV"))


def merge(summaries: dict[str, dict], ref_tol_meV: float = 1.0) -> dict:
    """Join the summaries written by `analyze` on several machines.

    Each structure keeps the most complete row (ties go to the machine listed first), labelled
    with its machine. The elemental references must agree between machines, since every dE is
    taken against the references of the machine that relaxed the structure.
    """
    refs: dict[str, dict[str, float]] = {}
    best: dict[str, dict] = {}
    for machine, s in summaries.items():
        for el, e in s.get("reference_energies_eV_per_atom", {}).items():
            refs.setdefault(el, {})[machine] = e
        for row in s["structures"]:
            cur = best.get(row["name"])
            if cur is None or _completeness(row) > _completeness(cur):
                best[row["name"]] = {**row, "machine": machine}
    spread = {el: round(1000 * (max(v.values()) - min(v.values())), 2)
              for el, v in refs.items() if len(v) > 1}
    off = {el: d for el, d in spread.items() if d > ref_tol_meV}
    if off:
        print(f"warning: elemental references differ by more than {ref_tol_meV} meV/atom "
              f"between machines: {off}", file=sys.stderr)
    return {"machines": list(summaries),
            "reference_energies_eV_per_atom": {el: min(v.values()) for el, v in refs.items()},
            "reference_spread_meV_per_atom": spread,
            "structures": list(best.values())}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--pseudo-dir", required=True, help="scalar-relativistic PBE (e.g. SSSP)")
    s.add_argument("--pseudo-dir-fr", help="fully relativistic PBE (e.g. PseudoDojo FR) for SOC")
    s.add_argument("--pseudo", action="append", default=[], metavar="EL=FILE")
    s.add_argument("--top", type=int, default=12)
    s.add_argument("--runs", type=Path, default=RUNS)
    s = sub.add_parser("post")
    s.add_argument("job", type=Path)
    s = sub.add_parser("restart", help="continue relaxations that stopped before convergence")
    s.add_argument("job", type=Path, nargs="+")
    s = sub.add_parser("steps", help="energy, cell and bond network along vc-relax outputs")
    s.add_argument("out", type=Path, nargs="+")
    s = sub.add_parser("analyze")
    s.add_argument("--runs", type=Path, default=RUNS)
    s = sub.add_parser("merge", help="join dft_summary.json files written on several machines")
    s.add_argument("summary", nargs="+", metavar="MACHINE=JSON")
    a = p.parse_args(argv)
    if a.cmd == "setup":
        override = dict(x.split("=", 1) for x in a.pseudo)
        for d in setup(a.pseudo_dir, a.pseudo_dir_fr, a.top, override, a.runs):
            print("wrote", d)
    elif a.cmd == "post":
        written = post(a.job)
        print(a.job.name, "->", ", ".join(written) if written
              else "tiling lost in the relaxation; phonons, bands and SOC skipped")
    elif a.cmd == "restart":
        for job in a.job:
            print(job.name, "->", ", ".join(restart(job)) or "nothing to continue")
    elif a.cmd == "steps":
        for out in a.out:
            print_steps(out)
    elif a.cmd == "merge":
        summaries = {}
        for item in a.summary:
            machine, path = item.split("=", 1)
            summaries[machine] = json.loads(Path(path).read_text(encoding="utf-8"))
        _write_summary(merge(summaries), EXPERIMENTS / "results", EXPERIMENTS / "tables")
    else:
        analyze(a.runs)


if __name__ == "__main__":
    main(sys.argv[1:])
