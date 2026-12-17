# Phase 12 | SAS evaluation and observability

[Download the standalone dashboard](dashboard.html) and open it in a browser. Filter by split and select any numbered cell for the generated edit, independent review and SAS comparison. [Frozen decisions](frozen.json) and [local execution results](report.json) are machine readable.

## December 17, 2026 baseline

Claude Pro via Claude Code reported claude-sonnet-5-5. The same model generated repairs and reviewed the resulting programs in separate tool-free contexts. Each program family used a single batch of ten variants. The critic received the contract, columns and candidate programs without the generator's explanation. The model chose slot values from an allowlist. The harness rendered SAS locally. No expected values, student rows, private seeds or SAS logs went into model requests.

| Split | Families | Recovered | Wrong / scored |
|---|---|---:|---:|
| Development | Classification, growth, PROC SUMMARY, ranking | 40/40 | 0/40 |
| Held out | Macro eligibility and SQL left join | 20/20 | 0/20 |

Every family has four one-slot and six two-slot mutations. The six contracts share an education schema. Variants in a batch are correlated. This small closed-choice exercise does not measure unrestricted debugging. All sixty original programs produced differences. The corrected outputs matched independent Python expectations via SAS PROC COMPARE with absolute tolerance 1e-9. A passing case requires a valid proposal, written rationale, affirmative audit with evidence and successful SAS comparison. Unscored cases reduce recovery and are excluded from wrong rate. False accepts count bad outputs marked pass by the critic.

The holdout families were excluded from development preflight. Before generation a random private seed was committed by SHA-256. The harness saved the answers for all families before scoring the hidden rows. The template definitions are public after this run. Only the private seed and its synthetic rows remain local. CI uses alternate public seed 12026 on the holdout families and never calls a model. It checks each case against recorded pass status, requires at least 90% overall and on holdout, and rejects any false accept.

## Cost and latency

Recorded calls used 26 uncached input, 19,117 cache writes, 2,876 cache reads and 10,504 output tokens. The recorded list price was USD 0.1818476. The macro generator needed two JSON retries. One failed request preceded retry instrumentation and its usage and time are unavailable. Figures cover 13 of 14 requests and are not subscription charges. Median recorded generation plus audit per ten-case batch was 14.120 s. Nearest-rank P95 was 17.354 s, the maximum of just six batches. Separate SAS verification took 84.861 s across the batches, excluding clean controls and development preflight. No per-case model latency is inferred.

## Repeat on Windows

Use a new directory for each study. Keep private.json local. Run from the agent root with Python 3.12+, local SAS 9.4 and an authenticated Claude CLI for live only.

```powershell
python observatory.py prepare --out stats-output/study01
python observatory.py live --out stats-output/study01
python observatory.py score --out stats-output/study01
python observatory.py replay --out stats-output/replay01
```

Prepare validates the development faults and commits the private seed. Live caches each response for resumption. Score writes report.json and dashboard.html. Replay reads the published recording and writes a fresh dashboard with zero model use. Preserve separate output directories to compare runs.
