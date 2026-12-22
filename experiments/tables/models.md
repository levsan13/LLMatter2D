| Model | No retrieval: curated | No retrieval: database | Curated | Database order | Random order | Usual order: string | Usual order: composition | Usual order: marked | Answers with a citation | Citations precise |
|---|---|---|---|---|---|---|---|---|---|---|
| Gemma-3-4B (Q4_K_M) | 17.3 (16.0-20.0, 3 runs) | 6.7 | 96.0 (3 runs) | 98.3 | 95.7 | 49.0 | 95.0 | 96.3 (2 runs) | 97.7 | 75.1 |
| Qwen2.5-7B-Instruct (Q4_K_M) | 40.0 (3 runs) | 3.3 | 92.0 (3 runs) | 99.0 | 95.7 | 50.0 | 96.0 | 98.5 (98.3-98.7, 2 runs) | 90.7 | 97.4 |
| Llama-3.1-8B-Instruct (Q4_K_M) | 54.7 (48.0-64.0, 3 runs) | 0.7 | 100.0 (3 runs) | 99.7 (99.3-100.0, 2 runs) | 98.0 (97.3-98.7, 2 runs) | 48.7 | 96.3 | 99.2 (99.0-99.3, 2 runs) | 97.2 | 96.7 |
| Gemma-3-12B (Q4_K_M) | 32.0 (28.0-36.0, 3 runs) | 4.3 | 100.0 (3 runs) | 100.0 (2 runs) | 97.2 (97.0-97.3, 2 runs) | 49.7 | 96.0 | 98.8 (98.7-99.0, 2 runs) | 100.0 | 93.4 |
| gpt-oss-20b (MXFP4) | 90.7 (88.0-96.0, 3 runs) | 7.0 | 100.0 (3 runs) | 99.7 (99.3-100.0, 2 runs) | 97.3 (96.3-98.3, 2 runs) | 48.3 | 73.7 | 96.5 (96.3-96.7, 2 runs) | 88.0 | 99.7 |
| Mistral-Small-3.2-24B (Q4_K_M) | 80.0 (76.0-84.0, 3 runs) | 9.7 | 100.0 (3 runs) | 100.0 | 99.3 | 48.3 | 100.0 | 100.0 (2 runs) | 100.0 | 99.5 |
| Gemma-3-27B (Q4_K_M) | 42.7 (40.0-48.0, 3 runs) | 7.3 | 100.0 (3 runs) | 100.0 | 100.0 | 51.3 | 98.7 | 100.0 | 100.0 | 91.1 |

Accuracy in %, first value stated; mean over the complete runs, with their range. Curated: 25 questions; database: 300 questions, with the formulas in the order of the database, in the usual order (IUPAC) and in a random order. Usual order: records found by string match, by composition match, and by composition match with the matching records marked for the model (the setting of the other columns with retrieval). Citations: usual order, marked. k = 8, temperature 0.2.
