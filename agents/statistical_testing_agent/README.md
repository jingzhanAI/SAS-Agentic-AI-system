# Statistical Testing Agent

Validate descriptive statistics for one numeric column per run. A trusted baseline is the reference for both engines. No model decides the verdict.

## Run locally

From the repository root, run the synthetic [CSV](../../evaluation/data_quality/data.csv) against the [baseline](../../evaluation/statistics/baseline.json).

```powershell
python -m agents.statistical_testing_agent evaluation/data_quality/data.csv evaluation/statistics/baseline.json --output-dir stats-output
python evaluation/statistics_benchmark.py
```

On a Windows machine with an active SAS 9.4 license, run the dual check and the SAS-enabled benchmark.

```powershell
$sas = "C:\Program Files\SASHome\SASFoundation\9.4\sas.exe"
python -m agents.statistical_testing_agent evaluation/data_quality/data.csv evaluation/statistics/baseline.json --output-dir stats-output --sas-exe $sas
python evaluation/statistics_benchmark.py --sas-exe $sas
```

Use a trusted executable and a private output directory. The second benchmark launches SAS for 13 valid numeric inputs. Seven invalid fixtures are rejected before execution. The [offline report](../../evaluation/statistics/example_report.md) records Python results only. A successful licensed SAS run is still pending.

## Five-stage workflow

Add `--stats-baseline <trusted.json>` to the [data quality workflow](../data_quality_agent/).
Both stages read `<quality-dir>/<full-head-sha>/data.csv`. Enable `--sas-exe` to require SAS.
Use immutable exports, protected baselines and a separate output directory per concurrent run.
The orchestrator runs statistics after data quality on green CI, including already-green PRs.
Independent findings remain visible even if another stage flags an issue. Dry runs and incomplete CI skip statistics.

## What is checked

The JSON baseline names the column and all seven expected metrics. Numeric CSV data use a decimal point.
Blank values, dot, dot underscore and dot-letter SAS missing codes are excluded and counted.
At least two finite observations are required. Counts use exact equality. Other metrics use absolute tolerance 1e-8.

| Metric | Independent Python calculation | SAS calculation |
| --- | --- | --- |
| n, nmiss | Count nonmissing and missing rows | N and NMISS |
| mean | statistics.mean | MEAN |
| std | statistics.stdev with denominator N minus 1 | STD with VARDEF=DF |
| min, max | min and max | MIN and MAX |
| total | math.fsum | SUM |

Python normalizes a single CSV column into numeric tokens shared by both engines. The statistics are independent, but parsing is shared. The check cannot detect errors common to both inputs.
The [batch program](compare.sas) runs PROC MEANS and PROC COMPARE, captures SYSINFO immediately and produces ODS HTML.
See [SAS comparison methods](https://support.sas.com/documentation/cdl/en/proc/65145/HTML/default/n04714wiqe78lln1dib6b2h0efoq.htm).
Python also compares each SAS value against its own result and the baseline.

## Reports and outcomes

The JSON result and Markdown table contain aggregate metrics. A completed SAS batch adds a uniquely named HTML file referenced by `ods_file`. Retain the files privately.

| Status | Meaning |
| --- | --- |
| passed | Both engines agree with each other and the baseline, and SYSINFO is zero |
| python_only | Python agrees with the baseline, SAS was not requested |
| failed | Metric mismatch or nonzero SYSINFO |
| error | Input error, insufficient data or SAS batch failure |
| not_run | Stage disabled or skipped |

Failed checks and errors return exit code 4. A requested SAS run cannot silently fall back to Python-only success. Human approval remains required.
