# Diagnosis Agent

Before each proposed SAS edit the repair loop gathers all failed job logs for the current PR commit. Diagnosis scans those logs before the repair prompt is shortened. It returns one primary category, bounded evidence by category, reported SAS file names, a recommended check and a routing decision. These are hypotheses based on logs. Confirm ambiguous causes against the source and schema.

| Category | Route | Example |
| --- | --- | --- |
| syntax, variable, lint | Repair | Missing column, syntax diagnostic, lint R2–R4 |
| permission, environment | Human | Access denied, runner offline |
| policy, dependency | Human | Prohibited statement, missing dataset |
| data_quality | Human | Invalid numeric data, duplicate BY values |
| unknown | Human | Empty logs, unrecognized errors or unclassified failed job |

A blocker takes priority over a repairable symptom. Diagnosis has no repository tools.
The optional model receives selected evidence, file names and the proposed category.
Its independent prompt lets it veto an edit. It cannot authorize a blocked category.
Malformed responses and model failures route to a person. Keep sensitive log content private.

## Try it locally

From the repository root, use Python 3.10 or later. These commands work offline.

```powershell
python -m diagnosis_agent path/to/sas.log
python evaluation/diagnosis_benchmark.py
python evaluation/benchmark.py
```

For optional model analysis, install the [repair dependencies](../repair-agent/agents/requirements.txt),
set `ANTHROPIC_API_KEY` and add `--model MODEL_ID` to the first command.

## PR workflow

Follow [Repair Agent setup](../repair-agent/README.md). Run from the repository root.
Replace the example PR, workflow ID and job name with values from the target repository.

```powershell
python repair-agent/agents/repair_agent.py --pr 24 --required-workflow 12345 --required-job "12345:Run SAS" --output-dir private-run --dry-run
```

Dry run can call the repair model but stops before committing or running Review.
Removing the dry-run option permits PR updates and commits. Add
`--diagnosis-model MODEL_ID` and `--critic-model MODEL_ID` for independent Anthropic requests.
The default diagnostic and review paths are local rules. The repair generator uses Anthropic.

Each new failed commit gets a fresh diagnosis, including the final failed attempt.
The repair budget still applies even if the last diagnosis recommends repair.
Review runs only after a repair passes CI and checks all edits together.
A human decides whether to merge.

## Results

Use a private output directory per concurrent run. Each completed run writes
`diagnosis_result.json`, `repair_result.json`, `review_result.json` and appends
`repair_log.jsonl`. Match the run ID and PR across files. The diagnosis refers to
the failing SHA, while the review refers to the repaired SHA. The shared CI status
describes the final run outcome. Read diagnosis_history for earlier failures.
When no diagnosis ran, category is `not_run`. The standalone command prints its
diagnosis to stdout without creating PR artifacts.

## Evaluation limits

The [27 labeled fixtures](../evaluation/diagnosis_cases.json) exercise the real routing
loop with fake GitHub, scripted repair output and simulated CI. Nine route to Repair
and 18 require human intervention. The benchmark deliberately reuses one SAS program
to isolate routing from code generation. One synthetic edit replaces SUM with MEAN.
The critic should flag it despite the scripted successful CI result. These tests
do not measure live model quality, SAS execution or generalization to production logs.
