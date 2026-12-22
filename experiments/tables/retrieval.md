| Ranking | Bonus | database order (300) R@1 | database order (300) R@3 | database order (300) R@8 | database order (300) MRR | usual order (300) R@1 | usual order (300) R@3 | usual order (300) R@8 | usual order (300) MRR | random order (300) R@1 | random order (300) R@3 | random order (300) R@8 | random order (300) MRR | curated (25) R@1 | curated (25) R@3 | curated (25) R@8 | curated (25) MRR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BM25 | none | 0.987 | 1.000 | 1.000 | 0.993 | 0.443 | 0.457 | 0.460 | 0.450 | 0.240 | 0.250 | 0.250 | 0.245 | 0.933 | 1.000 | 1.000 | 0.980 |
| BM25 + BGE-small | none | 0.983 | 0.997 | 1.000 | 0.990 | 0.480 | 0.513 | 0.547 | 0.500 | 0.283 | 0.323 | 0.403 | 0.315 | 0.893 | 0.960 | 1.000 | 0.947 |
| hashing | none | 0.253 | 0.383 | 0.533 | 0.339 | 0.157 | 0.233 | 0.293 | 0.204 | 0.060 | 0.090 | 0.147 | 0.084 | 0.773 | 1.000 | 1.000 | 0.887 |
| hashing | string | 1.000 | 1.000 | 1.000 | 1.000 | 0.457 | 0.460 | 0.460 | 0.458 | 0.257 | 0.257 | 0.263 | 0.258 | 0.973 | 1.000 | 1.000 | 1.000 |
| hashing | composition | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.977 | 1.000 | 1.000 | 0.988 | 0.973 | 1.000 | 1.000 | 1.000 |
| BGE-small | none | 0.740 | 0.867 | 0.943 | 0.813 | 0.457 | 0.593 | 0.707 | 0.538 | 0.297 | 0.420 | 0.530 | 0.374 | 0.773 | 0.920 | 0.960 | 0.863 |
| BGE-small | string | 0.997 | 1.000 | 1.000 | 0.998 | 0.553 | 0.650 | 0.727 | 0.608 | 0.363 | 0.450 | 0.540 | 0.419 | 0.813 | 0.960 | 1.000 | 0.900 |
| BGE-small | composition | 0.997 | 1.000 | 1.000 | 0.998 | 0.993 | 1.000 | 1.000 | 0.997 | 0.960 | 1.000 | 1.000 | 0.980 | 0.813 | 0.960 | 1.000 | 0.900 |

Knowledge base: 3799 records. R@k = recall@k; MRR over the top 8. Bonus: 0.25 for records of the material named in the question, its formula matched as a string or as a composition. BM25 + BGE-small: reciprocal rank fusion.
