"""Validate one numeric CSV column against a trusted JSON baseline."""
import argparse
import uuid
from pathlib import Path

from .agent import assess
from .report import publish_statistics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--sas-exe", type=Path, help="Trusted local SAS executable")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    ods = f"compare-{uuid.uuid4().hex}.html"
    for name in ("statistical_testing_result.json", "statistical_report.md", ods):
        if (args.output_dir / name).resolve() in (args.data.resolve(), args.baseline.resolve()):
            parser.error("Choose an output directory separate from inputs")
    result = assess(args.data, args.baseline, executable=args.sas_exe,
                    ods_path=args.output_dir / ods)
    publish_statistics(args.output_dir, result)
    print("Statistical validation:", result["status"])
    return 0 if result["status"] in ("passed", "python_only") else 4


if __name__ == "__main__":
    raise SystemExit(main())
