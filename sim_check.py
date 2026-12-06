#!/usr/bin/env python3
"""sim_check.py: check that both engines reproduce the simulator's trades,
and check the market maker's accounting.

Python 3 standard library only. Build first with CMake (see README.md).
Runs build/sim, seed 1, for 600 simulated seconds, ten times: with
tests/sim_MSFT_v4.params, tests/sim_MSFT_v5.params, tests/sim_MSFT_v6.params,
tests/sim_MSFT_v7.params and tests/sim_MSFT_v8.params, each without and with
the market maker (different market maker settings in the runs). For
every run it feeds <prefix>_orders.txt to build/ob and build/brute and
compares their TRADE lines, in order, with <prefix>_trades.txt (the trades the
simulator got from the OrderBook class). Messages only the engines print
(failed cancels) and the final book are ignored.

It also checks that passing mm=0 (with other market maker settings) gives
byte-identical output to passing no market maker arguments, and, for the
market maker runs, that:
  - the fills in <prefix>_mm_fills.csv are exactly the trades in
    <prefix>_trades.txt that involve the market maker's order ids (listed in
    <prefix>_mm_orders.csv), in the same order, and none is with itself;
  - inventory equals the sum of signed fills and never exceeds the limit;
  - cash equals the sum of signed fill values;
  - in the last row of <prefix>_mm_pnl.csv, cash + inventory x mid equals the
    profit exactly, and the summary on stderr reports the same inventory,
    cash, mid and profit, with spread earned + inventory profit = profit.
Exits with 1 on any difference, or if a program exits non-zero or crashes
(for example a sanitizer error).

tests/sim_MSFT_vN.params is a tracked copy of data/calib/MSFT_vN.params
(v4: v5 without the move_cancel lines; v6: v5 plus the burst lines; v7: v6
plus first-piece sizes by queue and the re-placement lines; v8: order moves,
whose MODIFY lines the engines must also reproduce; v6 is the main
version and data/calib/MSFT.params is a copy of it), because data/ is git-ignored and the LOBSTER files
are not in the repository. Outputs go in data/sim/ (git-ignored).
"""
import csv
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
EXE = ".exe" if os.name == "nt" else ""
OUT = ROOT / "data" / "sim"
SEED = 1
SECONDS = 600
TIMEOUT = 120  # seconds per program run
BUILD_HINT = 'Build first: cmake -S . -B build -G "MinGW Makefiles" then cmake --build build'
MM_EAGER = ["mm=1", "offset=0", "size=100", "skew=0.5", "limit=1000", "policy=eager"]
MM_PATIENT = ["mm=1", "offset=0", "size=100", "skew=0.2", "limit=300", "policy=patient", "tol=1", "latency=50"]
RUNS = [
    ("v4", "sim_MSFT_v4.params", []),
    ("v5", "sim_MSFT_v5.params", []),
    ("v6", "sim_MSFT_v6.params", []),
    ("v7", "sim_MSFT_v7.params", []),
    ("v8", "sim_MSFT_v8.params", []),
    ("v4_mm_patient", "sim_MSFT_v4.params", MM_PATIENT),
    ("v5_mm_eager", "sim_MSFT_v5.params", MM_EAGER),
    ("v6_mm_eager", "sim_MSFT_v6.params", MM_EAGER),
    ("v7_mm_patient", "sim_MSFT_v7.params", MM_PATIENT),
    ("v8_mm_patient", "sim_MSFT_v8.params", MM_PATIENT),
]
MM_OFF = ["mm=0", "offset=2", "size=50", "skew=1", "limit=10", "policy=patient", "tol=3", "latency=7"]
OUTPUTS = ["_orders.txt", "_trades.txt", "_message.csv"]
TRADE_RE = re.compile(r"TRADE buy #(\d+) sell #(\d+) (\d+) @ (\S+)$")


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


