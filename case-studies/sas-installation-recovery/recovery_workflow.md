# Recovery workflow

| Step | Evidence or decision |
| --- | --- |
| Diagnose | Identify the missing relative path, product build, platform and locale from the failure and package metadata. |
| Establish a reference | Obtain the expected size and checksum from a trusted target manifest before generating candidates. Stop if the entry is missing or ambiguous. |
| Propose | Compare sibling packages from the same build and platform. Change only the identified locale token in memory. |
| Verify | Compare raw byte length and digest. Reject either mismatch. Preserve encoding, line endings and the final newline. |
| Hand off | Show the diff and both checks to a human. If the candidate fails, request clean media from the vendor. |
| Validate | After an approved restoration, recheck the file on disk and run SAS Depot Checker before retrying setup. |

MD5 is used here for compatibility with the recorded manifest. It cannot establish publisher authenticity. If the package source is in doubt, obtain trusted installation media.

The [demo](verify_checksum.py) covers proposal and verification only. It never writes to an installation directory or starts setup.
