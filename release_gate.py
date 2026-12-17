"""Commit-bound SAS release checks. No GitHub write client or deployment tools."""
import argparse
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from agents.diagnosis_agent import diagnose
from agents.repair_agent import RepairAgent
from agents.audit_agent import audit
from agents.data_quality_agent import check_commit as quality
from agents.statistical_testing_agent import check_commit as statistics

PROGRAM = "01_prep.sas"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(out, name, report):
    (out / (name + ".json")).write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8")


def validate_bundle(directory, sha, job):
    dq, stat = [json.loads((directory / name).read_text(encoding="utf-8-sig"))
                for name in ("dq_result.json", "stat_result.json")]
    for report in (dq, stat):
        require(report["commit"] == sha and report["run_id"] == job, "Stale evidence")
    require(dq["gate"] == "passed" and dq["critical"] == dq["warning"] == 0
            and dq["required"] == dq["observed"] == len(dq["checks"]) > 0
            and not dq["missing_checks"], "Incomplete quality gate")
    require(stat["passed"] is True and stat["sysinfo"] == 0
            and stat["reference"] == "ci_2026", "Invalid statistical gate")


def batch(exe, source):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / PROGRAM).write_text(source, encoding="ascii")
        result = subprocess.run([exe, "-sysin", str(base / PROGRAM), "-noterminal",
                                 "-nosplash", "-sasuser", str(base), "-noxcmd", "-log", str(base / "test.log"),
                                 "-print", str(base / "test.lst")],
                                cwd=tmp, capture_output=True, timeout=120)
        log = (base / "test.log").read_text(errors="replace")
        return result.returncode, log


class Snapshot:
    def __init__(self, text):
        self.text = text

    def list_sas_files(self, branch):
        return [PROGRAM]

    def read_file(self, path, branch):
        return self.text if path == PROGRAM else None


def propose(source, diagnosis, client, model):
    if not diagnosis["auto_repairable"]:
        return {"gave_up": "Diagnosis requires human review"}
    if client is None:
        return RepairAgent.repair_terminator(PROGRAM, source, diagnosis)
    return RepairAgent(Snapshot(source), client, model).attempt(
        {"number": 0, "title": "Isolated SAS validation", "head": {"ref": "scratch"}},
        json.dumps(diagnosis), [])


def review(source, diagnosis, sha, out, client, model):
    patch = propose(source, diagnosis, client, model)
    require(set(patch.get("files", {})) == {PROGRAM}, patch.get("gave_up", "Invalid proposal"))
    fixed = patch["files"][PROGRAM]
    diff = "".join(difflib.unified_diff(source.splitlines(True), fixed.splitlines(True),
                                        "a/" + PROGRAM, "b/" + PROGRAM))
    require(diff and patch["explanation"].strip(), "Missing change or reason")
    attempt = dict(reason=patch["explanation"], diff=diff, verified=False)
    repair = dict(agent="repair", commit=sha, status="proposed", attempt_history=[attempt])
    write(out, "repair_result", repair)
    critic = audit({PROGRAM: source}, {PROGRAM: fixed}, sha, client, model)
    write(out, "audit_result", critic)
    require(not critic["findings"] and (client is None or critic["critic"] == "no_issue_found"),
            "Audit requires escalation")
    return fixed, repair


