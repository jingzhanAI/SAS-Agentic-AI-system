"""Exercise the actual CI routing loop with local job and model doubles."""
import json
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "repair-agent" / "tests"))
from test_repair_agent import BUGGY, FIXED, FakeClient, FakeGitHub, make_agent, reply, run, tool


def evaluate(cases):
    counts, errors = Counter(), []
    for case in cases:
        path = "10_validate.sas"
        gh = FakeGitHub({path: BUGGY}, {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        gh.job_log = lambda _: case["log"]
        # Force a known semantic regression on one repair to exercise the critic.
        risky = case["id"] == "variable-1"
        content = FIXED.replace("sum(", "mean(") if risky else FIXED
        client = FakeClient([
            reply(tool("write", "write_file", path=path, content=content)),
            reply(tool("done", "finish", commit_message="Fixture", explanation="Fixture edit")),
        ])
        record = make_agent(gh, client).repair(13)
        diagnosis = record["diagnosis_history"][0]
        category_ok = diagnosis["category"] == case["category"]
        route_ok = diagnosis["next_agent"] == case["route"]
        if case["route"] == "human":
            counts["human_cases"] += 1
            counts["unexpected_commits"] += len(gh.commits)
            flow_ok = not client.seen and not gh.commits and record["audit"] is None
        else:
            counts["repair_cases"] += 1
            expected = "flagged" if risky else "needs_review"
            flow_ok = (len(gh.commits) == 1 and record["ci_status"] == "success"
                       and record["semantic_status"] == expected
                       and record["audit"]["reviewed_sha"] == gh.commits[0]["sha"])
            counts["reviewed"] += int(bool(record["audit"]))
            counts["flagged"] += record["semantic_status"] == "flagged"
        counts["category_correct"] += category_ok
        counts["route_correct"] += route_ok
        if not (category_ok and route_ok and flow_ok):
            errors.append(case["id"])
    return dict(counts, cases=len(cases), errors=errors)


if __name__ == "__main__":
    result = evaluate(json.loads(Path(__file__).with_name("diagnosis_cases.json").read_text()))
    print(json.dumps(result, indent=2))
    sys.exit(bool(result["errors"]))
