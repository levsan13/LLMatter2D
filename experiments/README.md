# Experiments: figures, tables and benchmark results

The scripts in this directory regenerate every figure, table and benchmark result of the
article on LLMatter2D; `results/` holds all per-question outputs. The manuscript itself is
not part of this repository.

```bash
pip install -e ".[paper,jarvis,embeddings]"
python experiments/reproduce.py                          # figures and tables (no data needed)
python experiments/reproduce.py --data                   # + download MC2D and JARVIS-2D, build both
                                                   #   knowledge bases, retrieval table
python experiments/reproduce.py --llm lmstudio:<model>   # + RAG vs closed-book answers
```

## Map of figures, tables and results

| Item | Content | Produced by | Output |
|---|---|---|---|
| Fig. 2 | The 11 Archimedean tilings, primitive cells and bipartite sublattices | `scripts/fig_archimedean.py` | `figures/archimedean_tilings.{pdf,png}` |
| Fig. 3 | Nearest-neighbour tight-binding bands of the 11 tilings (flat bands highlighted) | `scripts/fig_archimedean.py` | `figures/archimedean_bands.{pdf,png}` |
| Sec. II C | Errors of the fits of the Fermi velocity and of the effective mass on synthetic ARPES maps, without and with noise | `scripts/arpes_synthetic.py` | `results/arpes_synthetic.json` |
| Table II | Sites per cell, coordination, site density, bipartiteness, flat bands, band touchings | `scripts/table_archimedean.py` | `tables/archimedean.{md,tex}` |
| Table III | Highest-ranked Archimedean candidates absent from the knowledge base (before DFT) | `scripts/table_candidates.py` | `tables/candidates.{md,tex}` |
| Table V | Retrieval on the 3799-record knowledge base: embedders x bonus for the material named in the question, against BM25 and rank fusion | `scripts/table_retrieval.py` (via `reproduce.py --data`) | `tables/retrieval.{md,tex}`, `results/retrieval_full.json`, `results/retrieval_ranks.jsonl` (every question) |
| Table VI | Answers of the seven models without and with retrieval, formulas in three orders, three ways of matching them | `reproduce.py --answers-only --llm <spec> --formula-match composition --link-formula`, then `scripts/table_models.py --kb kb/hashing` | `tables/models.{md,tex}`, `results/{string,composition,composition_linked}/answers_*.jsonl`, `results/models_summary.json` (averages, paired tests, kinds of error) |
| Sec. III D | Closed-book accuracies when an answer that starts with a range is graded on its lower bound, midpoint or whole range | `scripts/range_sensitivity.py` | `results/range_sensitivity.json` |
| First answers | Three models with the string match and the formulas of the database (release v0.1.0); their answers without retrieval enter Table VI | `reproduce.py --llm <spec>`, then `scripts/table_answers.py` | `tables/answers.{md,tex}`, `results/answers_*.jsonl`, `results/answers_summary.json` |
| Table IV | Relaxation, phonons, energy above the elemental reference and bands with/without SOC of the Table III candidates and five benchmarks | `dft/qe.py setup`, `dft/run.sh` (Quantum ESPRESSO), `dft/qe.py analyze` and `merge`; see [dft/README.md](dft/README.md) | `tables/dft.{md,tex}`, `results/dft_summary*.json` |
| Review | Verdicts of the seven models on the Table III candidates against the DFT outcome | `scripts/review_candidates.py`, `scripts/table_review.py` | `tables/review.{md,tex}`, `results/review_*.{json,md}` |
| Sec. III D | Citing record ids vs record numbers (Llama-3.1-8B, 50 database questions) | `llmatter2d benchmark --citation-style id/number --limit 50` | `results/quick/*_idcite.*`, `results/quick/*_numcite.*` |

## Question sets

* `benchmarks/seed_questions.jsonl`: 25 curated questions on the seed materials.
* `benchmarks/db_questions.jsonl`: 300 questions generated from MC2D and JARVIS-DFT records
  by `benchmarks/make_db_questions.py` (seed 2026). The file is committed and kept fixed,
  so results stay comparable when the databases are updated; regenerate it only on purpose.
* `benchmarks/db_questions_conventional.jsonl`: the same 300 questions with every formula in the
  IUPAC order of the elements (`make_db_questions.py --conventional`); 163 formulas change, such
  as BrLaO to LaOBr.
* `benchmarks/db_questions_shuffled.jsonl`: the same questions with the elements in a random order
  (`--shuffled`), so that the spelling follows neither the database nor the cards.

## Running the pre-trained models (LM Studio)

