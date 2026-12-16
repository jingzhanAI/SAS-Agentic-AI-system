# SAS Repair Agent

An agent that fixes failing pull requests in a SAS repository. It uses the Claude API with tool use and is meant to run against **[SAS-Workflow-Automation](https://github.com/jingzhanAI/SAS-Workflow-Automation)** (default target).

For one pull request it loops, at most 3 times: read the CI logs, let the model inspect the SAS files with tools, check the change against the guardrails, commit it to the pull request branch, wait for CI, and retry on a new failure. If it cannot fix the problem safely it comments on the pull request and stops. It never merges.

If the pull request branch is behind `main`, it first merges `main` into the branch and waits for CI to run again, because CI tests the pull request merged into `main`.

## Diagnosis before repair

[Diagnosis](../diagnosis_agent/) inspects each failure before the model proposes a change.
Non-code or uncertain failures stop the loop. Add `--diagnosis-model MODEL_ID` for an
optional independent model veto. Read `diagnosis_result.json` beside the repair and audit reports.

## Layout

- [Repair Agent](agent.py) generates candidate edits under [guardrails](../../shared/guardrails.py).
- [Orchestrator](../../orchestrator/workflow.py) handles the PR lifecycle, commits and CI.
- [Usage notes](usage.md) explain the permissions and simulation commands.
- [Tests](../../tests/) use fake GitHub and model clients.

## Use

Run all commands from the repository root.

```powershell
pip install -r requirements.txt
$env:GITHUB_TOKEN = "github_pat_..."     # target repository only: Contents and Pull requests read/write, Actions read
$env:ANTHROPIC_API_KEY = "sk-ant-..."
python -m orchestrator --pr 24 --required-workflow 12345 --dry-run     # show the proposed fix, commit nothing
python -m orchestrator --pr 24 --required-workflow 12345               # commit it
```

Optional: `GITHUB_REPOSITORY` (default `jingzhanAI/SAS-Workflow-Automation`), `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`).

Run the tests from the repository root:

```powershell
python -m unittest discover -s tests
```

## Results

See the "What I tested" table in the [SAS-Workflow-Automation README](https://github.com/jingzhanAI/SAS-Workflow-Automation#the-sas-repair-agent).

## Required checks and audit

Replace 12345 with a numeric workflow ID from the target repository.
Use `gh workflow list --repo jingzhanAI/SAS-Workflow-Automation` to find IDs.
Repeat `--required-workflow` for each required PR workflow. All observed PR workflows must succeed.
Use `--required-job "12345:Run SAS"` for each required job by exact name, including matrix suffixes.
Missing checks stop repair after a wait. Skipped, cancelled and unknown results stop immediately.
These inputs do not discover branch protection settings or third-party checks.

Local rules run after a successful repair. Add `--audit-model MODEL_ID` to send
the original and final changed files to Anthropic in a separate request.
The CLI exits 2 for a flag or unresolved requested model review. Rules alone cannot approve a change.
