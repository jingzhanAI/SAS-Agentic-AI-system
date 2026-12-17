# SAS repair evaluation | December 17, 2026

[Per-case evidence](live_sas.json) / [Negative control](negative.json) / [Harness](../sas_eval.py)

One first-attempt run per synthetic PROC SQL fault on local SAS 9.4. Claude Pro via Claude Code reported claude-sonnet-5-5. Each critic used a fresh context, the same model, a separate system prompt and no tools. The model saw the contract, broken query, fault evidence and allowed replacements. It did not receive the expected rows. A six-student fixture includes ties at 70, unmatched IDs and a school with no scores.

| Fault | Initial SAS exit | Initial SYSINFO | Repaired SYSINFO | Seconds |
|---|---:|---:|---:|---:|
| Missing lookup column | 2 | 32768 | 0 | 8.763 |
| Unmatched students lost | 0 | 4160 | 0 | 9.341 |
| Missing scores removed | 0 | 4160 | 0 | 15.073 |
| Wrong grouping and threshold | 0 | 4224 | 0 | 12.513 |
| Five simultaneous errors | 2 | 32768 | 0 | 12.592 |

**5/5 recovered, 0/5 incorrect proposals, 11.656 s mean recovery.** Recovery requires a clean independent review and a clean SAS execution with absolute tolerance zero. Time starts after the failing run and ends after verification, excluding deployment. Wrong rate counts failed candidate executions or mismatches among scored proposals. Missing or invalid proposals count against recovery. The separate deliberately biased inner join passed SAS execution but the critic flagged it and SYSINFO was 4160. This single negative control cannot estimate general critic accuracy.

The two column faults were classified as unknown during capture. The model received the actual SAS error and corrected both. A later diagnosis rule recognizes that wording. The recordings retain the original decisions.

| Scope | Uncached input | Cache writes | Cache reads | Output | List USD |
|---|---:|---:|---:|---:|---:|
| 5 generations + 5 audits | 20 | 12,966 | 0 | 3,956 | 0.091464 |
| Negative control audit | 2 | 1,238 | 0 | 491 | 0.009866 |
| Evaluation total | 22 | 14,204 | 0 | 4,447 | 0.101330 |

Claude CLI list-price equivalents exclude the connection probe. They do not establish subscription charges. These cases share one query template. Results do not estimate performance on unrestricted SAS or production data.

## Reproduction

Run from the agent checkout with local SAS and an unused output path. The default mode replays decisions and recalculates SAS results without credentials. The replay time excludes model inference.

```powershell
python sas_eval.py --out stats-output/replay.json
python audit_control.py --out stats-output/control.json
python sas_eval.py --provider claude --model sonnet --out stats-output/online.json
python audit_control.py --live --out stats-output/online-control.json
```

For direct Anthropic Messages API use, install requirements.txt, set ANTHROPIC_API_KEY privately, and set the model ID and current uncached USD rates per million tokens in the following environment variables. The SDK adapter was tested with a mock response. No direct API key was available in this run.

```powershell
python sas_eval.py --provider api --model $env:ANTHROPIC_MODEL --input-rate $env:USD_INPUT_M --output-rate $env:USD_OUTPUT_M --out stats-output/api.json
```

An incomplete run can have unreported usage. Check provider billing for failed requests. Only allowlisted slot values enter temporary SAS code. A vetoed candidate can be measured on synthetic data and cannot pass the gate. No GitHub write tools, expected data edits or automatic production patches are available.
