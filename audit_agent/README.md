# Audit Agent

The Repair Agent generates changes. The Audit Agent critiques the cumulative change after CI succeeds. It receives the original and final contents of changed SAS files and the final commit SHA. It has no GitHub tools and cannot edit, commit, approve or merge.

## Example

A repair changes `sum(amount) as total_amount` to `mean(amount) as total_amount`. Both expressions can execute. The aggregation rule reports the changed operation even when the optional model thinks it is safe.

| Signal | Result |
| --- | --- |
| Any rule or model flags a risk | `flagged` |
| No flags and independent model reports no issue | `no_issue_found` |
| No flags and model disabled, uncertain or unavailable | `needs_review` |
| CI has not succeeded on a repair | `pending` |

A human must confirm business intent in every case. The patterns in [critic.py](critic.py) compare text in joins, aggregations, filtering, grouping, missing-value handling, column declarations and duplicate handling. Comments or formatting may trigger them. They can miss changed operands, macros and effects on downstream programs.

## Run

Follow the [Repair Agent setup](../repair-agent/README.md). Run from `repair-agent/` with the target workflow ID and exact job name. Replace the examples below with your own values.

```powershell
python agents/repair_agent.py --pr 24 --required-workflow 12345 --required-job "12345:Run SAS" --critic-model $env:ANTHROPIC_MODEL
```

This is a live repair command that can commit changes to a PR. Omit the critic option to run only local rules after CI. Enabling the option sends the changed files to Anthropic in a fresh request and incurs model usage. A dry run stops before commit and audit.

For offline tests from the repository root, install dependencies from `repair-agent/agents/requirements.txt` and run `python -m unittest discover -s repair-agent/tests -v`.

## Read the report

Each line of the local `repair_log.jsonl` is a versioned JSON result. It can contain source snippets and should stay private. The legacy `outcome=fixed` means CI passed on a repair. Read `ci_status` and `semantic_status` separately. Check `audit.reviewed_sha` against the current PR head before using any findings.

Example fields from a flagged repair

```json
{
  "schema_version": "1.0",
  "agent": "repair",
  "ci_status": "success",
  "semantic_status": "flagged",
  "attempt_history": [
    {"attempt": 1, "reason": "Correct invalid expression", "files": ["10_totals.sas"], "base_sha": "abc123", "sha": "def456", "ci_status": "success"}
  ],
  "audit": {
    "agent": "audit",
    "reviewed_sha": "def456",
    "status": "flagged",
    "critic": "disabled",
    "findings": [{"file": "10_totals.sas", "rule": "aggregation", "before": ["sum("], "after": ["mean("]}],
    "human_approval_required": true
  },
  "human_approval_required": true
}
```
