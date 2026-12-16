"""Turn raw GitHub Actions job logs into a short digest the model can read."""
import re

TIMESTAMP_RE = re.compile(r"^﻿?\d{4}-\d\d-\d\dT[\d:.]+Z ")
KEEP_RE = re.compile(r"\b(ERROR|FAIL|FAILED|WARNING)\b|Error:|##\[error\]")
MAX_LINES_PER_JOB = 120
MAX_CHARS = 8000


SAS_NOTES = re.compile(
    r"^NOTE:\s+(?:Variable .+ is uninitialized|Invalid (?:numeric )?data|"
    r"Missing values were generated|MERGE statement has more than one data set "
    r"with repeats of BY values|Division by zero)", re.I)


def sas_findings(lines):
    """Promote a suspicious NOTE when nearby lines show a failed step."""
    for i, line in enumerate(lines):
        if SAS_NOTES.search(line.strip()):
            context = lines[max(0, i-2):i+3]
            failed = any(re.search(r"^\s*(?:ERROR\b|NOTE: The SAS System stopped processing)",
                                   item, re.I) for item in context)
            yield i, "critical" if failed else "warning"


def trim_log(text):
    """Keep the lines that mention a problem, plus one line of context each."""
    lines = [TIMESTAMP_RE.sub("", l).rstrip() for l in text.splitlines()]
    for i, severity in sas_findings(lines):
        lines[i] = f"[SAS {severity}] {lines[i]}"
    keep = set()
    for i, line in enumerate(lines):
        if KEEP_RE.search(line) or line.startswith("[SAS "):
            keep.update(j for j in (i - 1, i, i + 1) if 0 <= j < len(lines))
    out = [lines[i] for i in sorted(keep) if lines[i].strip()]
    if len(out) > MAX_LINES_PER_JOB:
        out = out[:MAX_LINES_PER_JOB] + ["... (log trimmed)"]
    return "\n".join(out)


def failed_step(job):
    for step in job.get("steps", []):
        if step.get("conclusion") == "failure":
            return step.get("name", "?")
    return "?"


def failed_logs(gh, runs):
    """Return every failed job, including explicit gaps in the evidence."""
    for run in runs:
        if run.get("conclusion") != "failure":
            continue
        found = False
        for job in gh.jobs(run["id"]):
            if job.get("conclusion") != "failure":
                continue
            found = True
            title = f"=== job '{job['name']}' failed at step '{failed_step(job)}' ==="
            yield title, gh.job_log(job["id"])
        if not found:
            yield "No failed job found", ""


def summarize(jobs):
    return "\n\n".join(f"{title}\n{trim_log(body)}" for title, body in jobs)[:MAX_CHARS]


def build_digest(gh, runs):
    return summarize(failed_logs(gh, runs)) or "(no failed job logs were found)"
