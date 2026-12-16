"""Validate a local export without GitHub access."""
import argparse
import json
from pathlib import Path

from shared.results import write_json
from .agent import assess, blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("rules", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", help="Opt in to sending aggregate findings to Anthropic")
    args = parser.parse_args()
    if args.output and args.output.resolve() in {args.data.resolve(), args.rules.resolve()}:
        parser.error("Output cannot overwrite an input")
    client = None
    if args.model:
        import anthropic
        client = anthropic.Anthropic()
    result = assess(args.data, args.rules, client=client, model=args.model)
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return 3 if blocks(result) else 0


if __name__ == "__main__":
    raise SystemExit(main())
