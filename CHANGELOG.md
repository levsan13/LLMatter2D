# Changelog

All notable changes to LLMatter2D are listed here. The project follows
[semantic versioning](https://semver.org).

## Unreleased

* Retrieval can match the formula in a question by composition, `KnowledgeBase(formula_match=
  "composition")`: MC2D lists BrLaO, people write LaOBr. The default stays the string match that
  produced the published answers; the 2025 stored record lists are unchanged.
* `KnowledgeBase(link_formula=True)` marks the records with the composition asked for in the text
  that the model reads (`P2S6Sn (same composition as SnS6P2)`), because models do not always
  recognize a compound written in another order. `llmatter2d benchmark` and
  `experiments/reproduce.py` take `--formula-match` and `--link-formula`.
* Answers of seven models of 4 to 27 billion parameters with the formulas in the order of the
  database, in the usual order and in a random order (`benchmarks/db_questions_shuffled.jsonl`),
  and a comparison of the three ways of matching a formula: `experiments/scripts/table_models.py`,
  `experiments/tables/models.*`, `experiments/results/{string,composition,composition_linked}/`
  and `experiments/results/models_summary.json`.
* Retrieval table: BM25 and the reciprocal rank fusion of BM25 and BGE-small as baselines, a copy
  of the 300 database questions with formulas in IUPAC order
  (`benchmarks/db_questions_conventional.jsonl`) and another in random order, exact McNemar tests,
  and the rank of the relevant records for every question
  (`experiments/results/retrieval_ranks.jsonl`).
* The review of the twelve candidates by four more models (`experiments/results/review_*`,
  `experiments/tables/review.*`).
* `experiments/scripts/range_sensitivity.py`: the closed-book accuracies when an answer that starts
  with a range (`20-40 meV`) is graded on the lower bound, the midpoint or the whole range instead
  of the bound that carries the unit.
* Grading: powers of ten in HTML (`10<sup>6</sup> m/s`), units in words (`electron volts`) and
  powers of ten without a mantissa are read, and an uncertainty (`0.23 ± 0.03 eV`) is not taken
  for a value. All stored answers were graded again. Ten curated answers without retrieval, marked
  wrong before, are correct; one of them is among the answers of v0.1.0 (Gemma-3-12B without
  retrieval: 32.0% instead of 30.7%). No answer with retrieval changes.
* DFT workflow: a relaxed structure keeps its tiling while its bonds form the network of the
  tiling. Bonds are measured in three dimensions, with a limit of 1.2 times the sum of the
  covalent radii (`llmatter2d.analysis.network_match`). The former test compared distances
  projected on the plane and could call a buckled sheet lost: the relaxations of Si, Ge and Sn on
  3.12^2 and of Ge and Sn on the kagome tiling were stopped for that reason, and these five rows
  of the DFT table are provisional until they are continued. `experiments/dft/qe.py restart`
  continues a relaxation from its last geometry.
* ARPES: `features_from_map` fits the Fermi velocity to the occupied states only. The rows above
  the Fermi level hold no signal, and in a map with noise they made the velocity 80% too small. No
  number of the article or of the knowledge base came from a map with noise.
* DFT table: the spin-orbit gap is given in meV (1.6 meV for silicene was shown as 0.002 eV);
  no result changed.
* Figures and LaTeX tables: the tilings are written as in the text of the article (3.12^2, with
  periods), a flat band at zero energy is given as 0 instead of +0, and the tables of retrieval and
  of the models have wider columns with a rule under every group of columns; no number changed.
* CITATION.cff and .zenodo.json carry the author's ORCID.
* Curated records: `value_references` in `seed_materials.json` gives the papers behind the values
  whose card names none, with what each paper reports and its DOI: WS2, WSe2 and 1T-TaS2, the
  optical gap of MoSe2, the lattice constant of MoS2, the PBE gap of hBN, the HSE06 gap of
  phosphorene and the buckling of silicene and germanene. No value changed. The cards do not show
  these papers and are still the ones that the models read (checked by a test). The HSE06 gap of
  phosphorene, 1.5 eV, is from Qiao et al.: the paper named in its card has about 1.1 eV in Fig. 1
  of the arXiv version.

## 0.1.0 (2026-12-07)

Archived on Zenodo: [10.5281/zenodo.24946515](https://doi.org/10.5281/zenodo.24946515).

First release of the code-only repository, with the experiments and the DFT validation of
the accompanying article. It replaces a first 0.1.0 release of 2026-11-30 (Zenodo
doi:10.5281/zenodo.24693361), withdrawn because it lacked `experiments/`. Development
versions published in October and November 2026 (0.1.1 to 0.3.0), which also contained the
manuscript, were withdrawn from GitHub as well.

The release assets include `LLMatter2D-kb-2026-10-29.zip`: the converted MC2D and
JARVIS-DFT records and both indexed knowledge bases (CC BY 4.0, with sources, citations and
SHA-256 checksums), so the benchmark can be repeated without downloading the databases.

### Experiments and DFT validation
- `experiments/`: the scripts that regenerate every figure, table and benchmark result of
  the article (`experiments/reproduce.py`, `experiments/scripts/`), the generated figures and
  tables, and all per-question outputs (`experiments/results/`), with their tests and the CI
  reproducibility check. The manuscript itself is kept outside this repository.
- `experiments/dft/`: Quantum ESPRESSO workflow for the DFT validation of the Archimedean
  candidates (`qe.py setup/post/analyze`, `run.sh`): planar and buckled relaxations of the
  in-plane cell, bands with and without SOC, phonons, energy above the elemental reference
  (alpha-B12 from Materials Project mp-160 in `references/`), five benchmarks. k meshes of
  hexagonal cells are multiples of 3, so they contain K (without K the Fermi-energy shift of
  ph.x diverges at Gamma for Dirac semimetals). `qe.py merge` joins the summaries of runs
  split between machines; interrupted phonon runs resume from the q points already done;
  empty outputs left by a step killed by a full disk count as missing. The DFT results of
  the article are in `results/dft_summary*.json` and `tables/dft.*`.
- `experiments/scripts/review_candidates.py` and `table_review.py`: the language-model review
  of the Table II candidates (three runs per model) and its comparison with the DFT outcome
  (`tables/review.*`), rebuilt by `reproduce.py`.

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
