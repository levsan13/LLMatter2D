"""Quantum ESPRESSO workflow of experiments/dft: inputs, parsing, choice of relaxed structure."""

import json
import runpy
from pathlib import Path

import numpy as np
import pytest

QE = runpy.run_path(str(Path(__file__).parents[1] / "experiments" / "dft" / "qe.py"))
ZVAL = {"B": 3, "C": 4, "N": 5, "Si": 4, "Ge": 14, "Sn": 14}


def _pseudo_dir(path: Path, suffix: str = "pbe_v1.uspp.F.UPF") -> Path:
    path.mkdir()
    for el, z in ZVAL.items():
        (path / f"{el}_{suffix}").write_text(f'<PP_HEADER z_valence="{z}.0" />\n', encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("dft")
    QE["setup"](str(_pseudo_dir(tmp / "sssp")), str(_pseudo_dir(tmp / "fr", "fr.upf")), 12, {},
                tmp / "runs")
    return tmp / "runs"


def test_setup_writes_candidates_benchmarks_and_references(runs):
    names = {d.name for d in runs.iterdir()}
    assert len(names) == 12 + 5 + 6
    assert {"C_kagome", "B_snub-square", "N_truncated-hexagonal", "graphene", "hBN",
            "ref_B_alpha", "ref_N2", "ref_Sn_diamond"} <= names
    planar = (runs / "C_kagome" / "relax_planar.in").read_text()
    buckled = (runs / "C_kagome" / "relax_buckled.in").read_text()
    assert "calculation = 'vc-relax'" in planar and "cell_dofree = '2Dxy'" in planar
    assert "nat = 3" in planar and "K_POINTS automatic" in planar
    z = [float(ln.split()[3]) for ln in buckled.split("ATOMIC_POSITIONS angstrom\n")[1]
         .split("K_POINTS")[0].strip().splitlines()]
    assert max(z) - min(z) == pytest.approx(2 * QE["BUCKLE"])
    assert "nosym = .true." in buckled and "nosym" not in planar  # odd nat: no symmetry
    assert "nosym" not in (runs / "graphene" / "relax_buckled.in").read_text()
    meta = json.loads((runs / "C_kagome" / "job.json").read_text())
    assert meta["nelec"] == 12 and meta["tiling"] == "3.6.3.6" and meta["rank"] == 2
    assert "K_POINTS gamma" in (runs / "ref_N2" / "relax.in").read_text()
    assert "nat = 12" in (runs / "ref_B_alpha" / "relax.in").read_text()


def _fake_relax(energy_ry: float, a: float, z: tuple[float, float], el: str = "Si",
                second=(0.6666666667, 0.3333333333)) -> str:
    h = a * np.sqrt(3) / 2
    return f"""
!    total energy              =     {energy_ry + 0.01:.8f} Ry
     bfgs converged in   6 scf cycles and   5 bfgs steps
Begin final coordinates
     new unit-cell volume =    100.0 a.u.^3

CELL_PARAMETERS (angstrom)
   {a:.10f}   0.0000000000   0.0000000000
  {-a / 2:.10f}   {h:.10f}   0.0000000000
   0.0000000000   0.0000000000  20.0000000000

ATOMIC_POSITIONS (crystal)
{el}            0.3333333333        0.6666666667        {z[0]:.10f}
{el}            {second[0]:.10f}        {second[1]:.10f}        {z[1]:.10f}
End final coordinates
!    total energy              =     {energy_ry:.8f} Ry
     the Fermi energy is    -4.2000 ev
     JOB DONE.
"""


def test_parse_final_coordinates_from_crystal_positions():
    res = QE["parse_pw"](_fake_relax(-22.0, 3.87, (0.511, 0.489)))
    assert res["job_done"] and res["bfgs_converged"]
    assert res["energy_eV"] == pytest.approx(-22.0 * QE["RY_TO_EV"])
    assert res["fermi_eV"] == -4.2 and res["species"] == ["Si", "Si"]
    assert np.linalg.norm(res["cell"][0]) == pytest.approx(3.87)
    assert np.ptp(res["pos"][:, 2]) == pytest.approx(0.022 * 20)


def test_post_keeps_lower_energy_relaxation_and_writes_inputs(runs):
    d = runs / "silicene"
    (d / "relax_planar.out").write_text(_fake_relax(-22.00, 3.90, (0.5, 0.5)))
    (d / "relax_buckled.out").write_text(_fake_relax(-22.05, 3.87, (0.511, 0.489)))
    written = QE["post"](d)
    assert {"scf.in", "bands.in", "ph.in", "q2r.in", "matdyn.in", "scf_soc.in",
            "bands_soc.in"} <= set(written)
    meta = json.loads((d / "job.json").read_text())
    assert meta["relaxed_from"] == "buckled" and meta["q_mesh"][2] == 1
    bands = (d / "bands.in").read_text()
    assert "K_POINTS crystal_b" in bands and "! K" in bands and "nbnd" in bands
    assert "lspinorb = .true." in (d / "scf_soc.in").read_text()
    assert "disk_io = 'low'" in bands and "disk_io" not in (d / "scf.in").read_text()
    assert "q_in_band_form = .true." in (d / "matdyn.in").read_text()
    scf = (d / "scf.in").read_text()
    assert "3.8700000000" in scf
    for key in ("nr1", "nr2", "nr3", "nr1s"):  # fixed, even FFT grids for ph.x
        n = int(scf.split(f"  {key} = ")[1].split()[0])
        assert n % 12 == 0
    assert "nr1s" not in (d / "scf_soc.in").read_text()  # norm-conserving: one grid


def test_analyze_treats_empty_outputs_as_missing(runs):
    """A full disk leaves 0-byte bands/phonon files; analyze must report them as missing."""
    d = runs / "silicene"
    (d / "scf.out").write_text(_fake_relax(-22.05, 3.87, (0.511, 0.489)))
    (d / "scf_soc.out").write_text(_fake_relax(-22.05, 3.87, (0.511, 0.489)))
    for name in ("matdyn.freq.gp", "bands.dat.gnu", "bands_soc.dat.gnu"):
        (d / name).write_text("")
    row = QE["analyze_job"](d, {"Si": -11.0 * QE["RY_TO_EV"]})
    assert row["status"] == "relaxed" and "dE_ref_meV" in row
    assert not {"min_freq_cm", "gap_eV", "gap_soc_eV"} & set(row)
    for name in ("matdyn.freq.gp", "bands.dat.gnu", "bands_soc.dat.gnu", "scf.out", "scf_soc.out"):
        (d / name).unlink()


def test_post_skips_phonons_when_the_tiling_is_lost(runs):
    d = runs / "germanene"
    # both atoms on top of each other in projection: no honeycomb left
    broken = _fake_relax(-30.0, 4.06, (0.45, 0.55), "Ge", second=(0.3433333333, 0.6566666667))
    (d / "relax_planar.out").write_text(broken)
    (d / "relax_buckled.out").write_text(broken.replace("-30.0", "-29.9"))
    assert QE["post"](d) == []
    assert not (d / "scf.in").exists() and not (d / "ph.in").exists()
    assert "tiling lost" in json.loads((d / "job.json").read_text())["skipped"]


def _stopped_relax(energy_ry: float, a: float, el: str, second, z=(0.479, 0.521)) -> str:
    """A relaxation stopped (EXIT file) before convergence: geometry of the last BFGS step."""
    h = a * np.sqrt(3) / 2
    return f"""
!    total energy              =     {energy_ry + 0.02:.8f} Ry
CELL_PARAMETERS (angstrom)
   {a:.10f}   0.0000000000   0.0000000000
  {-a / 2:.10f}   {h:.10f}   0.0000000000
   0.0000000000   0.0000000000  20.0000000000

ATOMIC_POSITIONS (crystal)
{el}            0.3333333333        0.6666666667        {z[0]:.10f}
{el}            {second[0]:.10f}        {second[1]:.10f}        {z[1]:.10f}

!    total energy              =     {energy_ry:.8f} Ry
     Program stopped by user request
     JOB DONE.
"""


def test_stopped_relaxation_counts_only_below_planar_and_with_tiling_lost(runs):
    d = runs / "stanene"
    (d / "relax_planar.out").write_text(_fake_relax(-40.00, 4.67, (0.5, 0.5), "Sn"))
    # 0.05 Ry (0.68 eV) lower but still a honeycomb: the planar one is not the minimum,
    # so neither is chosen and the relaxation must be finished first
    (d / "relax_buckled.out").write_text(
        _stopped_relax(-40.05, 4.6, "Sn", (0.6666666667, 0.3333333333)))
    with pytest.raises(SystemExit, match="keeps the tiling"):
        QE["relaxed_choice"](d)
    # the same with an SCF failure (pw.x still writes JOB DONE)
    (d / "relax_buckled.out").write_text(
        _stopped_relax(-40.05, 4.6, "Sn", (0.6666666667, 0.3333333333))
        .replace("Program stopped by user request", "convergence NOT achieved after 100 iterations"))
    with pytest.raises(SystemExit, match="SCF did not converge"):
        QE["relaxed_choice"](d)
    # slightly lower only (< 0.1 eV per cell): the converged planar relaxation stands
    (d / "relax_buckled.out").write_text(
        _stopped_relax(-40.004, 4.6, "Sn", (0.6666666667, 0.3333333333)))
    assert QE["relaxed_choice"](d)[0] == "planar"
    # lower and no honeycomb left: accepted, and post skips phonons and bands
    (d / "relax_buckled.out").write_text(
        _stopped_relax(-40.05, 4.6, "Sn", (0.3433333333, 0.6566666667)))
    tag, st, energies = QE["relaxed_choice"](d)
    assert tag == "buckled (stopped before convergence)" and st.nat == 2
    assert energies["buckled"] < energies["planar"]
    assert QE["post"](d) == []
    # a honeycomb in the projection only: the two sublattices are 4 A apart
    (d / "relax_buckled.out").write_text(
        _stopped_relax(-40.05, 4.6, "Sn", (0.6666666667, 0.3333333333), z=(0.4, 0.6)))
    assert QE["relaxed_choice"](d)[0] == "buckled (stopped before convergence)"


def test_restart_continues_from_the_last_geometry(runs):
    d = runs / "Sn_kagome"
    inp = d / "relax_buckled.in"
    inp.write_text(inp.read_text().replace("mixing_beta = 0.3", "mixing_beta = 0.1"))  # by hand
    before = inp.read_text()
    stopped = _stopped_relax(-60.0, 4.6, "Sn", (0.6666666667, 0.3333333333))
    (d / "relax_buckled.out").write_text(stopped)
    (d / "relax_planar.out").write_text(_fake_relax(-59.9, 4.67, (0.5, 0.5), "Sn"))
    assert QE["restart"](d) == ["relax_buckled.in"]  # the planar one had converged
    after = inp.read_text()
    assert after.split("CELL_PARAMETERS")[0] == before.split("CELL_PARAMETERS")[0]
    assert "mixing_beta = 0.1" in after and "4.6000000000" in after
    z = [float(ln.split()[3]) for ln in after.split("ATOMIC_POSITIONS angstrom\n")[1]
         .split("K_POINTS")[0].strip().splitlines()]
    assert z == pytest.approx([9.58, 10.42])
    assert (d / "relax_buckled.1.in").read_text() == before
    assert (d / "relax_buckled.1.out").read_text() == stopped
    assert not (d / "relax_buckled.out").exists() and (d / "relax_planar.out").exists()
    # a second interruption keeps the files of the first; nothing is left when both converge
    (d / "relax_buckled.out").write_text(stopped)
    assert QE["restart"](d) == ["relax_buckled.in"] and (d / "relax_buckled.2.out").exists()
    (d / "relax_buckled.out").write_text(_fake_relax(-60.1, 4.6, (0.479, 0.521), "Sn"))
    assert QE["restart"](d) == []
    (d / "scf.in").write_text("")  # phonons of another geometry
    with pytest.raises(SystemExit, match="remove the scf"):
        QE["restart"](d)


def test_steps_show_when_a_network_is_lost(tmp_path, capsys):
    def step(a1, a2, z, low, energy=None):
        cell = "\n".join(f"  {x:.6f}  {y:.6f}  0.000000" for x, y in (a1, a2))
        half = [(0, 0, z), (a1[0] / 2, a1[1] / 2, low), (a2[0] / 2, a2[1] / 2, z)]
        atoms = "\n".join(f"Ge  {x:.6f}  {y:.6f}  {h:.6f}" for x, y, h in half)
        end = f"!    total energy              =   {energy:.8f} Ry\n" if energy else ""
        return (f"CELL_PARAMETERS (angstrom)\n{cell}\n  0.0  0.0  20.0\n\n"
                f"ATOMIC_POSITIONS (angstrom)\n{atoms}\n\n{end}")

    # Ge on the kagome tiling: step 26 of its relaxation, and a denser cell with new bonds
    out = tmp_path / "relax_buckled.out"
    out.write_text("!    total energy              =   -640.70000000 Ry\n"
                   + step((4.277524, 0.651273), (2.702800, 4.681357), 10.627, 8.997, -640.78230725)
                   + step((3.6586, 0.0), (3.6955, 3.6442), 10.0, 7.856))
    (e1, first), (e2, last) = QE["relax_steps"](out.read_text())
    assert e1 == pytest.approx(-640.78230725 * QE["RY_TO_EV"]) and e2 is None
    assert QE["tiling_kept"](first, "3.6.3.6") == "yes" and QE["tiling_kept"](last, "3.6.3.6") == "no"
    QE["main"](["steps", str(out)])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith("relax_buckled.out: 2 steps")
    assert "neighbors [4, 4, 4]  3.6.3.6" in lines[1] and "neighbors [6, 4, 6]  another network" in lines[2]


def test_post_forgets_that_an_earlier_geometry_was_skipped(runs):
    d = runs / "graphene"
    meta = json.loads((d / "job.json").read_text())
    (d / "job.json").write_text(json.dumps({**meta, "skipped": "tiling lost"}))
    (d / "relax_planar.out").write_text(_fake_relax(-20.0, 2.467, (0.5, 0.5), "C"))
    assert "ph.in" in QE["post"](d)
    assert "skipped" not in json.loads((d / "job.json").read_text())
    row = QE["analyze_job"](d, {})
    assert row["tiling_kept"] == "yes" and row["neighbors"] == [3, 3]
    assert row["bonds_A"] == [1.424, 1.424] and row["next_distance_A"] == 2.467


def test_fft_dims_cover_the_cutoff():
    cell = np.array([[2.92, 0, 0], [1.46, 2.5288, 0], [0, 0, 20.0]])
    dims = QE["fft_dims"](cell, 480.0)
    assert all(n % 12 == 0 for n in dims)
    # pw.x needs at least 2 sqrt(ecut) |a| / 2pi + 1 points (|a| in bohr)
    need = [2 * np.sqrt(480.0) * np.linalg.norm(v) / 0.529177 / (2 * np.pi) + 1 for v in cell]
    assert all(n >= m for n, m in zip(dims, need))


def test_find_pseudo_accepts_short_names(tmp_path):
    for name in ("Si.upf", "Sb.upf", "S_pbe.UPF", "Sn-sp_r.upf"):
        (tmp_path / name).write_text("x")
    assert QE["find_pseudo"](tmp_path, "Si") == "Si.upf"
    assert QE["find_pseudo"](tmp_path, "S") == "S_pbe.UPF"
    assert QE["find_pseudo"](tmp_path, "Sn") == "Sn-sp_r.upf"


def test_run_script_computes_phonons_before_bands():
    """pw.x calculation='bands' overwrites the SCF data that ph.x reads."""
    script = (Path(__file__).parents[1] / "experiments" / "dft" / "run.sh").read_text()
    order = [script.index(s) for s in ('step "$PW" scf.in', 'step "$PH" ph.in',
                                       'step "$MATDYN" matdyn.in', 'step "$PW" bands.in')]
    assert order == sorted(order)
    # an interrupted ph.x run restarts from the q points it already finished
    assert "recover = .true." in script and script.index("recover") < script.index('step "$PH"')


def test_kpath_square_and_hexagonal():
    square = QE["kpath"](np.diag([4.0, 4.0, 20.0]))
    assert [p[0] for p in square] == ["G", "X", "M", "Y", "G"]
    hexagonal = QE["kpath"](np.array([[2.46, 0, 0], [-1.23, 2.13042, 0], [0, 0, 20]]))
    assert [p[0] for p in hexagonal] == ["G", "M", "K", "G"]
    assert hexagonal[2][1][:2] in ((1 / 3, 1 / 3), (2 / 3, 1 / 3))


def test_band_summary_gap_metal_and_flat_bands():
    bands = np.array([[-2.0, -1.5, -1.0], [1.0, 1.02, 1.05], [2.0, 3.0, 4.0]])
    s = QE["band_summary"](bands, 0.0, 1, None)
    assert not s["metal"] and s["gap_eV"] == pytest.approx(2.0)
    assert s["flat_bands_eV"] == [pytest.approx(1.023, abs=1e-3)]
    assert QE["band_summary"](bands, 0.0, 1.5, None)["metal"]
    dirac = np.array([[-1.0, -0.2, 0.0], [1.0, 0.2, 0.0005]])  # bands touch at the last k
    s = QE["band_summary"](dirac, 0.0, 1, None)
    assert not s["metal"] and s["gap_eV"] == pytest.approx(0.0005)
    overlap = np.array([[-1.0, 0.3], [-0.3, 1.0]])
    assert QE["band_summary"](overlap, 0.0, 1, None)["metal"]


def test_merge_keeps_the_most_complete_row_and_checks_references(capsys):
    apolo = {"reference_energies_eV_per_atom": {"C": -250.9406, "Sn": -2221.0142},
             "structures": [
                 {"name": "C_kagome", "kind": "candidate", "rank": 2, "status": "relaxation missing"},
                 {"name": "stanene", "kind": "benchmark", "rank": None, "status": "relaxed",
                  "dE_ref_meV": 438.3},
                 {"name": "N_truncated-hexagonal", "kind": "candidate", "rank": 8,
                  "status": "relaxed", "skipped": "tiling lost"}]}
    levy = {"reference_energies_eV_per_atom": {"C": -250.9409, "Si": -155.3785},
            "structures": [
                {"name": "C_kagome", "kind": "candidate", "rank": 2, "status": "relaxed",
                 "min_freq_cm": -300.0, "gap_eV": 0.0},
                {"name": "stanene", "kind": "benchmark", "rank": None, "status": "relaxed",
                 "dE_ref_meV": 440.0}]}
    m = QE["merge"]({"apolo": apolo, "levy": levy})
    rows = {r["name"]: r for r in m["structures"]}
    assert rows["C_kagome"]["machine"] == "levy" and rows["C_kagome"]["min_freq_cm"] == -300.0
    assert rows["stanene"]["machine"] == "apolo"  # tie: first machine listed
    assert rows["N_truncated-hexagonal"]["machine"] == "apolo"
    assert m["reference_spread_meV_per_atom"] == {"C": pytest.approx(0.3)}
    assert m["reference_energies_eV_per_atom"]["Si"] == -155.3785
    assert "warning" not in capsys.readouterr().err
    QE["merge"]({"apolo": apolo, "levy": levy}, ref_tol_meV=0.1)
    assert "warning" in capsys.readouterr().err


def test_latex_table_names_candidates_by_formula_and_separates_benchmarks():
    rows = [{"name": "C_truncated-hexagonal", "kind": "candidate", "tiling": "3.12^2", "rank": 7,
             "a_A": 5.1929, "buckling_A": 0.0, "tiling_kept": "yes (bond spread <8%)",
             "dE_ref_meV": 976.3, "min_freq_cm": -0.04, "gap_eV": 0.0},
            {"name": "graphene", "kind": "benchmark", "tiling": "6^3", "rank": None},
            {"name": "hBN", "kind": "benchmark", "tiling": "6^3", "rank": None,
             "dH_f_meV": -1274.2, "min_freq_cm": -3.4},
            {"name": "silicene", "kind": "benchmark", "tiling": "6^3", "rank": None,
             "gap_eV": 0.0, "gap_soc_eV": 0.0016}]
    tex = QE["to_latex"](rows)
    assert "\nC & $3.12^2$ & 5.193 & 0.00 & yes & 976 & 0 & 0.000 & - \\\\" in tex
    assert tex.index("graphene") > tex.index(r"\midrule", tex.index("C &"))
    assert "& $-$1274 & $-$3 &" in tex  # typographic minus; the '-' placeholder stays
    assert r"$E_g^\mathrm{SOC}$ (meV)" in tex and "& 0.000 & 1.6 \\\\" in tex  # meV, not 0.002 eV


def test_hexagonal_k_mesh_contains_k():
    """Silicene got 13x13 (no K): the Fermi shift of ph.x diverged at Gamma (-3250 cm^-1)."""
    for a in (2.4668, 3.8682, 4.0411, 4.675, 5.1929):
        cell = np.array([[a, 0, 0], [-a / 2, a * np.sqrt(3) / 2, 0], [0, 0, 20.0]])
        k = QE["kgrid"](cell)
        assert k[0] == k[1] and k[0] % 3 == 0 and k[2] == 1
        assert k[0] >= np.linalg.norm(QE["reciprocal"](cell)[0]) / QE["KSPACING"]
    assert QE["kgrid"](np.diag([4.0, 4.4, 20.0]))[:2] == [11, 10]  # other cells unchanged
