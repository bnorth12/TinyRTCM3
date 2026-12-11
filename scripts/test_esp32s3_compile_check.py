#!/usr/bin/env python3
"""Unit tests for esp32s3_compile_check.py using canned pio output (no PlatformIO needed).

Run from the repo root: python -m unittest discover -s scripts -p "test_*.py" -v
"""
import contextlib
import importlib.util
import io
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("esp32s3_compile_check", os.path.join(HERE, "esp32s3_compile_check.py"))
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)

KNOWN = "unsupported operand type(s) for +: '_Null' and 'str'"
OTHER = "unsupported operand type(s) for +: 'NoneType' and 'str'"

HEAD = "Processing esp32s3 (platform: espressif32@6.13.0; board: esp32-s3-devkitc-1; framework: arduino)\n"
COMPILE = (
    "xtensa-esp32s3-elf-g++ -o .pio/build/esp32s3/lib59f/TinyRTCM3/TinyRtcmCodec.cpp.o -c -std=gnu++17 -Os\n"
    "xtensa-esp32s3-elf-g++ -o .pio/build/esp32s3/lib59f/TinyRTCM3/TinyRtcmVerify.cpp.o -c -std=gnu++17 -Os\n"
)
BOOTLOADER = "esptool.py v4.11.0\nCreating esp32s3 image...\nMerged 1 ELF section\nSuccessfully created esp32s3 image.\n"
LINK_V = "xtensa-esp32s3-elf-g++ -o .pio\\build\\esp32s3\\firmware.elf -mlongcalls -Wl,--gc-sections\n"
LINK_PLAIN = "Linking .pio/build/esp32s3/firmware.elf\n"
SIZE = ("RAM:   [=         ]   5.6% (used 18432 bytes from 327680 bytes)\n"
        "Flash: [=         ]   8.7% (used 291993 bytes from 3342336 bytes)\n")
UNDEFINED = ("TinyRtcmVerify.cpp:(.text+0x10): undefined reference to `foo()'\n"
             "collect2: error: ld returned 1 exit status\n"
             "*** [.pio/build/esp32s3/firmware.elf] Error 1\n")
COMPILE_ERROR = "examples/SelfTest/SelfTest.ino:12:5: error: 'bar' was not declared in this scope\n"
KNOWN_FAIL = "*** [.pio\\build\\esp32s3\\firmware.bin] TypeError : " + KNOWN + "\n"
TRACEBACK = ("Traceback (most recent call last):\n"
             "  File \"SCons\\Action.py\", line 653, in print_cmd_line\n"
             "    sys.stdout.write(s + \"\\n\")\n"
             "TypeError: " + KNOWN + "\n")
OTHER_FAIL = "*** [.pio\\build\\esp32s3\\firmware.bin] TypeError : " + OTHER + "\n"
OTHER_TB = "TypeError: " + OTHER + "\n"
SUCCESS = "========================= [SUCCESS] Took 52.94 seconds =========================\n"
FAILED = "========================= [FAILED] Took 52.94 seconds =========================\n"
SUMMARY_FAILED = "esp32s3        FAILED    00:00:52.937\n==== 1 failed, 0 succeeded in 00:00:52.937 ====\n"


def clean_plain():
    return HEAD + COMPILE + BOOTLOADER + LINK_PLAIN + SIZE + SUCCESS


def clean_link_then_known():
    return HEAD + COMPILE + BOOTLOADER + LINK_V + SIZE + KNOWN_FAIL + TRACEBACK + FAILED + SUMMARY_FAILED


class FakePio:
    """Injectable runner: returns canned (returncode, output) instead of running pio."""

    def __init__(self, returncode, output):
        self.returncode, self.output, self.cmds = returncode, output, []

    def __call__(self, cmd, cwd):
        self.cmds.append(cmd)
        return self.returncode, self.output


def run_main(returncode, output, *flags):
    runner = FakePio(returncode, output)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = chk.main(["--pio", "fake-pio"] + list(flags), runner=runner)
    return code, buf.getvalue(), runner


class MustPass(unittest.TestCase):
    def test_clean_run(self):
        code, text, runner = run_main(0, clean_plain())
        self.assertEqual(code, 0, text)
        self.assertNotIn("-v", runner.cmds[0])

    def test_clean_link_then_known_firmware_bin_typeerror(self):
        code, text, runner = run_main(1, clean_link_then_known(), "--check-std")
        self.assertEqual(code, 0, text)
        self.assertIn("note: tolerating", text)
        self.assertIn("-v", runner.cmds[0])

    def test_clean_verbose_run_without_bug(self):
        code, text, _ = run_main(0, HEAD + COMPILE + BOOTLOADER + LINK_V + SIZE + SUCCESS, "--check-std")
        self.assertEqual(code, 0, text)


