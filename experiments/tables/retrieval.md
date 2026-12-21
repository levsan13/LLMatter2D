| Ranking | Bonus | database (300) R@1 | database (300) R@3 | database (300) R@8 | database (300) MRR@8 | usual formulas (300) R@1 | usual formulas (300) R@3 | usual formulas (300) R@8 | usual formulas (300) MRR@8 | curated (25) R@1 | curated (25) R@3 | curated (25) R@8 | curated (25) MRR@8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BM25 | none | 0.987 | 1.000 | 1.000 | 0.993 | 0.443 | 0.457 | 0.460 | 0.450 | 0.933 | 1.000 | 1.000 | 0.980 |
| BM25 + BGE-small | none | 0.983 | 0.997 | 1.000 | 0.990 | 0.480 | 0.513 | 0.547 | 0.500 | 0.893 | 0.960 | 1.000 | 0.947 |
| hashing | none | 0.253 | 0.383 | 0.533 | 0.339 | 0.157 | 0.233 | 0.293 | 0.204 | 0.773 | 1.000 | 1.000 | 0.887 |
| hashing | string | 1.000 | 1.000 | 1.000 | 1.000 | 0.457 | 0.460 | 0.460 | 0.458 | 0.973 | 1.000 | 1.000 | 1.000 |
| hashing | composition | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.973 | 1.000 | 1.000 | 1.000 |
| BGE-small | none | 0.740 | 0.867 | 0.943 | 0.813 | 0.457 | 0.593 | 0.707 | 0.538 | 0.773 | 0.920 | 0.960 | 0.863 |
| BGE-small | string | 0.997 | 1.000 | 1.000 | 0.998 | 0.553 | 0.650 | 0.727 | 0.608 | 0.813 | 0.960 | 1.000 | 0.900 |
| BGE-small | composition | 0.997 | 1.000 | 1.000 | 0.998 | 0.993 | 1.000 | 1.000 | 0.997 | 0.813 | 0.960 | 1.000 | 0.900 |

Knowledge base: 3799 records. R@k = recall@k; MRR over the top 8. Bonus: 0.25 for records of the material named in the question, its formula matched as a string or as a composition. BM25 + BGE-small: reciprocal rank fusion.
