"""Independent descriptive statistics and optional local SAS batch verification."""
import csv
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import tempfile

METRICS = ("n", "nmiss", "mean", "std", "min", "max", "total")
TOL = 1e-8


def inactive(reason, sha=None, status="not_run"):
    return dict(agent="statistical_testing", status=status, checked_sha=sha,
                reason=reason, checks=[], sas_status="not_run", human_approval_required=True)


def load_values(data, column):
    values = []
    with Path(data).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = [c.strip().casefold() for c in next(reader)]
        if not all(headers) or len(set(headers)) != len(headers):
            raise ValueError
        index = headers.index(column.casefold())
        for row in reader:
            if len(row) != len(headers):
                raise ValueError
            token = row[index].strip()
            if re.fullmatch(r"(?:\.[a-zA-Z_]?)?", token):
                values.append(None)
            elif re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", token):
                value = float(token)
                if not math.isfinite(value):
                    raise ValueError
                values.append(value)
            else:
                raise ValueError
    return values


def calculate(values):
    valid = [x for x in values if x is not None]
    return dict(n=len(valid), nmiss=len(values)-len(valid), mean=statistics.mean(valid),
                std=statistics.stdev(valid), min=min(valid), max=max(valid), total=math.fsum(valid))


def run_sas(executable, values, expected, ods_path=None):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "values.txt").write_text(
            "".join((". " if x is None else repr(x)) + "\n" for x in values), encoding="ascii")
        (root / "baseline.txt").write_text(
            " ".join(str(expected[k]) for k in METRICS) + "\n", encoding="ascii")
        result = subprocess.run(
            [str(Path(executable).resolve()), "-sysin", str(Path(__file__).with_name("compare.sas").resolve()),
             "-log", str(root / "run.log"), "-print", str(root / "run.lst"),
             "-noterminal", "-nosplash", "-sasuser", str(root)], cwd=root, timeout=180, capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise subprocess.CalledProcessError(result.returncode, "sas")
        log = (root / "run.log").read_text(errors="replace")
        if re.search(r"^\s*(?:ERROR\b|NOTE: Invalid data)", log, re.M | re.I):
            raise ValueError
        fields = (root / "observed.txt").read_text().split()
        if len(fields) != len(METRICS)+1:
            raise ValueError
        actual = dict(zip(METRICS, map(float, fields[1:])))
        if not all(map(math.isfinite, actual.values())):
            raise ValueError
        code = int(fields[0])
        html = (root / "compare.html").read_bytes()
        if not html:
            raise ValueError
        if ods_path:
            Path(ods_path).write_bytes(html)
        return code, actual


def assess(data, baseline, sha=None, executable=None, ods_path=None):
    try:
        config = json.loads(Path(baseline).read_text(encoding="utf-8-sig"))
        expected = config["expected"]
        column = config["column"]
        if (not isinstance(column, str) or not column.strip() or not isinstance(expected, dict)
                or set(expected) != set(METRICS)
                or any(type(v) not in (float, int) or not math.isfinite(v) for v in expected.values())
                or any(type(expected[k]) is not int or expected[k] < 0 for k in ("n", "nmiss"))):
            raise ValueError
    except (ValueError, TypeError, KeyError, OSError, OverflowError):
        return inactive("invalid_baseline", sha, "error")
    try:
        values = load_values(data, column)
        python = calculate(values)
        if not all(map(math.isfinite, python.values())):
            raise ValueError
    except (ValueError, OSError, StopIteration, csv.Error, ArithmeticError):
        return inactive("invalid_export_or_insufficient_observations", sha, "error")

    report = inactive("comparison_completed", sha)
    report.update(column=column, tolerance=TOL)
    sas = None
    if executable:
        try:
            code, sas = run_sas(executable, values, expected, ods_path)
            if ods_path:
                report["ods_file"] = Path(ods_path).name
            report.update(sas_status="passed" if code == 0 else "failed", sysinfo=code)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if ods_path:
                report["ods_file"] = Path(ods_path).name
            report.update(sas_status="error", reason="sas_execution_error",
                          sas_exit_code=getattr(exc, "returncode", None))
    for key in METRICS:
        tolerance = 0 if key in ("n", "nmiss") else TOL
        delta = abs(python[key] - expected[key])
        item = dict(metric=key, expected=expected[key], python=python[key],
                    absolute_error=delta if math.isfinite(delta) else None,
                    python_pass=delta <= tolerance, sas=None, cross_pass=None)
        if sas is not None:
            item.update(sas=sas[key], cross_pass=abs(python[key]-sas[key]) <= tolerance
                        and abs(expected[key]-sas[key]) <= tolerance)
        report["checks"].append(item)
    report["python_status"] = "passed" if all(c["python_pass"] for c in report["checks"]) else "failed"
    if report["sas_status"] == "error":
        report["status"] = "error"
    elif ("failed" in (report["python_status"], report["sas_status"])
          or any(c["cross_pass"] is False for c in report["checks"])):
        report["status"] = "failed"
    else:
        report["status"] = "passed" if sas is not None else "python_only"
    return report


def check_commit(directory, baseline, sha, executable=None, ods_path=None):
    if baseline is None:
        return inactive("not_configured")
    if not directory or not re.fullmatch(r"[0-9a-fA-F]{7,64}", sha):
        return inactive("invalid_configuration", sha, "error")
    return assess(Path(directory) / sha / "data.csv", baseline, sha, executable, ods_path)
