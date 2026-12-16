# SAS Repair Agent usage

Run the following commands from the repository root. The workflow fixes a failing pull request on its own: it reads the CI failure logs, inspects the
SAS programs with tools, commits a fix to the PR branch, waits for CI, and retries
up to 3 times. It never merges; a person reviews and merges.

```
python -m orchestrator --pr 13 --required-workflow 12345 --dry-run   # show the proposed fix only
python -m orchestrator --pr 13 --required-workflow 12345             # commit the fix and wait for CI
```

Setup (PowerShell): `pip install -r requirements.txt`, then set
`GITHUB_TOKEN` (fine-grained, this repository only: Contents and Pull requests
read/write, **Actions read**) and `ANTHROPIC_API_KEY`. Optional: `ANTHROPIC_MODEL`.

What the model decides: what to change. What plain Python enforces (`guardrails.py`):
only existing `NN_name.sas` files in the repository root may be edited (never workflows,
CI scripts or notes), no OS-command or network statements, no deleting most of a
program, 3 attempts maximum, same-repository PRs only, no merging.
Lint rule R6 (`ci/lint_sas.py`) blocks the same statements for everyone.

Before it starts, the agent checks that the PR branch contains the latest `main`. CI tests
the PR *merged into* main, so a branch that is behind hides files from the agent. If it is
behind, the agent does what the "Update branch" button does (merges main into the PR
branch), waits for CI to run on the result, then works. On a merge conflict it stops and
asks for a person. `--dry-run` only warns and never touches the branch.

Each run appends one line to `repair_log.jsonl` (outcome, attempts, tokens, seconds,
whether the branch was updated).

Test it: `python tools\simulate_team.py --wave 4` opens 4 PRs with bugs that have no
prepared fix, then run the agent on each. Unit tests (fake GitHub and fake model, no
network): `python -m unittest discover -s tests -v`.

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