class MustFail(unittest.TestCase):
    """Cases 1-3 are the Reviewer B1 holes; 4-6 must keep failing."""

    def test_1_success_then_failed(self):
        out = HEAD + COMPILE + BOOTLOADER + SUCCESS + LINK_V + SIZE + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_2_link_error_plus_known_typeerror(self):
        out = HEAD + COMPILE + LINK_V + UNDEFINED + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_2b_link_error_even_with_link_evidence_and_size_lines(self):
        out = HEAD + COMPILE + BOOTLOADER + LINK_V + SIZE + UNDEFINED + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_3_bootloader_image_then_link_failure_then_typeerror(self):
        out = HEAD + COMPILE + BOOTLOADER + LINK_V + UNDEFINED + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_4_compile_error_plus_known_typeerror(self):
        out = HEAD + COMPILE + COMPILE_ERROR + BOOTLOADER + LINK_V + SIZE + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_5_typeerror_with_no_image(self):
        out = HEAD + COMPILE + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_5b_typeerror_with_only_bootloader_image(self):
        out = HEAD + COMPILE + BOOTLOADER + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_6_different_typeerror(self):
        out = HEAD + COMPILE + BOOTLOADER + LINK_V + SIZE + OTHER_FAIL + OTHER_TB + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_6b_known_and_different_typeerror(self):
        out = clean_link_then_known() + OTHER_TB
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_known_typeerror_on_another_target(self):
        out = clean_link_then_known().replace("firmware.bin]", "firmware.elf]")
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_another_failed_target_next_to_known_typeerror(self):
        out = HEAD + COMPILE + BOOTLOADER + LINK_V + SIZE + "*** [.pio/build/esp32s3/foo.o] Error 1\n" + KNOWN_FAIL + TRACEBACK + FAILED
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)

    def test_two_failed_banners(self):
        self.assertEqual(run_main(1, clean_link_then_known() + FAILED, "--check-std")[0], 1)

    def test_known_typeerror_is_not_tolerated_without_check_std(self):
        self.assertEqual(run_main(1, clean_link_then_known())[0], 1)

    def test_known_typeerror_after_a_nonzero_exit_but_no_failed_banner(self):
        out = clean_link_then_known().replace(FAILED, "").replace(SUMMARY_FAILED, "")
        self.assertEqual(run_main(1, out, "--check-std")[0], 1)


class PlainCheckTrustsMoreThanTheExitCode(unittest.TestCase):
    """F1: exit 0 must not hide error lines or a failed build."""

    def test_exit0_with_compile_error_line(self):
        out = HEAD + COMPILE_ERROR + COMPILE + LINK_PLAIN + SIZE + SUCCESS
        code, text, _ = run_main(0, out)
        self.assertEqual(code, 1, text)
        self.assertIn("error line", text)

    def test_exit0_with_undefined_reference(self):
        out = HEAD + COMPILE + LINK_PLAIN + SIZE + "x.o: undefined reference to `y'\n" + SUCCESS
        self.assertEqual(run_main(0, out)[0], 1)

    def test_exit0_with_collect2(self):
        out = HEAD + COMPILE + LINK_PLAIN + SIZE + "collect2: ld returned 1 exit status\n" + SUCCESS
        self.assertEqual(run_main(0, out)[0], 1)

    def test_exit0_with_failed_banner(self):
        self.assertEqual(run_main(0, clean_plain() + FAILED)[0], 1)

    def test_exit0_without_success_banner(self):
        self.assertEqual(run_main(0, clean_plain().replace(SUCCESS, ""))[0], 1)

    def test_exit0_with_only_bootloader_image(self):
        out = HEAD + COMPILE + BOOTLOADER + SUCCESS
        self.assertEqual(run_main(0, out)[0], 1)


class OfflineAndStd(unittest.TestCase):
    def test_offline_fails_when_pio_downloads(self):
        out = clean_plain() + "Downloading toolchain-xtensa-esp32s3\n"
        self.assertEqual(run_main(0, out, "--offline")[0], 1)

    def test_offline_passes_when_nothing_is_fetched(self):
        self.assertEqual(run_main(0, clean_plain(), "--offline")[0], 0)

    def test_check_std_fails_on_gnu11_last(self):
        out = clean_link_then_known().replace("TinyRtcmVerify.cpp.o -c -std=gnu++17", "TinyRtcmVerify.cpp.o -c -std=gnu++17 -std=gnu++11")
        code, text, _ = run_main(1, out, "--check-std")
        self.assertEqual(code, 1, text)
        self.assertIn("gnu++11", text)


if __name__ == "__main__":
    unittest.main()
