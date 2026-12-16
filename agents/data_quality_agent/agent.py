"""Check UTF-8 SAS exports against a trusted, independently maintained rule set."""
import csv
import json
import math
from pathlib import Path
import re

from .prompts import SYSTEM_PROMPT

THRESHOLDS = {
    "missing_rate": "max",
    "unique": None,
    "numeric": None,
    "range": "min max",
    "row_change": "baseline tolerance",
    "join_rows": "expected",
}


def inactive(reason, sha=None, status="not_run"):
    return dict(agent="data_quality", status=status, reason=reason, checked_sha=sha,
                checks=[], human_approval_required=True, model_status="disabled")


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate(rule):
    if not isinstance(rule, dict) or rule.get("type") not in THRESHOLDS:
        raise ValueError
    kind = rule["type"]
    keys = (THRESHOLDS[kind] or "").split()
    fields = {"type", "severity", *keys}
    if kind not in ("row_change", "join_rows"):
        fields.add("column")
        if not isinstance(rule.get("column"), str) or not rule["column"].strip():
            raise ValueError
    if set(rule) != fields or rule["severity"] not in ("critical", "warning", "info"):
        raise ValueError
    if not all(number(rule[k]) for k in keys):
        raise ValueError
    if kind == "range" and rule["min"] > rule["max"]:
        raise ValueError
    if kind == "missing_rate" and not 0 <= rule["max"] <= 1:
        raise ValueError
    if kind == "row_change" and (type(rule["baseline"]) is not int or
                                 rule["baseline"] <= 0 or rule["tolerance"] < 0):
        raise ValueError
    if kind == "join_rows" and (type(rule["expected"]) is not int or rule["expected"] < 0):
        raise ValueError


def measure(rule, values, rows):
    kind = rule["type"]
    if kind == "row_change":
        change = abs(rows - rule["baseline"]) / rule["baseline"]
        return change, change <= rule["tolerance"]
    if kind == "join_rows":
        return rows, rows == rule["expected"]
    present = [v for v in values if not re.fullmatch(r"(?:\.[A-Za-z_]?)?", v)]
    if kind == "missing_rate":
        rate = (rows - len(present)) / rows
        return rate, rate <= rule["max"]
    if kind == "unique":
        excess = len(present) - len(set(present))
        return excess, excess == 0
    invalid = 0
    for value in present:
        try:
            x = float(value)
            valid = math.isfinite(x) and (kind == "numeric" or rule["min"] <= x <= rule["max"])
        except ValueError:
            valid = False
        invalid += not valid
    return invalid, invalid == 0


def assess(data, rules, sha=None, client=None, model=None):
    try:
        config = json.loads(Path(rules).read_text(encoding="utf-8-sig"))
        if not isinstance(config, list) or not config:
            raise ValueError
        for rule in config:
            validate(rule)
    except (OSError, ValueError, TypeError, OverflowError):
        return inactive("invalid_or_missing_rules", sha, "error")
    try:
        with Path(data).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            names = [v.strip().casefold() for v in next(reader)]
            if not names or "" in names or len(names) != len(set(names)):
                raise ValueError
            rows = []
            for row in reader:
                if len(row) != len(names):
                    raise ValueError
                rows.append(row)
            if not rows:
                raise ValueError
    except (OSError, ValueError, StopIteration, csv.Error):
        return inactive("invalid_or_missing_export", sha, "error")

    report = inactive("checks_completed", sha, "passed")
    report["rows"] = len(rows)
    for rule in config:
        column = rule.get("column")
        values = []
        if column:
            if column.casefold() not in names:
                return inactive("missing_required_column", sha, "error")
            index = names.index(column.casefold())
            values = [r[index].strip() for r in rows]
        observed, ok = measure(rule, values, len(rows))
        report["checks"].append(dict(rule, observed=observed, passed=ok))
    failed = {item["severity"] for item in report["checks"] if not item["passed"]}
    report["status"] = next((s for s in ("critical", "warning", "info") if s in failed), "passed")
    if client is not None and failed:
        try:
            response = client.messages.create(
                model=model, max_tokens=400, system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": json.dumps({
                    "rows": len(rows), "checks": report["checks"]})}])
            explanation = response.content[0].text.strip()
            if not explanation or response.stop_reason != "end_turn":
                raise ValueError
            report.update(model_status="completed", explanation=explanation)
        except Exception:
            report["model_status"] = "unavailable"
    return report


def check_commit(directory, rules, sha, client=None, model=None):
    if directory is None and rules is None:
        return inactive("not_configured")
    if not directory or not rules or not re.fullmatch(r"[0-9a-fA-F]{7,64}", sha):
        return inactive("invalid_configuration", sha, "error")
    return assess(Path(directory) / sha / "data.csv", rules, sha, client, model)


def blocks(report):
    return report["status"] in ("critical", "warning", "error")