1. Start the LM Studio server (Developer tab, or `lms server start`). Models are loaded on
   first use. If the server runs on another machine, forward its port over SSH and point
   LLMatter2D to it:

   ```bash
   ssh -N -o ServerAliveInterval=30 -L 1234:127.0.0.1:1234 user@server
   export LMSTUDIO_HOST=http://127.0.0.1:1234     # PowerShell: $env:LMSTUDIO_HOST = "..."
   ```

2. Run, for each model (the models of the manuscript are `meta-llama-3.1-8b-instruct`,
   `google/gemma-3-12b` and `openai/gpt-oss-20b`):

   ```bash
   python experiments/reproduce.py --llm lmstudio:meta-llama-3.1-8b-instruct --tag llama-3.1-8b
   python experiments/reproduce.py --llm lmstudio:google/gemma-3-12b --tag gemma-3-12b
   python experiments/reproduce.py --llm lmstudio:openai/gpt-oss-20b --tag gpt-oss-20b
   ```

   Each question is asked twice (with and without retrieval). Answers are written as they
   arrive and runs resume automatically (`--resume`), so an interrupted run is continued
   by repeating the command. After each model the answers table (`tables/answers.md`)
   is rebuilt.
3. Record the model identifier, quantisation, context length and LM Studio version.
4. Repeat runs to estimate the spread between runs. Runs 2, 3, ... are written to
   `answers_<set>_<tag>_run<N>.jsonl`; `--sets` and `--modes` restrict what is repeated.
   For the manuscript, the curated questions are repeated in both modes and the database
   questions with retrieval:

   ```bash
   python experiments/reproduce.py --llm lmstudio:google/gemma-3-12b --tag gemma-3-12b --run 2
   python experiments/reproduce.py --llm lmstudio:google/gemma-3-12b --tag gemma-3-12b --run 3 \
       --sets seed_questions
   ```

   `tables/answers.md` reports the mean over complete runs with the range in parentheses
   where the runs differ, and lists how many complete runs enter each cell.

5. Table VI: the records are found by composition and marked for the model
   (`--formula-match composition --link-formula`, stored in `results/composition_linked/`), and
   compared with the string match (`results/string/`) and with the composition match alone
   (`results/composition/`) on the questions with the usual formulas:

   ```bash
   python experiments/reproduce.py --answers-only --llm lmstudio:google/gemma-3-12b \
       --tag gemma-3-12b --formula-match composition --link-formula --modes rag \
       --sets seed_questions db_questions db_questions_conventional db_questions_shuffled
   python experiments/reproduce.py --answers-only --llm lmstudio:google/gemma-3-12b \
       --tag gemma-3-12b --formula-match string --modes rag --sets db_questions_conventional
   ```

   `results/composition_usual/` holds a variant that was dropped (`--usual-formula`, the usual
   formula in every card): it only helps when the question uses that same spelling.

Hardware used for the manuscript. The knowledge base, retrieval and grading run on the CPU; the
models were served by LM Studio:

* First answers (`results/answers_*`) and the reviews by the same three models: one NVIDIA RTX PRO 6000
  Blackwell GPU (96 GB of VRAM), queried from a desktop computer over the local network
  (`LMSTUDIO_HOST=http://<host>:1234`, directly or through an SSH tunnel). Times per answer in
  `tables/answers.md` are wall-clock times measured at that client.
* Table VI (`results/string/`, `results/composition/`, `results/composition_linked/`): one NVIDIA
  RTX 4090 GPU (24 GB of VRAM), LM Studio without interface (llmster 0.1.6-1, llama.cpp runtime
  2.89.0), all layers on the GPU, 8192 tokens of context per request and two to six requests at a
  time. Two rented machines were used, with the same versions and model files: the first ran
  Llama-3.1-8B, Gemma-3-12B, gpt-oss-20b and part of Mistral-Small-3.2 and Gemma-3-27B, the second
  the rest. They were shared with other users, so the times stored with these answers mean little.

Model files of Table VI, all from `lmstudio-community` on Hugging Face:

| Tag | File | SHA-256 |
|---|---|---|
| gemma-3-4b | `gemma-3-4b-it-Q4_K_M.gguf` | `be49949e48422e4547b00af14179a193d3777eea7fbbd7d6e1b0861304628a01` |
| qwen2.5-7b | `Qwen2.5-7B-Instruct-Q4_K_M.gguf` | `3e357ab3eda2c442f25c0080bb8998eedc05fd16ce1728eacff9ccc5c3d240c6` |
| llama-3.1-8b | `Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf` | `f2be3e1a239c12c9f3f01a962b11fb2807f8032fdb63b0a5502ea42ddef55e44` |
| gemma-3-12b | `gemma-3-12b-it-Q4_K_M.gguf` | `9610e3e07375303f6cd89086b496bcc1ab581177f52042eff536475a29283ba2` |
| gpt-oss-20b | `gpt-oss-20b-MXFP4.gguf` | `65d06d31a3977d553cb3af137b5c26b5f1e9297a6aaa29ae7caa98788cde53ab` |
| mistral-small-3.2-24b | `Mistral-Small-3.2-24B-Instruct-2506-Q4_K_M.gguf` | `9829cc54f2105c79499b783e81fbb476b610e91ee9373cc68334c267e49f6bbc` |
| gemma-3-27b | `gemma-3-27b-it-Q4_K_M.gguf` | `6a2cf008500636489eecfc09b96a85bc85832f9964f1a28745128901b5709326` |

