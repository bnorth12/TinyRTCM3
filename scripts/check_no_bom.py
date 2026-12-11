#!/usr/bin/env python3
"""Fail if any git-tracked file starts with a UTF-8 BOM (issue #5 / #8).

PlatformIO Core rejects a BOM at the start of platformio.ini, and the repo
keeps all text as UTF-8 without BOM (see .editorconfig). Run from anywhere
inside the repo: python scripts/check_no_bom.py
"""
import os
import subprocess
import sys

BOM = b"\xef\xbb\xbf"


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = subprocess.check_output(["git", "-C", root, "ls-files", "-z"]).split(b"\0")
    bad, checked = [], 0
    for raw in names:
        if not raw:
            continue
        path = os.path.join(root, raw.decode("utf-8", "surrogateescape"))
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            head = f.read(3)
        checked += 1
        if head == BOM:
            bad.append(raw.decode("utf-8", "replace"))
    if bad:
        print("FAIL: %d tracked file(s) start with a UTF-8 BOM:" % len(bad))
        for b in bad:
            print("  " + b)
        return 1
    print("OK: %d tracked files checked, none start with a UTF-8 BOM" % checked)
    return 0


if __name__ == "__main__":
    sys.exit(main())
