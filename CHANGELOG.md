# Changelog

All notable changes to LLMatter2D are listed here. The project follows
[semantic versioning](https://semver.org).

## 0.2.0 (2026-12-07)

### Added
- `experiments/`: the scripts that regenerate every figure, table and benchmark result of
  the article (`experiments/reproduce.py`, `experiments/scripts/`), the generated figures and
  tables, and all per-question outputs (`experiments/results/`), with their tests and the CI
  reproducibility check. The manuscript itself is kept outside this repository.
- `experiments/dft/`: Quantum ESPRESSO workflow for the DFT validation of the Archimedean
  candidates (`qe.py setup/post/analyze`, `run.sh`): planar and buckled relaxations of the
  in-plane cell, bands with and without SOC, phonons, energy above the elemental reference
  (alpha-B12 from Materials Project mp-160 in `references/`), five benchmarks. `qe.py merge`
  joins the summaries of runs split between machines; interrupted phonon runs resume from
  the q points already done. The DFT results of the manuscript (`results/dft_summary*.json`,
  `tables/dft.*`).
- `experiments/scripts/review_candidates.py` and `table_review.py`: the language-model review
  of the Table II candidates (three runs per model) and its comparison with the DFT outcome
  (`tables/review.*`), rebuilt by `reproduce.py`.

### Fixed
- `experiments/dft`: k meshes of hexagonal cells are multiples of 3, so they contain K. Without
  K the Fermi-energy shift of ph.x diverges at Gamma for Dirac semimetals (silicene showed a
  spurious -3250 cm^-1 mode).
- `experiments/dft`: `analyze` treats empty bands and phonon files (left by a step killed by
  a full disk) as missing instead of failing.

### Changed
- README, CITATION.cff and the knowledge-base snapshot README cite the archived version 0.1.0
  (doi:10.5281/zenodo.24693361).

## 0.1.0 (2026-11-30)

Archived on Zenodo: [10.5281/zenodo.24693361](https://doi.org/10.5281/zenodo.24693361).

First release of the code-only repository. Development versions published in October and November 2026 (0.1.1 to 0.3.0), which also
contained the manuscript, were withdrawn from GitHub; their code is identical to this release
except for the version number and the `paper/` directory.

The release assets include `LLMatter2D-kb-2026-10-29.zip`: the converted MC2D and
JARVIS-DFT records and both indexed knowledge bases (CC BY 4.0, with sources, citations and
SHA-256 checksums), so the benchmark can be repeated without downloading the databases.

### Data and retrieval
- `Material2D` data model with method-aware band gaps, magnetism, stability,
  tight-binding models, ARPES features and provenance.
- Connectors: MC2D (OPTIMADE), C2DB (ASE database), 2DMatPedia (JSON), JARVIS-DFT 2D
  (energy above hull, magnetic state, average effective masses; local `store_dir`), and a
  curated seed set of 13 monolayers.
- Wannier90 `_hr.dat` reader/writer; ARPES feature extraction (Fermi velocity from MDC
  peaks, effective mass from EDC peaks).
- Knowledge base with metadata filters, hashing and sentence-transformer embeddings, an
  exact formula/name bonus (`KnowledgeBase(formula_boost=...)`), structural neighbours and
  persistence.

### Language models
- LLM backends: LM Studio (default, local pre-trained models), Ollama, Claude, offline.
- Numbered citations: the model cites record numbers ([2]) that the pipeline maps to record
  ids (`RAGPipeline(citation="number")`, default); `--citation-style id` cites ids directly.

### Archimedean lattices and new materials
- The eleven Archimedean lattices with nearest-neighbour tight binding, flat-band,
  linear-crossing, quadratic-touching and multifold-degeneracy detection; POSCAR I/O.
- Candidate generation and screening on Archimedean lattices, LLM review, POSCAR export.
- Structure analysis of user-supplied monolayers (coordination, tiling match, neighbours).

### Benchmark
- `llmatter2d benchmark`: retrieval recall@k and MRR, answer accuracy with unit-aware
  grading, citation validity and precision; RAG versus closed-book modes; `--formula-boost`,
  `--limit/--seed` sampling, `--resume` with per-question retries and an automatic stop
  after three consecutive server failures.
- Numerical answers are graded on the first quantity with the expected unit; the lenient
  any-quantity criterion is reported as `accuracy_lenient`. The parser reads plain text,
  Unicode superscripts, LaTeX (including bold values), signed exponents and decimal commas;
  keywords are matched after Unicode normalization.
- `llmatter2d regrade` re-applies the grader to stored answers.
- Question sets: 25 curated questions (`benchmarks/seed_questions.jsonl`) and 300 questions
  generated from MC2D and JARVIS-DFT records (`benchmarks/make_db_questions.py`,
  `benchmarks/db_questions.jsonl`).

### Project
- Command-line interface, examples, test suite and GitHub Actions CI.
- Zenodo archive and CITATION.cff.
