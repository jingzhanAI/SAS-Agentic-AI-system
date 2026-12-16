# Data Quality Agent

This read-only stage evaluates a UTF-8 comma-separated export of one SAS output table.
Rules decide the result. An optional independent Anthropic call explains failed checks.
No row values are included in the prompt or report. Column names, thresholds and aggregate
measurements can still be sensitive.

## Run the example

From the repository root with Python 3.10+, run the local checks without GitHub or API keys.

```sh
python -m agents.data_quality_agent evaluation/data_quality/data.csv evaluation/data_quality/rules.json --output data_quality_result.json
python evaluation/data_quality_benchmark.py
```

The [four-row baseline](../../evaluation/data_quality/data.csv) passes all seven configured checks.
The [benchmark](../../evaluation/data_quality_benchmark.py) applies [20 labeled mutations](../../evaluation/data_quality/cases.json)
to temporary copies. It compares status and failed rule types. The SAS export program and live model
are outside this offline evaluation.

## Connect the workflow

1. Maintain a trusted JSON rule list separately from the output. Start with the [sample rules](../../evaluation/data_quality/rules.json).
2. Have the CI runner publish the UTF-8 export to a location the orchestrator can read before CI reports success.
   Use `quality-exports/<full PR head SHA>/data.csv`. Create the SHA directory first.
   The [example SAS program](../../evaluation/data_quality/export_demo.sas) writes synthetic data to the
   path in `DQ_EXPORT` and replaces any existing file there. Adapt the input dataset for actual use.
3. Add `--quality-dir quality-exports --quality-rules evaluation/data_quality/rules.json` to the
   [orchestrator command](../repair_agent/README.md). Replace the example rules for real tables.
   The workflow reads a local or shared directory. It does not fetch GitHub artifacts or run SAS.
   Use fresh, access-controlled exports for each run. A directory name alone cannot verify provenance.
4. Optionally add `--quality-model MODEL_ID` to the workflow or `--model MODEL_ID` to the standalone
   command. Model failure leaves the rule verdict unchanged.

The stage runs after Audit even when Audit flags a change, so both findings remain visible.
Already-green PRs skip code repair and can still check data. Failed CI and dry runs skip the stage.
The orchestrator writes `data_quality_result.json` with PR, run ID, checked SHA, status and checks.
The standalone CLI prints JSON and only writes a file when requested.

## Rule contract

Each object specifies a type and severity (`critical`, `warning` or `info`).
Column checks require `column`. Column names are case-insensitive. Cell values are trimmed.
Blank cells, a dot, dot followed by A through Z, and dot underscore count as SAS missing values.

| Type | Parameters | Observed value |
| --- | --- | --- |
| missing_rate | max fraction from 0 to 1 | Missing count divided by rows |
| unique | column | Excess nonmissing occurrences, compared as exact strings |
| numeric | column | Nonmissing values that cannot parse as finite numbers |
| range | min and max, inclusive | Nonmissing values outside the bounds or invalid numbers |
| row_change | positive integer baseline and nonnegative fractional tolerance | Absolute relative change from baseline |
| join_rows | expected integer output count | Actual output rows compared with the expected count |

Use a missing-rate rule alongside unique or range checks. Join row counts detect count changes only.
Export unformatted numeric values. The reader loads one table into memory.
An empty table, ambiguous headers, wrong row width, missing column or invalid rule file gives `error`.

## Decision

The highest failing severity wins. Warnings, critical results and errors return exit code 3 for manual investigation.
Informational findings do not block. `passed` means every configured check passed.
`not_run` is distinct from a pass. The independent audit decision still applies, and humans approve merges.
