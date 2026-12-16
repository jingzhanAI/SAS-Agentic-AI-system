"""Human-readable summary of the machine verdict."""
from pathlib import Path

from shared.results import write_json


def render(report):
    def fmt(value):
        if value is None:
            return "—"
        if isinstance(value, bool):
            return "PASS" if value else "FAIL"
        return str(value)

    lines = ["# Statistical validation", "", f"**{report['status']}** · {report['reason']}",
             "", f"Commit `{report.get('checked_sha') or 'local'}`",
             "", f"Python **{report.get('python_status', 'not_run')}** · SAS **{report['sas_status']}**",
             "", "Absolute tolerance 1e-8. Counts must match exactly. Sample standard deviation uses N−1."]
    if report["checks"]:
        lines += ["", "| Metric | Baseline | Python | SAS | Python absolute error | Python vs baseline | SAS vs both |",
                  "|---|---:|---:|---:|---:|---|---|"]
        for row in report["checks"]:
            lines.append("| " + " | ".join(fmt(row[k]) for k in (
                "metric", "expected", "python", "sas", "absolute_error", "python_pass", "cross_pass")) + " |")
    if "sysinfo" in report:
        lines.extend(["", f"PROC COMPARE SYSINFO = {report['sysinfo']}"])
    if report["sas_status"] == "error":
        lines.extend(["", f"SAS execution failed. Exit code {fmt(report.get('sas_exit_code'))}."])
    lines.extend(["", "A human must verify the baseline and approve any merge."])
    return "\n".join(lines) + "\n"


def publish_statistics(directory, report):
    directory = Path(directory)
    write_json(directory / "statistical_testing_result.json", report)
    (directory / "statistical_report.md").write_text(render(report), encoding="utf-8")
