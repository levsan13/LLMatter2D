# DFT validation of the Archimedean candidates (Quantum ESPRESSO)

This directory prepares and analyses the first-principles checks of the candidates in
Table III: relaxation, phonons, energy above the elemental reference and band structures with
and without spin-orbit coupling. The calculations run on a Linux workstation with Quantum
ESPRESSO; everything else is Python.

## What is computed

| Set | Structures | Purpose |
|---|---|---|
| Candidates | the 12 highest-ranked candidates of Table III, all absent from the knowledge base (B, C, Si, Ge, Sn kagome; B, C, N, Si, Ge, Sn on 3.12^2; B on the snub square) | the validation itself |
| Benchmarks | graphene, silicene, germanene, stanene, hBN | the workflow must reproduce known lattice constants, buckling and SOC gaps |
| References | diamond C, Si, Ge and alpha-Sn, N2 molecule, alpha-B12 (Materials Project mp-160, `references/`) | energy above the elemental ground state |

For every 2D structure:

1. two relaxations of positions and in-plane cell (`vc-relax`, `cell_dofree='2Dxy'`), one
   from the flat first-guess geometry and one with alternating +/-0.25 A displacements out of
   the plane; the lower-energy result is kept, so buckled minima are found. A structure that
   lost its tiling (see below) goes no further;
2. SCF and band structure along the same high-symmetry path as the tight-binding figure;
3. phonons on a q mesh (ph.x) interpolated along the path (q2r.x, matdyn.x);
4. for Si, Ge and Sn, SCF and bands with spin-orbit coupling (fully relativistic
   pseudopotentials).

A relaxed structure keeps its tiling while its bonds form the network of the tiling
(`llmatter2d.analysis.network_match`). Two atoms are bonded below 1.2 times the sum of their
covalent radii (B-B 2.02, C-C 1.75, N-N 1.70, Si-Si 2.66, Ge-Ge 2.88 and Sn-Sn 3.34 A). The
distances are taken in three dimensions, so a sheet that buckles keeps its tiling until a bond
breaks or another one forms. In the sheets of these six elements in the knowledge base no
distance between two atoms lies between 1.19 and 1.35 times the sum of their radii, so the
result does not depend on the exact limit.

Settings: PBE, 60/480 Ry (90/360 Ry for SOC with norm-conserving pseudopotentials),
Marzari-Vanderbilt smearing of 0.01 Ry, k spacing 0.15 1/A, 20 A of vacuum. Converge the
cutoff and the k mesh on one job before production runs.

## Running

On the workstation (Ubuntu, Quantum ESPRESSO 7.x with `pw.x`, `ph.x`, `bands.x`, `q2r.x`,
`matdyn.x`):

```bash
git clone https://github.com/levsan13/LLMatter2D && cd LLMatter2D
python3 -m venv .venv && . .venv/bin/activate && pip install -e .

# pseudopotentials: SSSP efficiency (PBE) and, for SOC, PseudoDojo fully relativistic (PBE)
python experiments/dft/qe.py setup --pseudo-dir ~/pseudo/SSSP_efficiency \
    --pseudo-dir-fr ~/pseudo/pseudodojo_fr_pbe

PW="mpirun -np 16 pw.x" PH="mpirun -np 16 ph.x" bash experiments/dft/run.sh
```

`setup` finds one pseudopotential per element by its file name (`C.pbe...`, `c_pbe...`); if a
directory holds several, choose with `--pseudo C=FILE`. Run a single job first to check the
settings and the timing, e.g. `bash experiments/dft/run.sh graphene`. `run.sh` skips finished
steps, so it can be stopped and restarted; a phonon run that was cut short (node failure,
time limit) resumes with `recover = .true.` from the q points it had finished. With a GPU
build of QE use one MPI rank per GPU.

A relaxation that ended before convergence (number of steps, time limit, SCF failure) continues
from its last geometry, with a k mesh for the present cell; its former files are kept with a
number:

