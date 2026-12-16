"""Replay an existing successful repair without GitHub access."""
import argparse
import json
from pathlib import Path

from .report import audit_record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repair_result", type=Path)
    parser.add_argument("--model", help="Opt in to sending the changes to Anthropic")
    args = parser.parse_args()
    client = None
    if args.model:
        import anthropic
        client = anthropic.Anthropic()
    report = audit_record(json.loads(args.repair_result.read_text(encoding="utf-8")), client, args.model)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
