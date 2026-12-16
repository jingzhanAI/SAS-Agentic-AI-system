# AI-assisted SAS installation recovery with checksum verification

The Japanese Windows 32-bit package for SAS Universal Viewer (94170) was missing `install.xml`. Could a neighboring language package help recover it without guessing what the installer should do?

## Evidence from the incident

The Japanese package's `filelist.xml` recorded a size of **270 bytes** and MD5 `f6225cc56f01841114f4d99f68b4a6f3`. The Korean file also measured 270 bytes, but its MD5 began with `4402ed6d`. Copying it unchanged would have passed a size check.

Changing the Korean resource path from `native_nls/ko` to `native_nls/ja` produced a candidate that matched both values. The Japanese file on disk also matched. The check covered one file. Full depot validation and installation success remain unconfirmed.

## Reproduce the decision

This case study uses synthetic XML and an independently fixed checksum. It includes no SAS installer files. Run from the repository root with Python 3.9+ and the standard library.

```sh
cd case-studies/sas-installation-recovery
python verify_checksum.py
python -m unittest -v
```

The demo rejects the unchanged Korean sample and accepts the Japanese candidate for human review. Both are 20 bytes. All operations happen in memory.

See the [recovery workflow](recovery_workflow.md) for the handoff and limits of the check. This is a prototype for a future environment recovery agent.
