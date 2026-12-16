"""Score independent Python metrics against fixed, labeled fixtures."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents.statistical_testing_agent import assess

ROOT = Path(__file__).parent / "statistics"


def evaluate(executable=None):
    config = json.loads((ROOT / "baseline.json").read_text())
    cases = json.loads((ROOT / "cases.json").read_text())
    counts, errors = {}, []
    with TemporaryDirectory() as tmp:
        data, baseline = Path(tmp) / "data.csv", Path(tmp) / "baseline.json"
        for case in cases:
            baseline.write_text(json.dumps({
                "column": "age", "expected": {**config["expected"], **case.get("expected", {})}}))
            data.write_text("age\n" + "".join(f"{v}\n" if v != "" else '""\n'
                                              for v in case.get("values", [18, 44, 56, 65])))
            result = assess(data, baseline, executable=executable)
            failures = [c["metric"] for c in result["checks"] if not c["python_pass"]]
            expected = "error" if case.get("error") else "failed" if case.get("failed") else "python_only"
            if executable and expected == "python_only":
                expected = "passed"
            if executable and expected == "failed" and result["sas_status"] != "failed":
                errors.append(case["id"] + ": PROC COMPARE did not flag the difference")
            status = result["status"]
            counts[status] = counts.get(status, 0) + 1
            if status != expected or failures != case.get("failed", []):
                errors.append(case["id"])
    return {"cases": len(cases), "counts": counts, "errors": errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sas-exe", type=Path, help="Also verify 13 numeric fixtures with licensed SAS")
    args = parser.parse_args()
    result = evaluate(args.sas_exe)
    print(json.dumps(result, indent=2))
    sys.exit(bool(result["errors"]))
