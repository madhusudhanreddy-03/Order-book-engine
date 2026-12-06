#!/usr/bin/env python3
"""run_tests.py: run every tests/*.txt through ob and compare with its .expected file.

Python 3 standard library only. Build first with CMake (see README.md).
Also runs build/book_test, which checks OrderBook queries that the input
format cannot reach (best_bid_below, best_ask_above, orders_at).
Only stdout is compared; the timing lines on stderr are ignored.
A test also fails if ob exits non-zero or crashes (for example a sanitizer
error); its stderr is then printed.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
EXE = ".exe" if os.name == "nt" else ""
TIMEOUT = 10  # seconds per program run
BUILD_HINT = 'Build first: cmake -S . -B build -G "MinGW Makefiles" then cmake --build build'


def find_exe(name):
    path = BUILD / (name + EXE)
    if not path.is_file():
        print(BUILD_HINT)
        sys.exit(1)
    return path


def split_lines(data):
    """Split bytes into lines, treating CRLF and LF the same and ignoring one trailing empty line."""
    lines = [line[:-1] if line.endswith(b"\r") else line for line in data.split(b"\n")]
    if lines and lines[-1] == b"":
        lines.pop()
    return lines


def first_difference(expected, actual):
    """Return the 0-based index of the first differing line, or None if equal."""
    for i in range(max(len(expected), len(actual))):
        e = expected[i] if i < len(expected) else None
        a = actual[i] if i < len(actual) else None
        if e != a:
            return i
    return None


def show(line):
    return "<no line>" if line is None else repr(line.decode("utf-8", errors="replace"))


def describe_exit(code):
    """Describe a non-zero return code: a negative one means a POSIX signal."""
    return f"killed by signal {-code}" if code < 0 else f"exit code {code}"


def print_stderr(data):
    for line in split_lines(data):
        print("  stderr: " + line.decode("utf-8", errors="replace"))


def main():
    ob = find_exe("ob")
    tests = sorted((ROOT / "tests").glob("*.txt"))
    failed = 0
    for test in tests:
        exp_file = test.with_suffix(".expected")
        if not exp_file.is_file():
            print(f"MISSING {exp_file.name}")
            failed += 1
            continue
        try:
            result = subprocess.run([str(ob)], input=test.read_bytes(),
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            print(f"FAIL {test.name} (timed out after {TIMEOUT}s)")
            failed += 1
            continue
        if result.returncode != 0:
            print(f"FAIL {test.name} ({ob.name} {describe_exit(result.returncode)})")
            print_stderr(result.stderr)
            failed += 1
            continue
        expected = split_lines(exp_file.read_bytes())
        actual = split_lines(result.stdout)
        i = first_difference(expected, actual)
        if i is None:
            print(f"PASS {test.name}")
        else:
            print(f"FAIL {test.name}")
            print(f"  first difference at line {i + 1}")
            print(f"  expected: {show(expected[i] if i < len(expected) else None)}")
            print(f"  actual:   {show(actual[i] if i < len(actual) else None)}")
            failed += 1
    book_test = find_exe("book_test")
    try:
        result = subprocess.run([str(book_test)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f"FAIL {book_test.name} (timed out after {TIMEOUT}s)")
        result = None
        failed += 1
    if result is not None:
        for line in split_lines(result.stdout):
            print(line.decode("utf-8", errors="replace"))
        if result.returncode != 0:
            print(f"FAIL {book_test.name} ({describe_exit(result.returncode)})")
            print_stderr(result.stderr)
            failed += 1
    if failed == 0:
        print("All tests passed")
    else:
        print(f"{failed} test(s) failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
