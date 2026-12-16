#!/usr/bin/env python3
"""Static checks for the team's SAS programs, run by the GitHub Actions workflow.

This is a lint, not a SAS compiler: it enforces team rules that can be checked
without SAS installed on the runner.

  R1  File names look like NN_name.sas (warning only)
  R2  Each program starts with a /* header comment */
  R3  No hard-coded personal paths (/export/..., /home/..., C:\\...)
  R4  Every DATA or PROC step is closed with run; or quit;
  R5  Every WORK dataset a program reads is created by that program
      or by an earlier-numbered program (catches "logical conflicts")
  R6  No statements that run operating-system commands or reach the network
      (X, SYSTASK, PIPE, CALL SYSTEM, %SYSEXEC, FILENAME URL/FTP, PROC HTTP).
      These would run on the self-hosted runner, i.e. on a real computer.
      Keep this list in sync with agents/guardrails.py.

Files listed in ci/lint_exclude.txt (one name per line) are skipped.
Usage: python ci/lint_sas.py [repo_dir]
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
NAME_RE = re.compile(r"^\d{2}_[a-z0-9_]+\.sas$")
PATH_RE = re.compile(r"""["'](?:/export/|/home/|/Users/|[A-Za-z]:\\)""")
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
PAREN_RE = re.compile(r"\([^()]*\)")
CREATE_RES = [re.compile(r"\bout\s*=\s*([\w.]+)", re.I),
              re.compile(r"\bcreate\s+table\s+([\w.]+)", re.I)]
USE_RES = [re.compile(r"\bdata\s*=\s*([\w.]+)", re.I),
           re.compile(r"\bfrom\s+([\w.]+)", re.I),
           re.compile(r"\bjoin\s+([\w.]+)", re.I)]


DANGEROUS = [
    (re.compile(r"^x\s+[\"'%&]", re.I), "the X statement runs an operating-system command"),
    (re.compile(r"^systask\b", re.I), "SYSTASK runs an operating-system command"),
    (re.compile(r"\bcall\s+system\b", re.I), "CALL SYSTEM runs an operating-system command"),
    (re.compile(r"%sysexec\b", re.I), "%SYSEXEC runs an operating-system command"),
    (re.compile(r"%sysfunc\s*\(\s*system\b", re.I), "%SYSFUNC(SYSTEM) runs an operating-system command"),
    (re.compile(r"\bpipe\b", re.I), "PIPE runs an operating-system command"),
    (re.compile(r"^filename\s+\S+\s+(url|ftp|socket|email|sftp)\b", re.I), "FILENAME to a network target"),
    (re.compile(r"\bproc\s+(http|socket|soap)\b", re.I), "PROC HTTP/SOCKET/SOAP reaches the network"),
]


def statements(code):
    code = BLOCK_COMMENT_RE.sub(" ", code)
    result = []
    for raw in code.split(";"):
        stmt = " ".join(raw.split())
        if stmt and not stmt.startswith("*"):
            result.append(stmt)
    return result


def work_name(name):
    """Return 'work.x' for a WORK dataset name, or None for other libraries."""
    name = name.lower().strip(".")
    if not name or name == "_null_":
        return None
    if "." not in name:
        return "work." + name
    return name if name.startswith("work.") else None


def strip_options(stmt):
    while PAREN_RE.search(stmt):
        stmt = PAREN_RE.sub(" ", stmt)
    return stmt


def check_file(path, created):
    errors, warnings = [], []
    text = path.read_text(encoding="utf-8", errors="replace")

    if not NAME_RE.match(path.name):
        warnings.append("R1 file name should look like NN_name.sas (e.g. 04_age_groups.sas)")

    first_line = next((l.strip() for l in text.splitlines() if l.strip()), "")
    if not first_line.startswith("/*"):
        errors.append("R2 missing header comment: start the file with /* name - purpose (author) */")

    code = BLOCK_COMMENT_RE.sub(" ", text)
    for match in PATH_RE.finditer(code):
        line_no = code[:match.start()].count("\n") + 1
        errors.append(f"R3 hard-coded path on line {line_no}: use a macro variable "
                      "(e.g. %let outdir=%sysfunc(pathname(work));) instead")

    open_step = None
    for stmt in statements(text):
        low = stmt.lower()
        first = low.split()[0]

        # R6: no operating-system commands or network access
        for regex, reason in DANGEROUS:
            if regex.search(stmt):
                errors.append(f"R6 '{stmt[:40]}' {reason}; not allowed in CI programs")
                break

        # R4: step boundaries
        if first in ("data", "proc"):
            if open_step:
                errors.append(f"R4 '{open_step}' is not closed with run; or quit; "
                              f"before '{stmt[:40]}'")
            open_step = " ".join(stmt.split()[:2])
        elif first in ("run", "quit"):
            open_step = None

        # R5: datasets read, then datasets written
        uses = []
        if first in ("set", "merge"):
            uses += [t for t in strip_options(stmt).split()[1:] if "=" not in t]
        for regex in USE_RES:
            uses += regex.findall(stmt)
        for name in uses:
            ds = work_name(name)
            if ds and ds not in created:
                errors.append(f"R5 reads {ds}, but no earlier program creates it "
                              "(was it renamed or deleted?)")

        if first == "data":
            for token in strip_options(stmt).split()[1:]:
                ds = work_name(token) if "=" not in token else None
                if ds:
                    created.add(ds)
        for regex in CREATE_RES:
            for name in regex.findall(stmt):
                ds = work_name(name)
                if ds:
                    created.add(ds)

    if open_step:
        errors.append(f"R4 '{open_step}' is not closed with run; or quit; at end of file")
    return errors, warnings


def main():
    exclude_file = ROOT / "ci" / "lint_exclude.txt"
    exclude = set()
    if exclude_file.exists():
        exclude = {l.strip() for l in exclude_file.read_text().splitlines()
                   if l.strip() and not l.startswith("#")}
    files = sorted(p for p in ROOT.glob("*.sas") if p.name not in exclude)
    print(f"Checking {len(files)} SAS program(s) in run order...\n")

    created, failed = set(), 0
    for path in files:
        errors, warnings = check_file(path, created)
        print(f"{'FAIL' if errors else 'PASS'}  {path.name}")
        for msg in errors:
            print(f"      ERROR   {msg}")
        for msg in warnings:
            print(f"      WARNING {msg}")
        failed += bool(errors)

    print(f"\n{len(files) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
