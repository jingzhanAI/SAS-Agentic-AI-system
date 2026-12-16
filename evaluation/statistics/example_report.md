# Statistical validation

**python_only** · comparison_completed

Commit `local`

Python **passed** · SAS **not_run**

Absolute tolerance 1e-8. Counts must match exactly. Sample standard deviation uses N−1.

| Metric | Baseline | Python | SAS | Python absolute error | Python vs baseline | SAS vs both |
|---|---:|---:|---:|---:|---|---|
| n | 4 | 4 | — | 0 | PASS | — |
| nmiss | 0 | 0 | — | 0 | PASS | — |
| mean | 45.75 | 45.75 | — | 0.0 | PASS | — |
| std | 20.402205763103165 | 20.402205763103165 | — | 0.0 | PASS | — |
| min | 18 | 18.0 | — | 0.0 | PASS | — |
| max | 65 | 65.0 | — | 0.0 | PASS | — |
| total | 183 | 183.0 | — | 0.0 | PASS | — |

A human must verify the baseline and approve any merge.
