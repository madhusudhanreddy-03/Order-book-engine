#!/usr/bin/env python3
import csv
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXE = ROOT / "build" / ("ob.exe" if os.name == "nt" else "ob")
INPUT = ROOT / "real.txt"
EXPECTED = ROOT / "real_expected.csv"

EXACT = "exact"
DIFF_REST = "same price and qty, different resting order"
DIFF_PRICE = "different price"
NO_FILL = "no fill"
OTHER = "other"
CLASSES = [EXACT, DIFF_REST, DIFF_PRICE, NO_FILL, OTHER]


def main():
    if not EXE.is_file():
        print(f"{EXE} not found. Build first: cmake --build build")
        sys.exit(1)
    for p in (INPUT, EXPECTED):
        if not p.is_file():
            print(f"{p.name} not found. Run convert_lobster.py first.")
            sys.exit(1)

    with open(EXPECTED, newline="") as f:
        expected = [
            {
                "ioc": int(r["ioc_id"]),
                "resting": int(r["resting_id"]),
                "qty": int(r["qty"]),
                "price": r["price"],
            }
            for r in csv.DictReader(f)
        ]
    expected_by_ioc = {e["ioc"]: e for e in expected}

    input_lines = INPUT.read_text().splitlines()
    id_line = {}
    ioc_side = {}
    remaining = {}
    fully_executed_at = {}
    next_id = 0
    for n, line in enumerate(input_lines, 1):
        w = line.split()
        if not w:
            continue
        if w[0] in ("BUY", "SELL"):
            next_id += 1
            id_line[next_id] = n
            if len(w) == 4 and w[3] == "IOC":
                ioc_side[next_id] = w[0]
                e = expected_by_ioc.get(next_id)
                if e and e["resting"] in remaining:
                    remaining[e["resting"]] -= e["qty"]
                    if remaining[e["resting"]] <= 0:
                        fully_executed_at[e["resting"]] = next_id
                        del remaining[e["resting"]]
            else:
                remaining[next_id] = int(w[1])
        elif w[0] == "MODIFY":
            remaining[int(w[1])] = int(w[2])
        elif w[0] == "CANCEL":
            remaining.pop(int(w[1]), None)

    with open(INPUT, "rb") as f:
        run = subprocess.run([str(EXE)], stdin=f, capture_output=True)
    if run.returncode != 0:
        print(f"ob exited with code {run.returncode}")
        print(run.stderr.decode(errors="replace"))
        return

    fills = {}
    engine_trades = 0
    no_ioc_trades = 0
    stale_trades = 0
    stale_iocs = set()
    for line in run.stdout.decode().splitlines():
        if not line.startswith("TRADE "):
            continue
        engine_trades += 1
        w = line.split()
        buy_id, sell_id, qty, price = int(w[2][1:]), int(w[4][1:]), int(w[5]), w[7]
        if ioc_side.get(buy_id) == "BUY":
            ioc, resting = buy_id, sell_id
        elif ioc_side.get(sell_id) == "SELL":
            ioc, resting = sell_id, buy_id
        else:
            no_ioc_trades += 1
            continue
        done = fully_executed_at.get(resting)
        stale = done is not None and done < ioc
        if stale:
            stale_trades += 1
            stale_iocs.add(ioc)
        fills.setdefault(ioc, []).append((resting, qty, price, stale))

    def classify(e):
        got = fills.get(e["ioc"], [])
        if not got:
            return NO_FILL
        if [g[:3] for g in got] == [(e["resting"], e["qty"], e["price"])]:
            return EXACT
        if any(g[2] != e["price"] for g in got):
            return DIFF_PRICE
        if sum(g[1] for g in got) == e["qty"]:
            return DIFF_REST
        return OTHER

    by_class = {c: [] for c in CLASSES}
    for e in expected:
        by_class[classify(e)].append(e)

    total = len(expected)
    print(f"Expected trades (one per IOC): {total}")
    print(f"Engine trades: {engine_trades}")
    if no_ioc_trades:
        print(f"Engine trades without an IOC: {no_ioc_trades}")
    print()
    for c in CLASSES:
        n = len(by_class[c])
        pct = 100.0 * n / total if total else 0.0
        print(f"  {c:<45} {n:>6}  {pct:5.1f}%")
    print()
    print(f"Engine trades against an order already fully executed in the real data: {stale_trades} (in {len(stale_iocs)} IOCs)")

    def show(oid):
        n = id_line.get(oid)
        return f"line {n}: {input_lines[n - 1]}" if n else "not in input"

    for c in CLASSES[1:]:
        if not by_class[c]:
            continue
        print()
        print(f"First examples: {c}")
        for e in by_class[c][:3]:
            print(f"  IOC #{e['ioc']} {show(e['ioc'])}")
            print(f"    expected: resting #{e['resting']} {e['qty']} @ {e['price']}   {show(e['resting'])}")
            got = fills.get(e["ioc"], [])
            if not got:
                print("    engine:   no fill")
            for resting, qty, price, stale in got:
                note = f"  [stale: fully executed at IOC #{fully_executed_at[resting]}]" if stale else ""
                print(f"    engine:   resting #{resting} {qty} @ {price}   {show(resting)}{note}")


if __name__ == "__main__":
    main()
