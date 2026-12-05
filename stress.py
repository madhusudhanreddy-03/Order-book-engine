#!/usr/bin/env python3
"""stress.py: compare ob and brute on random inputs from gen.

Usage: python stress.py [seeds] [lines]    (defaults: 1000 seeds, 300 lines)

Python 3 standard library only. Build first with CMake (see README.md).
Only stdout is compared; the timing lines on stderr are ignored.
On the first mismatch the input is saved to fail_input.txt.
A program that exits non-zero or crashes (for example a sanitizer error) also
stops the run; its stderr is printed.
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
FAIL_FILE = ROOT / "fail_input.txt"


def find_exe(name):
    path = BUILD / (name + EXE)
    if not path.is_file():
        print(BUILD_HINT)
        sys.exit(1)
    return path


def run(exe, args=(), stdin=b""):
    """Run exe and return its CompletedProcess, or None on timeout."""
    try:
        return subprocess.run([str(exe), *args], input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None


def describe_exit(code):
    """Describe a non-zero return code: a negative one means a POSIX signal."""
    return f"killed by signal {-code}" if code < 0 else f"exit code {code}"


def report_failed_exit(exe, result, seed, saved):
    where = " (input saved to fail_input.txt)" if saved else ""
    print(f"ERROR: {exe.name} {describe_exit(result.returncode)} at seed {seed}{where}")
    for line in split_lines(result.stderr):
        print("  stderr: " + line.decode("utf-8", errors="replace"))


def split_lines(data):
    """Split bytes into lines, treating CRLF and LF the same and ignoring one trailing empty line."""
    lines = [line[:-1] if line.endswith(b"\r") else line for line in data.split(b"\n")]
    if lines and lines[-1] == b"":
        lines.pop()
    return lines


def print_lines(lines):
    for line in lines:
        print(line.decode("utf-8", errors="replace"))


def parse_positive(text, what):
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        print(f"{what} must be a positive integer, got {text!r}")
        print("Usage: python stress.py [seeds] [lines]")
        sys.exit(2)
    return value


def main():
    args = sys.argv[1:]
    if len(args) > 2:
        print("Usage: python stress.py [seeds] [lines]")
        return 2
    runs = parse_positive(args[0], "seeds") if len(args) >= 1 else 1000
    lines = parse_positive(args[1], "lines") if len(args) >= 2 else 300

    ob = find_exe("ob")
    brute = find_exe("brute")
    gen = find_exe("gen")

    for seed in range(1, runs + 1):
        g = run(gen, [str(seed), str(lines)])
        if g is None:
            print(f"TIMEOUT: {gen.name} at seed {seed}")
            return 1
        if g.returncode != 0:
            report_failed_exit(gen, g, seed, saved=False)
            return 1
        inp = g.stdout
        a = run(ob, stdin=inp)
        b = run(brute, stdin=inp)
        if a is None or b is None:
            FAIL_FILE.write_bytes(inp)
            slow = ob.name if a is None else brute.name
            print(f"TIMEOUT: {slow} at seed {seed} (input saved to fail_input.txt)")
            return 1
        for exe, result in ((ob, a), (brute, b)):
            if result.returncode != 0:
                FAIL_FILE.write_bytes(inp)
                report_failed_exit(exe, result, seed, saved=True)
                return 1
        a_lines, b_lines = split_lines(a.stdout), split_lines(b.stdout)
        if a_lines != b_lines:
            FAIL_FILE.write_bytes(inp)
            print(f"MISMATCH at seed {seed} (input saved to fail_input.txt)")
            print(f"--- {ob.name} ---")
            print_lines(a_lines)
            print(f"--- {brute.name} ---")
            print_lines(b_lines)
            return 1
        if seed % 100 == 0:
            print(f"{seed} / {runs} passed")
    print(f"All {runs} random tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
