"""Deterministic risk indicators for SAS changes."""
import re

RULES = {
    "deduplication": r"\bnodupkey\b",
    "join": r"\b(?:(?:left|right|full|inner|cross)(?:\s+outer)?\s+)?join\b",
    "aggregation": r"\b(?:sum|mean|count|min|max|avg)\s*\(",
    "filter": r"\b(?:where|having|if)\b[^;]*",
    "grouping": r"\bby\b[^;]*",
    "missing": r"\b(?:missing|nmiss|cmiss|coalesce)\s*\(",
    "columns": r"\b(?:keep|drop)\b[^;]*",
    "length": r"\blength\b[^;]*",
    "format": r"\bformat\b[^;]*",
    "comparison": r">=|<=|<>|~=|\^=|>|<|\b(?:gt|lt|ge|le|eq|ne)\b",
}


TOKEN = re.compile(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|/\*.*?\*/|(?:^|(?<=;))\s*\*[^;]*;""", re.S)


def normalize(text):
    """Ignore ordinary comments and case outside quoted values."""
    parts = []
    start = 0
    for token in TOKEN.finditer(text):
        parts.append(text[start:token.start()].lower())
        value = token.group()
        parts.append(value if value.startswith(("'", '"')) else " ")
        start = token.end()
    return "".join(parts) + text[start:].lower()


def inspect_changes(before, after):
    findings = []
    for path, original in before.items():
        pair = (normalize(original), normalize(after[path]))
        for rule, pattern in RULES.items():
            old, new = [[m.strip() for m in re.findall(pattern, text)] for text in pair]
            if old != new:
                findings.append({"file": path, "rule": rule, "before": old, "after": new,
                                 "risk": "medium" if rule in ("format", "columns") else "high"})
    return findings
