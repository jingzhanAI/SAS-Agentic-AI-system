# Enterprise SAS Multi-Agent AI System for Automated Code Repair, Data Quality and Statistical Validation

AI agents that help a team check, repair and review **SAS 9.4** code inside a CI/CD pipeline. They work on pull requests: they read what failed, propose a fix or a report, and hand the result to a person.

> **AI proposes, people merge, scripts deploy.**

Part of my [Agentic AI System](https://github.com/jingzhanAI/Agentic-AI-system) portfolio. The pipeline these agents run in (lint rules, a real SAS run on a self-hosted Windows runner, approved and versioned releases, rollback) is in **[SAS-Workflow-Automation](https://github.com/jingzhanAI/SAS-Workflow-Automation)**, whose README has screenshots and the test results.

## Agents

I am building them one at a time. An agent is added only when it has tests and has been judged on planted problems.

| # | Agent | What it does | Status |
| --- | --- | --- | --- |
| 1 | [**Repair agent**](repair-agent/) | Reads the CI logs of a failing pull request, commits a minimal fix (up to 3 attempts), or gives up and asks a person | **Built and tested** |
| 2 | [Diagnosis Agent](diagnosis_agent/) | Classifies failed jobs and routes each attempt to Repair or a human | Implemented and tested offline |
| 3 | [Review Agent (Audit)](audit_agent/) | Reviews cumulative repairs for semantic risk | Rules implemented, optional LLM critic tested with mocks |
| 4 | Data quality agent | Missing rates, ranges, duplicate keys, join row counts, rated critical / warning / info | Planned |
| 5 | Statistical testing agent | `PROC COMPARE` against expected results, independent recalculation, reproducible ODS report | Planned |

## How the agents work together

**Diagnosis -> Repair -> Review**

```mermaid
flowchart LR
    A[Failed PR checks] --> B[Diagnosis]
    B -->|Code issue| C[Repair]
    B -->|Blocked or unknown| H[Human]
    C --> D{CI}
    D -->|Failure| B
    D -->|Success| E[Review]
    D -->|Incomplete or cancelled| H
    E --> H
```

Diagnosis checks every failed job before each attempt. Repair stops after at most three commits.
The final failure still gets a diagnosis for human handoff.

**Generator-Critic Pattern.** The Repair Agent proposes and commits a bounded fix on the PR branch.
After CI succeeds, the Audit Agent compares the original SAS files with the final version across all attempts.
A separate model call is optional. A person decides whether to merge.

| Component | Responsibility |
| --- | --- |
| [Diagnosis Agent](diagnosis_agent/) | Identifies likely causes and can stop automatic edits |
| [Repair Agent](repair-agent/) | Owns the repair loop and writes the PR summary |
| [Review Agent (Audit)](audit_agent/) | Returns risk findings with no repository access |
| [Shared services](shared/) | GitHub API, CI checks, edit guardrails and SAS log extraction |
| [Case studies](case-studies/) | Offline demonstrations using synthetic inputs |

The [log parser](shared/logs.py) retains SAS notes about uninitialized variables, invalid data,
generated missing values, division by zero and duplicate BY values in a MERGE.
A nearby error or stopped step within two lines raises a warning to critical.
These labels help prioritize evidence. They do not change CI results.

## Agent handoff and evaluation

Run `python evaluation/diagnosis_benchmark.py` from the repository root.
All 27 synthetic cases matched their expected category and route. Nine reached Review.
The 18 human handoffs produced zero commits. Review flagged the planted SUM-to-MEAN
regression. The benchmark uses fake GitHub, scripted edits and simulated CI.
See [diagnosis setup and limitations](diagnosis_agent/).

The Repair Agent writes a versioned [JSON handoff](audit_agent/#read-the-report).
Replay the read-only critic from the repository root with
`python -m review_agent path/to/repair_result.json`. No GitHub credentials are required.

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

For one pull request it loops, at most 3 times: read the CI logs, let the model inspect the SAS files with tools, check the change against the guardrails, commit it to the pull request branch, wait for CI, retry on a new failure. If the branch is behind `main`, it first merges `main` into it, because CI tests the pull request merged into `main`. Details, usage and the unit tests are in [`repair-agent/`](repair-agent/).

## Safety

- **Never put tokens or API keys in this repository, in a screenshot or in chat.** Use a fine-grained GitHub token limited to the target repository, a separate Anthropic API key with a monthly spend limit, and delete both after a demo.
- SAS is licensed software and is not included. The demo repository uses only sample data such as `sashelp.class`.

*Author: Jing Zhan*
