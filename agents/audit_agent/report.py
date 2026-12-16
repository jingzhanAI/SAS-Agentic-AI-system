"""Validate and replay a repair handoff."""
from .agent import audit


def audit_record(record, client=None, model=None):
    changes = record["changes"]
    sha = record["repaired_sha"]
    if (record["schema_version"] != "2.0" or record["ci_status"] != "success"
            or not sha or not changes or not record["attempt_history"]
            or record["attempt_history"][-1].get("sha") != sha):
        raise ValueError("Expected a CI-passed v2 repair with a matching commit")
    report = audit({p: c["before"] for p, c in changes.items()},
                   {p: c["after"] for p, c in changes.items()}, sha,
                   client, model, record["attempt_history"])
    return {**report, "agent": "audit", "schema_version": "2.0",
            "pr": record["pr"], "run_id": record["run_id"], "ci_status": "success"}
