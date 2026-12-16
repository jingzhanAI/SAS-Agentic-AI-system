"""Compare the cumulative change without GitHub credentials or write tools."""
import json

from .prompts import SYSTEM_PROMPT
from .semantic_rules import inspect_changes


def audit(before, after, sha, client=None, model=None, history=()):
    findings = inspect_changes(before, after)
    report = {"agent": "audit", "reviewed_sha": sha, "findings": findings,
              "status": "flagged" if findings else "needs_review",
              "human_approval_required": True, "critic": "disabled"}
    if client is None:
        return report
    # Isolated context. No generator messages, tools, or GitHub client.
    try:
        response = client.messages.create(
            model=model, max_tokens=1000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps({
                "before": before, "after": after,
                "reasons": [{"files": item["files"], "reason": item["reason"]}
                            for item in history],
            })}])
        result = json.loads(response.content[0].text)
        verdict, evidence = result["verdict"], result["evidence"]
        if (response.stop_reason != "end_turn" or not isinstance(evidence, str)
                or not evidence.strip() or verdict not in ("flagged", "uncertain", "no_issue_found")):
            raise ValueError("Invalid review")
        report.update(critic=verdict, evidence=evidence)
        if verdict == "flagged":
            report["status"] = "flagged"
        elif not findings and verdict == "no_issue_found":
            report["status"] = "no_issue_found"
    except Exception:
        # API outages or malformed model output must never imply approval.
        report["critic"] = "unavailable"
    return report
