"""Read-only demonstration using synthetic XML and a fixed manifest entry."""
import hashlib
import xml.etree.ElementTree as ET

SOURCE = b'<demo locale="ko"/>\n'
MANIFEST = b'<files><file name="install.xml" size="20" checksum="87b05e476f3b9dbecb7705b8fd83b18e"/></files>'


def propose(source):
    token = b'locale="ko"'
    if source.count(token) != 1:
        raise ValueError("Expected exactly one Korean locale token")
    return source.replace(token, b'locale="ja"')


def matches(data, manifest):
    entries = ET.fromstring(manifest).findall(".//file[@name='install.xml']")
    if len(entries) != 1:
        raise ValueError("Expected exactly one install.xml entry")
    entry = entries[0]
    digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
    return (str(len(data)) == entry.get("size")
            and digest == entry.get("checksum", "").lower())


def main():
    for label, data, expected in [
        ("Original", SOURCE, False),
        ("Candidate", propose(SOURCE), True),
    ]:
        ok = matches(data, MANIFEST)
        verdict = "MATCH - human review required" if ok else "REJECT"
        print(f"{label} ({len(data)} bytes): {verdict}")
        if ok != expected:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