def run_sim(sim, params, prefix, extra):
    """Run the simulator; return its stderr as text, or None if it failed."""
    result = run([str(sim), str(params), str(SEED), str(SECONDS), str(prefix)] + extra)
    if result.returncode != 0:
        failed_run(sim.name, result)
        return None
    return result.stderr.decode("utf-8", errors="replace")


def check_engines(label, engines, prefix):
    orders = Path(f"{prefix}_orders.txt").read_bytes()
    expected = split_lines(Path(f"{prefix}_trades.txt").read_bytes())
    commands = len(split_lines(orders))
    if not expected:
        print(f"FAIL {label}: the simulator produced no trades, so there is nothing to compare")
        return 1
    failed = 0
    for exe in engines:
        result = run([str(exe)], orders)
        if result.returncode != 0:
            failed += failed_run(f"{label} {exe.name}", result)
            continue
        actual = [line for line in split_lines(result.stdout) if line.startswith(b"TRADE ")]
        if actual == expected:
            continue
        i = next(k for k in range(max(len(actual), len(expected))) if k >= len(actual) or k >= len(expected) or actual[k] != expected[k])
        print(f"FAIL {label} {exe.name}: {len(actual)} TRADE lines, simulator has {len(expected)}")
        print(f"  first difference at trade {i + 1}")
        print(f"  simulator: {expected[i].decode() if i < len(expected) else '<no line>'}")
        print(f"  {exe.name}: {actual[i].decode() if i < len(actual) else '<no line>'}")
        failed += 1
    if failed == 0:
        print(f"PASS {label}: {commands} commands, {len(expected)} trades identical in ob and brute")
    return failed


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def summary_value(stderr, pattern):
    m = re.search(pattern, stderr)
    return m.group(1) if m else None


