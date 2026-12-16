"""Hard limits on what the repair agent may change.

These checks run in plain Python, outside the model, so the agent cannot talk
its way past them. Keep the dangerous-statement list in sync with rule R6 in
ci/lint_sas.py (the lint enforces it for human commits too).
"""
import re

# Only numbered SAS programs in the repository root may be edited. This rules
# out workflow files, CI scripts, notes, sub-folders and path tricks like ../.
ALLOWED_PATH = re.compile(r"^\d{2}_[a-z0-9_]+\.sas$")
MAX_BYTES = 20_000
# A fix should be small. Refuse an edit that throws away most of a program.
MIN_KEPT_FRACTION = 0.5

BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)

# Statements that run operating-system commands or reach the network. They
# would execute on the self-hosted runner, i.e. on a real computer.
DANGEROUS = [
    (re.compile(r"^x\s+[\"'%&]", re.I), "the X statement runs an operating-system command"),
    (re.compile(r"^systask\b", re.I), "SYSTASK runs an operating-system command"),
    (re.compile(r"\bcall\s+system\b", re.I), "CALL SYSTEM runs an operating-system command"),
    (re.compile(r"%sysexec\b", re.I), "%SYSEXEC runs an operating-system command"),
    (re.compile(r"%sysfunc\s*\(\s*system\b", re.I), "%SYSFUNC(SYSTEM) runs an operating-system command"),
    (re.compile(r"\bpipe\b", re.I), "FILENAME/INFILE PIPE runs an operating-system command"),
    (re.compile(r"^filename\s+\S+\s+(url|ftp|socket|email|sftp)\b", re.I),
     "FILENAME to a network target"),
    (re.compile(r"\bproc\s+(http|socket|soap)\b", re.I), "PROC HTTP/SOCKET/SOAP reaches the network"),
]


def check_path(path):
    """Return an error message if `path` may not be read or edited, else None."""
    if not isinstance(path, str) or not ALLOWED_PATH.match(path):
        return (f"'{path}' is not allowed. Only numbered programs in the repository "
                "root (like 04_age_groups.sas) may be read or edited.")
    return None


def dangerous_statements(code):
    """Return a list of reasons why `code` must not be committed."""
    code = BLOCK_COMMENT_RE.sub(" ", code)
    reasons = []
    for raw in code.split(";"):
        stmt = " ".join(raw.split())
        if not stmt:
            continue
        for regex, reason in DANGEROUS:
            if regex.search(stmt):
                reasons.append(f"'{stmt[:50]}' {reason}")
                break
    return reasons


def check_change(old, new):
    """Return an error message if replacing `old` with `new` is not allowed."""
    if not new.strip():
        return "The new content is empty. Deleting a program is not allowed."
    if len(new.encode("utf-8")) > MAX_BYTES:
        return f"The new content is larger than {MAX_BYTES} bytes."
    old_lines = [l for l in old.splitlines() if l.strip()]
    new_lines = [l for l in new.splitlines() if l.strip()]
    if old_lines and len(new_lines) < len(old_lines) * MIN_KEPT_FRACTION:
        return ("The edit removes more than half of the program. Make a smaller, "
                "targeted fix, or call give_up.")
    reasons = dangerous_statements(new)
    if reasons:
        return "Not allowed: " + "; ".join(reasons)
    return None
