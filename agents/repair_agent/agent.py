"""Generate a bounded SAS patch without committing it."""
import difflib

from shared import guardrails
from .prompts import SYSTEM_PROMPT

MAX_TURNS = 12            # model calls per attempt
TOOLS = [
    {"name": "list_files",
     "description": "List the SAS programs on the pull request branch.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_file",
     "description": "Read a SAS program from the branch (shows your staged edit if you made one).",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"}},
                      "required": ["path"]}},
    {"name": "write_file",
     "description": "Stage the complete new content of an existing SAS program. "
                    "Nothing is committed until you call finish.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "finish",
     "description": "Finish this attempt: commit the staged edits.",
     "input_schema": {"type": "object",
                      "properties": {"commit_message": {"type": "string"},
                                     "explanation": {"type": "string"}},
                      "required": ["commit_message", "explanation"]}},
    {"name": "give_up",
     "description": "Stop without a fix and hand the pull request to a person.",
     "input_schema": {"type": "object",
                      "properties": {"reason": {"type": "string"}},
                      "required": ["reason"]}},
]


class RepairAgent:
    @staticmethod
    def repair_terminator(path, source, diagnosis):
        """Correct one extra or transposed letter in the final RUN statement."""
        last = source.rstrip().split("\n")[-1]
        if (guardrails.check_path(path) or diagnosis.get("category") != "syntax"
                or diagnosis.get("auto_repairable") is not True
                or last.lower() not in {"rnu;", "runx;", "runn;", "runnn;"} or source.count(last) != 1):
            return {"gave_up": "No unique approved terminator correction"}
        fixed = source.replace(last, "run;")
        reason = guardrails.check_change(source, fixed)
        if reason:
            return {"gave_up": reason}
        return {"files": {path: fixed}, "explanation": "SAS syntax error at invalid RUN terminator"}

    def __init__(self, gh, client, model):
        self.gh, self.client, self.model = gh, client, model
        self.tokens_in = self.tokens_out = 0

    def attempt(self, pr, digest, history):
        """Let the model work once. Returns a dict: files, message, explanation or gave_up."""
        branch = pr["head"]["ref"]
        files = self.gh.list_sas_files(branch)
        original, staged = {}, {}

        def current(path):
            if path in staged:
                return staged[path]
            if path not in original:
                original[path] = self.gh.read_file(path, branch) or ""
            return original[path]

        def run_tool(name, args):
            if name == "list_files":
                return "\n".join(files)
            if name in ("read_file", "write_file"):
                path = args.get("path", "")
                error = guardrails.check_path(path)
                if error:
                    return "Rejected: " + error
                if path not in files:
                    return f"Rejected: {path} does not exist on the branch."
                if name == "read_file":
                    return current(path)
                new = args.get("content", "")
                error = guardrails.check_change(current(path), new)
                if error:
                    return "Rejected: " + error
                before = current(path)
                if new == before:
                    return "No change: the content is identical."
                staged[path] = new
                diff = "".join(difflib.unified_diff(
                    before.splitlines(True), new.splitlines(True), path, path, n=1))
                return "Staged. Diff of this write:\n" + diff
            return "Unknown tool."

        prompt = (f"Pull request #{pr['number']} \"{pr['title']}\" (branch {branch}) has "
                  f"failing CI checks.\n\nFailure digest from the latest run:\n{digest}\n")
        if history:
            prompt += "\nEarlier attempts on this pull request:\n" + "\n".join(history) + "\n"
        prompt += "\nFix it with the tools. Call finish when your edit is complete."
        messages = [{"role": "user", "content": prompt}]

        for _ in range(MAX_TURNS):
            response = self.client.messages.create(
                model=self.model, max_tokens=8192, system=SYSTEM_PROMPT,
                tools=TOOLS, messages=messages)
            self.tokens_in += response.usage.input_tokens
            self.tokens_out += response.usage.output_tokens
            messages.append({"role": "assistant",
                             "content": [_block_param(b) for b in response.content]})
            calls = [b for b in response.content if b.type == "tool_use"]
            if not calls:
                text = " ".join(b.text for b in response.content if b.type == "text")
                return {"gave_up": text or "The model stopped without a fix."}
            results = []
            for call in calls:
                if call.name == "give_up":
                    return {"gave_up": call.input.get("reason", "no reason given")}
                if call.name == "finish":
                    if not staged:
                        output = "Nothing is staged. Use write_file first, or call give_up."
                    else:
                        return {"files": dict(staged),
                                "original": {p: original.get(p, "") for p in staged},
                                "message": call.input.get("commit_message", "Fix SAS CI failure"),
                                "explanation": call.input.get("explanation", "")}
                else:
                    output = run_tool(call.name, call.input)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": output})
            messages.append({"role": "user", "content": results})
        return {"gave_up": f"No finished fix after {MAX_TURNS} model turns."}


def _block_param(block):
    """Turn a response block back into a request block for the next model call."""
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    if block.type == "text":
        return {"type": "text", "text": block.text}
    # Thinking blocks (and any other kind) must be sent back exactly as received,
    # or the model rejects the next turn after a tool call.
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return {k: v for k, v in vars(block).items() if v is not None}