def check_mm(label, prefix, extra, stderr):
    errors = []
    limit = int(dict(a.split("=", 1) for a in extra).get("limit", "1000"))
    mm_side = {int(r["order_id"]): r["side"] for r in read_csv(f"{prefix}_mm_orders.csv")}
    expected = []
    for line in split_lines(Path(f"{prefix}_trades.txt").read_bytes()):
        m = TRADE_RE.match(line.decode())
        if not m:
            errors.append(f"cannot parse trade line {line.decode()!r}")
            continue
        buy_id, sell_id, qty, price = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        if buy_id in mm_side and sell_id in mm_side:
            errors.append(f"market maker traded with itself: {line.decode()}")
        elif buy_id in mm_side:
            expected.append((buy_id, "BUY", price, qty))
        elif sell_id in mm_side:
            expected.append((sell_id, "SELL", price, qty))
    fills = read_csv(f"{prefix}_mm_fills.csv")
    actual = [(int(r["order_id"]), r["side"], r["price"], int(r["qty"])) for r in fills]
    if actual != expected:
        i = next(k for k in range(max(len(actual), len(expected))) if k >= len(actual) or k >= len(expected) or actual[k] != expected[k])
        errors.append(f"{len(actual)} fills, trades file has {len(expected)} market maker trades; first difference at fill {i + 1}: "
                      f"fills file {actual[i] if i < len(actual) else '<none>'}, trades file {expected[i] if i < len(expected) else '<none>'}")
    for order_id, side, _, _ in actual:
        if mm_side.get(order_id) != side:
            errors.append(f"fill for order #{order_id} has side {side}, the order was {mm_side.get(order_id)}")
            break
    inventory = 0
    cash = Decimal(0)
    max_inventory = 0
    for _, side, price, qty in actual:
        sign = 1 if side == "BUY" else -1
        inventory += sign * qty
        cash -= sign * qty * Decimal(price)
        max_inventory = max(max_inventory, abs(inventory))
    if max_inventory > limit:
        errors.append(f"inventory reached {max_inventory}, above the limit {limit}")
    pnl = read_csv(f"{prefix}_mm_pnl.csv")
    if len(pnl) != SECONDS:
        errors.append(f"{len(pnl)} rows in the profit file, expected {SECONDS}")
    if pnl:
        last = pnl[-1]
        last_cash, last_inventory, last_mid, last_profit = Decimal(last["cash"]), int(last["inventory"]), Decimal(last["mid"]), Decimal(last["profit"])
        if last_inventory != inventory:
            errors.append(f"final inventory {last_inventory} in the profit file, sum of signed fills is {inventory}")
        if last_cash != cash:
            errors.append(f"final cash {last_cash} in the profit file, sum of signed fill values is {cash}")
        if last_cash + last_inventory * last_mid != last_profit:
            errors.append(f"cash {last_cash} + inventory {last_inventory} x mid {last_mid} = {last_cash + last_inventory * last_mid}, profit file says {last_profit}")
        reported = {
            "inventory": summary_value(stderr, r"mm: final inventory (-?\d+)"),
            "cash": summary_value(stderr, r"mm: cash (-?[\d.]+),"),
            "mid": summary_value(stderr, r"final mid (-?[\d.]+)"),
            "profit": summary_value(stderr, r"mm: total profit (-?[\d.]+)"),
            "spread": summary_value(stderr, r"spread earned (-?[\d.]+)"),
            "inventory profit": summary_value(stderr, r"inventory profit (-?[\d.]+)"),
        }
        if None in reported.values():
            errors.append("summary on stderr is missing a value: " + ", ".join(k for k, v in reported.items() if v is None))
        else:
            if int(reported["inventory"]) != inventory:
                errors.append(f"summary says final inventory {reported['inventory']}, sum of signed fills is {inventory}")
            if Decimal(reported["cash"]) != cash or Decimal(reported["mid"]) != last_mid:
                errors.append(f"summary says cash {reported['cash']} and mid {reported['mid']}, expected {cash} and {last_mid}")
            if Decimal(reported["profit"]) != cash + inventory * last_mid:
                errors.append(f"summary says profit {reported['profit']}, cash + inventory x final mid = {cash + inventory * last_mid}")
            if Decimal(reported["spread"]) + Decimal(reported["inventory profit"]) != Decimal(reported["profit"]):
                errors.append("spread earned + inventory profit differs from total profit")
    if errors:
        print(f"FAIL {label} market maker accounting")
        for e in errors:
            print("  " + e)
        return 1
    taker = sum(r["taker"] == "1" for r in fills)
    print(f"PASS {label} market maker: {len(actual)} fills ({taker} as taker) match the trades file, "
          f"inventory {inventory} (max {max_inventory} of {limit}), profit {cash + inventory * last_mid} = cash + inventory x mid")
    return 0


def main():
    sim = find_exe("sim")
    engines = [find_exe("ob"), find_exe("brute")]
    OUT.mkdir(parents=True, exist_ok=True)
    failed = 0
    for label, params_name, extra in RUNS:
        params = ROOT / "tests" / params_name
        if not params.is_file():
            print(f"{params.relative_to(ROOT)} not found")
            return 1
        prefix = OUT / f"check_{label}_seed{SEED}_{SECONDS}s"
        stderr = run_sim(sim, params, prefix, extra)
        if stderr is None:
            failed += 1
            continue
        failed += check_engines(label, engines, prefix)
        if extra:
            failed += check_mm(label, prefix, extra, stderr)
        else:
            off_prefix = OUT / f"check_{label}_mm0_seed{SEED}_{SECONDS}s"
            if run_sim(sim, params, off_prefix, MM_OFF) is None:
                failed += 1
                continue
            same = [Path(f"{prefix}{s}").read_bytes() == Path(f"{off_prefix}{s}").read_bytes() for s in OUTPUTS]
            if all(same):
                print(f"PASS {label}: mm=0 output is byte-identical to no market maker arguments")
            else:
                print(f"FAIL {label}: mm=0 output differs in " + ", ".join(s for s, ok in zip(OUTPUTS, same) if not ok))
                failed += 1
    if failed == 0:
        print(f"Simulator check passed: {len(RUNS)} runs, trades identical in ob and brute, market maker accounting exact")
    else:
        print(f"Simulator check failed: {failed} problem(s)")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
