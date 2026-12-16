"""Evaluate seeded SAS snippets without network access or SAS."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_agent.critic import audit


def evaluate(cases):
    tp = fp = fn = tn = deferred = 0
    errors = []
    for case in cases:
        result = audit({"demo.sas": case["before"]}, {"demo.sas": case["after"]}, "fixture")
        flagged = result["status"] == "flagged"
        expected = case["expected"]
        if expected == "uncertain":
            deferred += result["status"] == "needs_review"
            if result["status"] != "needs_review":
                errors.append(case["id"])
            continue
        risk = expected == "risk"
        tp += risk and flagged
        fp += not risk and flagged
        fn += risk and not flagged
        tn += not risk and not flagged
        if risk != flagged:
            errors.append(case["id"])
    return dict(cases=len(cases), tp=tp, fp=fp, fn=fn, tn=tn, uncertain_deferred=deferred,
                precision=tp / (tp + fp) if tp + fp else None,
                recall=tp / (tp + fn) if tp + fn else None,
                false_positive_rate=fp / (fp + tn) if fp + tn else None, errors=errors)


if __name__ == "__main__":
    results = evaluate(json.loads(Path(__file__).with_name("cases.json").read_text()))
    print(json.dumps(results, indent=2))
    sys.exit(bool(results["errors"]))
