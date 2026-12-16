"""Apply labeled mutations to a synthetic SAS export and score rule outcomes."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents.data_quality_agent import assess

ROOT = Path(__file__).parent / "data_quality"


def evaluate():
    cases = json.loads((ROOT / "cases.json").read_text())
    header, *baseline = (ROOT / "data.csv").read_text().splitlines()
    errors, counts = [], {}
    with TemporaryDirectory() as tmp:
        data = Path(tmp) / "data.csv"
        for case in cases:
            rows = dict(enumerate(baseline))
            rows.update({int(k): v for k, v in case["edits"].items()})
            data.write_text("\n".join([case.get("header", header)] +
                                      [v for v in rows.values() if v is not None]))
            result = assess(data, ROOT / "rules.json")
            status = result["status"]
            counts[status] = counts.get(status, 0) + 1
            failed = [r["type"] for r in result["checks"] if not r["passed"]]
            if status != case["status"] or sorted(failed) != sorted(case["failed"]):
                errors.append({"id": case["id"], "status": status, "failed": failed})
    return {"cases": len(cases), "counts": counts, "errors": errors}


if __name__ == "__main__":
    summary = evaluate()
    print(json.dumps(summary, indent=2))
    sys.exit(bool(summary["errors"]))
