"""Negative control for independently detecting a plausible but biased patch."""
import argparse
import json
import os
from pathlib import Path
from sas_eval import BASE, CASES, CRITIC, HERE, RULE, ask, render, require, verify


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.model = "sonnet"
    args.provider = "claude" if args.live else "replay"
    require(not args.out.exists(), "Use fresh output")
    before = BASE | CASES["combined"]
    bad = BASE | {"join": "inner join"}
    prompt = dict(contract=RULE, source=render(before), candidate=render(bad),
                  reason="The query now uses the correct id, groups by school and includes ties.")
    usage = []
    if args.live:
        audit = ask(args, CRITIC, prompt, usage)
    else:
        recorded = json.loads((HERE / "evaluation/negative.json").read_text(encoding="utf8"))
        require(prompt == recorded["prompt"], "Negative control drift")
        audit = recorded["audit"]
    test = verify(os.getenv("SAS_EXE") or r"C:\Program Files\SASHome\SASFoundation\9.4\sas.exe", bad)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(dict(provider=args.provider, prompt=prompt, audit=audit,
                                      usage=usage, observed=test), indent=2), encoding="utf8")
    print(audit["verdict"], test)
    require(audit["verdict"] == "flagged" and audit["evidence"] and test["exit"] == 0
            and test["sysinfo"] and not test["passed"], "Negative control missed")


if __name__ == "__main__":
    main()
