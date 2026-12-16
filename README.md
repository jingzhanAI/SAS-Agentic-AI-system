# SAS Agentic AI System

AI agents that help a team check, repair and review **SAS 9.4** code inside a CI/CD pipeline. They work on pull requests: they read what failed, propose a fix or a report, and hand the result to a person.

> **AI proposes, people merge, scripts deploy.**

Part of my [Agentic AI System](https://github.com/jingzhanAI/Agentic-AI-system) portfolio. The pipeline these agents run in (lint rules, a real SAS run on a self-hosted Windows runner, approved and versioned releases, rollback) is in **[SAS-Workflow-Automation](https://github.com/jingzhanAI/SAS-Workflow-Automation)**, whose README has screenshots and the test results.

## Agents

I am building them one at a time. An agent is added only when it has tests and has been judged on planted problems.

| # | Agent | What it does | Status |
| --- | --- | --- | --- |
| 1 | [**Repair agent**](repair-agent/) | Reads the CI logs of a failing pull request, commits a minimal fix (up to 3 attempts), or gives up and asks a person | **Built and tested** |
| 2 | Diagnosis agent | Writes a root-cause report from logs, warnings and the branch state. Read-only | Planned |
| 3 | Review agent | Comments on fixes that pass CI but change the meaning. Read-only | Planned |
| 4 | Data quality agent | Missing rates, ranges, duplicate keys, join row counts, rated critical / warning / info | Planned |
| 5 | Statistical testing agent | `PROC COMPARE` against expected results, independent recalculation, reproducible ODS report | Planned |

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