def exercise(root, sha, out, exe, client, model):
    original = (root / PROGRAM).read_text(encoding="utf8")
    require(original.rstrip().endswith("\nrun;"), "Fixture changed")
    broken = original.rstrip()[:-4] + "runnn;\n"
    rc, log = batch(exe, broken)
    errors = "\n".join(re.findall(r"^\s*ERROR[^\n]*", log, re.M | re.I))
    diagnosis = diagnose(errors, sha, client, model)
    diagnosis.update(sas_exit=rc, scenario="isolated_fault")
    write(out, "diagnosis_result", diagnosis)
    require(rc >= 2 and diagnosis["category"] == "syntax", "Expected genuine SAS syntax failure")
    fixed, repair = review(broken, diagnosis, sha, out, client, model)
    require(fixed.rstrip() == original.rstrip(), "Refusing non-reference code")
    rc, log = batch(exe, original + """
proc datasets lib=work nolist;
  change class_prep=reference;
quit;
""" + fixed + """
proc compare base=work.reference compare=work.class_prep method=absolute criterion=0 noprint;
run;
%put REPAIR_SYSINFO=&sysinfo;
""")
    require(rc == 0 and re.search(r"^REPAIR_SYSINFO=0\s*$", log, re.M)
            and not re.search(r"^\s*(ERROR|WARNING)\b", log, re.M), "Repair verification failed")
    repair["attempt_history"][0].update(verified=True, sas_exit=rc, sysinfo=0)
    repair.update(status="verified_in_scratch", human_approval_required=True)
    write(out, "repair_result", repair)
    return rc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--failed", action="store_true")
    parser.add_argument("--model", help="Explicit opt-in for trusted synthetic data only")
    args = parser.parse_args()
    root, sha, model = args.root.resolve(), args.sha, args.model
    require(re.fullmatch("[0-9a-f]{40}", sha), "Expected full SHA")
    out = root / "ci_out" / "phase10" / sha / uuid.uuid4().hex
    out.mkdir(parents=True, exist_ok=False)
    state = dict(schema_version=1, commit=sha, gate="blocked", model=model,
                 agent_commit=subprocess.check_output(["git", "rev-parse", "HEAD"],
                 cwd=Path(__file__).resolve().parent, text=True).strip())
    client = None
    try:
        if model:
            from anthropic import Anthropic
            client = Anthropic(timeout=45, max_retries=1)
        if args.failed:
            # Never execute proposals from a real failed run or override its exit.
            log = (root / "ci_out/sas.log").read_text(errors="replace")
            sections = re.split(r"^NOTE: CI-PROGRAM-START (\S+)\s*$", log, flags=re.M)
            first = sections[2] if len(sections) > 2 and sections[1] == PROGRAM else ""
            diagnostic = re.findall(r"^\s*ERROR[^\n]*", first, re.M)
            diagnosis = diagnose("\n".join(diagnostic) if diagnostic else log, sha, client, model)
            diagnosis["scope"] = PROGRAM if diagnostic else "pipeline"
            write(out, "diagnosis_result", diagnosis)
            if diagnostic and diagnosis["auto_repairable"] and "FAIL  01_prep.sas" in (
                    root / "ci_out/summary.txt").read_text(encoding="utf-8-sig"):
                review((root / PROGRAM).read_text(encoding="utf8"), diagnosis,
                       sha, out, client, model)
            raise ValueError("Upstream SAS failed. Maintainer review required")
        exe = os.getenv("SAS_EXE") or r"C:\Program Files\SASHome\SASFoundation\9.4\sas.exe"
        year = root / "ci_out/education/2026"
        job = (year / "LATEST.txt").read_text(encoding="utf-8-sig").strip()
        require(re.fullmatch("[a-f0-9]{32}", job), "Invalid job")
        state["job"] = job
        directory = year / job / "agents"
        validate_bundle(directory / sha, sha, job)
        dq = quality(directory, root / "config/agent_quality.json", sha, client, model)
        write(out, "data_quality_result", dq)
        stat = statistics(directory, root / "config/agent_ci_baseline.json", sha, exe,
                          out / "compare.html")
        write(out, "statistical_testing_result", stat)
        require(dq["status"] == stat["status"] == "passed" and stat["sysinfo"] == 0,
                "Agent validation failed")
        exercise(root, sha, out, exe, client, model)
        state.update(gate="passed", approval="pending_human", scenario="isolated_fault")
        print("Five-agent gate passed", job, sha)
    finally:
        write(out, "release_gate", state)


if __name__ == "__main__":
    main()
