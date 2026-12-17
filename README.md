# Enterprise SAS Multi-Agent AI System for Automated Code Repair, Data Quality and Statistical Validation

AI agents that help a team diagnose, repair, audit and check the outputs of **SAS 9.4** code inside a CI/CD pipeline. They work on pull requests: they read what failed, propose a fix or a report, and hand the result to a person.

> **AI proposes, people merge, scripts deploy.**

## Phase 13 historical monitoring

[Usage export](usage_report.py) separates generation and audit costs, including cache reads and writes. It reconciles recorded totals and refuses replay results. Run `python usage_report.py stats-output/study01 --version study01 --out stats-output/study01-usage.json` after scoring a live study. Import the aggregate with [SAS Workflow history](https://github.com/jingzhanAI/SAS-Workflow-Automation/blob/main/docs/monitoring.md). Keep private seeds outside Git.

The [repeat study](evaluation/phase13/report.json) used the same 60 variants, a fresh holdout seed and separate Claude Pro contexts. All 60 passed. [Recorded decisions](evaluation/phase13/frozen.json) contain no hidden rows.

## Phase 12 evaluation dashboard

[Explore 60 SAS fault variants](evaluation/phase12/) across six families including 20 held-out cases. The [offline dashboard](evaluation/phase12/dashboard.html) shows repairs, critic evidence, SAS outcomes, recorded token costs and latency. Download the HTML and open it locally. [Run the evaluation](observatory.py) or replay the decisions without a model login.

## Phase 11 live SAS repair evaluation

[Results and reproduction](evaluation/phase11.md) cover five bounded SQL faults, ten live Claude calls and one independent negative control. All five repaired queries matched the SAS reference. The critic flagged a separate wrong join. CI replays the recorded decisions against local SAS without credentials.

## Phase 10 release integration

[release_gate.py](release_gate.py) is the five-agent CLI used by the [Windows SAS workflow](https://github.com/jingzhanAI/SAS-Workflow-Automation/blob/main/.github/workflows/sas-ci.yml). The workflow pins this repository by full commit. Run from a clean agent checkout after the workflow's CI profile has produced evidence for the same SHA.

```powershell
$root = "../SAS-Workflow-Automation"
$env:GITHUB_SHA = git -C $root rev-parse HEAD
python release_gate.py $root --sha $env:GITHUB_SHA
```

The default path requires only Python and local SAS. Data Quality and Statistical Testing verify the actual school export. Diagnosis, Repair and Audit exercise a syntax failure in an isolated copy of 01_prep.sas. Only a restoration matching the reference can execute. A SAS rerun and exact PROC COMPARE must pass. On an upstream failure use --failed for triage and a possible proposal. This always exits unsuccessfully. Real changes require human review.

For trusted synthetic data only, install requirements.txt, provide ANTHROPIC_API_KEY privately and pass --model with an accessible model ID to opt in to external review and generation. The CLI supplies a single in-memory SAS file to Repair. Audit has no write tools. Model responses cannot approve deployment. The CI default makes no model requests. See [release evidence](https://github.com/jingzhanAI/SAS-Workflow-Automation/blob/main/docs/phase10.md).

Part of my [Agentic AI System](https://github.com/jingzhanAI/Agentic-AI-system) portfolio. The pipeline these agents run in (lint rules, a real SAS run on a self-hosted Windows runner, approved and versioned releases, rollback) is in **[SAS-Workflow-Automation](https://github.com/jingzhanAI/SAS-Workflow-Automation)**, whose README has screenshots and the test results.

## Agents

I am building them one at a time. An agent is added only when it has tests and has been judged on planted problems.

| # | Agent | What it does | Status |
| --- | --- | --- | --- |
| 1 | [Diagnosis Agent](agents/diagnosis_agent/) | Classifies failed jobs and routes each attempt to Repair or a human | Implemented and tested offline |
| 2 | [**Repair Agent**](agents/repair_agent/) | Reads the CI logs of a failing pull request, commits a minimal fix (up to 3 attempts), or gives up and asks a person | **Built and tested** |
| 3 | [Audit Agent](agents/audit_agent/) | Checks cumulative repairs for semantic risk | Rules implemented, optional LLM critic tested with mocks |
| 4 | [Data Quality Agent](agents/data_quality_agent/) | Applies configurable checks to SAS CSV exports | Implemented and tested offline |
| 5 | [Statistical Testing Agent](agents/statistical_testing_agent/) | Python recalculation, SAS PROC COMPARE and statistical reports | Python verified offline, licensed SAS validation pending |

## How the agents work together

**Diagnosis → Repair → Audit → Data Quality → Statistical Testing**

```mermaid
flowchart LR
    A[Failed PR checks] --> B[Diagnosis]
    B -->|Code issue| C[Repair]
    B -->|Blocked or unknown| H[Human]
    C --> D{CI}
    D -->|Failure| B
    D -->|Success| E[Audit]
    D -->|Incomplete or cancelled| H
    E --> F[Data Quality]
    F --> I[Statistical Testing]
    I --> H
    G[Already green PR] --> F
```

Diagnosis checks every failed job before each attempt. Repair stops after at most three commits.
The final failure still gets a diagnosis for human handoff.

**Generator-Critic Pattern.** The Repair Agent proposes and commits a bounded fix on the PR branch.
After CI succeeds, the Audit Agent compares the original SAS files with the final version across all attempts.
A separate model call is optional. A person decides whether to merge.

| Component | Responsibility |
| --- | --- |
| [Diagnosis Agent](agents/diagnosis_agent/) | Identifies likely causes and can stop automatic edits |
| [Repair Agent](agents/repair_agent/) | Generates a bounded patch using SAS file tools |
| [Audit Agent](agents/audit_agent/) | Returns risk findings with no repository access |
| [Data Quality Agent](agents/data_quality_agent/) | Checks the export for the exact CI commit and reports aggregate findings |
| [Statistical Testing Agent](agents/statistical_testing_agent/) | Checks seven metrics against a trusted baseline and reports SAS and Python results separately |
| [Orchestrator](orchestrator/workflow.py) | Runs the five stages, submits commits, waits for CI and publishes results |
| [Shared services](shared/) | GitHub API, CI checks, edit guardrails and SAS log extraction |
| [Case studies](case-studies/) | Offline demonstrations using synthetic inputs |

The [log parser](shared/logs.py) retains SAS notes about uninitialized variables, invalid data,
generated missing values, division by zero and duplicate BY values in a MERGE.
A nearby error or stopped step within two lines raises a warning to critical.
These labels help prioritize evidence. They do not change CI results.

## Run from the repository root

Use Python 3.10+ and follow [Repair Agent setup](agents/repair_agent/) for credentials.
The help commands below do not change any PRs.

```sh
python -m pip install -r requirements.txt
python -m orchestrator --help
python -m agents.diagnosis_agent --help
python -m agents.audit_agent --help
python -m agents.data_quality_agent evaluation/data_quality/data.csv evaluation/data_quality/rules.json
python -m unittest discover -s tests
python -m unittest discover -s case-studies/sas-installation-recovery
```

Each completed run publishes `diagnosis_result.json`, `repair_result.json`,
`audit_result.json` and `data_quality_result.json` in the chosen private output directory. The [Audit Agent](agents/audit_agent/)
includes both the independent CLI and the critic used by the orchestrator.

Data quality is opt-in. Supply both `--quality-dir` and `--quality-rules` to the orchestrator.
Without them the result is `not_run`. A configured check with a missing export fails.
See [SAS export setup and thresholds](agents/data_quality_agent/).

## Statistical validation

With data quality configured, add `--stats-baseline evaluation/statistics/baseline.json` for
the sample age column. Add `--sas-exe` with the path to a licensed SAS executable to require
dual validation. Results are written to `statistical_testing_result.json` and `statistical_report.md`.
See the [example report](evaluation/statistics/example_report.md) and [setup](agents/statistical_testing_agent/).
Only a successful dual check receives `passed`. Python-only results are labeled `python_only`.

## Agent handoff and evaluation

Run `python evaluation/statistics_benchmark.py` for 20 statistical fixtures.
Six matched the baseline, seven identified the planted metric mismatch and seven rejected
invalid or insufficient data. These offline results exercise Python. The SAS success path
has been tested with a mocked batch process only.


Run `python evaluation/data_quality_benchmark.py` to check 20 synthetic data cases.
All 20 matched both their expected status and failed rule types. The suite includes
3 clean results, 8 critical results, 4 warnings, 1 informational result and 4 invalid inputs.

Run `python evaluation/diagnosis_benchmark.py` from the repository root.
All 27 synthetic cases matched their expected category and route. Nine reached Audit.
The 18 human handoffs produced zero commits. Audit flagged the planted SUM-to-MEAN
regression. The benchmark uses fake GitHub, scripted edits and simulated CI.
See [diagnosis setup and limitations](agents/diagnosis_agent/).

The orchestrator writes a versioned [JSON handoff](agents/audit_agent/#read-the-report).
Replay the read-only critic from the repository root with
`python -m agents.audit_agent path/to/repair_result.json`. No GitHub credentials are required.

Run `python evaluation/benchmark.py` for [20 synthetic SAS cases](evaluation/cases.json).
The local rules flagged 10 of 10 seeded risks, flagged none of 8 routine edits and
deferred both ambiguous cases. This small regression suite measures rule behavior.
It does not measure LLM accuracy or production performance. An unflagged change still needs review.

## Case study

[Recovering a missing SAS installation file](case-studies/sas-installation-recovery/) shows how a language variant supplied a candidate and a manifest supplied the acceptance criteria. Run the offline demo to see why a file of the right size can still fail verification.

## Rules shared by all agents

1. **Plain checks decide pass or fail; agents explain and propose.** Lint rules and tests are code, so the verdict is repeatable.
2. **At most one agent writes, only to the pull request branch, and only through guardrails enforced in code**, not in the prompt.
3. **A person merges every pull request and approves every deployment.**
4. **Limits:** a maximum number of attempts per pull request, same-repository pull requests only, a clear hand-off to a person when an agent gives up.
5. **Every agent logs what it did.**
6. **Judge an agent by repeated tests on planted problems.** A green CI result is not proof of a good fix (in my tests one fix passed CI but replaced a command with a different one that a person had to review).

## Repair agent in short

For one pull request it loops, at most 3 times: read the CI logs, let the model inspect the SAS files with tools, check the change against the guardrails, commit it to the pull request branch, wait for CI, retry on a new failure. If the branch is behind `main`, it first merges `main` into it, because CI tests the pull request merged into `main`. Details, usage and the unit tests are in [`agents/repair_agent/`](agents/repair_agent/).

## Safety

- **Never put tokens or API keys in this repository, in a screenshot or in chat.** Use a fine-grained GitHub token limited to the target repository, a separate Anthropic API key with a monthly spend limit, and delete both after a demo.
- SAS is licensed software and is not included. The demo repository uses only sample data such as `sashelp.class`.

*Author: Jing Zhan*
