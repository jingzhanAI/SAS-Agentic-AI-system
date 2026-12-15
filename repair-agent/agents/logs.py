"""Turn raw GitHub Actions job logs into a short digest the model can read."""
import re

TIMESTAMP_RE = re.compile(r"^﻿?\d{4}-\d\d-\d\dT[\d:.]+Z ")
KEEP_RE = re.compile(r"\b(ERROR|FAIL|FAILED|WARNING)\b|Error:|##\[error\]")
MAX_LINES_PER_JOB = 120
MAX_CHARS = 8000


def trim_log(text):
    """Keep the lines that mention a problem, plus one line of context each."""
    lines = [TIMESTAMP_RE.sub("", l).rstrip() for l in text.splitlines()]
    keep = set()
    for i, line in enumerate(lines):
        if KEEP_RE.search(line):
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


def build_digest(gh, runs):
    """Digest of every failed job in `runs` (workflow runs of one commit)."""
    parts = []
    for run in runs:
        if run.get("conclusion") not in ("failure", "timed_out"):
            continue
        for job in gh.jobs(run["id"]):
            if job.get("conclusion") != "failure":
                continue
            body = trim_log(gh.job_log(job["id"]))
            parts.append(f"=== job '{job['name']}' failed at step '{failed_step(job)}' ===\n{body}")
    digest = "\n\n".join(parts) or "(no failed job logs were found)"
    return digest[:MAX_CHARS]
