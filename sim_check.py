#!/usr/bin/env python3
"""sim_check.py: check that both engines reproduce the simulator's trades,
and check the market maker's accounting.

Python 3 standard library only. Build first with CMake (see README.md).
Runs build/sim, seed 1, for 600 simulated seconds, seventeen times: with
tests/sim_MSFT_v4.params, tests/sim_MSFT_v5.params, tests/sim_MSFT_v6.params,
tests/sim_MSFT_v7.params and tests/sim_MSFT_v8.params, each without and with
the market maker (different market maker settings in the runs), plus two v6
runs with the 2012 Nasdaq fees (rebate=0.0029 take_fee=0.0030), the second
also with the informed-flow stress test at its upper level f_max = 0.8
(informed.py), plus five runs with two market makers (mm2=1 and mm2_ options):
two identical eager ones on v6 (latency 0) and on v8 (both 1 ms, with fees),
an eager one (5 ms, base rebate) against a patient one (50 ms, high-tier
rebate) on v6 and v8, and two eager ones with skew_mode=retreat (0 and 1 ms,
with fees) on v6. For
every run it feeds <prefix>_orders.txt to build/ob and build/brute and
compares their TRADE lines, in order, with <prefix>_trades.txt (the trades the
simulator got from the OrderBook class). Messages only the engines print
(failed cancels) and the final book are ignored.

It also checks that passing mm=0 (with other market maker settings, fees and
informed=0) gives byte-identical output to passing no market maker arguments,
that rebate=0 take_fee=0 informed=0 give byte-identical output (all six files
and stderr) to leaving them out in the market maker runs without fees (with
one market maker also mm2=0 with other mm2_ settings; with two also
mm2_rebate=0 mm2_take_fee=0; skew_mode=improve, the default, is given too),
and, for each market maker of the market maker runs, that:
  - the fills in <prefix>_mm_fills.csv (the second market maker:
    <prefix>_mm2_fills.csv, and likewise for its other files and its mm2:
    lines on stderr) are exactly the trades in <prefix>_trades.txt that
    involve the market maker's order ids (listed in <prefix>_mm_orders.csv),
    in the same order, and none is with itself;
  - inventory equals the sum of signed fills and never exceeds the limit;
  - cash equals the sum of signed fill values;
  - in every row of <prefix>_mm_pnl.csv, cash + inventory x mid equals the
    profit exactly, and in the last row and in the summary on stderr the
    inventory, cash, mid and profit match the fills, with spread earned +
    inventory profit = gross trading profit;
  - with fees, rebates = rebate x passive quantity and fees = take_fee x taker
    quantity (from the fills file's taker column), cash includes them, and
    net profit = gross trading profit + rebates - fees, in every row and in the
    summary. Money is counted in exact units of $0.0001.
With two market makers it also checks that their order ids are disjoint, that
every trade between them is in both fills files, as taker for the later
(incoming) order and passive for the resting one, and that the counts of such
trades on stderr match.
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
FEES = ["rebate=0.0029", "take_fee=0.0030"]
SIGMA = "sigma=0.4004"  # real MSFT 10-second mid std 1.2663 / sqrt(10), see informed.py
INFORMED_MAX = ["informed=0.8", SIGMA]  # stress test, not part of the validated simulator; its upper level f_max from informed.py
ZERO = ["rebate=0", "take_fee=0", "informed=0", SIGMA, "skew_mode=improve"]
MM2_OFF = ["mm2=0", "mm2_offset=2", "mm2_policy=patient", "mm2_tol=1", "mm2_latency=3", "mm2_rebate=0.0029", "mm2_skew_mode=retreat"]
MM2_ZERO = ["mm2_rebate=0", "mm2_take_fee=0", "mm2_skew_mode=improve"]


def second(opts):
    """The same options for the second market maker: mm=1 becomes mm2=1, every other key gets the mm2_ prefix."""
    return ["mm2=" + a.split("=", 1)[1] if a.startswith("mm=") else "mm2_" + a for a in opts]


MM2_EAGER_EAGER = MM_EAGER + second(MM_EAGER)
MM2_EAGER_EAGER_LATENCY = MM_EAGER + ["latency=1", "rebate=0.0020", "take_fee=0.0030"] + second(MM_EAGER + ["latency=1", "rebate=0.0020", "take_fee=0.0030"])
MM2_EAGER_PATIENT = MM_EAGER + ["latency=5", "rebate=0.0020", "take_fee=0.0030"] + second(MM_PATIENT + FEES)
MM2_RETREAT = MM_EAGER + ["skew_mode=retreat", "rebate=0.0020", "take_fee=0.0030"] + second(MM_EAGER + ["skew_mode=retreat", "latency=1", "rebate=0.0020", "take_fee=0.0030"])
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
    ("v6_mm_patient_fees", "sim_MSFT_v6.params", MM_PATIENT + FEES),
    ("v6_mm_eager_fees_informed", "sim_MSFT_v6.params", MM_EAGER + FEES + INFORMED_MAX),
    ("v6_mm2_eager_eager", "sim_MSFT_v6.params", MM2_EAGER_EAGER),
    ("v8_mm2_eager_eager_latency_fees", "sim_MSFT_v8.params", MM2_EAGER_EAGER_LATENCY),
    ("v6_mm2_eager_patient_latency_fees", "sim_MSFT_v6.params", MM2_EAGER_PATIENT),
    ("v8_mm2_eager_patient_latency_fees", "sim_MSFT_v8.params", MM2_EAGER_PATIENT),
    ("v6_mm2_retreat_latency_fees", "sim_MSFT_v6.params", MM2_RETREAT),
]
MM_OFF = ["mm=0", "offset=2", "size=50", "skew=1", "skew_mode=retreat", "limit=10", "policy=patient", "tol=3", "latency=7"] + FEES + ["informed=0", SIGMA] + MM2_OFF
OUTPUTS = ["_orders.txt", "_trades.txt", "_message.csv"]
MM_OUTPUTS = OUTPUTS + ["_mm_orders.csv", "_mm_pnl.csv", "_mm_fills.csv"]
MM2_OUTPUTS = MM_OUTPUTS + ["_mm2_orders.csv", "_mm2_pnl.csv", "_mm2_fills.csv"]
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


def agent_options(extra, tag):
    """The options of one market maker: mm2_ options with the prefix removed for the second, the others for the first."""
    pairs = [a.split("=", 1) for a in extra]
    if tag == "mm2":
        return {k[4:]: v for k, v in pairs if k.startswith("mm2_")}
    return {k: v for k, v in pairs if not k.startswith("mm2")}


def two_mm(extra):
    return "mm2=1" in extra


def check_mm(label, prefix, extra, stderr, tag="mm"):
    errors = []
    opts = agent_options(extra, tag)
    stderr = "\n".join(line for line in stderr.splitlines() if line.startswith(tag + ": "))
    label = f"{label} {tag}" if two_mm(extra) else label
    limit = int(opts.get("limit", "1000"))
    rebate, take_fee = Decimal(opts.get("rebate", "0")), Decimal(opts.get("take_fee", "0"))
    fees = rebate > 0 or take_fee > 0
    mm_side = {int(r["order_id"]): r["side"] for r in read_csv(f"{prefix}_{tag}_orders.csv")}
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
    fills = read_csv(f"{prefix}_{tag}_fills.csv")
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
    # Rebates on passive fills and fees on taker fills, from the fills file's taker column; zero without fees.
    passive_qty = sum(int(r["qty"]) for r in fills if r["taker"] == "0")
    taker_qty = sum(int(r["qty"]) for r in fills if r["taker"] == "1")
    rebates, paid = rebate * passive_qty, take_fee * taker_qty
    net_cash = cash + rebates - paid
    pnl = read_csv(f"{prefix}_{tag}_pnl.csv")
    if len(pnl) != SECONDS:
        errors.append(f"{len(pnl)} rows in the profit file, expected {SECONDS}")
    for row in pnl:
        row_cash, row_inventory, row_mid, row_profit = Decimal(row["cash"]), int(row["inventory"]), Decimal(row["mid"]), Decimal(row["profit"])
        if row_cash + row_inventory * row_mid != row_profit:
            errors.append(f"at {row['time']}: cash {row_cash} + inventory {row_inventory} x mid {row_mid} = {row_cash + row_inventory * row_mid}, profit file says {row_profit}")
            break
        if fees and Decimal(row["gross_profit"]) + Decimal(row["rebates"]) - Decimal(row["fees"]) != row_profit:
            errors.append(f"at {row['time']}: gross profit {row['gross_profit']} + rebates {row['rebates']} - fees {row['fees']} differs from profit {row_profit}")
            break
    if pnl:
        last = pnl[-1]
        last_cash, last_inventory, last_mid, last_profit = Decimal(last["cash"]), int(last["inventory"]), Decimal(last["mid"]), Decimal(last["profit"])
        gross = cash + inventory * last_mid
        if last_inventory != inventory:
            errors.append(f"final inventory {last_inventory} in the profit file, sum of signed fills is {inventory}")
        if last_cash != net_cash:
            errors.append(f"final cash {last_cash} in the profit file, sum of signed fill values + rebates - fees is {net_cash}")
        if fees:
            if Decimal(last["rebates"]) != rebates or Decimal(last["fees"]) != paid:
                errors.append(f"final rebates {last['rebates']} and fees {last['fees']} in the profit file, expected {rebates} and {paid}")
            if Decimal(last["gross_profit"]) != gross:
                errors.append(f"final gross profit {last['gross_profit']} in the profit file, sum of signed fill values + inventory x mid is {gross}")
        reported = {
            "inventory": summary_value(stderr, tag + r": final inventory (-?\d+)"),
            "cash": summary_value(stderr, tag + r": cash (-?[\d.]+),"),
            "mid": summary_value(stderr, r"final mid (-?[\d.]+)"),
            "spread": summary_value(stderr, r"spread earned (-?[\d.]+)"),
            "inventory profit": summary_value(stderr, r"inventory profit (-?[\d.]+)"),
        }
        if fees:
            reported["gross"] = summary_value(stderr, tag + r": gross trading profit (-?[\d.]+)")
            reported["rebates"] = summary_value(stderr, tag + r": rebates earned (-?[\d.]+)")
            reported["fees"] = summary_value(stderr, r"fees paid (-?[\d.]+)")
            reported["profit"] = summary_value(stderr, tag + r": net profit (-?[\d.]+)")
        else:
            reported["gross"] = reported["profit"] = summary_value(stderr, tag + r": total profit (-?[\d.]+)")
        if None in reported.values():
            errors.append("summary on stderr is missing a value: " + ", ".join(k for k, v in reported.items() if v is None))
        else:
            if int(reported["inventory"]) != inventory:
                errors.append(f"summary says final inventory {reported['inventory']}, sum of signed fills is {inventory}")
            if Decimal(reported["cash"]) != net_cash or Decimal(reported["mid"]) != last_mid:
                errors.append(f"summary says cash {reported['cash']} and mid {reported['mid']}, expected {net_cash} and {last_mid}")
            if Decimal(reported["gross"]) != gross:
                errors.append(f"summary says gross trading profit {reported['gross']}, sum of signed fill values + inventory x final mid = {gross}")
            if Decimal(reported["spread"]) + Decimal(reported["inventory profit"]) != Decimal(reported["gross"]):
                errors.append("spread earned + inventory profit differs from the gross trading profit")
            if fees and (Decimal(reported["rebates"]) != rebates or Decimal(reported["fees"]) != paid):
                errors.append(f"summary says rebates {reported['rebates']} and fees {reported['fees']}, expected {rebates} and {paid}")
            if Decimal(reported["profit"]) != net_cash + inventory * last_mid or Decimal(reported["profit"]) != last_profit:
                errors.append(f"summary says profit {reported['profit']}, cash + inventory x final mid = {net_cash + inventory * last_mid}, profit file says {last_profit}")
            if Decimal(reported["profit"]) != Decimal(reported["gross"]) + Decimal(reported.get("rebates") or 0) - Decimal(reported.get("fees") or 0):
                errors.append("gross trading profit + rebates - fees differs from the net profit")
    if errors:
        print(f"FAIL {label} market maker accounting")
        for e in errors:
            print("  " + e)
        return 1
    taker = sum(r["taker"] == "1" for r in fills)
    fee_text = f"; net {net_cash + inventory * last_mid} = gross {gross} + rebates {rebates} - fees {paid}" if fees else ""
    print(f"PASS {label} market maker: {len(actual)} fills ({taker} as taker) match the trades file, "
          f"inventory {inventory} (max {max_inventory} of {limit}), profit {net_cash + inventory * last_mid} = cash + inventory x mid{fee_text}")
    return 0


def check_cross(label, prefix, stderr):
    """Two market makers: disjoint ids, trades between them in both fills files, taker flag = the incoming (later) order."""
    errors = []
    tags = ("mm", "mm2")
    ids = [{int(r["order_id"]) for r in read_csv(f"{prefix}_{tag}_orders.csv")} for tag in tags]
    if ids[0] & ids[1]:
        errors.append(f"{len(ids[0] & ids[1])} order ids belong to both market makers")
    own = ([], [])
    total = [0, 0]
    for line in split_lines(Path(f"{prefix}_trades.txt").read_bytes()):
        m = TRADE_RE.match(line.decode())
        if not m:
            continue
        buy_id, sell_id, qty = int(m.group(1)), int(m.group(2)), int(m.group(3))
        cross = (buy_id in ids[0] and sell_id in ids[1]) or (buy_id in ids[1] and sell_id in ids[0])
        if cross:
            total[0] += 1
            total[1] += qty
        for k in (0, 1):
            for oid in (buy_id, sell_id):
                if oid in ids[k]:
                    own[k].append((cross, "1" if oid == max(buy_id, sell_id) else "0", qty))
    counts = []
    for k, tag in enumerate(tags):
        fills = read_csv(f"{prefix}_{tag}_fills.csv")
        if len(fills) != len(own[k]):
            errors.append(f"{tag}: {len(fills)} fills, the trades file has {len(own[k])} trades with its orders")
            continue
        wrong = sum(1 for f, (_, taker, _) in zip(fills, own[k]) if f["taker"] != taker)
        if wrong:
            errors.append(f"{tag}: {wrong} fills have a taker flag that does not match the incoming (later) order")
        mine = [x for x in own[k] if x[0]]
        counts.append((len(mine), sum(x[2] for x in mine), sum(x[1] == "1" for x in mine)))
        m = re.search(tag + r": (\d+) fills with the other market maker \((\d+) shares, (\d+) as taker\)", stderr)
        if m is None or tuple(int(x) for x in m.groups()) != counts[-1]:
            errors.append(f"{tag}: summary says {m.group(0) if m else '<missing>'}, expected {counts[-1]} (fills, shares, as taker)")
    m = re.search(r"sim: two market makers; (\d+) trades between them \((\d+) shares\)", stderr)
    if m is None or [int(m.group(1)), int(m.group(2))] != total:
        errors.append(f"summary says {m.group(0) if m else '<missing>'}, the trades file has {total[0]} trades between them ({total[1]} shares)")
    if len(counts) == 2 and (counts[0][:2] != tuple(total) or counts[1][:2] != tuple(total) or counts[0][2] + counts[1][2] != total[0]):
        errors.append(f"trades between them: mm {counts[0]}, mm2 {counts[1]}, total {total}; each must have all of them, one side as taker")
    if errors:
        print(f"FAIL {label} trades between the two market makers")
        for e in errors:
            print("  " + e)
        return 1
    print(f"PASS {label}: disjoint order ids, every taker flag matches the incoming order; {total[0]} trades between the two "
          f"market makers ({total[1]} shares) are in both fills files (mm took {counts[0][2]}, mm2 took {counts[1][2]})")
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
            two = two_mm(extra)
            for tag in ("mm", "mm2") if two else ("mm",):
                failed += check_mm(label, prefix, extra, stderr, tag)
            if two:
                failed += check_cross(label, prefix, stderr)
            if any(a.split("=", 1)[0] in ("rebate", "take_fee", "informed", "mm2_rebate", "mm2_take_fee") for a in extra):
                continue
            zero_prefix = OUT / f"check_{label}_zero_seed{SEED}_{SECONDS}s"
            zero_stderr = run_sim(sim, params, zero_prefix, extra + ZERO + (MM2_ZERO if two else MM2_OFF))
            if zero_stderr is None:
                failed += 1
                continue
            outputs = MM2_OUTPUTS if two else MM_OUTPUTS
            zero_text = "rebate=0 take_fee=0 informed=0 skew_mode=improve " + ("mm2_rebate=0 mm2_take_fee=0 mm2_skew_mode=improve" if two else "(and mm2=0 with other mm2_ settings)")
            same = [Path(f"{prefix}{s}").read_bytes() == Path(f"{zero_prefix}{s}").read_bytes() for s in outputs]
            if all(same) and zero_stderr == stderr:
                print(f"PASS {label}: {zero_text} output is byte-identical to leaving them out")
            else:
                print(f"FAIL {label}: {zero_text} output differs in " + ", ".join([s for s, ok in zip(outputs, same) if not ok] + ([] if zero_stderr == stderr else ["stderr"])))
                failed += 1
        else:
            off_prefix = OUT / f"check_{label}_mm0_seed{SEED}_{SECONDS}s"
            if run_sim(sim, params, off_prefix, MM_OFF) is None:
                failed += 1
                continue
            same = [Path(f"{prefix}{s}").read_bytes() == Path(f"{off_prefix}{s}").read_bytes() for s in OUTPUTS]
            if all(same):
                print(f"PASS {label}: mm=0 and mm2=0 (with rebate, take_fee, mm2_ settings and informed=0) output is byte-identical to no market maker arguments")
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
