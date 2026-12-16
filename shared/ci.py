"""Conservative GitHub Actions workflow checks."""


def ci_state(runs, required=()):
    latest = {}
    for run in runs:
        if run.get("event") == "pull_request":
            key = run.get("workflow_id")
            if key is None:
                return "unknown", []
            # A rerun keeps its run number, but increments run_attempt.
            def order(item):
                return (item.get("run_number", item.get("id", 0)), item.get("run_attempt", 1))
            if key not in latest or order(run) > order(latest[key]):
                latest[key] = run

    selected = list(latest.values())
    if set(required) - latest.keys():
        return "missing", selected
    if not selected:
        return "none", []
    if any(r.get("status") in ("queued", "pending", "requested", "waiting", "in_progress")
           for r in selected):
        return "pending", selected
    if any(r.get("status") != "completed" for r in selected):
        return "unknown", selected
    results = {r.get("conclusion") for r in selected}
    for value in ("cancelled", "skipped", "timed_out", "startup_failure", "action_required"):
        if value in results:
            return value, selected
    if results - {"success", "failure"}:
        return "unknown", selected
    return ("failure" if "failure" in results else "success"), selected


def check_runs(gh, sha, required, required_jobs):
    """A green workflow can still contain a skipped required job."""
    state, runs = ci_state(gh.workflow_runs(sha), required | required_jobs.keys())
    if state != "success":
        return state, runs
    for run in runs:
        names = required_jobs.get(run["workflow_id"])
        if not names:
            continue
        jobs = [job for job in gh.jobs(run["id"]) if job.get("name") in names]
        if names - {job["name"] for job in jobs}:
            return "missing", runs
        for job in jobs:
            if job.get("status") != "completed":
                return "pending", runs
            result = job.get("conclusion")
            if result != "success":
                return (result if result in ("cancelled", "skipped", "timed_out") else "unknown"), runs
    return state, runs