Notes for whoever repeats these runs:

* The chat template inside the GGUF file of Llama-3.1-8B lacks the lines that set `tools` to none.
  Without tools, this runtime then adds instructions for function calls to the prompt, and the
  model answers in JSON. We used the same template with
  `{%- if not tools is defined or not tools %}{%- set tools = none %}{%- endif %}` in the model
  settings of LM Studio.
* LM Studio offers `google/gemma-3-27b` only as a QAT file in Q4_0. The Q4_K_M file was used
  instead, so that the three sizes of Gemma-3 have the same quantization.
* With automatic loading switched off and a single model loaded, LM Studio answers with that model
  whatever name is requested. Check in the server log which model answered; this was done for all
  answers of the second machine.
* The configuration `--formula-match composition --link-formula` was fixed after seeing answers of
  Llama-3.1-8B and Gemma-3-12B with simpler variants. Nothing was changed for the other models.

Review of the short list: `experiments/scripts/review_candidates.py` gives the twelve
candidates of Table III to a model with the records retrieved from the knowledge base (as
`llmatter2d predict` does) and asks for a verdict per candidate before any DFT, three runs per
model:

```bash
python experiments/scripts/review_candidates.py --llm lmstudio:meta-llama-3.1-8b-instruct \
    --tag llama-3.1-8b --run 1
python experiments/scripts/table_review.py   # verdicts against experiments/results/dft_summary.json
```

The answers are in `results/review_<tag>[_run<N>].json` and `.md`. The Llama-3.1-8B and
Gemma-3-12B runs used the server of the first answers; the gpt-oss-20b runs used a second
server with the same GPU model, because the first one failed to load gpt-oss at the time. The
other four models ran on the second RTX 4090 machine, after the DFT calculations, whose results
they did not receive. A run that gives no verdict for a candidate is left out of that candidate's count.

Knowledge-base snapshot: `python experiments/scripts/make_kb_snapshot.py` bundles the converted
records (`data/raw/*.jsonl`) and both indexed knowledge bases into
`dist/LLMatter2D-kb-<date>.zip`, with a README listing sources, licences (MC2D and
JARVIS-DFT data are CC BY 4.0), citations and SHA-256 checksums. The zip is attached to the
GitHub release v0.1.0; unzip it in the repository root to reproduce the benchmark without
downloading the databases again.

Grading: numerical answers are graded on the first value with the expected unit
(strict; for a range such as `20-40 meV`, the bound that carries the unit); the lenient
criterion, any value within tolerance, is also reported because closed-book answers often
list several candidate values. The parser reads LaTeX (also bold, `\mathbf{3.73~\text{\AA}}`),
powers of ten in HTML (`10<sup>6</sup> m/s`), units in words (`electron volts`) and decimal
commas, and an uncertainty (`0.23 ± 0.03 eV`) is not taken for a value; keywords are matched
after Unicode normalization (non-breaking hyphens);
refusals are detected with straight or typographic apostrophes. To re-apply the grader to
stored answers after a change: `llmatter2d regrade <results.jsonl> <questions.jsonl>`.

## Status of the results

* Figs. 2-3 and Tables II-III are final for the nearest-neighbour model and screening heuristic.
* Table V (2026-12-21) is computed on the full knowledge base (MC2D + JARVIS-2D + seed, 3799
  records, built on 2026-10-29). C2DB and 2DMatPedia can be added when their files are available.
* First answers (2026-11-05, `tables/answers.md`): complete for three models. Each has three runs
  on the curated questions (RAG and closed book), two retrieval-augmented runs on the database
  questions and one closed-book run on them. An interrupted pilot run of gpt-oss-20b (39 answers)
  is kept in `results/quick/seed_gpt-oss-20b_pilot.*` and is not part of the table.
* Table VI (2026-12-22): complete for the seven models. `results/models_summary.json` lists how
  many complete runs enter each cell.
* Table IV (2026-12-03): twelve candidates and five benchmarks. Five rows (Si, Ge and Sn on
  3.12^2, Ge and Sn on the kagome tiling) are provisional, because their relaxations were stopped
  too early; [dft/README.md](dft/README.md) says why, and how the runs were split between two
  machines.
* Review (2026-12-03; four more models on 2026-12-22): three runs per model, compared with that
  DFT table.
