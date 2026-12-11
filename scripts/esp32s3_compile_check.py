#!/usr/bin/env python3
"""Compile TinyRTCM3 for ESP32-S3 through examples/SelfTest (issue #8).

TinyRTCM3 is a library with no sketch, so `pio run -e esp32s3` cannot link
(the Arduino core's main.cpp needs setup() and loop()). This script instead
builds the library and the SelfTest sketch with `pio ci`, using the `esp32s3`
env from platformio.ini. That env pins platform = espressif32@6.13.0 and the
-std flags, so one place defines the toolchain and nothing new is downloaded
when that platform is already installed.

Usage (PlatformIO Core on PATH, or pass --pio):
  python scripts/esp32s3_compile_check.py             compile + link check
  python scripts/esp32s3_compile_check.py --check-std also prove -std=gnu++17 is the last -std flag
  python scripts/esp32s3_compile_check.py --offline   fail if PlatformIO downloads or installs anything

Exit 0 only when the library and SelfTest compile and link. No flashing.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = "esp32s3"
EXAMPLE = os.path.join("examples", "SelfTest")
# `pio ci -v` prints each SCons action; on espressif32 6.13.0 printing the elf2image
# action raises this TypeError after the image was already created. It only happens
# with -v, so --check-std tolerates it and the plain check never uses -v.
KNOWN_VERBOSE_PRINT_BUG = "unsupported operand type(s) for +: '_Null' and 'str'"


def find_pio(explicit):
    pio = explicit or os.environ.get("PIO") or shutil.which("pio") or shutil.which("platformio")
    if not pio:
        sys.exit("pio not found: put PlatformIO Core on PATH or pass --pio")
    return pio


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pio", help="path to the pio executable")
    ap.add_argument("--check-std", action="store_true", help="run verbose and check the -std flag order on library sources")
    ap.add_argument("--expect-std", default="gnu++17", help="the -std value that must come last (default gnu++17)")
    ap.add_argument("--offline", action="store_true", help="fail if PlatformIO downloads, installs or updates anything")
    args = ap.parse_args()

    cmd = [find_pio(args.pio), "ci", EXAMPLE, "--lib", ".", "-c", "platformio.ini", "-e", ENV]
    if args.check_std:
        cmd.append("-v")
    print("+ " + " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, errors="replace")
    out = proc.stdout
    print(out)
    lines = out.splitlines()
    compile_errors = [l for l in lines if re.search(r"\.(cpp|c|h|ino):\d+(:\d+)?: error:", l)]
    warnings = [l for l in lines if re.search(r"\.(cpp|c|h|ino):\d+(:\d+)?: warning:", l)]
    print("compile errors: %d, compile warnings: %d" % (len(compile_errors), len(warnings)))

    ok = proc.returncode == 0
    if not ok and args.check_std and not compile_errors and KNOWN_VERBOSE_PRINT_BUG in out \
            and "Successfully created" in out:
        print("note: tolerating the known pio -v print error after the image was created")
        ok = True
    if not ok:
        print("FAIL: pio ci exited %d" % proc.returncode)
        return 1

    if args.offline:
        net = [l for l in lines if re.search(r"Downloading|Installing|Unpacking|Updating|Tool Manager", l)]
        if net:
            print("FAIL: --offline but PlatformIO fetched something:")
            print("\n".join(net[:10]))
            return 1

    if args.check_std:
        want = "-std=" + args.expect_std
        checked = 0
        for l in lines:
            if "g++" in l and "TinyRtcm" in l and ".cpp" in l:
                stds = re.findall(r"-std=[A-Za-z0-9+]+", l)
                checked += 1
                if not stds or stds[-1] != want:
                    print("FAIL: library compile line ends with %s, wanted %s" % (stds[-1] if stds else "no -std", want))
                    return 1
        if checked == 0:
            print("FAIL: no TinyRTCM3 g++ compile line found in verbose output")
            return 1
        print("OK: %d TinyRTCM3 compile lines, last -std is %s" % (checked, want))

    print("OK: TinyRTCM3 + examples/SelfTest compile and link for esp32s3")
    return 0


if __name__ == "__main__":
    sys.exit(main())