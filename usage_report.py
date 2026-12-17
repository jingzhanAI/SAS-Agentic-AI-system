"""Aggregate Claude CLI list-price evidence without prompts, code or private data."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

FIELDS = ("input", "output", "cache_write", "cache_read")


def aggregate(report, packets, version):
    if (report["mode"] != "live" or report["fingerprint"] != packets["fingerprint"]
            or len(packets["batches"]) != len(report["timing"])):
        raise ValueError("Require matching live evaluation and usage packets")
    totals = defaultdict(lambda: dict.fromkeys((*FIELDS, "usd", "calls", "retries", "seconds"), 0))
    for name, batch in packets["batches"].items():
        for role in ("gen", "critic"):
            part = batch[role]
            if not part["usage"] or len({u["model"] for u in part["usage"]}) != 1:
                raise ValueError("Require one model per batch role")
            row = totals[(role, part["usage"][0]["model"])]
            row["seconds"] += part["seconds"]
            row["retries"] += len(part.get("failures", []))
            for usage in part["usage"]:
                row["calls"] += 1
                for k in (*FIELDS, "usd"):
                    v = usage[k]
                    if not math.isfinite(v) or v < 0 or (k != "usd" and type(v) is not int):
                        raise ValueError("Invalid token count or cost")
                    row[k] += v
    for k in (*FIELDS, "usd"):
        if not math.isclose(sum(r[k] for r in totals.values()), report["summary"]["totals"][k],
                            abs_tol=1e-7):
            raise ValueError("Usage does not reconcile")
    roles = [dict(role=k, model=m, **v) for (k, m), v in totals.items()]
    return dict(version=version, suite=report["fingerprint"], **report["summary"]["all"],
                roles=roles, note=report.get("note", ""), median_batch=report["summary"]["median_batch"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--version", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    inputs = [json.loads((a.directory / f).read_text(encoding="utf8"))
              for f in ("report.json", "frozen.json")]
    with a.out.open("x", encoding="utf8") as stream:
        json.dump(aggregate(*inputs, a.version), stream, indent=2, allow_nan=False)
