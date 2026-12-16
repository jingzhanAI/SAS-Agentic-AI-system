# Audit Agent

The Repair Agent generates changes. The Audit Agent critiques the cumulative change after CI succeeds. It receives the original and final changed SAS files, repair reasons, affected paths and final commit SHA. It has no GitHub tools and cannot edit, commit, approve or merge.

## Example

A repair changes `sum(amount) as total_amount` to `mean(amount) as total_amount`. Both expressions can execute. The aggregation rule reports the changed operation even when the optional model thinks it is safe.

| Signal | Result |
| --- | --- |
| Any rule or model flags a risk | `flagged` |
| No flags and independent model reports no issue | `no_issue_found` |
| No flags and model disabled, uncertain or unavailable | `needs_review` |
| CI has not succeeded on a repair | `pending` |

A human must confirm business intent in every case. The patterns in [semantic_rules.py](semantic_rules.py) compare text in joins, aggregations, filtering, grouping, missing-value handling, column declarations and duplicate handling. Comments or formatting may trigger them. They can miss changed operands, macros and effects on downstream programs.

## Run

Follow the [Repair Agent setup](../repair_agent/README.md). Run from the repository root with the target workflow ID and exact job name. Replace the examples below with your own values.

```powershell
python -m orchestrator --pr 24 --required-workflow 12345 --required-job "12345:Run SAS" --audit-model $env:ANTHROPIC_MODEL
```

This is a live repair command that can commit changes to a PR. Omit the critic option to run only local rules after CI. Enabling the option sends the changed files to Anthropic in a fresh request and incurs model usage. A dry run stops before commit and audit.

For offline tests from the repository root, install dependencies from `requirements.txt` and run `python -m unittest discover -s tests -v`.

## Read the report

Use `--output-dir` with a separate private directory for each concurrent repair.
Files include source code. Keep them out of public artifacts and version control.

| File | Contract |
| --- | --- |
| `repair_log.jsonl` | Appends one record per completed run. Existing readers still see `outcome=fixed` for CI success after repair. |
| `repair_result.json` | Latest repair with `outcome=ci_passed_pending_review` on CI success after repair, original and final snapshots, and per-attempt diffs, reasons, SHAs and CI outcomes. |
| `audit_result.json` | Latest audit with findings, critic verdict and evidence when available. Pending with no reviewed SHA when no review ran. |

Schema 2.0 separates `ci_status` from `semantic_status`. The new repair outcome describes the handoff to human review even when the critic has already flagged a risk. Legacy Python callers can read the new value via `repair_status`.
Files are replaced individually. Match `run_id`, PR and commit SHA before consuming paired results.
The reviewed SHA must still equal the current PR head. A dry run has no reviewed commit.

## Independent audit

Run from the repository root. The first command reads the repair artifact and prints a fresh JSON review.
The second also sends changed code and reasons to the configured Anthropic model. Neither command edits
the artifact or calls GitHub.

```powershell
python -m agents.audit_agent repair_result.json
python -m agents.audit_agent repair_result.json --model $env:ANTHROPIC_MODEL
```

The [system prompt](prompts.py) and [ten rule families](semantic_rules.py) are shared with the integrated reviewer.
The critic receives one new message and no tools or generator conversation. A model failure
cannot clear a rule finding. A clean rule scan without a model still requires human review.


## Migration

The old `python -m review_agent` command forwards to the Audit Agent.
The CLI accepts `--critic-model` as an alias for the orchestrator's `--audit-model`.
The legacy `review_result.json` mirrors the audit with its original agent label.
Existing v2 fields such as `reviewed_sha` and human review states are unchanged.
