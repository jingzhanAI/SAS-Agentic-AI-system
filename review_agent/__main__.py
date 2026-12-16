"""Replay an existing successful repair without GitHub access."""
import argparse
import json
from pathlib import Path

from audit_agent.critic import audit


def review(record, client=None, model=None):
    changes = record["changes"]
    sha = record["repaired_sha"]
    if (record["schema_version"] != "2.0" or record["ci_status"] != "success"
            or not sha or not changes or not record["attempt_history"]
            or record["attempt_history"][-1].get("sha") != sha):
        raise ValueError("Expected a CI-passed v2 repair with a matching commit")
    report = audit({p: c["before"] for p, c in changes.items()},
                   {p: c["after"] for p, c in changes.items()}, sha,
                   client, model, record["attempt_history"])
    return {**report, "agent": "review", "schema_version": "2.0",
            "pr": record["pr"], "run_id": record["run_id"], "ci_status": "success"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repair_result", type=Path)
    parser.add_argument("--model", help="Opt in to sending the changes to Anthropic")
    args = parser.parse_args()
    client = None
    if args.model:
        import anthropic
        client = anthropic.Anthropic()
    report = review(json.loads(args.repair_result.read_text(encoding="utf-8")), client, args.model)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
