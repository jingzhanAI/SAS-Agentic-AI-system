"""Read a local SAS log and print a diagnosis without GitHub access."""
import argparse
import json
from pathlib import Path

from diagnosis_agent import diagnose

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--model", help="Send selected evidence to Anthropic")
    args = parser.parse_args()
    client = None
    if args.model:
        import anthropic
        client = anthropic.Anthropic()
    print(json.dumps(diagnose(args.log.read_text(encoding="utf-8-sig", errors="replace"),
                              client=client, model=args.model), indent=2))
