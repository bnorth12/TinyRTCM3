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

Pass rules (see evaluate()):
  - Any `error:`, `undefined reference` or `collect2` line fails, even with exit 0.
  - Any [FAILED] fails, except the single one the known -v print bug causes.
  - firmware.elf must show link evidence (a link line plus the RAM/Flash size lines).
  - Exit 0 additionally needs a [SUCCESS] line. "Successfully created" does not
    count: the bootloader image prints it early in every build.
  - --check-std only: a non-zero exit is tolerated when the sole failure is the
    known `pio -v` TypeError raised by the firmware.bin action after firmware.elf
    linked: no [SUCCESS], exactly one [FAILED] after that TypeError, no other
    `*** [target]` failure and no other TypeError.
Unit tests with canned pio output: python -m unittest discover -s scripts -p "test_*.py"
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
# action raises this TypeError after firmware.elf linked. It only happens with -v,
# so --check-std tolerates it (narrowly, see evaluate()) and the plain check never uses -v.
KNOWN_VERBOSE_PRINT_BUG = "unsupported operand type(s) for +: '_Null' and 'str'"

ERROR_LINE = re.compile(r"error:|undefined reference|collect2")
COMPILE_ERROR = re.compile(r"\.(cpp|c|h|ino):\d+(:\d+)?: error:")
COMPILE_WARNING = re.compile(r"\.(cpp|c|h|ino):\d+(:\d+)?: warning:")
SUCCESS_BANNER = re.compile(r"\[SUCCESS\]")
FAILED_BANNER = re.compile(r"\[FAILED\]")
SCONS_TARGET_FAILURE = re.compile(r"^\*\*\* \[")
KNOWN_FIRMWARE_BIN_FAILURE = re.compile(
    r"^\*\*\* \[[^\]]*firmware\.bin\] TypeError\s*: " + re.escape(KNOWN_VERBOSE_PRINT_BUG) + r"\s*$")
LINK_LINE = re.compile(r"(?:\bLinking\s+|-o\s+)\S*firmware\.elf\b")
RAM_LINE = re.compile(r"^RAM:\s")
FLASH_LINE = re.compile(r"^Flash:\s")
NETWORK_LINE = re.compile(r"Downloading|Installing|Unpacking|Updating|Tool Manager")


def find_pio(explicit):
    pio = explicit or os.environ.get("PIO") or shutil.which("pio") or shutil.which("platformio")
    if not pio:
        sys.exit("pio not found: put PlatformIO Core on PATH or pass --pio")
    return pio


def run_subprocess(cmd, cwd):
    proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, errors="replace")
    return proc.returncode, proc.stdout


def _first(lines, pattern):
    for i, line in enumerate(lines):
        if pattern.search(line):
            return i
    return None


def link_evidence(lines):
    """Index of the first firmware.elf link line if the size lines also printed, else None."""
    link = _first(lines, LINK_LINE)
    if link is None:
        return None
    if _first(lines, RAM_LINE) is None or _first(lines, FLASH_LINE) is None:
        return None
    return link


def evaluate(out, returncode, check_std=False):
    """Judge one pio ci run. Returns (ok, notes, failures)."""
    lines = [l.rstrip("\r") for l in out.splitlines()]
    notes, failures = [], []

    bad = [l for l in lines if ERROR_LINE.search(l)]
    if bad:
        failures.append("%d error line(s) (error: / undefined reference / collect2), first: %s"
                        % (len(bad), bad[0].strip()[:200]))
    success = [i for i, l in enumerate(lines) if SUCCESS_BANNER.search(l)]
    failed = [i for i, l in enumerate(lines) if FAILED_BANNER.search(l)]
    link = link_evidence(lines)

    if returncode == 0:
        if failed:
            failures.append("[FAILED] printed although pio exited 0")
        if not success:
            failures.append("no [SUCCESS] line")
        if link is None:
            failures.append("no firmware.elf link evidence (link line plus RAM and Flash lines)")
        return not failures, notes, failures

    failures.insert(0, "pio ci exited %d" % returncode)
    if not check_std:
        return False, notes, failures

    # --check-std runs with -v: tolerate only the known print bug on the firmware.bin action.
    known = [i for i, l in enumerate(lines) if KNOWN_FIRMWARE_BIN_FAILURE.search(l.strip())]
    if not known:
        failures.append("no known TypeError from the firmware.bin action")
    other_type = [l for l in lines if "TypeError" in l and KNOWN_VERBOSE_PRINT_BUG not in l]
    if other_type:
        failures.append("a different TypeError: %s" % other_type[0].strip()[:200])
    other_target = [l for l in lines if SCONS_TARGET_FAILURE.search(l)
                    and not KNOWN_FIRMWARE_BIN_FAILURE.search(l.strip())]
    if other_target:
        failures.append("another failed target: %s" % other_target[0].strip()[:200])
    if link is None:
        failures.append("no firmware.elf link evidence (link line plus RAM and Flash lines)")
    elif known and link > known[0]:
        failures.append("firmware.elf link evidence comes after the TypeError")
    if success:
        failures.append("[SUCCESS] printed in a run that also failed")
    if len(failed) != 1:
        failures.append("expected exactly one [FAILED], found %d" % len(failed))
    elif known and failed[0] < known[0]:
        failures.append("[FAILED] printed before the known TypeError")
    if not failures[1:]:
        notes.append("tolerating the known pio -v print error from the firmware.bin action after firmware.elf linked")
        return True, notes, []
    return False, notes, failures


def main(argv=None, runner=run_subprocess):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pio", help="path to the pio executable")
    ap.add_argument("--check-std", action="store_true", help="run verbose and check the -std flag order on library sources")
    ap.add_argument("--expect-std", default="gnu++17", help="the -std value that must come last (default gnu++17)")
    ap.add_argument("--offline", action="store_true", help="fail if PlatformIO downloads, installs or updates anything")
    args = ap.parse_args(argv)

    cmd = [find_pio(args.pio), "ci", EXAMPLE, "--lib", ".", "-c", "platformio.ini", "-e", ENV]
    if args.check_std:
        cmd.append("-v")
    print("+ " + " ".join(cmd), flush=True)
    returncode, out = runner(cmd, ROOT)
    print(out)
    lines = out.splitlines()
    print("compile errors: %d, compile warnings: %d" % (
        len([l for l in lines if COMPILE_ERROR.search(l)]),
        len([l for l in lines if COMPILE_WARNING.search(l)])))

    ok, notes, failures = evaluate(out, returncode, args.check_std)
    for n in notes:
        print("note: " + n)
    if not ok:
        for f in failures:
            print("FAIL: " + f)
        return 1

    if args.offline:
        net = [l for l in lines if NETWORK_LINE.search(l)]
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
