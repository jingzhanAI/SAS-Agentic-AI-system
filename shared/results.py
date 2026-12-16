"""Local agent handoffs. Each replacement is atomic within the output directory."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_json(path, data):
    path = Path(path)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        try:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.write("\n")
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            tmp.close()
            Path(tmp.name).unlink(missing_ok=True)


def publish(log_path, record, snapshots):
    directory = Path(log_path).parent
    common = {key: record[key] for key in ("schema_version", "run_id", "pr", "ci_status")}
    write_json(directory / "data_quality_result.json", {**common, **record["data_quality"]})
    from agents.statistical_testing_agent.report import publish_statistics
    publish_statistics(directory, {**common, **record["statistical_testing"]})
    history = record["diagnosis_history"]
    diagnosis = history[-1] if history else {"agent": "diagnosis", "category": "not_run",
                                              "diagnosed_sha": None, "auto_repairable": False,
                                              "next_agent": None}
    write_json(directory / "diagnosis_result.json", {
        **common, **diagnosis, "diagnosis_history": history, "repair_status": record["repair_status"],
    })
    audit = record["audit"] or {"status": "pending", "reviewed_sha": None,
                                 "findings": [], "human_approval_required": True}
    write_json(directory / "audit_result.json", {**common, **audit, "agent": "audit"})
    # Compatibility for consumers of the original v2 filename.
    write_json(directory / "review_result.json", {**common, **audit, "agent": "review"})
    write_json(directory / "repair_result.json", {
        **record, "legacy_outcome": record["outcome"], "outcome": record["repair_status"],
        "changes": snapshots, "repaired_sha": audit["reviewed_sha"],
    })
