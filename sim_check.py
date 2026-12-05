#!/usr/bin/env python3
"""sim_check.py: check that both engines reproduce the simulator's trades.

Python 3 standard library only. Build first with CMake (see README.md).
Runs build/sim with tests/sim_MSFT.params, seed 1, for 600 simulated seconds,
then feeds <prefix>_orders.txt to build/ob and build/brute and compares their
TRADE lines, in order, with <prefix>_trades.txt (the trades the simulator got
from the OrderBook class). Messages only the engines print (failed cancels)
and the final book are ignored. Exits with 1 on any difference, or if a
program exits non-zero or crashes (for example a sanitizer error).

tests/sim_MSFT.params is a tracked copy of data/calib/MSFT.params, because
data/ is git-ignored and the LOBSTER files are not in the repository.
Outputs go in data/sim/ (git-ignored).
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
EXE = ".exe" if os.name == "nt" else ""
PARAMS = ROOT / "tests" / "sim_MSFT.params"
OUT = ROOT / "data" / "sim"
SEED = 1
SECONDS = 600
TIMEOUT = 120  # seconds per program run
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


def describe_exit(code):
    """Describe a non-zero return code: a negative one means a POSIX signal."""
    return f"killed by signal {-code}" if code < 0 else f"exit code {code}"


def run(cmd, data=None):
    try:
        return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f"FAIL {Path(cmd[0]).name} timed out after {TIMEOUT}s")
        sys.exit(1)


def failed_run(name, result):
    print(f"FAIL {name} ({describe_exit(result.returncode)})")
    for line in split_lines(result.stderr):
        print("  stderr: " + line.decode("utf-8", errors="replace"))
    return 1


def main():
    sim = find_exe("sim")
    engines = [find_exe("ob"), find_exe("brute")]
    if not PARAMS.is_file():
        print(f"{PARAMS.relative_to(ROOT)} not found")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    prefix = OUT / f"check_seed{SEED}_{SECONDS}s"
    result = run([str(sim), str(PARAMS), str(SEED), str(SECONDS), str(prefix)])
    if result.returncode != 0:
        return failed_run(sim.name, result)
    orders = Path(f"{prefix}_orders.txt").read_bytes()
    expected = split_lines(Path(f"{prefix}_trades.txt").read_bytes())
    commands = len(split_lines(orders))
    if not expected:
        print("FAIL the simulator produced no trades, so there is nothing to compare")
        return 1
    failed = 0
    for exe in engines:
        result = run([str(exe)], orders)
        if result.returncode != 0:
            failed += failed_run(exe.name, result)
            continue
        actual = [line for line in split_lines(result.stdout) if line.startswith(b"TRADE ")]
        if actual == expected:
            print(f"PASS {exe.name}: {len(actual)} TRADE lines match")
            continue
        i = next(k for k in range(max(len(actual), len(expected))) if k >= len(actual) or k >= len(expected) or actual[k] != expected[k])
        print(f"FAIL {exe.name}: {len(actual)} TRADE lines, simulator has {len(expected)}")
        print(f"  first difference at trade {i + 1}")
        print(f"  simulator: {expected[i].decode() if i < len(expected) else '<no line>'}")
        print(f"  {exe.name}: {actual[i].decode() if i < len(actual) else '<no line>'}")
        failed += 1
    if failed == 0:
        print(f"Simulator check passed: {commands} commands, {len(expected)} trades identical in ob and brute")
    else:
        print(f"Simulator check failed for {failed} engine(s)")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