```bash
python experiments/dft/qe.py restart experiments/dft/runs/Ge_kagome
bash experiments/dft/run.sh Ge_kagome
```

To see whether and when a sheet loses its tiling, print the energy, the cell and the bonds of
every step:

```bash
python experiments/dft/qe.py steps experiments/dft/runs/Ge_kagome/relax_buckled*.out*
```

## Results

`run.sh` ends with `python experiments/dft/qe.py analyze`, which writes

* `experiments/results/dft_summary.json`: all numbers per structure, with the network that the
  bonds form, the number of neighbors of every atom, the shortest and the longest bond and the
  shortest distance between atoms that are not bonded;
* `experiments/tables/dft.md` and `dft.tex`: relaxed lattice constant, buckling, whether the
  tiling survives the relaxation, energy above the elemental reference, lowest phonon
  frequency (below -20 cm^-1 counts as unstable), band gap with and without SOC and flat
  bands within 3 eV of the Fermi level, to compare with the tight-binding features of
  Table II.

When the jobs are split between machines, copy each machine's `dft_summary.json` and join
them with

```bash
python experiments/dft/qe.py merge apolo=dft_summary_apolo.json levy=dft_summary_levy.json
```

which keeps, for every structure, the row of the machine that got furthest and warns if the
elemental reference energies of the machines differ by more than 1 meV/atom (every energy
above the reference is taken against the references of the machine that relaxed the
structure).

The raw outputs stay in `experiments/dft/runs/` (not versioned); copy the relaxed structures
and the `.out` files worth keeping before deleting it.

## Runs of the manuscript (December 2026)

The jobs were split between the Apolo cluster of the Physics Department of UFC (Slurm) and a
workstation (Intel i7-8700, 6 cores, QE 7.6). Their summaries are
`experiments/results/dft_summary_apolo.json` and `dft_summary_levy.json`; the merged table was
made with Apolo listed first,

```bash
python experiments/dft/qe.py merge apolo=experiments/results/dft_summary_apolo.json \
    levy=experiments/results/dft_summary_levy.json
```

and the `machine` field of each row in `dft_summary.json` says where it was computed. The
elemental references agree between the two machines to within 1e-8 Ry.

* **Five rows are provisional.** These runs decided whether a tiling was kept with a first
  version of the test, which compared distances projected on the plane. Bonds get shorter in the
  projection when a sheet buckles, so the test could call an intact sheet lost: the kagome sheet
  of Ge failed it after 26 steps with every atom still bonded to its four neighbors, at
  2.70-2.71 A. The relaxations of Si, Ge and Sn on 3.12^2 and of Ge and Sn on the kagome tiling
  were stopped for that reason after 32 to 62 steps, without phonons or bands. They have to be
  continued with the test described above before these rows can be used. The other rows stand:
  the cell of B on 3.12^2 shrinks from 6.27 to 4.55 A and N on 3.12^2 falls apart into N2.
* k meshes: since commit 083de82 the meshes of hexagonal cells are multiples of 3, so they
  contain K. Graphene (20x20), C on 3.12^2 (10x10) and stanene (11x11) had finished before
  that change and were not repeated; their Fermi-energy shifts at Gamma stayed finite and
  their phonons show no Gamma artifact. Silicene was first computed with 13x13 on the
  workstation, where ph.x gave a spurious -3250 cm^-1 mode at Gamma; it was redone on Apolo
  with 15x15 (no imaginary frequency, SOC gap 1.6 meV), and that row replaces the first one
  in the merge.
* Stanene: the SCF with Marzari-Vanderbilt smearing did not converge (the Fermi level of the
  buckled semimetal jumped between solutions), so stanene was run with Gaussian smearing of
  the same width (0.01 Ry), set by hand in its inputs. Its energy in the table is taken from
  the Marzari-Vanderbilt alpha-Sn reference (438.3 meV/atom); with alpha-Sn also computed with
  Gaussian smearing it is 438.9 meV/atom.
* Phonon runs cut short by a shutdown (workstation) or by the disk quota (Apolo) were resumed
  with `recover = .true.`.
