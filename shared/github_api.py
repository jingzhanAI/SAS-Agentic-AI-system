"""Small GitHub REST client for the repair agent (no git, no local clone).

The token needs, for this repository only:
    Contents: read and write        (commit the fix to the PR branch)
    Pull requests: read and write   (read the PR, post a comment)
    Actions: read                   (read workflow runs and job logs)
"""
import base64

import requests


class GitHubError(RuntimeError):
    pass


class GitHub:
    API = "https://api.github.com"

    def __init__(self, token, repository):
        self.repo = repository
        self.http = requests.Session()
        self.http.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    def _call(self, method, path, ok=(200, 201, 202), **kwargs):
        resp = self.http.request(method, f"{self.API}/repos/{self.repo}{path}",
                                 timeout=60, **kwargs)
        if resp.status_code not in ok:
            raise GitHubError(f"GitHub API {resp.status_code} for {method} {path}: "
                              f"{resp.text[:300]}")
        return resp.json() if resp.content else {}

    # ---- pull requests ---------------------------------------------------

    def get_pr(self, number):
        return self._call("GET", f"/pulls/{number}")

    def comment(self, number, body):
        self._call("POST", f"/issues/{number}/comments", json={"body": body})

    def behind_by(self, base, head):
        """How many commits of `base` the `head` branch does not have yet."""
        data = self._call("GET", f"/compare/{base}...{head}")
        return int(data.get("behind_by", 0))

    def update_branch(self, number, expected_head_sha):
        """Merge the base branch into the PR branch (the 'Update branch' button).

        Returns (ok, message). GitHub answers 202 and does the merge a moment later,
        so the caller must wait for the PR's head sha to change.
        """
        resp = self.http.put(f"{self.API}/repos/{self.repo}/pulls/{number}/update-branch",
                             json={"expected_head_sha": expected_head_sha}, timeout=60)
        if resp.status_code == 202:
            return True, "update started"
        try:
            message = resp.json().get("message", resp.text[:200])
        except ValueError:
            message = resp.text[:200]
        return False, f"GitHub {resp.status_code}: {message}"

    # ---- files and commits -------------------------------------------------

    def read_file(self, path, ref):
        data = self._call("GET", f"/contents/{path}", ok=(200, 404), params={"ref": ref})
        if not data or isinstance(data, list) or "content" not in data:
            return None
        return base64.b64decode(data["content"]).decode("utf-8")

    def list_sas_files(self, ref):
        data = self._call("GET", "/contents", params={"ref": ref})
        return sorted(item["name"] for item in data
                      if item["type"] == "file" and item["name"].endswith(".sas"))

    def _head(self, branch):
        return self._call("GET", f"/git/ref/heads/{branch}")["object"]["sha"]

    def commit_files(self, branch, message, files, author, expected_sha=None):
        """One commit with all the files. Returns the new commit's sha."""
        parent = self._head(branch)
        if expected_sha and expected_sha != parent:
            raise RuntimeError("PR changed during repair. Review the new head before retrying.")
        base_tree = self._call("GET", f"/git/commits/{parent}")["tree"]["sha"]
        tree = self._call("POST", "/git/trees", json={
            "base_tree": base_tree,
            "tree": [{"path": p, "mode": "100644", "type": "blob", "content": c}
                     for p, c in files.items()]})
        new = self._call("POST", "/git/commits", json={
            "message": message, "tree": tree["sha"], "parents": [parent],
            "author": {"name": author[0], "email": author[1]}})
        self._call("PATCH", f"/git/refs/heads/{branch}", json={"sha": new["sha"]})
        return new["sha"]

    # ---- CI results ----------------------------------------------------------

    def workflow_runs(self, head_sha):
        data = self._call("GET", "/actions/runs",
                          params={"head_sha": head_sha, "event": "pull_request", "per_page": 100})
        return data.get("workflow_runs", [])

    def jobs(self, run_id):
        data = self._call("GET", f"/actions/runs/{run_id}/jobs",
                          params={"filter": "latest", "per_page": 50})
        return data.get("jobs", [])

    def job_log(self, job_id):
        # GitHub answers with a redirect to the log file; requests follows it.
        resp = self.http.get(f"{self.API}/repos/{self.repo}/actions/jobs/{job_id}/logs",
                             timeout=120)
        if resp.status_code == 403:
            raise GitHubError("Cannot read job logs (403). Give the token the "
                              "'Actions: Read' permission.")
        if resp.status_code != 200:
            raise GitHubError(f"GitHub API {resp.status_code} for job log {job_id}")
        return resp.text
